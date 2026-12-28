from sqlalchemy.orm import Session
from sqlalchemy import select
from database.models.user_preference import UserPreference
from sqlalchemy.ext.asyncio import AsyncSession
from database.models.user import User
from database.session import async_session_scope
from schemas.preference import PreferencesResponse

def get_user_preferences(
        db: Session,
        user_id: str):
    return (
        db.query(UserPreference).filter(
            UserPreference.user_id == user_id).first()
        )


def get_or_create_user_preferences(
    db: Session,
    user_id: str
):
    """
    Preference rows aren't created at signup today, so a brand-new
    user has none. Rather than 404ing the preferences page, create a
    default row on first read.
    """

    preferences = get_user_preferences(db, user_id)

    if not preferences:

        preferences = UserPreference(
            user_id=user_id
        )

        db.add(preferences)
        db.commit()
        db.refresh(preferences)

    return preferences


def update_user_preferences(
    db: Session,
    user_id: str,
    wake_time=None,
    sleep_time=None,
    work_start_time=None,
    focus_duration=None
):
    preferences = get_or_create_user_preferences(db, user_id)

    if wake_time is not None:
        preferences.wake_time = wake_time

    if sleep_time is not None:
        preferences.sleep_time = sleep_time

    if work_start_time is not None:
        preferences.work_start_time = work_start_time

    if focus_duration is not None:
        preferences.focus_duration = focus_duration

    db.commit()
    db.refresh(preferences)

    return preferences


async def async_get_user_preferences(user_id: str) -> dict | None:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        row = await db.scalar(
            select(UserPreference).where(UserPreference.user_id == user_id)
        )
        if row is None:
            return None
        return {
            "id": row.id,
            "user_id": row.user_id,
            "wake_time": row.wake_time,
            "sleep_time": row.sleep_time,
            "work_start_time": row.work_start_time,
            "focus_duration": row.focus_duration,
        }

# ==========================================
# INTERNAL GET OR CREATE PREFERENCES
# ==========================================

async def _get_or_create_preferences(
    db: AsyncSession,
    user_id: str
) -> UserPreference:

    # Serialize preference creation for the same user.
    owner_id = await db.scalar(
        select(User.id)
        .where(User.id == user_id)
        .with_for_update()
    )

    if owner_id is None:
        raise LookupError("User not found")

    preferences = await db.scalar(
        select(UserPreference).where(
            UserPreference.user_id == user_id
        )
    )

    if preferences is None:

        preferences = UserPreference(
            user_id=user_id
        )

        db.add(preferences)

        await db.flush()

    return preferences


# ==========================================
# ASYNC GET OR CREATE PREFERENCES
# ==========================================

async def async_get_or_create_user_preferences(
    user_id: str
) -> PreferencesResponse:

    async with async_session_scope() as db:

        preferences = await _get_or_create_preferences(
            db=db,
            user_id=user_id
        )

        response = PreferencesResponse.model_validate(
            preferences
        )

        await db.commit()

        return response


# ==========================================
# ASYNC UPDATE PREFERENCES
# ==========================================

async def async_update_user_preferences(
    user_id: str,
    wake_time=None,
    sleep_time=None,
    work_start_time=None,
    focus_duration=None
) -> PreferencesResponse:

    async with async_session_scope() as db:

        preferences = await _get_or_create_preferences(
            db=db,
            user_id=user_id
        )

        if wake_time is not None:
            preferences.wake_time = wake_time

        if sleep_time is not None:
            preferences.sleep_time = sleep_time

        if work_start_time is not None:
            preferences.work_start_time = work_start_time

        if focus_duration is not None:
            preferences.focus_duration = focus_duration

        await db.flush()

        response = PreferencesResponse.model_validate(
            preferences
        )

        await db.commit()

        return response
