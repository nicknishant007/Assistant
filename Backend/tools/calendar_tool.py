from services.async_calendar_service import get_events, find_event_by_title


async def get_events_tool(user_id: str, max_results: int = 20):
    return await get_events(user_id=user_id, max_results=max_results)


async def find_event_by_title_tool(
    user_id: str,
    title: str,
    date=None,
    day=None,
):
    return await find_event_by_title(
        user_id=user_id,
        title=title,
        date=date,
        day=day,
    )
