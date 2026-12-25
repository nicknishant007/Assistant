import av


class AudioFileError(ValueError):
    pass


class AudioUploadTooLarge(ValueError):
    pass


class AudioDurationLimitExceeded(ValueError):
    pass


async def copy_upload_in_chunks(
    upload_file,
    destination,
    max_bytes: int,
    chunk_size: int = 1024 * 1024,
) -> int:
    total_bytes = 0

    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            return total_bytes

        if total_bytes + len(chunk) > max_bytes:
            raise AudioUploadTooLarge

        destination.write(chunk)
        total_bytes += len(chunk)


def get_decoded_audio_duration(
    audio_path: str,
    max_duration_seconds: float,
) -> float:
    try:
        with av.open(audio_path) as container:
            if not container.streams.audio:
                raise AudioFileError("No audio stream found")

            duration_seconds = 0.0
            for frame in container.decode(audio=0):
                sample_rate = frame.sample_rate
                if not sample_rate or not frame.samples:
                    continue

                duration_seconds += frame.samples / sample_rate
                if duration_seconds > max_duration_seconds:
                    raise AudioDurationLimitExceeded

            if duration_seconds <= 0:
                raise AudioFileError("Audio stream contained no samples")

            return duration_seconds
    except (AudioFileError, AudioDurationLimitExceeded):
        raise
    except Exception as exc:
        raise AudioFileError("Audio file could not be decoded") from exc
