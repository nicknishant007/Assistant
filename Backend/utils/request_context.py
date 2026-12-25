import logging
import uuid

from fastapi.responses import JSONResponse
from starlette.requests import Request


logger = logging.getLogger("nuroflow.metrics")


def new_request_id() -> str:
    return uuid.uuid4().hex


def internal_server_error_response(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    if not request_id:
        request_id = new_request_id()

    logger.error(
        "unhandled_exception request_id=%s error_type=%s",
        request_id,
        type(exc).__name__,
    )

    return JSONResponse(
        status_code=500,
        headers={"X-Request-ID": request_id},
        content={
            "detail": "Internal server error",
            "request_id": request_id,
        },
    )
