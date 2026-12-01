"""Provider-neutral types. Adapters translate these to and from one vendor's HTTP API."""
import hashlib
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
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None  # input tokens the provider served from its prompt cache


@dataclass(frozen=True)
class ApiKey:
    secret: str = field(repr=False)  # never printed or logged
    label: str = ""

    @property
    def id(self) -> str:
        """Fingerprint: the same key added twice shares one limit."""
        return hashlib.sha256(self.secret.encode()).hexdigest()[:12]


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
    max_input_tokens: int = 0  # largest prompt the model accepts in one request; 0: limited by tpm only
    rpm: int = 10
    tpm: int = 100_000
    extra: dict = field(default_factory=dict)  # merged into the request body


class ProviderError(Exception):
    """An HTTP or transport failure. `retry_after` is how long to rest, in seconds.

    `invalid_key`: the provider does not accept the key at all, whatever the model.
    """

    def __init__(self, message: str, status: int | None = None, retry_after: float = 15.0, invalid_key: bool = False):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.invalid_key = invalid_key

    @property
    def key_specific(self) -> bool:
        """Another key might succeed: this one is rate limited or not allowed to use the model."""
        return self.status in (403, 429)


class LLMError(RuntimeError):
    """No lane could produce a valid reply."""


class Provider(Protocol):
    async def complete(self, client: httpx.AsyncClient, lane: Lane, key: str, req: LLMRequest) -> LLMResult: ...

    async def list_models(self, client: httpx.AsyncClient, base_url: str, key: str) -> set[str]:
        """Model ids this key can see. Costs no generation quota."""
