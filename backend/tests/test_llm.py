"""Gateway and adapters against a fake HTTP transport (no keys or network needed)."""
import asyncio
import json

import httpx
import pytest
import yaml

from app.agent.actions import Action, InvalidAction, validate
from app.llm import ApiKey, Gateway, Image, LLMError
from app.llm.gateway import CONFIG_PATH
from app.llm.limiter import LaneLimiter

STATE = {"elements": [{"id": 1}]}
CONFIG = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
# the models of 'decide' that can be tried when only the Gemini and Groq keys are set
CHAIN = sum(CONFIG["lanes"][n]["key_env"] in ("GEMINI_API_KEY", "GROQ_API_KEY") for n in CONFIG["roles"]["decide"])
GOOD = {"action": "click", "target": 1}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    async def sleep(self, seconds):
        self.t += seconds


def gemini_reply(text):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}],
                                     "usageMetadata": {"totalTokenCount": 123}})


def groq_reply(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {"total_tokens": 77}})


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("GROQ_API_KEY", "q-key")


def run(handler, **kwargs):
    """One 'decide' call through the real llm.yaml. Returns (result or exception, requests, clock)."""
    seen, clock = [], Clock()

    def transport(request):
        seen.append(request)
        return handler(request, len(seen))

    async def go():
        gw = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(transport)),
                                 sleep=clock.sleep, clock=clock)
        try:
            return await gw.complete("decide", Action, "sys", "prompt", **kwargs)
        finally:
            await gw.aclose()

    try:
        return asyncio.run(go()), seen, clock
    except LLMError as e:
        return e, seen, clock


def is_gemini(request):
    return "generativelanguage" in request.url.host


def test_gemini_request_shape_with_image():
    (action, meta), seen, _ = run(lambda r, n: gemini_reply(json.dumps(GOOD)), images=[Image(b"jpg")])
    assert action.target == 1 and meta.lane == "gemini_lite" and meta.tokens == 123
    assert seen[0].headers["x-goog-api-key"] == "g-key" and "g-key" not in str(seen[0].url)
    body = json.loads(seen[0].content)
    assert body["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_rate_limit_falls_back_to_groq():
    def handler(r, n):
        return httpx.Response(429, headers={"retry-after": "40"}) if is_gemini(r) else groq_reply(json.dumps(GOOD))

    (_, meta), seen, _ = run(handler, images=[Image(b"jpg")])
    assert meta.lane == "groq_qwen" and len(seen) == 2
    body = json.loads(seen[1].content)
    assert seen[1].url.path == "/openai/v1/chat/completions"
    assert body["reasoning_effort"] == "none" and body["response_format"] == {"type": "json_object"}
    assert body["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("offline"), httpx.ReadTimeout("slow"),
    httpx.Response(500), httpx.Response(200, json={"candidates": []}), httpx.Response(200, text="<html>"),
])
def test_transport_and_shape_failures_fall_back(failure):
    def handler(r, n):
        if not is_gemini(r):
            return groq_reply(json.dumps(GOOD))
        if isinstance(failure, Exception):
            raise failure
        return failure

    (_, meta), _, _ = run(handler)
    assert meta.lane == "groq_qwen"


def test_invalid_reply_gets_one_repair_attempt_on_same_lane():
    def handler(r, n):
        return gemini_reply('{"action": "dance"}' if n == 1 else "```json\n" + json.dumps(GOOD) + "\n```")

    (_, meta), seen, _ = run(handler)
    assert meta.lane == "gemini_lite" and len(seen) == 2
    assert "previous reply was rejected" in json.loads(seen[1].content)["contents"][0]["parts"][0]["text"]


def test_page_check_rejects_unknown_target():
    def check(a):
        if a.target != 1:
            raise InvalidAction("target not on page")

    def handler(r, n):
        reply = json.dumps({"action": "click", "target": 9 if is_gemini(r) else 1})
        return gemini_reply(reply) if is_gemini(r) else groq_reply(reply)

    (action, meta), seen, _ = run(handler, check=check)
    assert meta.lane == "groq_qwen" and action.target == 1 and len(seen) == 3


def test_all_lanes_failing_raises_instead_of_looping():
    error, seen, _ = run(lambda r, n: httpx.Response(500))
    assert isinstance(error, LLMError) and len(seen) == 2 * CHAIN  # two tries per lane


def test_daily_quota_gives_up_without_waiting_an_hour():
    error, seen, clock = run(lambda r, n: httpx.Response(429, text="limit: requests per day"))
    assert isinstance(error, LLMError) and len(seen) == CHAIN and clock.t - 1000 < 130


