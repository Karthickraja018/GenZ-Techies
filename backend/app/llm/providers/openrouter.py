"""OpenRouter: the OpenAI request shape, with two differences."""
import httpx

from .common import get_json
from .openai_compat import OpenAICompatProvider


class OpenRouterProvider(OpenAICompatProvider):
    max_tokens_field = "max_tokens"  # the name every OpenRouter model accepts

    async def list_models(self, client: httpx.AsyncClient, base_url: str, key: str) -> set[str]:
        # the model list is public, so it would accept any key: ask about the key itself first
        await get_json(client, f"{base_url.rstrip('/')}/key", self.headers(key))
        return await super().list_models(client, base_url, key)
