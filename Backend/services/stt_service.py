from __future__ import annotations

import logging
import threading

import anyio
import numpy as np

from faster_whisper import WhisperModel

from config.settings import settings

from utils.metrics import record_stage


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# SHARED WHISPER MODEL
# ==========================================

_model: WhisperModel | None = None

_model_lock = threading.Lock()


# ==========================================
# SHARED CAPACITY LIMITERS
# ==========================================

_stt_limiter: anyio.CapacityLimiter | None = None

_prepared_audio_limiter: (
    anyio.CapacityLimiter | None
) = None


# ==========================================
# WHISPER INFERENCE LIMITER
# ==========================================

def _get_stt_limiter() -> anyio.CapacityLimiter:

    global _stt_limiter

    if _stt_limiter is None:

        _stt_limiter = anyio.CapacityLimiter(
            settings.STT_MAX_CONCURRENCY
        )

    return _stt_limiter


# ==========================================
# PREPARED AUDIO MEMORY LIMITER
# ==========================================

def get_prepared_audio_limiter() -> anyio.CapacityLimiter:

    global _prepared_audio_limiter

    if _prepared_audio_limiter is None:

        _prepared_audio_limiter = (
            anyio.CapacityLimiter(
                settings.STT_PREPARED_MAX_CONCURRENCY
            )
        )

    return _prepared_audio_limiter


# ==========================================
# THREAD-SAFE MODEL INITIALIZATION
# ==========================================

def get_model() -> WhisperModel:

    global _model

    if _model is None:

        with _model_lock:

            if _model is None:

                with record_stage("stt_model_load"):

                    _model = WhisperModel(
                        settings.STT_MODEL_SIZE,
                        device=settings.STT_DEVICE,
                        compute_type=settings.STT_COMPUTE_TYPE
                    )

                logger.info(
                    "stt_model_initialized "
                    "model=%s device=%s",
                    settings.STT_MODEL_SIZE,
                    settings.STT_DEVICE
                )

    return _model


# ==========================================
# SYNCHRONOUS WHISPER INFERENCE
# ==========================================

def speech_to_text(
    audio: np.ndarray
) -> str:

    model = get_model()

    with record_stage("stt_inference"):

        segments, _ = model.transcribe(
            audio
        )

        # Iterate through all segments inside
        # the worker thread.

        text = " ".join(
            segment.text.strip()
            for segment in segments
        )

    return text.strip()


# ==========================================
# ASYNCHRONOUS STT WRAPPER
# ==========================================

async def async_speech_to_text(
    audio: np.ndarray
) -> str:

    limiter = _get_stt_limiter()


    # Measure waiting time for Whisper capacity.

    with record_stage("stt_queue_wait"):

        await limiter.acquire()


    try:

        # Run complete inference outside
        # the event-loop thread.

        with record_stage("stt_work"):

            result = await anyio.to_thread.run_sync(
                speech_to_text,
                audio,
                abandon_on_cancel=False
            )

        return result


    finally:

        limiter.release()