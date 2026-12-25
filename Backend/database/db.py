import logging
from time import perf_counter

from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from config.settings import settings
from database.url import async_database_config
from utils.metrics import current_request_id

logger = logging.getLogger("nuroflow.metrics")

engine = create_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=300
)
async_database_url, async_connect_args = async_database_config(
    settings.DATABASE_URL
)
async_engine = create_async_engine(
    async_database_url,
    connect_args=async_connect_args,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=settings.ASYNC_DB_POOL_SIZE,
    max_overflow=settings.ASYNC_DB_MAX_OVERFLOW,
    pool_timeout=settings.ASYNC_DB_POOL_TIMEOUT_SECONDS,
)


@event.listens_for(engine, "checkout")
def record_connection_checkout(dbapi_connection, connection_record, connection_proxy):
    connection_record.info["nuroflow_checkout_started"] = perf_counter()


@event.listens_for(engine, "checkin")
def record_connection_checkin(dbapi_connection, connection_record):
    started = connection_record.info.pop(
        "nuroflow_checkout_started",
        None,
    )
    if started is None:
        return

    logger.info(
        "db_connection_hold request_id=%s duration_ms=%.3f",
        current_request_id(),
        (perf_counter() - started) * 1000,
    )


event.listen(
    async_engine.sync_engine,
    "checkout",
    record_connection_checkout,
)
event.listen(
    async_engine.sync_engine,
    "checkin",
    record_connection_checkin,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    autoflush=False,
    expire_on_commit=False,
)
