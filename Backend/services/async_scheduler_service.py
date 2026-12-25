from datetime import datetime, timedelta

from services.async_calendar_service import (
    create_event,
    delete_event,
    get_day_events,
    get_events_range,
    update_event,
)
from services.preference_service import async_get_user_preferences
from services.scheduler_service import (
    choose_best_slot_from_free_slots,
    find_free_slots_from_events,
    normalize_datetimes,
    to_iso,
)


async def find_free_slots(user_id: str, date):
    if isinstance(date, str):
        date = datetime.fromisoformat(date).date()

    preferences = await async_get_user_preferences(user_id)
    if preferences is None:
        raise ValueError("User scheduling preferences are not set")

    events = await get_day_events(user_id, date)
    return find_free_slots_from_events(
        events=events,
        wake_time=preferences["wake_time"],
        sleep_time=preferences["sleep_time"],
    )


def choose_best_slot(free_slots, date, duration_minutes: int):
    return choose_best_slot_from_free_slots(
        free_slots=free_slots,
        date=date,
        duration_minutes=duration_minutes,
    )


async def schedule_task_fixed_time(
    user_id: str,
    title: str,
    start_datetime,
    duration_minutes: int,
):
    if isinstance(start_datetime, str):
        start_datetime = datetime.fromisoformat(start_datetime)
    end_datetime = start_datetime + timedelta(minutes=duration_minutes)
    return await create_event(
        user_id=user_id,
        title=title,
        start_time=to_iso(start_datetime),
        end_time=to_iso(end_datetime),
    )


async def schedule_task_auto(
    user_id: str,
    title: str,
    start_datetime,
    end_datetime,
):
    return await create_event(
        user_id=user_id,
        title=title,
        start_time=to_iso(start_datetime),
        end_time=to_iso(end_datetime),
    )


async def find_next_available_day(
    user_id: str,
    start_date,
    duration_minutes: int,
    max_days: int = 7,
):
    if isinstance(start_date, str):
        start_date = datetime.fromisoformat(start_date)
    if not isinstance(start_date, datetime):
        start_date = datetime.combine(start_date, datetime.min.time())

    preferences = await async_get_user_preferences(user_id)
    if preferences is None:
        raise ValueError("User scheduling preferences are not set")

    events = await get_events_range(
        user_id,
        start_date,
        start_date + timedelta(days=max_days),
    )

    for day_offset in range(max_days + 1):
        current_date = start_date + timedelta(days=day_offset)
        day_events = []
        for event in events:
            start_text = event.get("start", {}).get("dateTime")
            if not start_text:
                continue
            event_date = datetime.fromisoformat(
                start_text.replace("Z", "+00:00")
            ).date()
            if event_date == current_date.date():
                day_events.append(event)

        free_slots = find_free_slots_from_events(
            events=day_events,
            wake_time=preferences["wake_time"],
            sleep_time=preferences["sleep_time"],
        )
        slot = choose_best_slot_from_free_slots(
            free_slots=free_slots,
            date=current_date,
            duration_minutes=duration_minutes,
        )
        if slot:
            return {"date": current_date.date(), "slot": slot}
    return None


async def reschedule_event(
    user_id: str,
    event_id: str,
    title: str,
    start_datetime=None,
    end_datetime=None,
    date=None,
    start_time=None,
    end_time=None,
):
    start_datetime, end_datetime = normalize_datetimes(
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        date=date,
        start_time=start_time,
        end_time=end_time,
    )
    return await update_event(
        user_id=user_id,
        event_id=event_id,
        title=title,
        start_time=start_datetime,
        end_time=end_datetime,
    )


async def delete_task(user_id: str, event_id: str):
    await delete_event(user_id=user_id, event_id=event_id)
    return {"success": True, "message": "Event deleted successfully"}
