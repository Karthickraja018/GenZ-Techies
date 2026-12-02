"""Adapter registry. A new vendor with its own API shape is one module plus one line here."""
from .anthropic import AnthropicProvider
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider
from .openrouter import OpenRouterProvider

ADAPTERS = {
    "gemini": GeminiProvider(),
    "anthropic": AnthropicProvider(),
    "openai_compat": OpenAICompatProvider(),  # OpenAI, Groq, Ollama, ...
    "openrouter": OpenRouterProvider(),
}
