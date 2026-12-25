import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.orm import Session
from sqlalchemy.ext.asyncio import AsyncSession

from database.db import AsyncSessionLocal, SessionLocal

logger = logging.getLogger("nuroflow.metrics")


def get_db():
    db: Session = SessionLocal()

    try:
        yield db

    finally:
        db.close()


@asynccontextmanager
async def async_session_scope() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as db:
        try:
            yield db
        except BaseException as exc:
            try:
                await db.rollback()
            except Exception as rollback_exc:
                logger.error(
                    "async_db_rollback_failed error_type=%s",
                    type(rollback_exc).__name__,
                )
            logger.info(
                "async_db_session_rolled_back error_type=%s",
                type(exc).__name__,
            )
            raise


async def get_async_db() -> AsyncIterator[AsyncSession]:
    async with async_session_scope() as db:
        yield db