def test_no_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY")
    error, seen, _ = run(lambda r, n: gemini_reply("{}"))
    assert "GEMINI_API_KEY" in str(error) and not seen


def test_limiter_spaces_requests_and_respects_token_budget():
    clock = Clock()
    lim = LaneLimiter(rpm=30, tpm=8000, headroom=0.8, clock=clock)
    assert lim.wait_time(3000) == 0
    lim.reserve(3000)
    assert lim.wait_time(3000) == pytest.approx(2.5)  # 60 / (30 * 0.8)
    clock.t += 2.5
    lim.reserve(3000)
    clock.t += 2.5
    assert lim.wait_time(3000) == pytest.approx(55)  # 6400-token budget: wait for the first to expire


def test_action_coercion():
    a = validate({"action": "click", "target": "1", "clarity": "2", "confidence": "high", "reason": None}, STATE)
    assert (a["target"], a["clarity"], a["confidence"], a["reason"]) == (1, 2, 0.5, "")
    for bad in ({"action": "type", "target": 1, "value": None}, {"action": ["click"]}, [],
                {"action": "navigate", "value": "https://evil.example"}):
        with pytest.raises(InvalidAction):
            validate(bad, STATE)


# --- several keys per provider ---

def rotate(handler, keys=("first-key", "second-key"), calls=1):
    """`calls` 'decide' calls with extra Gemini keys. Returns (results, requests, shared gateway)."""
    seen, clock = [], Clock()

    def transport(request):
        seen.append(request)
        return handler(request, len(seen))

    async def go():
        base = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(transport)),
                                   sleep=clock.sleep, clock=clock)
        view = base.with_keys({"GEMINI_API_KEY": [ApiKey(k, k.split("-")[0]) for k in keys]})
        results = []
        try:
            for _ in range(calls):
                try:
                    results.append(await view.complete("decide", Action, "sys", "prompt"))
                except LLMError as e:
                    results.append(e)
            return results, base
        finally:
            await base.aclose()

    results, base = asyncio.run(go())
    return results, seen, base


def used(requests):
    return [r.headers.get("x-goog-api-key") or "groq" for r in requests]


@pytest.fixture
def no_server_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY")


@pytest.mark.parametrize("status", [429, 403])
def test_limited_key_rotates_to_the_next_on_the_same_model(no_server_keys, status):
    def handler(r, n):
        if r.headers["x-goog-api-key"] == "first-key":
            return httpx.Response(status, headers={"retry-after": "40"})
        return gemini_reply(json.dumps(GOOD))

    results, seen, base = rotate(handler, calls=2)
    assert [meta.lane for _, meta in results] == ["gemini_lite", "gemini_lite"]
    assert used(seen) == ["first-key", "second-key", "second-key"]  # the resting key is not asked again
    assert not base.keys_for(base.lanes["gemini_lite"])  # a workspace's keys never reach the shared gateway


@pytest.mark.parametrize("rejection", [httpx.Response(401), httpx.Response(400, text='"reason": "API_KEY_INVALID"')])
def test_rejected_key_is_rested_on_every_model(no_server_keys, rejection):
    def handler(r, n):
        if r.headers["x-goog-api-key"] == "first-key":
            return rejection
        return httpx.Response(429) if "3.5-flash-lite" in r.url.path else gemini_reply(json.dumps(GOOD))

    results, seen, base = rotate(handler)
    assert results[0][1].lane == "gemini_lite_31"
    assert used(seen) == ["first-key", "second-key", "second-key"]
    state = base.key_state(ApiKey("first-key"))
    assert state["invalid"] and len(state["resting"]) == 2  # both Gemini models


def test_server_error_moves_to_the_next_model_not_the_next_key(no_server_keys, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "q-key")

    def handler(r, n):
        return httpx.Response(500) if is_gemini(r) else groq_reply(json.dumps(GOOD))

    results, seen, _ = rotate(handler)
    assert results[0][1].lane == "groq_qwen" and used(seen) == ["first-key", "groq"]


def test_server_key_is_the_last_resort_and_errors_hide_secrets(no_server_keys, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "server-key")

    results, seen, _ = rotate(lambda r, n: httpx.Response(429, text=f"per day: {r.headers['x-goog-api-key']}"))
    assert used(seen) == ["first-key", "second-key", "server-key"] * 2  # 3 keys on each of 2 Gemini models
    for secret in ("first-key", "second-key", "server-key"):
        assert secret not in str(results[0]) and secret not in caplog.text
