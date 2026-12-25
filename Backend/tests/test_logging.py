import contextlib
import importlib.util
import io
import json
import sys
import types
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import APIRouter, HTTPException
from starlette.requests import Request
from starlette.responses import Response

from utils.request_context import internal_server_error_response
from utils.metrics import bind_request_id, record_stage, reset_request_id


SENSITIVE_MARKER = "synthetic-sensitive-marker-9f2c"


def load_auth_module_without_settings():
    fake_database = types.ModuleType("database")
    fake_database.__path__ = []
    fake_session = types.ModuleType("database.session")
    fake_session.get_db = lambda: None
    fake_session.async_session_scope = lambda: None

    fake_models = types.ModuleType("database.models")
    fake_models.__path__ = []
    fake_user = types.ModuleType("database.models.user")

    class User:
        id = "test-user-id"

    fake_user.User = User

    fake_utils = types.ModuleType("utils")
    fake_utils.__path__ = []
    fake_security = types.ModuleType("utils.security")
    fake_security.verify_token = lambda token: None

    modules = {
        "database": fake_database,
        "database.session": fake_session,
        "database.models": fake_models,
        "database.models.user": fake_user,
        "utils": fake_utils,
        "utils.security": fake_security,
    }
    auth_path = Path(__file__).resolve().parents[1] / "dependencies" / "auth.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_auth",
        auth_path,
    )
    module = importlib.util.module_from_spec(spec)

    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)

    return module


def make_request(request_id="test-request-id"):
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/test",
            "raw_path": b"/test",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 12345),
        }
    )
    request.state.request_id = request_id
    return request


def load_main_without_environment_or_database():
    fake_dotenv = types.ModuleType("dotenv")
    fake_dotenv.load_dotenv = lambda: None

    fake_config = types.ModuleType("config")
    fake_config.__path__ = []
    fake_settings = types.ModuleType("config.settings")
    fake_settings.settings = SimpleNamespace(
        SESSION_SECRET_KEY="test-session-key",
        FRONTEND_URL="https://frontend.test",
    )

    fake_database = types.ModuleType("database")
    fake_database.__path__ = []
    fake_init_db = types.ModuleType("database.init_db")
    fake_init_db.init_db = lambda: None
    fake_database_db = types.ModuleType("database.db")
    async def dispose_async_engine():
        return None
    fake_database_db.async_engine = SimpleNamespace(
        dispose=dispose_async_engine,
    )
    fake_cache_service = types.ModuleType("services.cache_service")
    async def open_async_redis():
        return None
    async def close_async_redis():
        return None
    fake_cache_service.open_async_redis = open_async_redis
    fake_cache_service.close_async_redis = close_async_redis

    fake_api = types.ModuleType("api")
    fake_api.__path__ = []
    fake_routes = types.ModuleType("api.routes")
    fake_routes.__path__ = []
    modules = {
        "dotenv": fake_dotenv,
        "config": fake_config,
        "config.settings": fake_settings,
        "database": fake_database,
        "database.init_db": fake_init_db,
        "database.db": fake_database_db,
        "services.cache_service": fake_cache_service,
        "api": fake_api,
        "api.routes": fake_routes,
    }
    for route_name in (
        "auth",
        "scheduler",
        "chat",
        "voice",
        "conversations",
        "profile",
        "preferences",
        "notion",
    ):
        route_module = types.ModuleType(f"api.routes.{route_name}")
        route_module.router = APIRouter()
        modules[f"api.routes.{route_name}"] = route_module

    module_path = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_main",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)

    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)

    return module


class LoggingSafetyTests(unittest.IsolatedAsyncioTestCase):
    def test_unexpected_error_response_redacts_exception_text(self):
        request_id = "test-request-id-123"
        request = make_request(request_id)
        error = RuntimeError(SENSITIVE_MARKER)

        with self.assertLogs("nuroflow.metrics", level="ERROR") as captured_logs:
            response = internal_server_error_response(request, error)

        body = json.loads(response.body)
        log_output = "\n".join(captured_logs.output)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers["X-Request-ID"], request_id)
        self.assertEqual(body["request_id"], request_id)
        self.assertEqual(body["detail"], "Internal server error")
        self.assertNotIn(SENSITIVE_MARKER, response.body.decode())
        self.assertNotIn(SENSITIVE_MARKER, log_output)

    def test_stage_metric_records_timing_without_request_content(self):
        token = bind_request_id("test-request-id-stage")
        try:
            with self.assertLogs("nuroflow.metrics", level="INFO") as captured_logs:
                with record_stage("fake_dependency", operation="test"):
                    time.sleep(0.01)
        finally:
            reset_request_id(token)

        log_output = "\n".join(captured_logs.output)
        self.assertIn("stage_complete", log_output)
        self.assertIn("duration_ms=", log_output)
        self.assertIn("request_id=test-request-id-stage", log_output)
        self.assertNotIn(SENSITIVE_MARKER, log_output)

    async def test_request_middleware_emits_id_and_terminal_count(self):
        main_module = load_main_without_environment_or_database()
        request = make_request()

        async def reject_request(_request):
            return Response(status_code=401)

        with self.assertLogs("nuroflow.metrics", level="INFO") as captured_logs:
            response = await main_module.add_request_id(
                request,
                reject_request,
            )

        log_output = "\n".join(captured_logs.output)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["X-Request-ID"], request.state.request_id)
        self.assertIn("request_started", log_output)
        self.assertIn("request_rejected", log_output)
        self.assertIn("duration_ms=", log_output)
        self.assertNotIn(SENSITIVE_MARKER, log_output)

    def test_invalid_login_keeps_401_without_logging_cookie(self):
        auth_module = load_auth_module_without_settings()
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(HTTPException) as raised:
                auth_module.get_current_user(
                    access_token=SENSITIVE_MARKER,
                    db=object(),
                )

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(raised.exception.detail, "Invalid or expired token")
        self.assertNotIn(SENSITIVE_MARKER, stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
