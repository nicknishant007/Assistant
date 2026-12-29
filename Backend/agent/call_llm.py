from __future__ import annotations

import logging
import math
import random

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import anyio
import httpx

from langchain.chat_models import init_chat_model

from langchain_core.messages import AIMessage

from config.settings import settings

from utils.metrics import (
    current_request_id,
    record_stage
)


logger = logging.getLogger("nuroflow.metrics")


# ==========================================
# CUSTOM LLM EXCEPTIONS
# ==========================================

class LLMExecutionError(Exception):
    pass


class LLMTimeoutError(LLMExecutionError):
    pass


class LLMRateLimitError(LLMExecutionError):
    pass


class LLMUnavailableError(LLMExecutionError):
    pass


# ==========================================
# RETRYABLE HTTP STATUS CODES
# ==========================================

RETRYABLE_STATUS_CODES = {
    408,
    429,
    500,
    502,
    503,
    504,
}


# ==========================================
# SHARED LLM CLIENT
# ==========================================

llm = init_chat_model(
    model="gemini-2.5-flash",
    model_provider="google_genai",
    google_api_key=settings.GOOGLE_API_KEY,
    temperature=0.1,
    max_tokens=4000,

    # Single SDK attempt for the inspected
    # Google GenAI integration version.
    # Application retries are managed below.

    max_retries=1,
)


# ==========================================
# SHARED LLM CAPACITY LIMITER
# ==========================================

_llm_limiter: anyio.CapacityLimiter | None = None


def _get_llm_limiter() -> anyio.CapacityLimiter:

    global _llm_limiter

    if _llm_limiter is None:

        _llm_limiter = anyio.CapacityLimiter(
            settings.LLM_MAX_CONCURRENCY
        )

    return _llm_limiter


# ==========================================
# EXTRACT ORIGINAL EXCEPTION CHAIN
# ==========================================

def _exception_chain(exc: Exception):

    current = exc

    visited = set()

    while (
        current is not None
        and id(current) not in visited
    ):

        visited.add(id(current))

        yield current

        if current.__cause__ is not None:

            current = current.__cause__

        elif not current.__suppress_context__:

            current = current.__context__

        else:

            break


# ==========================================
# EXTRACT PROVIDER HTTP STATUS CODE
# ==========================================

def _get_status_code(
    exc: Exception
) -> int | None:

    for error in _exception_chain(exc):

        response = getattr(
            error,
            "response",
            None
        )

        candidates = (
            getattr(error, "status_code", None),
            getattr(error, "code", None),
            getattr(response, "status_code", None),
            getattr(response, "status", None),
        )

        for value in candidates:

            if isinstance(value, int):

                if 100 <= value <= 599:

                    return value

            if isinstance(value, str):

                if value.isdigit() and len(value) == 3:

                    return int(value)

    return None


# ==========================================
# EXTRACT RETRY-AFTER HEADER
# ==========================================

def _get_retry_after(
    exc: Exception
) -> float | None:

    for error in _exception_chain(exc):

        response = getattr(
            error,
            "response",
            None
        )

        headers = getattr(
            response,
            "headers",
            None
        )

        if not headers:

            continue

        value = (
            headers.get("Retry-After")
            or headers.get("retry-after")
        )

        if not value:

            continue


        # Retry-After expressed in seconds.

        try:

            seconds = float(value)

            if math.isfinite(seconds):

                return max(0.0, seconds)

        except (ValueError, TypeError):

            pass


        # Retry-After expressed as an HTTP date.

        try:

            retry_date = parsedate_to_datetime(
                str(value)
            )

            if retry_date.tzinfo is None:

                retry_date = retry_date.replace(
                    tzinfo=timezone.utc
                )

            seconds = (
                retry_date
                - datetime.now(timezone.utc)
            ).total_seconds()

            return max(0.0, seconds)

        except (
            ValueError,
            TypeError,
            OverflowError
        ):

            continue

    return None


# ==========================================
# IDENTIFY TIMEOUT ERRORS
# ==========================================

def _is_timeout(
    exc: Exception
) -> bool:

    return any(
        isinstance(
            error,
            (
                TimeoutError,
                httpx.TimeoutException,
            )
        )
        for error in _exception_chain(exc)
    )


# ==========================================
# IDENTIFY RETRYABLE ERRORS
# ==========================================

def _is_retryable(
    exc: Exception,
    status_code: int | None
) -> bool:

    # Prefer explicit provider status codes.

    if status_code is not None:

        return status_code in RETRYABLE_STATUS_CODES


    # Retry known transient network failures.

    return any(
        isinstance(
            error,
            (
                TimeoutError,
                ConnectionError,
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            )
        )
        for error in _exception_chain(exc)
    )


