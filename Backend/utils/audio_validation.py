from __future__ import annotations

from typing import BinaryIO

import av
import numpy as np

from av.audio.resampler import AudioResampler


# ==========================================
# WHISPER AUDIO CONFIGURATION
# ==========================================

WHISPER_SAMPLE_RATE = 16000


# ==========================================
# CUSTOM AUDIO EXCEPTIONS
# ==========================================

class AudioFileError(ValueError):
    pass


class AudioUploadTooLarge(ValueError):
    pass


class AudioDurationLimitExceeded(ValueError):
    pass


# ==========================================
# VALIDATE AND DECODE AUDIO ONCE
# ==========================================

def decode_and_validate_audio(
    audio_file: BinaryIO,
    max_bytes: int,
    max_duration_seconds: float
) -> np.ndarray:

    # ======================================
    # STEP 1: VALIDATE ACTUAL FILE SIZE
    # ======================================

    audio_file.seek(0, 2)

    file_size = audio_file.tell()

    audio_file.seek(0)

    if file_size == 0:

        raise AudioFileError(
            "Audio file is empty."
        )

    if file_size > max_bytes:

        raise AudioUploadTooLarge(
            "Audio file exceeds the size limit."
        )


    # ======================================
    # STEP 2: PREPARE OUTPUT BUFFER
    # ======================================

    max_samples = int(
        max_duration_seconds
        * WHISPER_SAMPLE_RATE
    )

    pcm_buffer = bytearray()

    total_samples = 0


    # ======================================
    # STEP 3: CONFIGURE AUDIO RESAMPLER
    # ======================================

    resampler = AudioResampler(
        format="s16",
        layout="mono",
        rate=WHISPER_SAMPLE_RATE
    )


    # ======================================
    # STEP 4: COLLECT VALIDATED PCM SAMPLES
    # ======================================

    def append_frame(
        frame: av.AudioFrame
    ) -> None:

        nonlocal total_samples

        samples = frame.samples

        if samples <= 0:

            return

        if total_samples + samples > max_samples:

            raise AudioDurationLimitExceeded(
                "Audio duration exceeds the limit."
            )

        data = frame.to_ndarray()

        pcm_buffer.extend(
            data.tobytes()
        )

        total_samples += samples


    try:

        # ==================================
        # STEP 5: DECODE ORIGINAL UPLOAD
        # ==================================

        with av.open(
            audio_file,
            mode="r"
        ) as container:

            if not container.streams.audio:

                raise AudioFileError(
                    "No audio stream found."
                )

            for frame in container.decode(audio=0):

                if not frame.samples:

                    continue

                if not frame.sample_rate:

                    raise AudioFileError(
                        "Invalid audio sample rate."
                    )

                # Ignore source timestamp discontinuities.

                frame.pts = None


                # Convert each frame into
                # 16 kHz mono audio.

                for output_frame in resampler.resample(
                    frame
                ):

                    append_frame(output_frame)


            # Flush remaining audio from resampler.

            for output_frame in resampler.resample(
                None
            ):

                append_frame(output_frame)


        # ==================================
        # STEP 6: VALIDATE DECODED AUDIO
        # ==================================

        if total_samples == 0:

            raise AudioFileError(
                "Audio contains no decodable samples."
            )


        # ==================================
        # STEP 7: CONVERT PCM TO NUMPY
        # ==================================

        pcm_array = np.frombuffer(
            pcm_buffer,
            dtype=np.int16
        )


        # Convert int16 audio into normalized
        # float32 audio for Whisper.

        audio_array = np.divide(
            pcm_array,
            32768.0,
            dtype=np.float32
        )

        return audio_array


    except (
        AudioFileError,
        AudioUploadTooLarge,
        AudioDurationLimitExceeded
    ):

        raise

    except (
        av.error.FFmpegError,
        ValueError,
        EOFError
    ) as exc:

        raise AudioFileError(
            "Audio could not be decoded."
        ) from exc