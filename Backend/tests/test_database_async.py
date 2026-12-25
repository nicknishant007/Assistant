import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from database.url import async_database_config


class FakeAsyncSession:
    def __init__(self):
        self.rollback_count = 0
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        self.closed = True

    async def rollback(self):
        self.rollback_count += 1


class FakeAsyncSessionFactory:
    def __init__(self):
        self.sessions = []

    def __call__(self):
        session = FakeAsyncSession()
        self.sessions.append(session)
        return session


def load_session_helpers(session_factory):
    fake_database = types.ModuleType("database")
    fake_database.__path__ = []
    fake_db = types.ModuleType("database.db")
    fake_db.AsyncSessionLocal = session_factory
    fake_db.SessionLocal = lambda: None
    module_path = Path(__file__).resolve().parents[1] / "database" / "session.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_database_session",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)

    with patch.dict(
        sys.modules,
        {
            "database": fake_database,
            "database.db": fake_db,
        },
    ):
        spec.loader.exec_module(module)

    return module


class AsyncDatabaseSetupTests(unittest.IsolatedAsyncioTestCase):
    def test_postgres_url_driver_and_ssl_options_are_converted(self):
        url, connect_args = async_database_config(
            "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full"
        )

        self.assertEqual(url.drivername, "postgresql+asyncpg")
        self.assertEqual(url.password, "secret")
        self.assertNotIn("sslmode", url.query)
        self.assertEqual(connect_args, {"ssl": "verify-full"})

    def test_asyncpg_url_with_boolean_ssl_option_is_validated(self):
        url, connect_args = async_database_config(
            "postgresql+asyncpg://user:secret@db.example.test/app?ssl=false"
        )

        self.assertEqual(url.drivername, "postgresql+asyncpg")
        self.assertEqual(connect_args, {"ssl": False})

    def test_non_postgres_or_unsupported_ssl_options_fail_clearly(self):
        with self.assertRaisesRegex(ValueError, "PostgreSQL"):
            async_database_config("sqlite:///local.db")

        with self.assertRaisesRegex(ValueError, "invalid SSL mode"):
            async_database_config(
                "postgresql://user:secret@db.example.test/app?sslmode=unknown"
            )

        with self.assertRaisesRegex(ValueError, "SSL file options"):
            async_database_config(
                "postgresql://user:secret@db.example.test/app?sslrootcert=ca.pem"
            )

    async def test_async_session_closes_on_success_and_rolls_back_on_error(self):
        factory = FakeAsyncSessionFactory()
        session_helpers = load_session_helpers(factory)

        generator = session_helpers.get_async_db()
        session = await generator.__anext__()
        self.assertEqual(session.rollback_count, 0)
        with self.assertRaises(StopAsyncIteration):
            await generator.__anext__()
        self.assertTrue(session.closed)
        self.assertEqual(session.rollback_count, 0)

        failed_generator = session_helpers.get_async_db()
        failed_session = await failed_generator.__anext__()
        with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
            await failed_generator.athrow(RuntimeError("synthetic failure"))
        self.assertEqual(failed_session.rollback_count, 1)
        self.assertTrue(failed_session.closed)

        cancelled_generator = session_helpers.get_async_db()
        cancelled_session = await cancelled_generator.__anext__()
        with self.assertRaises(asyncio.CancelledError):
            await cancelled_generator.athrow(asyncio.CancelledError())
        self.assertEqual(cancelled_session.rollback_count, 1)
        self.assertTrue(cancelled_session.closed)


if __name__ == "__main__":
    unittest.main()
