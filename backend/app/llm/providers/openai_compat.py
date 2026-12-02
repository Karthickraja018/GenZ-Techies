"""Adapter for any OpenAI-style /chat/completions API (OpenAI, Groq and others)."""
import base64

import httpx

from ..base import Lane, LLMRequest, LLMResult, ProviderError
from .common import get_json, post_json


class OpenAICompatProvider:
    max_tokens_field = "max_completion_tokens"

    @staticmethod
    def headers(key: str) -> dict:
        return {"Authorization": f"Bearer {key}"}

    async def list_models(self, client: httpx.AsyncClient, base_url: str, key: str) -> set[str]:
        data = await get_json(client, f"{base_url.rstrip('/')}/models", self.headers(key))
        return {m.get("id", "") for m in data.get("data", [])}

    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult:
        content = [{"type": "text", "text": req.prompt}]
        content += [{"type": "image_url",
                     "image_url": {"url": f"data:{i.mime};base64,{base64.b64encode(i.data).decode()}"}}
                    for i in req.images]
        body = {
            "model": lane.model,
            "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": content}],
            self.max_tokens_field: req.max_output_tokens + lane.reasoning_tokens,
            "response_format": {"type": "json_object"},
            **({"temperature": req.temperature} if lane.sampling else {}),
            **lane.extra,
        }
        data = await post_json(client, f"{lane.base_url.rstrip('/')}/chat/completions", self.headers(key), body,
                               lane.timeout)
        if "choices" not in data and isinstance(data.get("error"), dict):  # OpenRouter: an upstream failure in a 200
            error = data["error"]
            status = error.get("code") if isinstance(error.get("code"), int) else None
            raise ProviderError(f"provider error: {str(error.get('message'))[:160]}", status)  # rests like a 5xx
        try:
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected reply: {str(data)[:160]}", retry_after=2.0) from e
        if not text:
            raise ProviderError("reply had no text", retry_after=2.0)
        usage = data.get("usage") or {}
        return LLMResult(text, usage.get("total_tokens"), usage.get("prompt_tokens"), usage.get("completion_tokens"),
                         (usage.get("prompt_tokens_details") or {}).get("cached_tokens"))
