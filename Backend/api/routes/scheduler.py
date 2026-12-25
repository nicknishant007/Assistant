from datetime import datetime

from fastapi import APIRouter, Depends

from dependencies.auth import UserIdentity, get_async_current_user
from schemas.scheduler import ScheduleTaskRequest, RescheduleTaskRequest
from services.async_scheduler_service import (
    delete_task,
    find_free_slots,
    find_next_available_day,
    reschedule_event,
    schedule_task_fixed_time,
)
from services.preference_service import async_get_user_preferences


router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


@router.get("/preferences")
async def get_preferences(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    return await async_get_user_preferences(current_user.id)


@router.get("/free-slots")
async def get_free_slots(
    date: str,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    slots = await find_free_slots(
        user_id=current_user.id,
        date=date,
    )
    return {"free_slots": slots}


@router.get("/next-available")
async def next_available_day(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    return await find_next_available_day(
        user_id=current_user.id,
        start_date=datetime.now(),
        duration_minutes=120,
    )


@router.post("/task")
async def schedule_new_task(
    request: ScheduleTaskRequest,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    event = await schedule_task_fixed_time(
        user_id=current_user.id,
        title=request.title,
        start_datetime=request.start_datetime,
        duration_minutes=request.duration_minutes,
    )
    if not event:
        return {"message": "No free slot found"}
    return event


@router.post("/reschedule")
async def reschedule_existing_task(
    request: RescheduleTaskRequest,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    event = await reschedule_event(
        user_id=current_user.id,
        event_id=request.event_id,
        title=request.title,
        date=request.date,
        start_time=request.start_time,
        end_time=request.end_time,
        start_datetime=request.start_datetime,
        end_datetime=request.end_datetime,
    )
    if not event:
        return {"message": "No available slot found"}
    return event


@router.delete("/event/{event_id}")
async def delete_existing_event(
    event_id: str,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    return await delete_task(
        user_id=current_user.id,
        event_id=event_id,
    )
