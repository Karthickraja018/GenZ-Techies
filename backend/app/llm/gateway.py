"""The only way the application talks to an LLM.

gateway.complete(role, ...) walks the role's lane chain: pace, call, validate, and fall back.
Each role (task) may have a profile in llm.yaml `tasks`: how many images it may send and whether it needs a model
that can see them. A request is fitted to each model before it is sent: images are dropped one by one until the
estimate fits the model's per-minute token budget, and a model it cannot fit is skipped instead of answering 413.
Estimates are calibrated per model from the usage each reply reports. Every call is written to the current run's
token ledger (ledger.py), if there is one.
A provider may have several API keys. Each key has its own limits per model. Keys that are free take turns, and
a key that is rate limited or rejected rests while the others carry on.
A workspace may name a primary provider for requests with screenshots and another for text-only requests: that
provider's models are tried first, and the rest of the role's chain stays behind them as the fallback.
"""
import asyncio
import copy
import itertools
import json
import logging
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, TypeVar

import httpx
import yaml
from pydantic import BaseModel

from . import ledger as ledgers
from .base import ApiKey, Lane, LLMError, LLMRequest, ProviderError
from .limiter import LaneLimiter
from .providers import ADAPTERS

log = logging.getLogger("llm")
T = TypeVar("T", bound=BaseModel)
CONFIG_PATH = Path(__file__).parent.parent.parent / "llm.yaml"


def server_keys(key_env: str) -> list[ApiKey]:
    """The server's keys for one provider: `<NAME>_API_KEY` and `<NAME>_API_KEYS`, each of which may hold several,
    separated by commas, spaces or new lines."""
    values = f"{os.environ.get(key_env, '')} {os.environ.get(f'{key_env}S', '')}"
    found = list(dict.fromkeys(v for v in re.split(r"[\s,;]+", values) if v))
    return [ApiKey(v, f"server {key_env}" + (f" #{n}" if len(found) > 1 else ""), server=True)
            for n, v in enumerate(found, 1)]


