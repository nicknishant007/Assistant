from __future__ import annotations

import logging

from collections.abc import Callable
from time import perf_counter

import anyio

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from starlette.formparsers import MultiPartException

from config.settings import settings

from dependencies.auth import (
    UserIdentity,
    get_async_current_user,
)

from utils.metrics import (
    current_request_id,
    record_stage,
)


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# SHARED RESOURCE LIMITERS
# ==========================================

_voice_limiter: anyio.CapacityLimiter | None = None

_audio_processing_limiter: (
    anyio.CapacityLimiter | None
) = None


# ==========================================
# VOICE REQUEST LIMITER
# ==========================================

def get_voice_limiter() -> anyio.CapacityLimiter:

    global _voice_limiter

    if _voice_limiter is None:

        _voice_limiter = anyio.CapacityLimiter(
            settings.VOICE_MAX_CONCURRENCY
        )

    return _voice_limiter


# ==========================================
# AUDIO PROCESSING LIMITER
# ==========================================

def get_audio_processing_limiter() -> anyio.CapacityLimiter:

    global _audio_processing_limiter

    if _audio_processing_limiter is None:

        _audio_processing_limiter = (
            anyio.CapacityLimiter(
                settings.AUDIO_PROCESSING_MAX_CONCURRENCY
            )
        )

    return _audio_processing_limiter


# ==========================================
# REUSE AUTHENTICATED USER
# ==========================================

async def get_voice_current_user(
    request: Request
) -> UserIdentity:

    user = getattr(
        request.state,
        "voice_user",
        None
    )

    if not isinstance(user, UserIdentity):

        raise HTTPException(
            status_code=401,
            detail="Not authenticated."
        )

    return user


# ==========================================
# CONTROLLED VOICE REQUEST
# ==========================================

class LimitedVoiceRequest(Request):

    async def stream(self):

        received_bytes = 0

        max_request_bytes = (
            settings.VOICE_MAX_AUDIO_MB + 1
        ) * 1024 * 1024

        deadline = (
            anyio.current_time()
            + settings.VOICE_UPLOAD_TIMEOUT_SECONDS
        )

        stream = super().stream()

        while True:

            remaining = (
                deadline - anyio.current_time()
            )

            if remaining <= 0:

                self.state.voice_upload_timeout = True

                raise MultiPartException(
                    "Voice upload timed out."
                )

            try:

                with anyio.fail_after(remaining):

                    chunk = await anext(stream)

            except StopAsyncIteration:

                break

            except TimeoutError:

                self.state.voice_upload_timeout = True

                raise MultiPartException(
                    "Voice upload timed out."
                ) from None

            received_bytes += len(chunk)

            if received_bytes > max_request_bytes:

                self.state.voice_upload_too_large = True

                raise MultiPartException(
                    "Voice request exceeds the size limit."
                )

            yield chunk


# ==========================================
# CUSTOM VOICE API ROUTE
# ==========================================

class VoiceCapacityRoute(APIRoute):

    def get_route_handler(self) -> Callable:

        original_route_handler = (
            super().get_route_handler()
        )

        async def controlled_voice_handler(
            request: Request
        ) -> Response:

            limiter = get_voice_limiter()

            max_request_bytes = (
                settings.VOICE_MAX_AUDIO_MB + 1
            ) * 1024 * 1024


            # ==================================
            # STEP 1: CHECK CONTENT TYPE
            # ==================================

            content_type = request.headers.get(
                "content-type",
                ""
            )

            if (
                content_type.split(";")[0]
                .strip()
                .lower()
                != "multipart/form-data"
            ):

                raise HTTPException(
                    status_code=415,
                    detail="Expected multipart audio upload."
                )


            # ==================================
            # STEP 2: CHECK CONTENT LENGTH
            # ==================================

            content_length = request.headers.get(
                "content-length"
            )

            if content_length is not None:

                try:

                    request_size = int(content_length)

                    if request_size < 0:

                        raise ValueError

                except ValueError:

                    raise HTTPException(
                        status_code=400,
                        detail="Invalid Content-Length."
                    ) from None

                if request_size > max_request_bytes:

                    raise HTTPException(
                        status_code=413,
                        detail="Voice request exceeds the size limit."
                    )


            # ==================================
            # STEP 3: AUTHENTICATE BEFORE UPLOAD
            # ==================================

            access_token = request.cookies.get(
                "access_token"
            )

            with record_stage("voice_authentication"):

                current_user = await get_async_current_user(
                    access_token=access_token
                )

            # Store authenticated identity for this request.
            request.state.voice_user = current_user


            # ==================================
            # STEP 4: VOICE ADMISSION CONTROL
            # ==================================

            try:

                limiter.acquire_nowait()

            except anyio.WouldBlock:

                logger.warning(
                    "voice_capacity_exceeded "
                    "request_id=%s active=%s maximum=%s",
                    current_request_id(),
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

                return JSONResponse(
                    status_code=503,
                    content={
                        "code": "VOICE_CAPACITY_EXCEEDED",
                        "detail": (
                            "Voice service is busy. "
                            "Please try again later."
                        )
                    }
                )


            try:

                logger.info(
                    "voice_request_admitted "
                    "request_id=%s active=%s maximum=%s",
                    current_request_id(),
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

                limited_request = LimitedVoiceRequest(
                    request.scope,
                    request.receive
                )

                try:

                    # ==================================
                    # STEP 5: MEASURE MULTIPART UPLOAD
                    # ==================================

                    upload_started = perf_counter()

                    with record_stage("audio_upload"):

                        await limited_request.form(
                            max_files=1,
                            max_fields=1
                        )

                    upload_ms = (
                        perf_counter() - upload_started
                    ) * 1000

                    request.state.voice_upload_ms = upload_ms


                    # ==================================
                    # STEP 6: EXECUTE VOICE ENDPOINT
                    # ==================================

                    return await original_route_handler(
                        limited_request
                    )

                except Exception as exc:

                    if getattr(
                        request.state,
                        "voice_upload_too_large",
                        False
                    ):

                        raise HTTPException(
                            status_code=413,
                            detail=(
                                "Voice request exceeds "
                                "the size limit."
                            )
                        ) from None

                    if getattr(
                        request.state,
                        "voice_upload_timeout",
                        False
                    ):

                        raise HTTPException(
                            status_code=408,
                            detail="Voice upload timed out."
                        ) from None

                    if isinstance(
                        exc,
                        MultiPartException
                    ):

                        raise HTTPException(
                            status_code=400,
                            detail="Invalid multipart upload."
                        ) from None

                    raise

                finally:

                    with anyio.CancelScope(shield=True):

                        await limited_request.close()


            finally:

                # Always release voice capacity.
                limiter.release()

                logger.info(
                    "voice_capacity_released "
                    "request_id=%s active=%s maximum=%s",
                    current_request_id(),
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

        return controlled_voice_handler