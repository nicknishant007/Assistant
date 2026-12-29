from dotenv import load_dotenv
from config.settings import settings
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from time import perf_counter
import logging
import traceback
from database.init_db import init_db
from database.db import async_engine
from services.cache_service import open_async_redis, close_async_redis
from utils.metrics import bind_request_id, reset_request_id
from utils.request_context import new_request_id
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware
from api.routes.auth import router as auth_router
from api.routes.scheduler import router as scheduler_router
from api.routes.chat import router as chat_router
from api.routes.voice import router as voice_router
from api.routes.conversations import router as conversations_router
from api.routes.profile import router as profile_router
from api.routes.preferences import router as preferences_router
from api.routes.notion import router as notion_router
from agent.call_llm import (
    LLMExecutionError,
    LLMTimeoutError,
    LLMRateLimitError,
    LLMUnavailableError
)
load_dotenv()

@asynccontextmanager
async def lifespan(_app: FastAPI):
    await open_async_redis()
    try:
        yield
    finally:
        try:
            await close_async_redis()
        finally:
            await async_engine.dispose()

app = FastAPI(
    title="AI Executive Assistant",
    version="1.0.0",
    lifespan=lifespan,
) 
# ==========================================
# LLM EXCEPTION HANDLER
# ==========================================

@app.exception_handler(LLMExecutionError)
async def llm_exception_handler(
    request: Request,
    exc: LLMExecutionError
):

    request_id = getattr(
        request.state,
        "request_id",
        "-"
    )


    if isinstance(exc, LLMTimeoutError):

        status_code = 504

        error_code = "LLM_TIMEOUT"

        message = (
            "The AI service took too long to respond."
        )


    elif isinstance(exc, LLMRateLimitError):

        status_code = 503

        error_code = "LLM_RATE_LIMITED"

        message = (
            "The AI service is currently busy."
        )


    elif isinstance(exc, LLMUnavailableError):

        status_code = 503

        error_code = "LLM_UNAVAILABLE"

        message = (
            "The AI service is temporarily unavailable."
        )


    else:

        status_code = 502

        error_code = "LLM_EXECUTION_FAILED"

        message = (
            "The AI service could not complete the request."
        )


    logger.error(
        "llm_request_failed "
        "request_id=%s "
        "error_code=%s "
        "error_type=%s",
        request_id,
        error_code,
        type(exc).__name__
    )


    return JSONResponse(
        status_code=status_code,
        content={
            "code": error_code,
            "detail": (
                f"{message} "
                "Some actions may already have completed. "
                "Check before repeating the request."
            ),
            "request_id": request_id
        }
    )
logger = logging.getLogger("nuroflow.metrics")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = new_request_id()
    request.state.request_id = request_id
    context_token = bind_request_id(request_id)
    started = perf_counter()
    logger.info("request_started request_id=%s", request_id)
    try:
        response = await call_next(request)
        duration_ms = (perf_counter() - started) * 1000
        if response.status_code >= 400:
            logger.info(
                "request_rejected request_id=%s status_code=%s duration_ms=%.3f",
                request_id,
                response.status_code,
                duration_ms,
            )
        else:
            logger.info(
                "request_completed request_id=%s status_code=%s duration_ms=%.3f",
                request_id,
                response.status_code,
                duration_ms,
            )
        response.headers["X-Request-ID"] = request_id
        return response
    except BaseException as exc:
        logger.info(
            "request_failed request_id=%s error_type=%s duration_ms=%.3f",
            request_id,
            type(exc).__name__,
            (perf_counter() - started) * 1000,
        )
        raise
    finally:
        reset_request_id(context_token)

@app.exception_handler(Exception)
async def unhandled_exception_handler(
    request: Request,
    exc: Exception
):

    request_id = getattr(
        request.state,
        "request_id",
        "-"
    )

    logger.error(
        "unhandled_exception "
        "request_id=%s "
        "error_type=%s",
        request_id,
        type(exc).__name__
    )

    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_SERVER_ERROR",
            "detail": "An unexpected server error occurred.",
            "request_id": request_id
        }
    )
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SESSION_SECRET_KEY,
    same_site="none",
    https_only=True
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)
init_db()
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(scheduler_router)
app.include_router(voice_router)
app.include_router(conversations_router)
app.include_router(profile_router)
app.include_router(preferences_router)
app.include_router(notion_router)

@app.get("/")
async def root():
    return {
        "message": "Backend Running"
    }
@app.get("/health")
async def health():
    return {
        "status": "healthy"
    }
