"""Provider-neutral types. Adapters translate these to and from one vendor's HTTP API."""
from dataclasses import dataclass, field
from typing import Protocol

import httpx


@dataclass(frozen=True)
class Image:
    data: bytes
    mime: str = "image/jpeg"


@dataclass
class LLMRequest:
    system: str
    prompt: str
    images: list[Image] = field(default_factory=list)
    temperature: float = 0.3
    max_output_tokens: int = 2048


@dataclass
class LLMResult:
    text: str
    total_tokens: int | None = None


@dataclass
class Lane:
    """One provider + model with its own limits. Loaded from llm.yaml."""
    name: str
    adapter: str
    model: str
    key_env: str
    base_url: str = ""
    vision: bool = False
    max_images: int = 3
    image_tokens: int = 2048  # estimate used for pacing before the real usage is known
    rpm: int = 10
    tpm: int = 100_000
    extra: dict = field(default_factory=dict)  # merged into the request body


class ProviderError(Exception):
    """An HTTP or transport failure. `retry_after` is how long the lane should rest, in seconds."""

    def __init__(self, message: str, status: int | None = None, retry_after: float = 15.0):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class LLMError(RuntimeError):
    """No lane could produce a valid reply."""


class Provider(Protocol):
    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult: ...
