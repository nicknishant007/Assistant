from fastapi import APIRouter, Depends, HTTPException

from dependencies.auth import (
    UserIdentity,
    get_async_current_user
)

from schemas.preference import (
    PreferencesResponse,
    PreferencesUpdateRequest
)

from services.preference_service import (
    async_get_or_create_user_preferences,
    async_update_user_preferences
)


router = APIRouter(
    prefix="/api/preferences",
    tags=["Preferences"]
)


# ==========================================
# GET PREFERENCES
# ==========================================

@router.get("", response_model=PreferencesResponse)
async def get_preferences(
    current_user: UserIdentity = Depends(
        get_async_current_user
    )
):

    try:
        return await async_get_or_create_user_preferences(
            user_id=current_user.id
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        ) from None


# ==========================================
# UPDATE PREFERENCES
# ==========================================

@router.put("", response_model=PreferencesResponse)
async def update_preferences(
    data: PreferencesUpdateRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    )
):

    try:
        return await async_update_user_preferences(
            user_id=current_user.id,
            wake_time=data.wake_time,
            sleep_time=data.sleep_time,
            work_start_time=data.work_start_time,
            focus_duration=data.focus_duration
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        ) from None