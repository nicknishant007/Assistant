from sqlalchemy.orm import Session
from database.models.user import User
from sqlalchemy import select
import uuid
from datetime import datetime
from database.session import async_session_scope
from schemas.user import UserProfileResponse
from sqlalchemy.dialects.postgresql import insert
from database.models.user_integration import UserIntegration

def get_user_by_email(
    db: Session,
    email: str
):

    return (
        db.query(User)
        .filter(User.email == email)
        .first()
    )


def create_user(
    db: Session,
    email: str,
    full_name: str,
    profile_picture: str
):

    user = User(
        id=str(uuid.uuid4()),
        email=email,
        full_name=full_name,
        profile_picture=profile_picture,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )

    db.add(user)

    db.commit()

    db.refresh(user)

    return user


def update_user(
    db: Session,
    user: User,
    full_name: str | None = None,
    profile_picture: str | None = None
):
    """Partial update of the authenticated user's own profile."""

    if full_name is not None:
        user.full_name = full_name

    if profile_picture is not None:
        user.profile_picture = profile_picture

    user.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(user)

    return user


# ==========================================
# ASYNC GET USER PROFILE
# ==========================================

async def async_get_user_profile(
    user_id: str
) -> UserProfileResponse | None:

    async with async_session_scope() as db:

        user = await db.scalar(
            select(User).where(
                User.id == user_id
            )
        )

        if user is None:
            return None

        return UserProfileResponse.model_validate(user)


# ==========================================
# ASYNC UPDATE USER PROFILE
# ==========================================

async def async_update_user(
    user_id: str,
    full_name: str | None = None,
    profile_picture: str | None = None
) -> UserProfileResponse | None:

    async with async_session_scope() as db:

        user = await db.scalar(
            select(User).where(
                User.id == user_id
            )
        )

        if user is None:
            return None

        if full_name is not None:
            user.full_name = full_name

        if profile_picture is not None:
            user.profile_picture = profile_picture

        user.updated_at = datetime.utcnow()

        await db.flush()

        response = UserProfileResponse.model_validate(user)

        await db.commit()

        return response
# ==========================================
# ASYNC GOOGLE LOGIN AND INTEGRATION
# ==========================================

async def async_save_google_login(
    email: str,
    full_name: str,
    profile_picture: str | None,
    google_access_token: str,
    google_refresh_token: str | None,
) -> dict[str, str]:

    async with async_session_scope() as db:

        # Create user if email does not exist.
        await db.execute(
            insert(User)
            .values(
                email=email,
                full_name=full_name,
                profile_picture=profile_picture,
            )
            .on_conflict_do_nothing(
                index_elements=[User.email]
            )
        )

        # Retrieve user and lock the row during update.
        user = await db.scalar(
            select(User)
            .where(User.email == email)
            .with_for_update()
        )

        if user is None:
            raise RuntimeError(
                "Unable to retrieve Google user"
            )

        # Check existing Google Calendar integration.
        integration = await db.scalar(
            select(UserIntegration).where(
                UserIntegration.user_id == user.id,
                UserIntegration.provider == "google_calendar",
            )
        )

        # Create integration if it does not exist.
        if integration is None:

            integration = UserIntegration(
                user_id=user.id,
                provider="google_calendar",
            )

            db.add(integration)

        # Update Google access token.
        integration.access_token = google_access_token
        integration.connected = True

        # Preserve existing refresh token if Google
        # does not provide a new refresh token.
        if google_refresh_token:
            integration.refresh_token = google_refresh_token

        # Extract required information before commit.
        result = {
            "id": user.id,
            "email": user.email
        }

        # Commit user and integration together.
        await db.commit()

        return result