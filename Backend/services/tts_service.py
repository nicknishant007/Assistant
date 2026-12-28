from __future__ import annotations

import logging

from contextlib import aclosing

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
# MAXIMUM GENERATED AUDIO SIZE
# ==========================================

MAX_TTS_AUDIO_BYTES = (
    settings.TTS_MAX_AUDIO_MB
    * 1024
    * 1024
)


# ==========================================
# IN-MEMORY TEXT TO SPEECH
# ==========================================

async def text_to_speech(
    text: str
) -> bytearray:

    if not text or not text.strip():

        raise TTSProcessingError(
            "Cannot synthesize empty text."
        )

    limiter = _get_tts_limiter()


    # ======================================
    # WAIT FOR AVAILABLE TTS CAPACITY
    # ======================================

    with record_stage("tts_queue_wait"):

        await limiter.acquire()


    try:

        audio_buffer = bytearray()


        # ==================================
        # GENERATE AUDIO IN MEMORY
        # ==================================

        with record_stage("tts_work"):

            with anyio.fail_after(
                settings.TTS_TIMEOUT_SECONDS
            ):

                communicate = edge_tts.Communicate(
                    text=text,
                    voice=settings.TTS_VOICE
                )


                async with aclosing(
                    communicate.stream()
                ) as stream:

                    async for chunk in stream:

                        # Ignore word boundaries
                        # and other metadata.

                        if chunk["type"] != "audio":

                            continue

                        audio_chunk = chunk.get("data")

                        if not audio_chunk:

                            continue


                        # Prevent excessive memory use.

                        if (
                            len(audio_buffer)
                            + len(audio_chunk)
                            > MAX_TTS_AUDIO_BYTES
                        ):

                            raise TTSProcessingError(
                                "Generated audio exceeds the size limit."
                            )


                        # Append audio directly.

                        audio_buffer.extend(
                            audio_chunk
                        )


            if not audio_buffer:

                raise TTSProcessingError(
                    "No audio was generated."
                )


        # Return existing buffer without creating
        # an additional complete bytes copy.

        return audio_buffer


    except TimeoutError:

        logger.warning(
            "tts_execution_timeout"
        )

        raise TTSTimeoutError(
            "Speech synthesis timed out."
        ) from None


    except TTSProcessingError:

        logger.warning(
            "tts_output_invalid"
        )

        raise


    except Exception as exc:

        logger.error(
            "tts_execution_failed error_type=%s",
            type(exc).__name__
        )

        raise TTSProcessingError(
            "Speech synthesis failed."
        ) from None


    finally:

        limiter.release()