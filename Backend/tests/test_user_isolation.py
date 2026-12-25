import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database.base import Base
from database.models.agent_conversation import AgentConversation
from database.models.conversation_message import ConversationMessage
from database.models.user import User
from services.conversation_service import (
    add_message,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_messages,
    get_user_conversations,
)


class FakeGraph:
    def __init__(self, fail_user_id=None):
        self.states = []
        self.fail_user_id = fail_user_id

    async def ainvoke(self, state):
        self.states.append(state)
        if state.user_id == self.fail_user_id:
            state.step_results["user_a_only"] = "synthetic-private-result"
            raise RuntimeError("synthetic graph failure")
        return {"final_response": f"reply for {state.user_id}"}


def load_chat_service(graph):
    graph_module = types.ModuleType("agent.graph")
    graph_module.graph = graph
    module_path = Path(__file__).resolve().parents[1] / "services" / "chat_service.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_chat_service",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"agent.graph": graph_module}):
        spec.loader.exec_module(module)
    return module


def load_cache_key_builder():
    fake_config = types.ModuleType("config")
    fake_config.__path__ = []
    fake_settings_module = types.ModuleType("config.settings")
    fake_settings_module.settings = types.SimpleNamespace(
        REDIS_URL="redis://localhost/0",
        REDIS_MAX_CONNECTIONS=100,
        REDIS_SOCKET_TIMEOUT_SECONDS=2,
    )

    class FakeRedis:
        def __init__(self):
            self.ping_count = 0

        def ping(self):
            self.ping_count += 1
            return True

    fake_redis = types.ModuleType("redis")
    fake_redis.from_url = lambda *args, **kwargs: FakeRedis()
    module_path = Path(__file__).resolve().parents[1] / "services" / "cache_service.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_cache_service",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(
        sys.modules,
        {
            "config": fake_config,
            "config.settings": fake_settings_module,
            "redis": fake_redis,
        },
    ):
        spec.loader.exec_module(module)
    return module


class UserIsolationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.user_a = User(email="a@example.test", full_name="A")
        self.user_b = User(email="b@example.test", full_name="B")
        self.db.add_all([self.user_a, self.user_b])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_non_owner_cannot_delete_conversation_or_messages(self):
        conversation = create_conversation(
            self.db,
            self.user_a.id,
            title="A conversation",
        )
        add_message(
            self.db,
            conversation.id,
            role="user",
            content="synthetic-private-message",
        )

        self.assertFalse(delete_conversation(self.db, conversation.id, self.user_b.id))
        self.assertIsNotNone(get_conversation(self.db, conversation.id, self.user_a.id))
        self.assertEqual(
            [message.content for message in get_messages(self.db, conversation.id)],
            ["synthetic-private-message"],
        )
        self.assertTrue(delete_conversation(self.db, conversation.id, self.user_a.id))
        self.assertIsNone(get_conversation(self.db, conversation.id, self.user_a.id))

    def test_conversation_lists_are_user_scoped(self):
        conversation_a = create_conversation(self.db, self.user_a.id)
        conversation_b = create_conversation(self.db, self.user_b.id)
        self.assertEqual(
            [item.id for item in get_user_conversations(self.db, self.user_a.id)],
            [conversation_a.id],
        )
        self.assertEqual(
            [item.id for item in get_user_conversations(self.db, self.user_b.id)],
            [conversation_b.id],
        )

    def test_cache_keys_are_user_scoped(self):
        cache_service = load_cache_key_builder()
        self.assertNotEqual(
            cache_service._events_key(self.user_a.id),
            cache_service._events_key(self.user_b.id),
        )
        self.assertEqual(cache_service.redis_client.ping_count, 0)


class AsyncCalendarCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_calendar_result_is_a_cache_hit_and_ttl_is_preserved(self):
        cache_service = load_cache_key_builder()

        class FakeAsyncRedis:
            def __init__(self):
                self.values = {"calendar:events:user-a": "[]"}
                self.last_set = None
                self.deleted = []

            async def get(self, key):
                return self.values.get(key)

            async def set(self, key, value, ex):
                self.last_set = (key, value, ex)
                self.values[key] = value

            async def delete(self, key):
                self.deleted.append(key)
                self.values.pop(key, None)

        client = FakeAsyncRedis()
        cache_service.async_redis_client = client
        self.assertEqual(await cache_service.async_get_cached_events("user-a"), [])

        await cache_service.async_set_cached_events("user-a", [{"id": "event-a"}])
        self.assertEqual(client.last_set[2], 240)
        await cache_service.async_invalidate_events_cache("user-a")
        self.assertEqual(client.deleted, ["calendar:events:user-a"])


class AsyncChatIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_state_is_fresh_for_each_user_and_turn(self):
        graph = FakeGraph()
        service = load_chat_service(graph)
        next_conversation = 0

        async def prepare(user_id, message, conversation_id, history_limit):
            nonlocal next_conversation
            if conversation_id == "owned-by-a" and user_id == "user-b":
                next_conversation += 1
                return f"new-{next_conversation}", []
            return conversation_id or "new-for-user", []

        service.prepare_chat_turn = AsyncMock(side_effect=prepare)
        service.save_assistant_turn = AsyncMock(return_value=True)

        response_a = await service.chat_service(
            user_id="user-a",
            conversation_id="owned-by-a",
            message="marker-a",
        )
        response_b = await service.chat_service(
            user_id="user-b",
            conversation_id="owned-by-a",
            message="marker-b",
        )

        self.assertEqual(response_a.conversation_id, "owned-by-a")
        self.assertNotEqual(response_b.conversation_id, "owned-by-a")
        self.assertEqual(len(graph.states), 2)
        self.assertIsNot(graph.states[0], graph.states[1])
        self.assertEqual(graph.states[0].user_id, "user-a")
        self.assertEqual(graph.states[1].user_id, "user-b")
        self.assertFalse(hasattr(graph.states[0], "db"))

    async def test_graph_failure_does_not_contaminate_next_user(self):
        graph = FakeGraph(fail_user_id="user-a")
        service = load_chat_service(graph)
        service.prepare_chat_turn = AsyncMock(
            side_effect=[("conversation-a", []), ("conversation-b", [])]
        )
        service.save_assistant_turn = AsyncMock(return_value=True)

        with self.assertRaisesRegex(RuntimeError, "synthetic graph failure"):
            await service.chat_service(user_id="user-a", message="request-a")

        response_b = await service.chat_service(
            user_id="user-b",
            message="request-b",
        )
        self.assertIsNot(graph.states[0], graph.states[1])
        self.assertNotIn("user_a_only", graph.states[1].step_results)
        self.assertEqual(response_b.response, "reply for user-b")


if __name__ == "__main__":
    unittest.main()
