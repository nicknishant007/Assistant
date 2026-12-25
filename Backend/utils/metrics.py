import asyncio
import logging
from contextlib import contextmanager
from contextvars import ContextVar, Token
from time import perf_counter
from typing import Iterator


logger = logging.getLogger("nuroflow.metrics")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    )
    logger.addHandler(handler)
logger.propagate = False
_request_id: ContextVar[str] = ContextVar("nuroflow_request_id", default="-")


def bind_request_id(request_id: str) -> Token:
    return _request_id.set(request_id)


def reset_request_id(token: Token) -> None:
    _request_id.reset(token)


def current_request_id() -> str:
    return _request_id.get()


@contextmanager
def record_stage(stage: str, operation: str = "-") -> Iterator[None]:
    started = perf_counter()
    outcome = "success"
    error_type = "-"

    try:
        yield
    except asyncio.CancelledError as exc:
        outcome = "cancelled"
        error_type = type(exc).__name__
        raise
    except BaseException as exc:
        outcome = "failed"
        error_type = type(exc).__name__
        raise
    finally:
        logger.info(
            "stage_complete request_id=%s stage=%s operation=%s "
            "outcome=%s error_type=%s duration_ms=%.3f",
            current_request_id(),
            stage,
            operation,
            outcome,
            error_type,
            (perf_counter() - started) * 1000,
        )
