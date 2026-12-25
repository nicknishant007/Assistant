from services.async_scheduler_service import (
    choose_best_slot,
    delete_task,
    find_free_slots,
    find_next_available_day,
    reschedule_event,
    schedule_task_auto,
    schedule_task_fixed_time,
)


async def schedule_task_fixed_tool(
    user_id,
    title,
    start_datetime,
    duration_minutes,
):
    return await schedule_task_fixed_time(
        user_id=user_id,
        title=title,
        start_datetime=start_datetime,
        duration_minutes=duration_minutes,
    )


async def schedule_task_auto_tool(
    user_id,
    title,
    start_datetime,
    end_datetime,
):
    return await schedule_task_auto(
        user_id=user_id,
        title=title,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
    )


async def free_slots_tool(user_id, date):
    return {"free_slots": await find_free_slots(user_id=user_id, date=date)}


async def choose_best_slot_tool(
    free_slots,
    date,
    duration_minutes,
    **_kwargs,
):
    return choose_best_slot(
        free_slots=free_slots,
        date=date,
        duration_minutes=duration_minutes,
    )


async def next_available_day_tool(
    user_id,
    start_date,
    duration_minutes,
    max_days=7,
):
    return await find_next_available_day(
        user_id=user_id,
        start_date=start_date,
        duration_minutes=duration_minutes,
        max_days=max_days,
    )


async def reschedule_event_tool(
    user_id,
    event_id,
    title,
    start_datetime=None,
    end_datetime=None,
    date=None,
    start_time=None,
    end_time=None,
):
    return await reschedule_event(
        user_id=user_id,
        event_id=event_id,
        title=title,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        date=date,
        start_time=start_time,
        end_time=end_time,
    )


async def delete_task_tool(user_id, event_id):
    return await delete_task(user_id=user_id, event_id=event_id)
