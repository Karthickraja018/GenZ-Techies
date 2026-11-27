"""The only way the application talks to an LLM.

gateway.complete(role, ...) walks the role's lane chain: pace, call, validate, and fall back.
"""
import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, TypeVar

import httpx
import yaml
from pydantic import BaseModel

from .base import Lane, LLMError, LLMRequest, ProviderError
from .limiter import LaneLimiter
from .providers import ADAPTERS

log = logging.getLogger("llm")
T = TypeVar("T", bound=BaseModel)
CONFIG_PATH = Path(__file__).parent.parent.parent / "llm.yaml"


@dataclass
class Meta:
    lane: str
    model: str
    tokens: int | None
    ms: int


def parse_json(text: str) -> dict:
    """First JSON object in the reply, tolerating reasoning blocks, code fences and trailing text."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    return obj


class Gateway:
    def __init__(self, lanes: dict[str, Lane], roles: dict[str, list[str]], *, headroom: float = 0.8,
                 max_wait: float = 10.0, deadline: float = 120.0, client: httpx.AsyncClient | None = None,
                 adapters=None, sleep=asyncio.sleep, clock=time.monotonic):
        unknown = {n for chain in roles.values() for n in chain} - set(lanes)
        if unknown:
            raise ValueError(f"llm config: roles name unknown lanes {sorted(unknown)}")
        self.lanes, self.roles = lanes, roles
        self.max_wait, self.deadline = max_wait, deadline
        self.adapters = adapters or ADAPTERS
        self.sleep, self.clock = sleep, clock
        self.client = client or httpx.AsyncClient(timeout=60)
        self.limiters = {n: LaneLimiter(l.rpm, l.tpm, headroom, clock) for n, l in lanes.items()}
        self._lock = asyncio.Lock()

    @classmethod
    def from_config(cls, path: Path = CONFIG_PATH, **kwargs) -> "Gateway":
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        lanes = {name: Lane(name=name, **spec) for name, spec in cfg["lanes"].items()}
        for lane in lanes.values():  # e.g. LLM_MODEL_GEMINI_LITE overrides the model without editing the file
            lane.model = os.environ.get(f"LLM_MODEL_{lane.name.upper()}") or lane.model
        return cls(lanes, cfg["roles"], **{**cfg.get("settings", {}), **kwargs})

    def available(self, role: str) -> list[Lane]:
        """Lanes for this role that have an API key configured."""
        return [self.lanes[n] for n in self.roles.get(role, []) if os.environ.get(self.lanes[n].key_env)]

    async def aclose(self):
        await self.client.aclose()

    async def complete(self, role: str, schema: type[T], system: str, prompt: str, *, images=(),
                       check: Callable[[T], None] | None = None, temperature: float = 0.3,
                       max_output_tokens: int = 2048) -> tuple[T, Meta]:
        """Return a validated `schema` instance. `check` may raise ValueError to reject a reply."""
        lanes = self.available(role)
        if not lanes:
            raise LLMError(f"no API key configured for role '{role}' "
                           f"(set one of: {', '.join(sorted({self.lanes[n].key_env for n in self.roles.get(role, [])}))})")
        req = LLMRequest(system, prompt, list(images), temperature, max_output_tokens)
        started = self.clock()
        errors: list[str] = []
        failures = {lane.name: 0 for lane in lanes}
        feedback: dict[str, str] = {}

        while True:
            usable = [l for l in lanes if failures[l.name] < 2]  # per call: at most two tries on a lane
            if not usable:
                break
            lane, entry, wait = await self._acquire(usable, req)
            if entry is None:
                if self.clock() - started + wait > self.deadline:
                    errors.append(f"next free slot is {wait:.0f}s away")
                    break
                await self.sleep(wait)
                continue
            sized = self._fit(lane, req)
            if lane.name in feedback:
                sized = replace(sized, prompt=f"{sized.prompt}\n\nYour previous reply was rejected: "
                                              f"{feedback[lane.name]}\nReply with one corrected JSON object only.")
            t0 = self.clock()
            try:
                result = await self.adapters[lane.adapter].complete(
                    self.client, lane, os.environ[lane.key_env], sized)
            except ProviderError as e:
                failures[lane.name] += 1
                self.limiters[lane.name].cool(e.retry_after)
                errors.append(f"{lane.name}: {e}")
                log.warning("%s failed: %s", lane.name, e)
                continue
            if result.total_tokens:
                entry[1] = result.total_tokens  # replace the estimate with real usage
            try:
                parsed = schema.model_validate(parse_json(result.text))
                if check:
                    check(parsed)
            except ValueError as e:  # covers JSON and pydantic errors
                failures[lane.name] += 1  # one repair attempt, then move on
                feedback[lane.name] = str(e)[:300]
                errors.append(f"{lane.name}: invalid reply: {str(e)[:120]}")
                log.warning("%s invalid reply: %s", lane.name, str(e)[:200])
                continue
            return parsed, Meta(lane.name, lane.model, result.total_tokens, int((self.clock() - t0) * 1000))

        raise LLMError("; ".join(errors)[-600:] or "no lane available")

    async def _acquire(self, lanes: list[Lane], req: LLMRequest):
        """First lane (in preference order) free within max_wait; otherwise the soonest one."""
        async with self._lock:
            waits = [(lane, self.limiters[lane.name].wait_time(self._estimate(lane, req))) for lane in lanes]
            ready = next(((l, w) for l, w in waits if w <= self.max_wait), None)
            lane, wait = ready or min(waits, key=lambda x: x[1])
            if wait > 0.001:
                return lane, None, wait
            return lane, self.limiters[lane.name].reserve(self._estimate(lane, req)), 0.0

    @staticmethod
    def _fit(lane: Lane, req: LLMRequest) -> LLMRequest:
        return replace(req, images=req.images[:lane.max_images] if lane.vision else [])

    def _estimate(self, lane: Lane, req: LLMRequest) -> int:
        images = len(self._fit(lane, req).images) * lane.image_tokens
        return (len(req.system) + len(req.prompt)) // 4 + images + 400  # 400: typical reply size
