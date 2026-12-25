import json
import logging
import redis
from contextlib import asynccontextmanager

from config.settings import settings

# --------------------------------------------------
# Redis Client
# --------------------------------------------------

redis_client = redis.from_url(
    settings.REDIS_URL,
    decode_responses=True,
    max_connections=settings.REDIS_MAX_CONNECTIONS,
    socket_timeout=settings.REDIS_SOCKET_TIMEOUT_SECONDS,
    socket_connect_timeout=settings.REDIS_SOCKET_TIMEOUT_SECONDS,
)
logger = logging.getLogger(__name__)
async_redis_client = None

DEFAULT_TTL_SECONDS = 240


async def open_async_redis():
    """Create the process-wide async Redis client without probing at import."""
    global async_redis_client
    from redis.asyncio import Redis

    if async_redis_client is None:
        async_redis_client = Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            socket_timeout=settings.REDIS_SOCKET_TIMEOUT_SECONDS,
            socket_connect_timeout=settings.REDIS_SOCKET_TIMEOUT_SECONDS,
        )
    return async_redis_client


def get_async_redis():
    if async_redis_client is None:
        raise RuntimeError("Async Redis client is not initialized")
    return async_redis_client


async def close_async_redis():
    global async_redis_client
    client, async_redis_client = async_redis_client, None
    try:
        if client is not None:
            await client.aclose()
    finally:
        redis_client.close()


async def async_get_cached_events(user_id: str):
    try:
        raw = await get_async_redis().get(_events_key(user_id))
        return None if raw is None else json.loads(raw)
    except Exception as exc:
        logger.warning("redis_async_get_failed error_type=%s", type(exc).__name__)
        return None


async def async_set_cached_events(
    user_id: str,
    events: list,
    ttl: int = DEFAULT_TTL_SECONDS,
):
    try:
        await get_async_redis().set(
            _events_key(user_id),
            json.dumps(events),
            ex=ttl,
        )
    except Exception as exc:
        logger.warning("redis_async_set_failed error_type=%s", type(exc).__name__)


async def async_invalidate_events_cache(user_id: str):
    try:
        await get_async_redis().delete(_events_key(user_id))
    except Exception as exc:
        logger.warning("redis_async_invalidate_failed error_type=%s", type(exc).__name__)


@asynccontextmanager
async def calendar_events_lock(user_id: str):
    """Coordinate cache fills and mutations across API workers when Redis is up."""
    lock = None
    acquired = False
    try:
        lock = get_async_redis().lock(
            f"calendar:events:lock:{user_id}",
            timeout=45,
            blocking_timeout=5,
        )
        acquired = await lock.acquire()
    except Exception as exc:
        lock = None
        logger.warning("redis_calendar_lock_failed error_type=%s", type(exc).__name__)

    if lock is not None and not acquired:
        raise TimeoutError("Timed out waiting for a Calendar operation lock")

    try:
        yield acquired
    finally:
        if acquired and lock is not None:
            try:
                await lock.release()
            except Exception as exc:
                logger.warning("redis_calendar_unlock_failed error_type=%s", type(exc).__name__)


# --------------------------------------------------
# Keys
# --------------------------------------------------

def _events_key(user_id: str) -> str:
    return f"calendar:events:{user_id}"


# --------------------------------------------------
# Read Cache
# --------------------------------------------------

def get_cached_events(user_id: str):
    """
    Returns cached events or None on cache miss.
    """

    try:
        key = _events_key(user_id)
        raw = redis_client.get(key)

        if raw is None:
            return None

        return json.loads(raw)

    except Exception as exc:
        logger.warning(
            "redis_get_failed error_type=%s",
            type(exc).__name__,
        )
        return None


# --------------------------------------------------
# Write Cache
# --------------------------------------------------

def set_cached_events(
    user_id: str,
    events: list,
    ttl: int = DEFAULT_TTL_SECONDS
):
    """
    Store events in Redis.
    """

    try:
        key = _events_key(user_id)

        redis_client.set(
            key,
            json.dumps(events),
            ex=ttl
        )

    except Exception as exc:
        logger.warning(
            "redis_set_failed error_type=%s",
            type(exc).__name__,
        )


# --------------------------------------------------
# Delete Cache
# --------------------------------------------------

def invalidate_events_cache(user_id: str):
    """
    Remove cached events.
    """

    try:
        key = _events_key(user_id)

        redis_client.delete(key)

    except Exception as exc:
        logger.warning(
            "redis_invalidate_failed error_type=%s",
            type(exc).__name__,
        )


# --------------------------------------------------
# Force Refresh
# --------------------------------------------------

def refresh_events_cache(db, user_id: str):
    """
    Refetch from Google and repopulate cache.
    """

    from services.calendar_service import fetch_events_live

    invalidate_events_cache(user_id)

    try:
        fresh_events = fetch_events_live(
            db=db,
            user_id=user_id
        )

        set_cached_events(
            user_id=user_id,
            events=fresh_events
        )

        return fresh_events

    except Exception as exc:
        logger.warning(
            "redis_refresh_failed error_type=%s",
            type(exc).__name__,
        )
        return None
