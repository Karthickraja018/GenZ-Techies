"""Adapter registry. A new vendor with its own API shape is one module plus one line here."""
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider

ADAPTERS = {
    "gemini": GeminiProvider(),
    "openai_compat": OpenAICompatProvider(),  # Groq, OpenRouter, OpenAI, Ollama, ...
}
