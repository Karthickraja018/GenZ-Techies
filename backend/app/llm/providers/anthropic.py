"""Anthropic REST adapter (Messages API).

Current Claude models reject `temperature`, and they may think before answering: the thinking counts against
`max_tokens`, so each lane adds `reasoning_tokens` to the reply size. There is no JSON mode to switch on; the
prompts ask for JSON and the gateway validates the reply.
"""
import base64

import httpx

from ..base import Lane, LLMRequest, LLMResult, ProviderError
from .common import get_json, post_json

BASE_URL = "https://api.anthropic.com/v1"
API_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"  # needed when a lane sets `fallbacks`


class AnthropicProvider:
    @staticmethod
    def headers(key: str, body: dict | None = None) -> dict:
        headers = {"x-api-key": key, "anthropic-version": API_VERSION}
        if body and "fallbacks" in body:
            headers["anthropic-beta"] = FALLBACK_BETA
        return headers

    async def list_models(self, client: httpx.AsyncClient, base_url: str, key: str) -> set[str]:
        data = await get_json(client, f"{(base_url or BASE_URL).rstrip('/')}/models?limit=1000", self.headers(key))
        return {m.get("id", "") for m in data.get("data", [])}

    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult:
        content = [{"type": "image", "source": {"type": "base64", "media_type": i.mime,
                                                "data": base64.b64encode(i.data).decode()}} for i in req.images]
        content.append({"type": "text", "text": req.prompt})
        body = {
            "model": lane.model,
            "max_tokens": req.max_output_tokens + lane.reasoning_tokens,
            "system": req.system,
            "messages": [{"role": "user", "content": content}],
            **lane.extra,
        }
        data = await post_json(client, f"{(lane.base_url or BASE_URL).rstrip('/')}/messages",
                               self.headers(key, body), body, lane.timeout)
        if data.get("stop_reason") == "refusal":
            raise ProviderError("the model declined this request", retry_after=2.0)
        try:
            text = "".join(b["text"] for b in data["content"] if b.get("type") == "text").strip()
        except (KeyError, TypeError, AttributeError) as e:
            raise ProviderError(f"unexpected reply: {str(data)[:160]}", retry_after=2.0) from e
        if not text:
            raise ProviderError(f"reply had no text (stop reason: {data.get('stop_reason')})", retry_after=2.0)
        usage = data.get("usage") or {}
        cached = usage.get("cache_read_input_tokens") or 0
        # `input_tokens` leaves out what was read from or written to the prompt cache
        sent = (usage.get("input_tokens") or 0) + cached + (usage.get("cache_creation_input_tokens") or 0)
        output = usage.get("output_tokens") or 0
        return LLMResult(text, (sent + output) or None, sent or None, output or None, cached)
