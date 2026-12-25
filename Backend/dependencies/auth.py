from dataclasses import dataclass
from contextlib import asynccontextmanager

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models.user import User
from utils.metrics import record_stage
from utils.security import verify_token


def get_db():
    # Delay engine construction until a sync-auth route is actually called.
    from database.session import get_db as session_dependency

    yield from session_dependency()


@asynccontextmanager
async def async_session_scope():
    # Keep auth module imports independent of a configured database driver.
    from database.session import async_session_scope as session_scope

    async with session_scope() as db:
        yield db


@dataclass(frozen=True)
class UserIdentity:
    id: str
    email: str
    full_name: str | None


def get_current_user(
    access_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db)
):
    # Keep this sync dependency for routes not migrated yet.
    if not access_token:
        raise HTTPException(401, "Not authenticated")

    with record_stage("token_validation"):
        payload = verify_token(access_token)

    if not payload:
        raise HTTPException(401, "Invalid or expired token")

    with record_stage("auth_user_lookup"):
        user = db.query(User).filter(
            User.id == payload.get("sub")
        ).first()

    if not user:
        raise HTTPException(401, "User not found")

    return user


async def get_async_current_user(
    access_token: str | None = Cookie(default=None)
) -> UserIdentity:
    if not access_token:
        raise HTTPException(401, "Not authenticated")

    with record_stage("token_validation"):
        payload = verify_token(access_token)

    if not payload:
        raise HTTPException(401, "Invalid or expired token")

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(401, "Invalid or expired token")

    with record_stage("auth_user_lookup"):
        async with async_session_scope() as db:
            result = await db.execute(
                select(User.id, User.email, User.full_name).where(
                    User.id == user_id
                )
            )
            row = result.one_or_none()

    if row is None:
        raise HTTPException(401, "User not found")

    # Return plain values; no ORM object or open session leaves the scope.
    return UserIdentity(
        id=row[0],
        email=row[1],
        full_name=row[2],
    )
