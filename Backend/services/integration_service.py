from datetime import datetime
from dataclasses import dataclass
from sqlalchemy.orm import Session
from sqlalchemy import select

from database.models.user_integration import UserIntegration


@dataclass(frozen=True)
class IntegrationSnapshot:
    user_id: str
    provider: str
    access_token: str | None
    refresh_token: str | None
    connected: bool
    notion_client_id: str | None
    token_expires_at: datetime | None


def _integration_snapshot(row: UserIntegration) -> IntegrationSnapshot:
    return IntegrationSnapshot(
        user_id=row.user_id,
        provider=row.provider,
        access_token=row.access_token,
        refresh_token=row.refresh_token,
        connected=bool(row.connected),
        notion_client_id=row.notion_client_id,
        token_expires_at=row.token_expires_at,
    )


async def async_get_integration(user_id: str, provider: str) -> IntegrationSnapshot | None:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        row = await db.scalar(
            select(UserIntegration).where(
                UserIntegration.user_id == user_id,
                UserIntegration.provider == provider,
            )
        )
        return None if row is None else _integration_snapshot(row)


async def async_upsert_integration(
    user_id: str,
    provider: str,
    access_token: str | None,
    refresh_token: str | None,
    client_id: str | None = None,
    expires_at: datetime | None = None,
) -> IntegrationSnapshot:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        row = await db.scalar(
            select(UserIntegration).where(
                UserIntegration.user_id == user_id,
                UserIntegration.provider == provider,
            )
        )
        if row is None:
            row = UserIntegration(
                user_id=user_id,
                provider=provider,
                access_token=access_token,
                refresh_token=refresh_token,
                notion_client_id=client_id,
                token_expires_at=expires_at,
                connected=True,
            )
            db.add(row)
        else:
            row.access_token = access_token
            if refresh_token is not None:
                row.refresh_token = refresh_token
            if client_id is not None:
                row.notion_client_id = client_id
            row.token_expires_at = expires_at
            row.connected = True
        await db.commit()
        return _integration_snapshot(row)


async def async_disconnect_integration(user_id: str, provider: str) -> bool:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        row = await db.scalar(
            select(UserIntegration).where(
                UserIntegration.user_id == user_id,
                UserIntegration.provider == provider,
            )
        )
        if row is None:
            return False
        row.connected = False
        row.access_token = None
        row.refresh_token = None
        await db.commit()
        return True


def get_integration(
    db: Session,
    user_id: str,
    provider: str
):
    return (
        db.query(UserIntegration)
        .filter(
            UserIntegration.user_id == user_id,
            UserIntegration.provider == provider
        )
        .first()
    )


def get_google_integration(
    db: Session,
    user_id: str
):
    return get_integration(
        db=db,
        user_id=user_id,
        provider="google_calendar"
    )


def get_notion_integration(
    db: Session,
    user_id: str
):
    return get_integration(
        db=db,
        user_id=user_id,
        provider="notion"
    )


def create_or_update_integration(
    db: Session,
    user_id: str,
    provider: str,
    access_token: str,
    refresh_token: str | None,
    client_id: str | None = None,
    expires_at: datetime | None = None
):
    integration = get_integration(
        db=db,
        user_id=user_id,
        provider=provider
    )

    if integration:
        integration.access_token = access_token

        if refresh_token:
            integration.refresh_token = refresh_token

        if client_id is not None:
            integration.notion_client_id = client_id

        if expires_at is not None:
            integration.token_expires_at = expires_at

        integration.connected = True

    else:
        integration = UserIntegration(
            user_id=user_id,
            provider=provider,
            access_token=access_token,
            refresh_token=refresh_token,
            notion_client_id=client_id,
            token_expires_at=expires_at,
            connected=True
        )

        db.add(integration)

    db.commit()
    db.refresh(integration)

    return integration


def disconnect_integration(
    db: Session,
    user_id: str,
    provider: str
):
    integration = get_integration(
        db=db,
        user_id=user_id,
        provider=provider
    )

    if not integration:
        return None

    integration.connected = False
    integration.access_token = None
    integration.refresh_token = None

    db.commit()
    db.refresh(integration)

    return integration
