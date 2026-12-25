import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch

from fastapi import HTTPException

from dependencies.auth import get_async_current_user


class FakeResult:
    def __init__(self, row):
        self.row = row

    def one_or_none(self):
        return self.row


class FakeSession:
    def __init__(self, row):
        self.row = row
        self.executed = False

    async def execute(self, _statement):
        self.executed = True
        return FakeResult(self.row)


class AsyncAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_cookie_keeps_401(self):
        with self.assertRaises(HTTPException) as raised:
            await get_async_current_user(access_token=None)

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.detail, "Not authenticated")

    async def test_invalid_token_keeps_401_without_opening_session(self):
        async def session_must_not_open():
            raise AssertionError("Database should not be queried")

        with (
            patch("dependencies.auth.verify_token", return_value=None),
            patch(
                "dependencies.auth.async_session_scope",
                session_must_not_open,
            ),
        ):
            with self.assertRaises(HTTPException) as raised:
                await get_async_current_user(access_token="synthetic-token")

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.detail, "Invalid or expired token")

    async def test_user_values_return_after_session_scope_closes(self):
        state = {"released": False}
        session = FakeSession(
            ("synthetic-user-id", "user@example.test", "Synthetic User")
        )

        @asynccontextmanager
        async def fake_session_scope():
            try:
                yield session
            finally:
                state["released"] = True

        with (
            patch(
                "dependencies.auth.verify_token",
                return_value={"sub": "synthetic-user-id"},
            ),
            patch(
                "dependencies.auth.async_session_scope",
                fake_session_scope,
            ),
        ):
            user = await get_async_current_user(
                access_token="synthetic-token"
            )

        self.assertTrue(state["released"])
        self.assertTrue(session.executed)
        self.assertEqual(user.id, "synthetic-user-id")
        self.assertEqual(user.email, "user@example.test")
        self.assertEqual(user.full_name, "Synthetic User")


if __name__ == "__main__":
    unittest.main()