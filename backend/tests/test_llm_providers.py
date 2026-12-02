"""OpenAI, Anthropic and OpenRouter requests, key rotation and the primary provider (fake transport, no network)."""
import asyncio
import json

import httpx
import pytest

from app.agent.actions import Action
from app.llm import ApiKey, Gateway, Image, LLMError, ProviderError, server_keys

GOOD = json.dumps({"action": "wait"})


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    async def sleep(self, seconds):
        self.t += seconds


def chat_reply():
    return httpx.Response(200, json={"choices": [{"message": {"content": GOOD}}],
                                     "usage": {"total_tokens": 77, "prompt_tokens": 60, "completion_tokens": 17}})


def claude_reply(text=GOOD, stop="end_turn", **usage):
    return httpx.Response(200, json={"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
                                     "stop_reason": stop, "usage": {"input_tokens": 100, "output_tokens": 20, **usage}})


def gemini_reply():
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": GOOD}]}}]})


def any_reply(request):
    if "generativelanguage" in request.url.host:
        return gemini_reply()
    return claude_reply() if "anthropic" in request.url.host else chat_reply()


def run(handler, keys: dict, *, primary=None, calls=1, role="decide", images=(), advance=0.0):
    """`calls` requests through the real llm.yaml. Returns (results, requests, shared gateway).

    `keys`: provider -> key strings, saved as a workspace would. `advance`: seconds between calls.
    """
    seen, clock = [], Clock()

    def transport(request):
        seen.append(request)
        return handler(request)

    async def go():
        base = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(transport)),
                                   sleep=clock.sleep, clock=clock)
        view = base.with_keys({f"{p.upper()}_API_KEY": [ApiKey(k, k) for k in found] for p, found in keys.items()},
                              primary)
        results = []
        try:
            for _ in range(calls):
                try:
                    results.append(await view.complete(role, Action, "sys", "prompt", images=list(images)))
                except LLMError as e:
                    results.append(e)
                clock.t += advance
            return results, base
        finally:
            await base.aclose()

    results, base = asyncio.run(go())
    return results, seen, base


def key_of(request) -> str:
    return (request.headers.get("x-goog-api-key") or request.headers.get("x-api-key")
            or request.headers["authorization"].removeprefix("Bearer "))


# --- request shapes ---

def test_anthropic_request_and_usage():
    handler = lambda r: claude_reply(cache_read_input_tokens=30, cache_creation_input_tokens=10)
    results, seen, _ = run(handler, {"anthropic": ["ant-key"]}, images=[Image(b"jpg")])
    (action, meta), request = results[0], seen[0]
    assert action.action == "wait" and meta.lane == "anthropic_opus" and meta.images == 1
    assert (meta.input_tokens, meta.cached_tokens, meta.tokens) == (140, 30, 160)
    assert str(request.url) == "https://api.anthropic.com/v1/messages" and request.headers["x-api-key"] == "ant-key"
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert request.headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    body = json.loads(request.content)
    assert body["model"] == "claude-opus-5-5" and body["system"] == "sys" and body["fallbacks"] == "default"
    assert not {"temperature", "thinking"} & set(body) and body["output_config"] == {"effort": "medium"}
    assert body["max_tokens"] == 2048 + 6000  # room to think before the reply
    assert [block["type"] for block in body["messages"][0]["content"]] == ["image", "text"]
    assert body["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


def test_anthropic_refusal_moves_to_the_next_model_without_the_beta_header_where_unused():
    def handler(r):
        model = json.loads(r.content)["model"]
        return claude_reply() if "haiku" in model else claude_reply("", stop="refusal")

    results, seen, _ = run(handler, {"anthropic": ["ant-key"]})
    assert results[0][1].lane == "anthropic_haiku" and len(seen) == 5  # two tries of Opus and of Sonnet first
    assert "anthropic-beta" in seen[0].headers and "anthropic-beta" not in seen[-1].headers


def test_openai_request_leaves_out_temperature_and_allows_for_reasoning():
    results, seen, _ = run(lambda r: chat_reply(), {"openai": ["sk-key"]}, images=[Image(b"jpg")])
    body = json.loads(seen[0].content)
    assert results[0][1].lane == "openai_sol" and str(seen[0].url) == "https://api.openai.com/v1/chat/completions"
    assert "temperature" not in body and body["reasoning_effort"] == "low"
    assert body["max_completion_tokens"] == 2048 + 6000 and body["response_format"] == {"type": "json_object"}


def test_openrouter_uses_max_tokens_and_reports_upstream_errors_sent_as_success():
    def handler(r):
        if "gemini" in json.loads(r.content)["model"]:
            return httpx.Response(200, json={"error": {"code": 502, "message": "upstream down"}})
        return chat_reply()

    results, seen, _ = run(handler, {"openrouter": ["or-key"]})
    body = json.loads(seen[1].content)
    assert results[0][1].lane == "openrouter_qwen" and seen[1].url.path == "/api/v1/chat/completions"
    assert "max_tokens" in body and "max_completion_tokens" not in body and body["reasoning"] == {"enabled": False}


@pytest.mark.parametrize("provider, status, message", [
    ("openrouter", 402, "Insufficient credits"),
    ("openai", 429, "insufficient_quota"),
    ("anthropic", 400, "Your credit balance is too low"),
    ("anthropic", 400, "You have reached your specified API usage limits"),
])
def test_a_key_without_credit_hands_over_to_the_next_key(provider, status, message):
    def handler(r):
        return httpx.Response(status, text=message) if key_of(r) == "empty-key" else any_reply(r)

    results, seen, base = run(handler, {provider: ["empty-key", "paid-key"]}, calls=2, advance=30)
    assert results[1][1].lane == results[0][1].lane
    assert [key_of(r) for r in seen] == ["empty-key", "paid-key", "paid-key"]  # the empty key rests
    assert base.key_state(ApiKey("empty-key"))["resting"][0]["seconds"] > 500


def test_an_ordinary_bad_request_is_not_treated_as_a_key_problem():
    handler = lambda r: httpx.Response(400, text="messages: field required")
    results, seen, _ = run(handler, {"anthropic": ["a-key", "b-key"]})
    assert isinstance(results[0], LLMError) and len(seen) == 3 * 2  # two tries per model, however many keys


# --- rotation ---

def test_free_keys_take_turns():
    results, seen, _ = run(any_reply, {"gemini": ["one", "two", "three"]}, calls=6, advance=30)
    assert [key_of(r) for r in seen] == ["one", "two", "three"] * 2
    assert {meta.lane for _, meta in results} == {"gemini_lite"}


def test_several_server_keys_in_one_variable_take_turns(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "s-one, s-two")
    monkeypatch.setenv("GEMINI_API_KEYS", "s-two\ns-three")  # a repeat counts once
    assert [(k.secret, k.label) for k in server_keys("GEMINI_API_KEY")] == [
        ("s-one", "server GEMINI_API_KEY #1"), ("s-two", "server GEMINI_API_KEY #2"),
        ("s-three", "server GEMINI_API_KEY #3")]
    _, seen, _ = run(any_reply, {}, calls=4, advance=30)
    assert [key_of(r) for r in seen] == ["s-one", "s-two", "s-three", "s-one"]


def test_saved_keys_are_used_before_the_server_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "server")
    _, seen, _ = run(any_reply, {"gemini": ["one", "two"]}, calls=4, advance=30)
    assert [key_of(r) for r in seen] == ["one", "two", "one", "two"]


