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
    Request,
    UploadFile
)

from config.settings import settings

from dependencies.auth import UserIdentity

from services.chat_service import chat_service

from services.stt_service import (
    async_speech_to_text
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
    copy_upload_in_chunks,
    get_decoded_audio_duration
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
# SYNCHRONOUS TEMPORARY FILE CLEANUP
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
            "voice_temp_file_cleanup_failed "
            "error_type=%s",
            type(exc).__name__
        )


# ==========================================
# ASYNCHRONOUS TEMPORARY FILE CLEANUP
# ==========================================

async def _async_cleanup_file(
    path: str | None
) -> None:

    if not path:

        return

    with anyio.CancelScope(shield=True):

        await anyio.to_thread.run_sync(
            _cleanup_file,
            path,
            limiter=get_audio_processing_limiter(),
            abandon_on_cancel=False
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

    # Upload has already been measured
    # inside VoiceCapacityRoute.

    upload_ms = request.state.voice_upload_ms

    temp_audio = None

    temp_audio_path = None

    audio_path = None

    audio_limiter = get_audio_processing_limiter()


    try:

        # ==================================
        # STEP 1: CREATE TEMPORARY AUDIO FILE
        # ==================================

        temp_audio = await anyio.to_thread.run_sync(
            partial(
                tempfile.NamedTemporaryFile,
                delete=False,
                suffix=".wav"
            ),
            limiter=audio_limiter,
            abandon_on_cancel=False
        )

        temp_audio_path = temp_audio.name


        # ==================================
        # STEP 2: COPY UPLOADED AUDIO
        # ==================================

        copy_started = perf_counter()

        with record_stage("audio_file_copy"):

            try:

                upload_bytes = await copy_upload_in_chunks(
                    upload_file=file,
                    destination=temp_audio,
                    max_bytes=MAX_AUDIO_BYTES,
                    chunk_size=(
                        settings.VOICE_UPLOAD_CHUNK_BYTES
                    )
                )

            except AudioUploadTooLarge:

                raise HTTPException(
                    status_code=413,
                    detail="Audio upload exceeds the size limit."
                ) from None


        # Close temporary file before decoding.

        await anyio.to_thread.run_sync(
            temp_audio.close,
            limiter=audio_limiter,
            abandon_on_cancel=False
        )


        # Release original uploaded file.

        await file.close()


        copy_ms = (
            perf_counter() - copy_started
        ) * 1000


        if upload_bytes == 0:

            raise HTTPException(
                status_code=400,
                detail="Audio upload is empty."
            )


        # ==================================
        # STEP 3: AUDIO VALIDATION
        # ==================================

        validation_started = perf_counter()

        with record_stage("audio_validation"):

            try:

                await anyio.to_thread.run_sync(
                    partial(
                        get_decoded_audio_duration,
                        temp_audio_path,
                        max_duration_seconds=(
                            MAX_AUDIO_DURATION_SECONDS
                        )
                    ),
                    limiter=audio_limiter,
                    abandon_on_cancel=False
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


        validation_ms = (
            perf_counter() - validation_started
        ) * 1000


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

        await _async_cleanup_file(
            temp_audio_path
        )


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

        except (
            TTSTimeoutError,
            TTSProcessingError
        ) as exc:

            # Agent execution has already completed.
            # Preserve the text response without
            # repeating the agent workflow.

            logger.warning(
                "voice_tts_fallback error_type=%s",
                type(exc).__name__
            )


        tts_ms = (
            perf_counter() - tts_started
        ) * 1000


        # ==================================
        # STEP 7: AUDIO BASE64 ENCODING
        # ==================================

        if audio_path:

            encode_started = perf_counter()

            try:

                with record_stage("audio_encode"):

                    audio_base64 = (
                        await anyio.to_thread.run_sync(
                            _encode_audio,
                            audio_path,
                            limiter=audio_limiter,
                            abandon_on_cancel=False
                        )
                    )

            except OSError as exc:

                # Preserve text even if audio
                # encoding fails.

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
            "copy_ms=%.0f "
            "validation_ms=%.0f "
            "stt_ms=%.0f "
            "agent_ms=%.0f "
            "tts_ms=%.0f "
            "encode_ms=%.0f "
            "handler_ms=%.0f",
            current_request_id(),
            upload_ms,
            copy_ms,
            validation_ms,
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
            "audio_base64": audio_base64
        }


    finally:

        # ==================================
        # STEP 10: RESOURCE CLEANUP
        # ==================================

        with anyio.CancelScope(shield=True):

            # Close temporary input file if
            # an exception occurred while copying.

            if (
                temp_audio is not None
                and not temp_audio.closed
            ):

                try:

                    await anyio.to_thread.run_sync(
                        temp_audio.close,
                        limiter=audio_limiter,
                        abandon_on_cancel=False
                    )

                except OSError as exc:

                    logger.warning(
                        "voice_temp_close_failed "
                        "error_type=%s",
                        type(exc).__name__
                    )


            # Remove temporary input audio.

            await _async_cleanup_file(
                temp_audio_path
            )


            # Remove temporary TTS audio.

            await _async_cleanup_file(
                audio_path
            )


            # Close original uploaded file.

            try:

                await file.close()

            except Exception as exc:

                logger.warning(
                    "voice_upload_close_failed "
                    "error_type=%s",
                    type(exc).__name__
                )