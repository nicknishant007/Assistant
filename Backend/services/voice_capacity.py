from __future__ import annotations

import logging

from collections.abc import Callable

import anyio

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRoute

from starlette.formparsers import MultiPartException

from config.settings import settings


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
# CONTROLLED VOICE REQUEST
# ==========================================

class LimitedVoiceRequest(Request):

    async def stream(self):

        received_bytes = 0

        # Allow 1 MiB extra for multipart metadata.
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
            # CHECK REQUEST CONTENT TYPE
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
            # EARLY CONTENT LENGTH CHECK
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
            # VOICE ADMISSION CONTROL
            # ==================================

            try:

                limiter.acquire_nowait()

            except anyio.WouldBlock:

                logger.warning(
                    "voice_capacity_exceeded "
                    "active=%s maximum=%s",
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Voice service is busy. "
                        "Please try again later."
                    )
                ) from None


            try:

                logger.info(
                    "voice_request_admitted "
                    "active=%s maximum=%s",
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

                limited_request = LimitedVoiceRequest(
                    request.scope,
                    request.receive
                )

                try:

                    # Accept one audio file and at most
                    # one optional conversation_id field.
                    await limited_request.form(
                        max_files=1,
                        max_fields=1
                    )

                    # FastAPI reuses the parsed form.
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

                # Release voice capacity even if
                # validation or execution fails.
                limiter.release()

                logger.info(
                    "voice_capacity_released "
                    "active=%s maximum=%s",
                    limiter.borrowed_tokens,
                    limiter.total_tokens
                )

        return controlled_voice_handler