# --- primary provider ---

EVERY = {p: [f"{p}-key"] for p in ("gemini", "groq", "openai", "anthropic", "openrouter")}


@pytest.mark.parametrize("provider, lane", [("gemini", "gemini_lite"), ("groq", "groq_qwen"), ("openai", "openai_sol"),
                                            ("anthropic", "anthropic_opus"), ("openrouter", "openrouter_gemini")])
def test_screenshots_go_to_the_primary_image_provider(provider, lane):
    results, _, _ = run(any_reply, EVERY, primary={"image": provider}, images=[Image(b"jpg")])
    assert results[0][1].lane == lane and results[0][1].images == 1


def test_text_requests_follow_their_own_choice():
    primary = {"image": "anthropic", "text": "openai"}
    with_shot, _, _ = run(any_reply, EVERY, primary=primary, images=[Image(b"jpg")])
    without, _, _ = run(any_reply, EVERY, primary=primary)
    merge, _, _ = run(any_reply, EVERY, primary=primary, role="write")
    assert [x[0][1].lane for x in (with_shot, without, merge)] == ["anthropic_opus", "openai_sol", "openai_sol"]


def test_without_a_text_choice_text_keeps_the_configured_order():
    results, _, _ = run(any_reply, EVERY, primary={"image": "anthropic"}, role="write")
    assert results[0][1].lane == "groq_gpt_oss_120b"


def test_a_failing_primary_falls_back_to_the_rest_of_the_chain():
    def handler(r):
        return httpx.Response(529) if "anthropic" in r.url.host else any_reply(r)

    results, seen, _ = run(handler, EVERY, primary={"image": "anthropic"}, images=[Image(b"jpg")])
    assert results[0][1].lane == "gemini_lite" and len(seen) == 4  # three Claude models, then the configured order


def test_a_text_only_model_never_moves_ahead_of_one_that_sees():
    base = Gateway.from_config()
    order = [l.name for l in base.with_keys({}, {"image": "groq"}).ordered("decide", True)]
    assert order[0] == "groq_qwen" and order[-2:] == ["groq_gpt_oss_120b", "groq_gpt_oss_20b"]
    assert sorted(order) == sorted(base.roles["decide"])  # nothing is lost
    text = [l.name for l in base.with_keys({}, {"text": "groq"}).ordered("decide", False)]
    assert text[:3] == ["groq_qwen", "groq_gpt_oss_120b", "groq_gpt_oss_20b"]
    assert not base.primary  # a workspace's choice never reaches the shared gateway


# --- checking a key ---

def check(provider: str, handler):
    seen = []

    def transport(request):
        seen.append(request)
        return handler(request)

    async def go():
        gw = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))
        try:
            return await gw.check_key(f"{provider.upper()}_API_KEY", ApiKey("the-key"))
        except ProviderError as e:
            return e
        finally:
            await gw.aclose()

    return asyncio.run(go()), seen


def test_openrouter_check_asks_about_the_key_because_its_model_list_is_public():
    def handler(r):
        return httpx.Response(401, text="no such key") if r.url.path.endswith("/key") else httpx.Response(200)

    error, seen = check("openrouter", handler)
    assert error.invalid_key and [r.url.path for r in seen] == ["/api/v1/key"]


@pytest.mark.parametrize("provider, url", [("openai", "https://api.openai.com/v1/models"),
                                           ("anthropic", "https://api.anthropic.com/v1/models?limit=1000")])
def test_check_lists_the_models_a_key_can_see(provider, url):
    found, seen = check(provider, lambda r: httpx.Response(200, json={"data": [{"id": "a-model"}]}))
    assert found == {"a-model"} and str(seen[0].url) == url and key_of(seen[0]) == "the-key"