# ==========================================
# EXPONENTIAL BACKOFF WITH FULL JITTER
# ==========================================

def _calculate_retry_delay(
    attempt: int,
    retry_after: float | None
) -> float | None:

    # Never retry earlier than the provider requests.

    if retry_after is not None:

        if (
            retry_after
            > settings.LLM_RETRY_AFTER_LIMIT_SECONDS
        ):

            return None


    maximum_delay = min(
        settings.LLM_RETRY_MAX_SECONDS,
        settings.LLM_RETRY_BASE_SECONDS
        * (2 ** (attempt - 1))
    )


    # Randomize retry timing across requests.

    jitter_delay = random.uniform(
        0,
        maximum_delay
    )

    if retry_after is not None:

        return max(
            retry_after,
            jitter_delay
        )

    return jitter_delay


# ==========================================
# CONVERT FAILURES TO APPLICATION EXCEPTIONS
# ==========================================

def _build_llm_error(
    exc: Exception,
    status_code: int | None
) -> LLMExecutionError:

    if status_code == 429:

        return LLMRateLimitError(
            "AI service rate limit reached."
        )

    if (
        status_code in {408, 504}
        or _is_timeout(exc)
    ):

        return LLMTimeoutError(
            "AI service execution timed out."
        )

    if _is_retryable(exc, status_code):

        return LLMUnavailableError(
            "AI service is temporarily unavailable."
        )

    return LLMExecutionError(
        "AI service request failed."
    )


# ==========================================
# EXECUTE ONE MODEL ATTEMPT
# ==========================================

async def _execute_model_attempt(
    messages: list[tuple[str, str]],
    operation: str
) -> AIMessage:

    limiter = _get_llm_limiter()


    # Wait asynchronously for available capacity.

    with record_stage(
        "llm_queue_wait",
        operation=operation
    ):

        await limiter.acquire()


    try:

        with record_stage(
            "model_attempt",
            operation=operation
        ):

            with anyio.fail_after(
                settings.LLM_ATTEMPT_TIMEOUT_SECONDS
            ):

                response = await llm.ainvoke(
                    messages
                )

            return response


    finally:

        # Release capacity before any retry delay.

        limiter.release()


# ==========================================
# CENTRALIZED ASYNC LLM EXECUTION
# ==========================================

async def call_model(
    messages: list[tuple[str, str]],
    operation: str
) -> AIMessage:

    max_attempts = settings.LLM_MAX_ATTEMPTS


    with record_stage(
        "llm_operation",
        operation=operation
    ):

        for attempt in range(
            1,
            max_attempts + 1
        ):

            try:

                logger.info(
                    "llm_attempt_started "
                    "request_id=%s "
                    "operation=%s "
                    "attempt=%s "
                    "max_attempts=%s",
                    current_request_id(),
                    operation,
                    attempt,
                    max_attempts
                )


                response = await _execute_model_attempt(
                    messages=messages,
                    operation=operation
                )


                logger.info(
                    "llm_attempt_success "
                    "request_id=%s "
                    "operation=%s "
                    "attempt=%s",
                    current_request_id(),
                    operation,
                    attempt
                )

                return response


            except Exception as exc:

                status_code = _get_status_code(exc)

                retryable = _is_retryable(
                    exc,
                    status_code
                )


                logger.warning(
                    "llm_attempt_failed "
                    "request_id=%s "
                    "operation=%s "
                    "attempt=%s "
                    "status_code=%s "
                    "error_type=%s "
                    "retryable=%s",
                    current_request_id(),
                    operation,
                    attempt,
                    status_code,
                    type(exc).__name__,
                    retryable
                )


                # Permanent failure.

                if not retryable:

                    raise _build_llm_error(
                        exc,
                        status_code
                    ) from exc


                # Retry budget exhausted.

                if attempt >= max_attempts:

                    raise _build_llm_error(
                        exc,
                        status_code
                    ) from exc


                # Check provider retry instructions.

                retry_after = _get_retry_after(
                    exc
                )


                delay = _calculate_retry_delay(
                    attempt=attempt,
                    retry_after=retry_after
                )


                # Provider requires a longer wait
                # than this operation permits.

                if delay is None:

                    raise _build_llm_error(
                        exc,
                        status_code
                    ) from exc


                logger.info(
                    "llm_retry_scheduled "
                    "request_id=%s "
                    "operation=%s "
                    "next_attempt=%s "
                    "delay_seconds=%.3f",
                    current_request_id(),
                    operation,
                    attempt + 1,
                    delay
                )


                # Limiter has already been released.
                # Other users can use the available slot.

                with record_stage(
                    "llm_retry_backoff",
                    operation=operation
                ):

                    await anyio.sleep(delay)


    raise LLMExecutionError(
        "AI service execution failed."
    )