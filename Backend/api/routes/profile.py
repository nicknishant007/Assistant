from fastapi import APIRouter, Depends, HTTPException

from dependencies.auth import (
    UserIdentity,
    get_async_current_user
)

from schemas.user import (
    UserProfileResponse,
    UserProfileUpdateRequest
)

from services.user_service import (
    async_get_user_profile,
    async_update_user
)


router = APIRouter(
    prefix="/api/profile",
    tags=["Profile"]
)


# ==========================================
# GET PROFILE
# ==========================================

@router.get("", response_model=UserProfileResponse)
async def get_profile(
    current_user: UserIdentity = Depends(
        get_async_current_user
    )
):

    profile = await async_get_user_profile(
        user_id=current_user.id
    )

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    return profile


# ==========================================
# UPDATE PROFILE
# ==========================================

@router.put("", response_model=UserProfileResponse)
async def update_profile(
    data: UserProfileUpdateRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    )
):

    profile = await async_update_user(
        user_id=current_user.id,
        full_name=data.full_name,
        profile_picture=data.profile_picture
    )

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    return profile