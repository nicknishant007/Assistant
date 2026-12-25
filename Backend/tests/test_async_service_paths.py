import importlib.util
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


class AsyncNotionToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_notion_tool_awaits_service_without_sync_bridge(self):
        service = types.ModuleType("services.notion.notion_service")
        service.search_notion = AsyncMock(return_value={"results": []})
        for name in (
            "create_notion_comment",
            "create_notion_pages",
            "fetch_notion",
            "get_notion_comments",
            "get_notion_tool_access",
            "query_notion_data_source",
            "update_notion_page",
        ):
            setattr(service, name, AsyncMock(return_value={"ok": True}))

        module_path = Path(__file__).resolve().parents[1] / "tools" / "notion_tool.py"
        spec = importlib.util.spec_from_file_location(
            "nuroflow_test_notion_tool",
            module_path,
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"services.notion.notion_service": service}):
            spec.loader.exec_module(module)

        result = await module.notion_search_tool(
            user_id="synthetic-user",
            query="synthetic query",
        )
        self.assertEqual(result, {"results": []})
        service.search_notion.assert_awaited_once_with(
            user_id="synthetic-user",
            query="synthetic query",
            query_type=None,
            data_source_url=None,
            page_url=None,
            teamspace_id=None,
            filters=None,
            sort=None,
            page_size=10,
            max_highlight_length=200,
        )
        self.assertFalse(hasattr(module, "_run_async"))


class AsyncCalendarWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_google_work_runs_in_limited_worker_and_closes_its_session(self):
        state = {"session": None, "thread_id": None}

        class FakeSession:
            def __init__(self):
                self.closed = False

            def close(self):
                self.closed = True

        def session_factory():
            state["session"] = FakeSession()
            return state["session"]

        fake_config = types.ModuleType("config")
        fake_config.__path__ = []
        fake_settings = types.ModuleType("config.settings")
        fake_settings.settings = types.SimpleNamespace(
            CALENDAR_IO_MAX_CONCURRENCY=1,
        )

        fake_database = types.ModuleType("database")
        fake_database.__path__ = []
        fake_db = types.ModuleType("database.db")
        fake_db.SessionLocal = session_factory

        fake_services = types.ModuleType("services")
        fake_services.__path__ = []
        fake_calendar = types.ModuleType("services.calendar_service")
        fake_services.calendar_service = fake_calendar

        fake_cache = types.ModuleType("services.cache_service")
        fake_cache.async_get_cached_events = AsyncMock(return_value=None)
        fake_cache.async_invalidate_events_cache = AsyncMock()
        fake_cache.async_set_cached_events = AsyncMock()
        fake_cache.calendar_events_lock = None

        module_path = (
            Path(__file__).resolve().parents[1]
            / "services"
            / "async_calendar_service.py"
        )
        spec = importlib.util.spec_from_file_location(
            "nuroflow_test_async_calendar_service",
            module_path,
        )
        module = importlib.util.module_from_spec(spec)

        with patch.dict(
            sys.modules,
            {
                "config": fake_config,
                "config.settings": fake_settings,
                "database": fake_database,
                "database.db": fake_db,
                "services": fake_services,
                "services.calendar_service": fake_calendar,
                "services.cache_service": fake_cache,
            },
        ):
            spec.loader.exec_module(module)

        loop_thread_id = threading.get_ident()

        def operation(*, db, user_id, value):
            state["thread_id"] = threading.get_ident()
            self.assertIs(db, state["session"])
            self.assertEqual(user_id, "synthetic-user")
            return value

        result = await module._run_with_db(
            "synthetic-user",
            operation,
            value="synthetic-result",
        )
        self.assertEqual(result, "synthetic-result")
        self.assertNotEqual(state["thread_id"], loop_thread_id)
        self.assertTrue(state["session"].closed)


if __name__ == "__main__":
    unittest.main()
