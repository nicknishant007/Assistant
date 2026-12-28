from __future__ import annotations

import logging
import os
import tempfile

import anyio
import edge_tts

from config.settings import settings
from utils.metrics import record_stage


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# CUSTOM TTS EXCEPTIONS
# ==========================================

class TTSTimeoutError(Exception):
    pass


class TTSProcessingError(Exception):
    pass


# ==========================================
# SHARED TTS CAPACITY LIMITER
# ==========================================

_tts_limiter: anyio.CapacityLimiter | None = None


def _get_tts_limiter() -> anyio.CapacityLimiter:

    global _tts_limiter

    if _tts_limiter is None:

        _tts_limiter = anyio.CapacityLimiter(
            settings.TTS_MAX_CONCURRENCY
        )

    return _tts_limiter


# ==========================================
# TEMPORARY AUDIO CLEANUP
# ==========================================

def _cleanup_audio_file(
    audio_path: str | None
) -> None:

    if not audio_path:
        return

    try:

        os.remove(audio_path)

    except FileNotFoundError:

        pass

    except OSError as exc:

        logger.warning(
            "tts_temp_file_cleanup_failed error_type=%s",
            type(exc).__name__
        )


# ==========================================
# TEXT TO SPEECH
# ==========================================

async def text_to_speech(
    text: str
) -> str:

    if not text or not text.strip():

        raise TTSProcessingError(
            "Cannot synthesize empty text."
        )

    limiter = _get_tts_limiter()

    audio_path = None

    # Wait for available TTS capacity.
    with record_stage("tts_queue_wait"):

        await limiter.acquire()

    try:

        # Create a unique temporary audio file.
        with tempfile.NamedTemporaryFile(
            suffix=".mp3",
            delete=False
        ) as temp_file:

            audio_path = temp_file.name

        # Execute speech synthesis.
        with record_stage("tts_work"):

            with anyio.fail_after(
                settings.TTS_TIMEOUT_SECONDS
            ):

                communicate = edge_tts.Communicate(
                    text=text,
                    voice=settings.TTS_VOICE
                )

                await communicate.save(
                    audio_path
                )

        return audio_path

    except TimeoutError:

        _cleanup_audio_file(audio_path)

        logger.warning(
            "tts_execution_timeout"
        )

        raise TTSTimeoutError(
            "Speech synthesis timed out."
        ) from None

    except Exception as exc:

        _cleanup_audio_file(audio_path)

        logger.error(
            "tts_execution_failed error_type=%s",
            type(exc).__name__
        )

        raise TTSProcessingError(
            "Speech synthesis failed."
        ) from None

    except BaseException:

        # Clean up on cancellation as well.
        _cleanup_audio_file(audio_path)

        raise

    finally:

        limiter.release()