"""The real API server and worker with the LLM replaced by test doubles. Usage: python tests/fake_server.py

The configured models look ready; every call they would receive is answered by FakeLLM. Profile drafting is
left unavailable, so the app's behaviour without a key can be tested too.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import uvicorn  # noqa: E402

from app import pipeline  # noqa: E402
from app.llm import ApiKey, Gateway  # noqa: E402
from fakes import FakeLLM, ScriptedUser  # noqa: E402


class OfflineGateway(Gateway):
    fake = FakeLLM()

    def keys_for(self, lane):
        return [ApiKey("offline-test-key", "test double")]

    def available(self, role, images=None):
        return [] if role == "persona" else super().available(role, images)

    async def complete(self, role, schema, system, prompt, **kwargs):
        return await self.fake.complete(role, schema, system, prompt, **kwargs)


real_from_config = Gateway.from_config.__func__
Gateway.from_config = classmethod(lambda cls, *args, **kwargs: real_from_config(OfflineGateway, *args, **kwargs))
pipeline.LLMDecider = lambda gateway: ScriptedUser()

from app.main import app  # noqa: E402

uvicorn.run(app, host="127.0.0.1", port=int(os.environ["PORT"]))
