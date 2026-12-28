import runpy
import sys
import types
import unittest

from pathlib import Path
from unittest.mock import patch

import anyio


class FakeLLM:

    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.completed = 0

    async def ainvoke(self, messages):

        self.active += 1

        self.max_active = max(
            self.max_active,
            self.active,
        )

        try:
            await anyio.sleep(0.05)

            self.completed += 1

            return "Fake response"

        finally:
            self.active -= 1


class LLMConcurrencyTests(
    unittest.IsolatedAsyncioTestCase
):

    async def test_shared_llm_limit(self):

        fake_llm = FakeLLM()

        fake_settings = types.ModuleType("config.settings")

        fake_settings.settings = types.SimpleNamespace(
            GOOGLE_API_KEY="offline-test",
            LLM_MAX_CONCURRENCY=3,
        )

        fake_models = types.ModuleType(
            "langchain.chat_models"
        )

        fake_models.init_chat_model = (
            lambda **kwargs: fake_llm
        )

        module_path = (
            Path(__file__).resolve().parents[1]
            / "agent"
            / "call_llm.py"
        )

        with patch.dict(
            sys.modules,
            {
                "config.settings": fake_settings,
                "langchain.chat_models": fake_models,
            },
        ):
            module = runpy.run_path(str(module_path))

        call_model = module["call_model"]

        async def request(index):

            await call_model(
                messages=[
                    ("user", f"Request {index}")
                ],
                operation="test_agent",
            )

        with anyio.fail_after(5):

            async with anyio.create_task_group() as tg:

                for i in range(10):
                    tg.start_soon(request, i)

        self.assertEqual(fake_llm.completed, 10)
        self.assertEqual(fake_llm.max_active, 3)
        self.assertEqual(fake_llm.active, 0)

        print("Total completed:", fake_llm.completed)
        print("Maximum concurrent:", fake_llm.max_active)