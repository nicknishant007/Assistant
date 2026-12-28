from __future__ import annotations

import base64
import logging

from functools import partial
from time import perf_counter

import anyio

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile
)

from config.settings import settings

from dependencies.auth import UserIdentity

from services.chat_service import chat_service

from services.stt_service import (
    async_speech_to_text,
    get_prepared_audio_limiter
)

from services.tts_service import (
    text_to_speech,
    TTSTimeoutError,
    TTSProcessingError
)

from services.voice_capacity import (
    VoiceCapacityRoute,
    get_audio_processing_limiter,
    get_voice_current_user
)

from utils.audio_validation import (
    AudioDurationLimitExceeded,
    AudioFileError,
    AudioUploadTooLarge,
    decode_and_validate_audio
)

from utils.metrics import (
    current_request_id,
    record_stage
)


# ==========================================
# VOICE ROUTER
# ==========================================

router = APIRouter(
    prefix="/voice",
    tags=["Voice"],
    route_class=VoiceCapacityRoute
)


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# AUDIO CONFIGURATION
# ==========================================

MAX_AUDIO_BYTES = (
    settings.VOICE_MAX_AUDIO_MB
    * 1024
    * 1024
)

MAX_AUDIO_DURATION_SECONDS = (
    settings.VOICE_MAX_DURATION_SECONDS
)


# ==========================================
# IN-MEMORY BASE64 ENCODING
# ==========================================

def _encode_audio(
    audio_bytes: bytearray
) -> str:

    return base64.b64encode(
        audio_bytes
    ).decode("ascii")


# ==========================================
# SAFE UPLOAD CLEANUP
# ==========================================

async def _close_upload(
    file: UploadFile
) -> None:

    with anyio.CancelScope(shield=True):

        try:

            if not file.file.closed:

                await file.close()

        except Exception as exc:

            logger.warning(
                "voice_upload_close_failed "
                "error_type=%s",
                type(exc).__name__
            )


# ==========================================
# VOICE CHAT ENDPOINT
# ==========================================