@dataclass
class Meta:
    lane: str
    model: str
    tokens: int | None
    ms: int
    input_tokens: int | None = None
    cached_tokens: int | None = None
    images: int = 0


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
                 adapters=None, sleep=asyncio.sleep, clock=time.monotonic, tasks: dict[str, dict] | None = None):
        unknown = {n for chain in roles.values() for n in chain} - set(lanes)
        if unknown:
            raise ValueError(f"llm config: roles name unknown lanes {sorted(unknown)}")
        self.lanes, self.roles = lanes, roles
        self.tasks = tasks or {}  # role -> {max_images, needs_vision: prefer|require}
        self.ratio: dict[str, float] = {}  # lane -> real prompt tokens per estimated token (calibration)
        self.max_wait, self.deadline = max_wait, deadline
        self.adapters = adapters or ADAPTERS
        self.sleep, self.clock = sleep, clock
        self.client = client or httpx.AsyncClient(timeout=60)
        self.headroom = headroom
        self.limiters: dict[tuple[str, str], LaneLimiter] = {}  # (lane, key id)
        self.health: dict[str, dict] = {}  # key id -> usage since this process started
        self.stored: dict[str, list[ApiKey]] = {}  # key_env -> keys added in the app
        self.primary: dict[str, str] = {}  # "image" / "text" -> provider tried first
        self.use_server_keys = True  # False: only the keys added in the app (a workspace the operator has not allowed)
        self.turns: dict[str, int] = {}  # key id -> when it was last chosen, so free keys take turns
        self._turn = itertools.count(1)
        self._lock = asyncio.Lock()

    @classmethod
    def from_config(cls, path: Path = CONFIG_PATH, **kwargs) -> "Gateway":
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        lanes = {name: Lane(name=name, **spec) for name, spec in cfg["lanes"].items()}
        for lane in lanes.values():  # e.g. LLM_MODEL_GEMINI_LITE overrides the model without editing the file
            lane.model = os.environ.get(f"LLM_MODEL_{lane.name.upper()}") or lane.model
        return cls(lanes, cfg["roles"], tasks=cfg.get("tasks"), **{**cfg.get("settings", {}), **kwargs})

    def with_keys(self, stored: dict[str, list[ApiKey]], primary: dict[str, str] | None = None,
                  server: bool = True) -> "Gateway":
        """A view of this gateway that also uses these keys and this choice of primary providers.
        `server`: whether the server's own environment keys may be used too.
        Limits, usage, turns and the HTTP client are shared."""
        view = copy.copy(self)
        view.stored = stored
        view.primary = dict(primary or {})
        view.use_server_keys = server
        return view

    def keys_for(self, lane: Lane) -> list[ApiKey]:
        """Keys added in the app, then the server's environment keys."""
        unique: dict[str, ApiKey] = {}
        for key in [*self.stored.get(lane.key_env, []), *(server_keys(lane.key_env) if self.use_server_keys else [])]:
            unique.setdefault(key.id, key)
        return list(unique.values())

    def sends_images(self, role: str) -> bool:
        """Whether this task normally attaches screenshots (its profile allows images)."""
        return bool(self.tasks.get(role, {}).get("max_images"))

    def ordered(self, role: str, images: bool) -> list[Lane]:
        """The role's lanes in the order they are tried, with or without a key.

        The primary provider for this kind of request goes first. For a request with screenshots only its models
        that can see them move up, so a text-only model never gets ahead of one that can.
        """
        lanes = [self.lanes[n] for n in self.roles.get(role, [])]
        first = self.primary.get("image" if images else "text")
        if not first:
            return lanes
        return sorted(lanes, key=lambda l: not (l.provider == first and (l.vision or not images)))

    def available(self, role: str, images: bool | None = None) -> list[Lane]:
        """Lanes for this role that have an API key configured, in the order they are tried.

        `images`: whether the request carries screenshots; by default, whether the task normally does.
        """
        if images is None:
            images = self.sends_images(role)
        return [l for l in self.ordered(role, images) if self.keys_for(l)]

    def key_state(self, key: ApiKey) -> dict:
        """Usage of one key since the server started, and the models it is resting on right now."""
        now = self.clock()
        resting = [{"model": self.lanes[lane].model, "seconds": int(limiter.cooldown_until - now) + 1}
                   for (lane, key_id), limiter in self.limiters.items()
                   if key_id == key.id and limiter.cooldown_until > now]
        empty = {"requests": 0, "last_used": None, "last_error": None, "invalid": False}
        return {**empty, **self.health.get(key.id, {}), "resting": resting}

    async def check_key(self, key_env: str, key: ApiKey) -> set[str]:
        """Ask the provider which models the key can see (no generation quota). Raises ProviderError."""
        lane = next(l for l in self.lanes.values() if l.key_env == key_env)
        try:
            models = await self.adapters[lane.adapter].list_models(self.client, lane.base_url, key.secret)
        except ProviderError as e:
            message = str(e).replace(key.secret, "***")
            self.health.setdefault(key.id, {}).update(last_error=message, invalid=e.invalid_key)
            raise ProviderError(message, e.status, e.retry_after, e.invalid_key) from None
        if self.health.get(key.id, {}).get("invalid"):  # accepted again: stop resting it
            for (_, key_id), limiter in self.limiters.items():
                if key_id == key.id:
                    limiter.cooldown_until = 0.0
        self.health.setdefault(key.id, {}).update(last_error=None, invalid=False)
        return models

    async def aclose(self):
        await self.client.aclose()

    async def complete(self, role: str, schema: type[T], system: str, prompt: str, *, images=(),
                       check: Callable[[T], None] | None = None, temperature: float = 0.3,
                       max_output_tokens: int = 2048, avoid=()) -> tuple[T, Meta]:
        """Return a validated `schema` instance. `check` may raise ValueError to reject a reply.

        `avoid`: lane names to try last (e.g. to get a second opinion from another model).
        """
        images = list(images)
        lanes = self.available(role, bool(images))
        if not lanes:
            raise LLMError(f"no API key configured for role '{role}' "
                           f"(set one of: {', '.join(sorted({self.lanes[n].key_env for n in self.roles.get(role, [])}))})")
        lanes = [l for l in lanes if l.name not in avoid] + [l for l in lanes if l.name in avoid]
        req = LLMRequest(system, prompt, images, temperature, max_output_tokens)
        started = self.clock()
        errors: list[str] = []
        sized: dict[str, LLMRequest] = {}
        for lane in lanes:
            fitted = self._fit(lane, req, role)
            if isinstance(fitted, str):
                errors.append(f"{lane.name}: {fitted}")
            else:
                sized[lane.name] = fitted
        if not sized:
            raise LLMError("; ".join(errors)[-600:])
        targets = [(lane, key) for lane in lanes if lane.name in sized for key in self.keys_for(lane)]
        ledger = ledgers.current()
        # per call: at most two tries of a model with one key
        model_failures: Counter = Counter()  # would happen with any key: server errors, unusable replies
        key_failures: Counter = Counter()  # (lane, key id): rate limits and refusals
        feedback: dict[str, str] = {}

        while True:
            usable = [(l, k) for l, k in targets if model_failures[l.name] + key_failures[l.name, k.id] < 2]
            if not usable:
                break
            lane, key, entry, wait = await self._acquire(usable, sized)
            if entry is None:
                if self.clock() - started + wait > self.deadline:
                    last = self.health.get(key.id, {}).get("last_error")
                    if last and not errors:  # say why everything is resting
                        errors.append(f"{lane.name} [{key.label}]: {last}")
                    errors.append(f"next free slot is {wait:.0f}s away")
                    break
                await self.sleep(wait)
                continue
            request = sized[lane.name]
            if lane.name in feedback:
                request = replace(request, prompt=f"{request.prompt}\n\nYour previous reply was rejected: "
                                                  f"{feedback[lane.name]}\nReply with one corrected JSON object only.")
            used = self.health.setdefault(key.id, {})
            used.update(requests=used.get("requests", 0) + 1, last_used=time.time())
            t0 = self.clock()
            try:
                result = await self.adapters[lane.adapter].complete(self.client, lane, key.secret, request)
            except ProviderError as e:
                message = str(e).replace(key.secret, "***")
                used.update(last_error=message, invalid=e.invalid_key)
                if e.invalid_key:  # rest this key on every model of the provider
                    for l, k in targets:
                        if k.id == key.id and l.key_env == lane.key_env:
                            key_failures[l.name, k.id] = 2
                            self._limiter(l, k).cool(e.retry_after)
                elif e.key_specific:  # rest this key on this model; another key can take over at once
                    key_failures[lane.name, key.id] += 1
                    self._limiter(lane, key).cool(e.retry_after)
                else:  # the model or the network: rest the model, whichever key is used
                    model_failures[lane.name] += 1
                    for l, k in targets:
                        if l.name == lane.name:
                            self._limiter(l, k).cool(e.retry_after)
                errors.append(f"{lane.name} [{key.label}]: {message}")
                log.warning("%s [%s] failed: %s", lane.name, key.label, message)
                if ledger:
                    ledger.add(role, lane.name, lane.model, error=f"HTTP {e.status}" if e.status else "network",
                               ms=int((self.clock() - t0) * 1000))
                continue
            used.update(last_error=None, invalid=False)
            if result.total_tokens:
                entry[1] = result.total_tokens  # replace the estimate with real usage
            self._calibrate(lane, request, result)
            if ledger:
                ledger.add(role, lane.name, lane.model, tokens=result.total_tokens, input=result.input_tokens,
                           output=result.output_tokens, cached=result.cached_tokens, images=len(request.images),
                           ms=int((self.clock() - t0) * 1000))
            try:
                parsed = schema.model_validate(parse_json(result.text))
                if check:
                    check(parsed)
            except ValueError as e:  # covers JSON and pydantic errors
                model_failures[lane.name] += 1  # one repair attempt, then move on
                feedback[lane.name] = str(e)[:300]
                errors.append(f"{lane.name}: invalid reply: {str(e)[:120]}")
                log.warning("%s invalid reply: %s", lane.name, str(e)[:200])
                continue
            return parsed, Meta(lane.name, lane.model, result.total_tokens, int((self.clock() - t0) * 1000),
                                result.input_tokens, result.cached_tokens, len(request.images))

        raise LLMError("; ".join(errors)[-600:] or "no lane available")

    def _limiter(self, lane: Lane, key: ApiKey) -> LaneLimiter:
        slot = (lane.name, key.id)
        if slot not in self.limiters:
            self.limiters[slot] = LaneLimiter(lane.rpm, lane.tpm, self.headroom, self.clock)
        return self.limiters[slot]

    async def _acquire(self, targets: list[tuple[Lane, ApiKey]], sized: dict[str, LLMRequest]):
        """First model (in preference order) with a key free within max_wait; otherwise the soonest one.

        Within a model the key that is free soonest is used. Among keys free at the same moment, keys saved in the
        app come before the server's, and the one used longest ago comes first, so the keys take turns.
        """
        async with self._lock:
            best: dict[str, tuple[tuple, Lane, ApiKey, float]] = {}  # lane -> (rank, lane, key, wait)
            for lane, key in targets:
                wait = self._limiter(lane, key).wait_time(self._estimate(lane, sized[lane.name]))
                rank = (wait, key.server, self.turns.get(key.id, 0))
                if lane.name not in best or rank < best[lane.name][0]:
                    best[lane.name] = (rank, lane, key, wait)
            ready = next((x for x in best.values() if x[3] <= self.max_wait), None)
            _, lane, key, wait = ready or min(best.values(), key=lambda x: x[3])
            if wait > 0.001:
                return lane, key, None, wait
            self.turns[key.id] = next(self._turn)
            return lane, key, self._limiter(lane, key).reserve(self._estimate(lane, sized[lane.name])), 0.0

    def capacity(self, lane: Lane) -> int:
        """The largest request (estimated tokens) this model takes: its per-minute budget or its input limit."""
        budget = int(lane.tpm * self.headroom)
        return min(budget, lane.max_input_tokens) if lane.max_input_tokens else budget

    def _fit(self, lane: Lane, req: LLMRequest, role: str = "") -> LLMRequest | str:
        """The request this model can take, or why it cannot. Images go first, most important first kept."""
        profile = self.tasks.get(role) or {}
        limit = min(lane.max_images, profile.get("max_images", lane.max_images))
        images = req.images[:limit] if lane.vision else []
        fitted = replace(req, images=images)
        while fitted.images and self._estimate(lane, fitted) > self.capacity(lane):
            fitted = replace(fitted, images=fitted.images[:-1])
        if profile.get("needs_vision") == "require" and req.images and not fitted.images:
            return "this task needs a model that can see the screenshot"
        if self._estimate(lane, fitted) > self.capacity(lane):
            return (f"request too large for this model (about {self._estimate(lane, fitted)} tokens, "
                    f"limit {self.capacity(lane)})")
        return fitted

    def _raw(self, req: LLMRequest) -> int:
        return (len(req.system) + len(req.prompt)) // 4

    def _estimate(self, lane: Lane, req: LLMRequest) -> int:
        text = int(self._raw(req) * self.ratio.get(lane.name, 1.0))
        reply = min(req.max_output_tokens, 400)  # typical reply size
        return text + len(req.images) * lane.image_tokens + reply

    def _calibrate(self, lane: Lane, req: LLMRequest, result) -> None:
        """Learn how many real prompt tokens one estimated token is, for this model (moving average)."""
        if not result.input_tokens or not self._raw(req):
            return
        text = result.input_tokens - len(req.images) * lane.image_tokens
        if text <= 0:
            return
        seen = max(0.5, min(3.0, text / self._raw(req)))
        self.ratio[lane.name] = round(0.7 * self.ratio.get(lane.name, 1.0) + 0.3 * seen, 3)
