"""Gemini REST adapter (generateContent)."""
import base64

import httpx

from ..base import Lane, LLMRequest, LLMResult, ProviderError
from .common import get_json, post_json

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider:
    async def list_models(self, client: httpx.AsyncClient, base_url: str, key: str) -> set[str]:
        data = await get_json(client, f"{base_url or BASE_URL}/models?pageSize=1000", {"x-goog-api-key": key})
        return {m.get("name", "").removeprefix("models/") for m in data.get("models", [])}

    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult:
        parts = [{"text": req.prompt}]
        parts += [{"inlineData": {"mimeType": i.mime, "data": base64.b64encode(i.data).decode()}} for i in req.images]
        body = {
            "systemInstruction": {"parts": [{"text": req.system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": req.temperature,
                "maxOutputTokens": req.max_output_tokens,
                **lane.extra,
            },
        }
        url = f"{lane.base_url or BASE_URL}/models/{lane.model}:generateContent"
        data = await post_json(client, url, {"x-goog-api-key": key}, body, lane.timeout)
        try:
            out = data["candidates"][0]["content"]["parts"]
            text = "".join(p["text"] for p in out if "text" in p and not p.get("thought")).strip()
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"empty or blocked reply: {str(data)[:160]}", retry_after=2.0) from e
        if not text:
            raise ProviderError("reply had no text", retry_after=2.0)
        usage = data.get("usageMetadata", {})
        return LLMResult(text, usage.get("totalTokenCount"), usage.get("promptTokenCount"),
                         usage.get("candidatesTokenCount"), usage.get("cachedContentTokenCount"))
