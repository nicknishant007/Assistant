from __future__ import annotations

import base64
import logging
import os
import tempfile

from functools import partial
from time import perf_counter

import anyio

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile
)

from dependencies.auth import (
    UserIdentity,
    get_async_current_user
)

from services.chat_service import chat_service

from services.stt_service import (
    async_speech_to_text
)

from services.tts_service import (
    text_to_speech,
    TTSTimeoutError,
    TTSProcessingError
)

from utils.audio_validation import (
    AudioDurationLimitExceeded,
    AudioFileError,
    AudioUploadTooLarge,
    copy_upload_in_chunks,
    get_decoded_audio_duration,
)

from utils.metrics import (
    current_request_id,
    record_stage
)


router = APIRouter(
    prefix="/voice",
    tags=["Voice"]
)


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# AUDIO CONFIGURATION
# ==========================================

MAX_AUDIO_BYTES = 25 * 1024 * 1024

MAX_AUDIO_DURATION_SECONDS = 120.0


# ==========================================
# AUDIO BASE64 ENCODING
# ==========================================

def _encode_audio(
    audio_path: str
) -> str:

    with open(audio_path, "rb") as audio_file:

        return base64.b64encode(
            audio_file.read()
        ).decode("ascii")


# ==========================================
# TEMPORARY FILE CLEANUP
# ==========================================

def _cleanup_file(
    path: str | None
) -> None:

    if not path:
        return

    try:

        os.remove(path)

    except FileNotFoundError:

        pass

    except OSError as exc:

        logger.warning(
            "voice_temp_file_cleanup_failed error_type=%s",
            type(exc).__name__
        )


# ==========================================
# VOICE CHAT ENDPOINT
# ==========================================

@router.post("")
async def voice_chat(
    file: UploadFile = File(...),
    conversation_id: str | None = Form(None),
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    request_started = perf_counter()

    temp_audio = None
    temp_audio_path = None
    audio_path = None

    try:

        # ==================================
        # STEP 1: CREATE TEMPORARY AUDIO FILE
        # ==================================

        temp_audio = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".wav"
        )

        temp_audio_path = temp_audio.name

        # ==================================
        # STEP 2: AUDIO UPLOAD
        # ==================================

        upload_started = perf_counter()

        with record_stage("audio_upload"):

            try:

                upload_bytes = await copy_upload_in_chunks(
                    file,
                    temp_audio,
                    max_bytes=MAX_AUDIO_BYTES
                )

            except AudioUploadTooLarge:

                raise HTTPException(
                    status_code=413,
                    detail="Audio upload exceeds the size limit."
                ) from None

        temp_audio.close()

        upload_ms = (
            perf_counter() - upload_started
        ) * 1000

        if upload_bytes == 0:

            raise HTTPException(
                status_code=400,
                detail="Audio upload is empty."
            )

        # ==================================
        # STEP 3: AUDIO VALIDATION
        # ==================================

        with record_stage("audio_validation"):

            try:

                await anyio.to_thread.run_sync(
                    partial(
                        get_decoded_audio_duration,
                        temp_audio_path,
                        max_duration_seconds=(
                            MAX_AUDIO_DURATION_SECONDS
                        )
                    )
                )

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

        # ==================================
        # STEP 4: ASYNC SPEECH TO TEXT
        # ==================================

        stt_started = perf_counter()

        try:

            user_message = await async_speech_to_text(
                temp_audio_path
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

        if not user_message.strip():

            raise HTTPException(
                status_code=422,
                detail="No speech detected."
            )

        # Input audio is no longer required.
        _cleanup_file(temp_audio_path)

        # ==================================
        # STEP 5: ASYNC CHAT SERVICE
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
        # STEP 6: ASYNC TEXT TO SPEECH
        # ==================================

        tts_started = perf_counter()

        audio_base64 = ""
        encode_ms = 0.0

        try:

            audio_path = await text_to_speech(
                result.response
            )

        except (TTSTimeoutError, TTSProcessingError) as exc:

            # The agent has already completed.
            # Return its text without repeating the workflow.
            logger.warning(
                "voice_tts_fallback error_type=%s",
                type(exc).__name__
            )

        tts_ms = (
            perf_counter() - tts_started
        ) * 1000

        # ==================================
        # STEP 7: AUDIO ENCODING
        # ==================================

        if audio_path:

            encode_started = perf_counter()

            try:

                with record_stage("audio_encode"):

                    audio_base64 = (
                        await anyio.to_thread.run_sync(
                            _encode_audio,
                            audio_path
                        )
                    )

            except OSError as exc:

                logger.warning(
                    "voice_encode_failed error_type=%s",
                    type(exc).__name__
                )

            encode_ms = (
                perf_counter() - encode_started
            ) * 1000

        # ==================================
        # STEP 8: PERFORMANCE METRICS
        # ==================================

        handler_ms = (
            perf_counter() - request_started
        ) * 1000

        logger.info(
            "voice_stage_timings "
            "request_id=%s "
            "upload_ms=%.0f "
            "stt_ms=%.0f "
            "agent_ms=%.0f "
            "tts_ms=%.0f "
            "encode_ms=%.0f "
            "handler_ms=%.0f",
            current_request_id(),
            upload_ms,
            stt_ms,
            agent_ms,
            tts_ms,
            encode_ms,
            handler_ms
        )

        # ==================================
        # STEP 9: RETURN RESPONSE
        # ==================================

        return {
            "conversation_id": result.conversation_id,
            "response": result.response,
            "user_message": user_message,
            "audio_base64": audio_base64,
        }

    finally:

        # ==================================
        # STEP 10: RESOURCE CLEANUP
        # ==================================

        if temp_audio is not None and not temp_audio.closed:

            try:
                temp_audio.close()

            except OSError as exc:

                logger.warning(
                    "voice_temp_close_failed error_type=%s",
                    type(exc).__name__
                )

        _cleanup_file(temp_audio_path)

        _cleanup_file(audio_path)

        try:

            with anyio.CancelScope(shield=True):

                await file.close()

        except Exception as exc:

            logger.warning(
                "voice_upload_close_failed error_type=%s",
                type(exc).__name__
            )