from __future__ import annotations

from functools import partial

import anyio
import av

from services.voice_capacity import (
    get_audio_processing_limiter
)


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
# SYNCHRONOUS AUDIO COPY
# ==========================================

def _copy_audio_sync(
    source,
    destination,
    max_bytes: int,
    chunk_size: int
) -> int:

    total_bytes = 0

    source.seek(0)

    while True:

        chunk = source.read(chunk_size)

        if not chunk:
            break

        if total_bytes + len(chunk) > max_bytes:

            raise AudioUploadTooLarge(
                "Audio file exceeds the size limit."
            )

        destination.write(chunk)

        total_bytes += len(chunk)

    destination.flush()

    return total_bytes


# ==========================================
# NON-BLOCKING AUDIO COPY
# ==========================================

async def copy_upload_in_chunks(
    upload_file,
    destination,
    max_bytes: int,
    chunk_size: int = 1024 * 1024
) -> int:

    return await anyio.to_thread.run_sync(

        partial(
            _copy_audio_sync,
            upload_file.file,
            destination,
            max_bytes,
            chunk_size
        ),

        limiter=get_audio_processing_limiter(),

        abandon_on_cancel=False
    )


# ==========================================
# AUDIO DURATION VALIDATION
# ==========================================

def get_decoded_audio_duration(
    audio_path: str,
    max_duration_seconds: float
) -> float:

    try:

        with av.open(audio_path) as container:

            if not container.streams.audio:

                raise AudioFileError(
                    "No audio stream found."
                )

            duration_seconds = 0.0

            for frame in container.decode(audio=0):

                sample_rate = frame.sample_rate

                if not sample_rate or not frame.samples:
                    continue

                duration_seconds += (
                    frame.samples / sample_rate
                )

                if duration_seconds > max_duration_seconds:

                    raise AudioDurationLimitExceeded(
                        "Audio duration exceeds the limit."
                    )

            if duration_seconds <= 0:

                raise AudioFileError(
                    "Audio stream contained no samples."
                )

            return duration_seconds

    except (
        AudioFileError,
        AudioDurationLimitExceeded
    ):

        raise

    except Exception as exc:

        raise AudioFileError(
            "Audio file could not be decoded."
        ) from exc