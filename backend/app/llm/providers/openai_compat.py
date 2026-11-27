"""Adapter for any OpenAI-style /chat/completions API (Groq and others)."""
import base64

import httpx

from ..base import Lane, LLMRequest, LLMResult, ProviderError
from .common import post_json


class OpenAICompatProvider:
    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult:
        content = [{"type": "text", "text": req.prompt}]
        content += [{"type": "image_url",
                     "image_url": {"url": f"data:{i.mime};base64,{base64.b64encode(i.data).decode()}"}}
                    for i in req.images]
        body = {
            "model": lane.model,
            "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": content}],
            "temperature": req.temperature,
            "max_completion_tokens": req.max_output_tokens,
            "response_format": {"type": "json_object"},
            **lane.extra,
        }
        data = await post_json(client, f"{lane.base_url.rstrip('/')}/chat/completions",
                               {"Authorization": f"Bearer {key}"}, body)
        try:
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected reply: {str(data)[:160]}", retry_after=2.0) from e
        if not text:
            raise ProviderError("reply had no text", retry_after=2.0)
        return LLMResult(text, (data.get("usage") or {}).get("total_tokens"))
