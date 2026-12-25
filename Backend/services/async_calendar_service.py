from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import anyio

from config.settings import settings
from database.db import SessionLocal
from services import calendar_service as sync_calendar
from services.cache_service import (
    async_get_cached_events,
    async_invalidate_events_cache,
    async_set_cached_events,
    calendar_events_lock,
)


_calendar_limiter: anyio.CapacityLimiter | None = None


def _get_calendar_limiter() -> anyio.CapacityLimiter:
    global _calendar_limiter
    if _calendar_limiter is None:
        _calendar_limiter = anyio.CapacityLimiter(
            settings.CALENDAR_IO_MAX_CONCURRENCY
        )
    return _calendar_limiter


async def _run_with_db(
    user_id: str,
    operation: Callable,
    **kwargs,
):
    def call():
        db = SessionLocal()
        try:
            return operation(db=db, user_id=user_id, **kwargs)
        finally:
            db.close()

    return await anyio.to_thread.run_sync(
        call,
        limiter=_get_calendar_limiter(),
    )


async def _run_with_calendar_service(
    user_id: str,
    operation: Callable,
    **kwargs,
):
    def call():
        db = SessionLocal()
        try:
            service = sync_calendar.build_calendar_service(db, user_id)
            return operation(service=service, **kwargs)
        finally:
            db.close()

    return await anyio.to_thread.run_sync(
        call,
        limiter=_get_calendar_limiter(),
    )


async def get_events(user_id: str, max_results: int = 100) -> list:
    async with calendar_events_lock(user_id):
        cached = await async_get_cached_events(user_id)
        if cached is not None:
            return cached[:max_results]

        events = await _run_with_db(
            user_id,
            sync_calendar.fetch_events_live,
            max_results=max(100, max_results),
        )
        await async_set_cached_events(user_id, events)
        return events[:max_results]


async def find_event_by_title(
    user_id: str,
    title: str,
    date: str | None = None,
    day: str | None = None,
):
    events = await get_events(user_id, max_results=100)
    return sync_calendar.find_event_by_title(
        db=None,
        user_id=user_id,
        title=title,
        date=date,
        day=day,
        events=events,
    )


async def create_event(
    user_id: str,
    title: str,
    start_time: str,
    end_time: str,
):
    async with calendar_events_lock(user_id):
        result = await _run_with_db(
            user_id,
            sync_calendar.create_event,
            title=title,
            start_time=start_time,
            end_time=end_time,
            refresh_cache=False,
        )
        await async_invalidate_events_cache(user_id)
        return result


async def update_event(
    user_id: str,
    event_id: str,
    title: str,
    start_time: str,
    end_time: str,
):
    async with calendar_events_lock(user_id):
        result = await _run_with_db(
            user_id,
            sync_calendar.update_event,
            event_id=event_id,
            title=title,
            start_time=start_time,
            end_time=end_time,
            refresh_cache=False,
        )
        await async_invalidate_events_cache(user_id)
        return result


async def delete_event(user_id: str, event_id: str):
    async with calendar_events_lock(user_id):
        result = await _run_with_db(
            user_id,
            sync_calendar.delete_event,
            event_id=event_id,
            refresh_cache=False,
        )
        await async_invalidate_events_cache(user_id)
        return result


async def get_day_events(user_id: str, date: datetime) -> list:
    async with calendar_events_lock(user_id):
        return await _run_with_calendar_service(
            user_id,
            lambda service, date: sync_calendar.get_day_events(service, date),
            date=date,
        )


async def get_events_range(
    user_id: str,
    start_date: datetime,
    end_date: datetime,
) -> list:
    async with calendar_events_lock(user_id):
        return await _run_with_calendar_service(
            user_id,
            lambda service, start_date, end_date: sync_calendar.get_events_range(
                service,
                start_date,
                end_date,
            ),
            start_date=start_date,
            end_date=end_date,
        )


async def list_calendars(user_id: str) -> dict:
    def operation(service):
        return service.calendarList().list().execute()

    async with calendar_events_lock(user_id):
        return await _run_with_calendar_service(user_id, operation)
