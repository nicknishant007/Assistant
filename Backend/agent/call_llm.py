from __future__ import annotations

import anyio

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage

from config.settings import settings
from utils.metrics import record_stage


# ==========================================
# SHARED LLM CLIENT
# ==========================================

llm = init_chat_model(
    model="gemini-2.5-flash",
    model_provider="google_genai",
    google_api_key=settings.GOOGLE_API_KEY,
    temperature=0.1,
    max_tokens=4000,
    max_retries=3,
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
# CENTRALIZED ASYNC LLM EXECUTION
# ==========================================

async def call_model(
    messages: list[tuple[str, str]],
    operation: str,
) -> AIMessage:

    limiter = _get_llm_limiter()

    # Measure time spent waiting for capacity.
    with record_stage(
        "llm_queue_wait",
        operation=operation,
    ):
        await limiter.acquire()

    try:
        # Measure the complete model invocation.
        with record_stage(
            "model_attempt",
            operation=operation,
        ):
            response = await llm.ainvoke(messages)

        return response

    finally:
        limiter.release()