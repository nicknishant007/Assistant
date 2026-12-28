from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from config.settings import settings

from dependencies.auth import (
    UserIdentity,
    get_async_current_user
)

from schemas.calendar import (
    CreateEventRequest,
    DeleteEventRequest,
    FindEventRequest,
    UpdateEventRequest,
)

from services.async_calendar_service import (
    create_event,
    delete_event,
    find_event_by_title,
    get_events,
    list_calendars,
    update_event,
)

from services.google_oauth import oauth
from services.integration_service import async_get_integration
from services.user_service import async_save_google_login

from utils.security import create_access_token


router = APIRouter(
    prefix="/api/auth",
    tags=["auth"]
)


# ==========================================
# GOOGLE LOGIN
# ==========================================

@router.get("/login/google")
async def login_google(
    request: Request
):

    return await oauth.google.authorize_redirect(
        request,
        settings.GOOGLE_REDIRECT_URI,
        access_type="offline",
        prompt="consent"
    )


# ==========================================
# GOOGLE OAUTH CALLBACK
# ==========================================

@router.get("/callback/google")
async def callback_google(
    request: Request
):

    # Exchange authorization code for Google tokens.
    token = await oauth.google.authorize_access_token(
        request
    )

    # Extract Google tokens and user information.
    google_access_token = token.get("access_token")
    google_refresh_token = token.get("refresh_token")

    user_info = token.get("userinfo")

    if not user_info or not google_access_token:
        raise HTTPException(
            status_code=401,
            detail="Google authentication failed"
        )

    email = user_info.get("email")
    name = user_info.get("name") or ""
    picture = user_info.get("picture")

    # Validate Google email.
    if not email or user_info.get("email_verified") is not True:
        raise HTTPException(
            status_code=401,
            detail="Verified Google email required"
        )

    # Create or retrieve user and save Google integration.
    user = await async_save_google_login(
        email=email,
        full_name=name,
        profile_picture=picture,
        google_access_token=google_access_token,
        google_refresh_token=google_refresh_token
    )

    # Create application JWT.
    access_token = create_access_token(
        {
            "sub": user["id"],
            "email": user["email"]
        }
    )

    # Redirect to frontend.
    response = RedirectResponse(
        url=f"{settings.FRONTEND_URL}/home"
    )

    # Set authentication cookie.
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=True,
        samesite="none",
        max_age=60 * 60 * 24 * 7
    )

    return response


# ==========================================
# GET CURRENT USER
# ==========================================

@router.get("/me")
async def get_me(
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return {
        "id": current_user.id,
        "email": current_user.email,
        "name": current_user.full_name,
    }


# ==========================================
# DEBUG AUTHENTICATION COOKIE
# ==========================================

@router.get("/debug")
async def debug(
    request: Request
):

    # Checks cookie presence only.
    # JWT validation is performed by get_async_current_user.
    return {
        "authenticated": bool(
            request.cookies.get("access_token")
        )
    }


# ==========================================
# LOGOUT
# ==========================================

@router.post("/logout")
async def logout():

    response = JSONResponse(
        {
            "message": "Logout Successful"
        }
    )

    response.delete_cookie(
        key="access_token",
        path="/",
        secure=True,
        httponly=True,
        samesite="none"
    )

    return response


# ==========================================
# TEST GOOGLE INTEGRATION
# ==========================================

@router.get("/test-integration")
async def test_integration(
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    integration = await async_get_integration(
        user_id=current_user.id,
        provider="google_calendar"
    )

    return {
        "provider": "google_calendar",
        "connected": (
            integration.connected
            if integration is not None
            else False
        )
    }


# ==========================================
# TEST GOOGLE CALENDAR SERVICE
# ==========================================

@router.get("/calendar/test")
async def calendar_test(
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return await list_calendars(
        current_user.id
    )


# ==========================================
# GET CALENDAR EVENTS
# ==========================================

@router.get("/events")
async def get_calendar_events(
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    events = await get_events(
        user_id=current_user.id
    )

    return {
        "count": len(events),
        "events": events
    }


# ==========================================
# CREATE CALENDAR EVENT
# ==========================================

@router.post("/events")
async def create_calendar_event(
    payload: CreateEventRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return await create_event(
        user_id=current_user.id,
        title=payload.title,
        start_time=payload.start_time,
        end_time=payload.end_time
    )


# ==========================================
# SEARCH CALENDAR EVENT
# ==========================================

@router.post("/events/search")
async def search_event(
    data: FindEventRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return await find_event_by_title(
        user_id=current_user.id,
        title=data.title,
        date=data.date,
        day=data.day
    )


# ==========================================
# UPDATE CALENDAR EVENT
# ==========================================

@router.put("/events")
async def update_calendar_event(
    data: UpdateEventRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return await update_event(
        user_id=current_user.id,
        event_id=data.event_id,
        title=data.title,
        start_time=data.start_time,
        end_time=data.end_time
    )


# ==========================================
# DELETE CALENDAR EVENT
# ==========================================

@router.delete("/events")
async def delete_calendar_event(
    data: DeleteEventRequest,
    current_user: UserIdentity = Depends(
        get_async_current_user
    ),
):

    return await delete_event(
        user_id=current_user.id,
        event_id=data.event_id
    )