@router.post("")
async def voice_chat(
    request: Request,
    file: UploadFile = File(...),
    conversation_id: str | None = Form(None),
    current_user: UserIdentity = Depends(
        get_voice_current_user
    ),
):

    request_started = perf_counter()

    upload_ms = request.state.voice_upload_ms

    audio_limiter = get_audio_processing_limiter()

    prepared_limiter = get_prepared_audio_limiter()

    audio_array = None

    audio_bytes = None


    try:

        # ==================================
        # STEP 1: EARLY FILE SIZE VALIDATION
        # ==================================

        if file.size is not None:

            if file.size == 0:

                raise HTTPException(
                    status_code=400,
                    detail="Audio upload is empty."
                )

            if file.size > MAX_AUDIO_BYTES:

                raise HTTPException(
                    status_code=413,
                    detail="Audio upload exceeds the size limit."
                )


        # ==================================
        # STEP 2: ACQUIRE PREPARATION CAPACITY
        # ==================================

        preparation_started = perf_counter()

        with record_stage("audio_preparation_wait"):

            await prepared_limiter.acquire()


        try:

            preparation_wait_ms = (
                perf_counter() - preparation_started
            ) * 1000


            # ==================================
            # STEP 3: DECODE AND VALIDATE ONCE
            # ==================================

            decode_started = perf_counter()

            try:

                with record_stage("audio_decode"):

                    audio_array = (
                        await anyio.to_thread.run_sync(
                            partial(
                                decode_and_validate_audio,
                                file.file,
                                max_bytes=MAX_AUDIO_BYTES,
                                max_duration_seconds=(
                                    MAX_AUDIO_DURATION_SECONDS
                                )
                            ),
                            limiter=audio_limiter,
                            abandon_on_cancel=False
                        )
                    )

            except AudioUploadTooLarge:

                raise HTTPException(
                    status_code=413,
                    detail="Audio upload exceeds the size limit."
                ) from None


            except AudioDurationLimitExceeded:

                raise HTTPException(
                    status_code=413,
                    detail="Audio duration exceeds the limit."
                ) from None


            except AudioFileError:

                raise HTTPException(
                    status_code=400,
                    detail="Audio file is invalid or unsupported."
                ) from None


            decode_ms = (
                perf_counter() - decode_started
            ) * 1000


            # Original upload is no longer required.

            await _close_upload(file)


            # ==================================
            # STEP 4: WHISPER TRANSCRIPTION
            # ==================================

            stt_started = perf_counter()

            try:

                user_message = await async_speech_to_text(
                    audio_array
                )

            except Exception as exc:

                logger.error(
                    "voice_stt_failed error_type=%s",
                    type(exc).__name__
                )

                raise HTTPException(
                    status_code=500,
                    detail="Speech transcription failed."
                ) from None


            stt_ms = (
                perf_counter() - stt_started
            ) * 1000


        finally:

            # Release waveform reference before
            # admitting another prepared recording.

            audio_array = None

            prepared_limiter.release()


        # ==================================
        # STEP 5: CHECK TRANSCRIPTION
        # ==================================

        if not user_message.strip():

            raise HTTPException(
                status_code=422,
                detail="No speech detected."
            )


        # ==================================
        # STEP 6: ASYNC CHAT SERVICE
        # ==================================

        agent_started = perf_counter()

        with record_stage("voice_chat_service"):

            result = await chat_service(
                user_id=current_user.id,
                conversation_id=conversation_id,
                message=user_message
            )


        agent_ms = (
            perf_counter() - agent_started
        ) * 1000


        # ==================================
        # STEP 7: IN-MEMORY TEXT TO SPEECH
        # ==================================

        tts_started = perf_counter()

        audio_base64 = ""

        encode_ms = 0.0

        try:

            audio_bytes = await text_to_speech(
                result.response
            )

        except (
            TTSTimeoutError,
            TTSProcessingError
        ) as exc:

            # Agent execution has already completed.
            # Return text without repeating the workflow.

            logger.warning(
                "voice_tts_fallback error_type=%s",
                type(exc).__name__
            )


        tts_ms = (
            perf_counter() - tts_started
        ) * 1000


        # ==================================
        # STEP 8: BASE64 ENCODING
        # ==================================

        if audio_bytes:

            encode_started = perf_counter()

            try:

                with record_stage("audio_encode"):

                    audio_base64 = (
                        await anyio.to_thread.run_sync(
                            _encode_audio,
                            audio_bytes,
                            limiter=audio_limiter,
                            abandon_on_cancel=False
                        )
                    )

            except (ValueError, TypeError) as exc:

                logger.warning(
                    "voice_encode_failed error_type=%s",
                    type(exc).__name__
                )

            finally:

                audio_bytes = None


            encode_ms = (
                perf_counter() - encode_started
            ) * 1000


        # ==================================
        # STEP 9: PERFORMANCE METRICS
        # ==================================

        handler_ms = (
            perf_counter() - request_started
        ) * 1000


        logger.info(
            "voice_stage_timings "
            "request_id=%s "
            "upload_ms=%.0f "
            "preparation_wait_ms=%.0f "
            "decode_ms=%.0f "
            "stt_ms=%.0f "
            "agent_ms=%.0f "
            "tts_ms=%.0f "
            "encode_ms=%.0f "
            "handler_ms=%.0f",
            current_request_id(),
            upload_ms,
            preparation_wait_ms,
            decode_ms,
            stt_ms,
            agent_ms,
            tts_ms,
            encode_ms,
            handler_ms
        )


        # ==================================
        # STEP 10: RETURN RESPONSE
        # ==================================

        return {
            "conversation_id": result.conversation_id,
            "response": result.response,
            "user_message": user_message,
            "audio_base64": audio_base64
        }


    finally:

        # ==================================
        # STEP 11: RESOURCE CLEANUP
        # ==================================

        audio_array = None

        audio_bytes = None

        await _close_upload(file)