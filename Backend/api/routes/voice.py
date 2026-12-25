import logging
import os
import tempfile
from time import perf_counter

import base64
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from dependencies.auth import UserIdentity, get_async_current_user
from services.chat_service import (chat_service)
from services.stt_service import (speech_to_text)
from services.tts_service import (text_to_speech)
from utils.audio_validation import (
    AudioDurationLimitExceeded,
    AudioFileError,
    AudioUploadTooLarge,
    copy_upload_in_chunks,
    get_decoded_audio_duration,
)
from utils.metrics import current_request_id, record_stage

router = APIRouter(
    prefix="/voice",
    tags=["Voice"]
)
logger = logging.getLogger("nuroflow.metrics")
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_AUDIO_DURATION_SECONDS = 120.0


@router.post("")
async def voice_chat(
    file: UploadFile = File(...),
    conversation_id:str| None=Form(None),
    current_user: UserIdentity = Depends(get_async_current_user),
):
    request_started = perf_counter()
    temp_audio = tempfile.NamedTemporaryFile(
        delete=False,
        suffix=".wav"
    )
    temp_audio_path = temp_audio.name
    audio_path = None

    try:
        upload_started = perf_counter()
        with record_stage("audio_upload"):
            try:
                upload_bytes = await copy_upload_in_chunks(
                    file,
                    temp_audio,
                    max_bytes=MAX_AUDIO_BYTES,
                )
            except AudioUploadTooLarge:
                raise HTTPException(
                    status_code=413,
                    detail="Audio upload exceeds the size limit",
                ) from None

        temp_audio.close()
        upload_ms = (perf_counter() - upload_started) * 1000
        if upload_bytes == 0:
            raise HTTPException(status_code=400, detail="Audio upload is empty")

        with record_stage("audio_validation"):
            try:
                get_decoded_audio_duration(
                    temp_audio_path,
                    max_duration_seconds=MAX_AUDIO_DURATION_SECONDS,
                )
            except AudioDurationLimitExceeded:
                raise HTTPException(
                    status_code=413,
                    detail="Audio duration exceeds the limit",
                ) from None
            except AudioFileError:
                raise HTTPException(
                    status_code=400,
                    detail="Audio file is invalid or unsupported",
                ) from None

        stt_started = perf_counter()
        with record_stage("stt_work"):
            user_message = speech_to_text(temp_audio_path)
        stt_ms = (perf_counter() - stt_started) * 1000

        agent_started = perf_counter()
        with record_stage("voice_chat_service"):
            result = await chat_service(
                user_id=current_user.id,
                conversation_id=conversation_id,
                message=user_message
            )
        agent_ms = (perf_counter() - agent_started) * 1000

        tts_started = perf_counter()
        with record_stage("tts_work"):
            audio_path = await text_to_speech(result.response)
        tts_ms = (perf_counter() - tts_started) * 1000

        encode_started = perf_counter()
        with record_stage("audio_encode"):
            with open(audio_path, "rb") as audio_file:
                audio_base64 = base64.b64encode(
                    audio_file.read()
                ).decode()
        encode_ms = (perf_counter() - encode_started) * 1000

        handler_ms = (perf_counter() - request_started) * 1000
        logger.info(
            "voice_stage_timings request_id=%s upload_ms=%.0f stt_ms=%.0f "
            "agent_ms=%.0f tts_ms=%.0f encode_ms=%.0f handler_ms=%.0f",
            current_request_id(),
            upload_ms,
            stt_ms,
            agent_ms,
            tts_ms,
            encode_ms,
            handler_ms,
        )

        return {
            "conversation_id": result.conversation_id,
            "response": result.response,
            "user_message": user_message,
            "audio_base64": audio_base64,
        }
    finally:
        if not temp_audio.closed:
            temp_audio.close()

        for path in (temp_audio_path, audio_path):
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as exc:
                    logger.warning(
                        "voice_temp_file_cleanup_failed error_type=%s",
                        type(exc).__name__,
                    )

        try:
            await file.close()
        except Exception as exc:
            logger.warning(
                "voice_upload_close_failed error_type=%s",
                type(exc).__name__,
            )
