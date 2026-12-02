"""HTTP handling shared by the adapters."""
import re

import httpx

from ..base import ProviderError

DAILY_COOLDOWN_S = 3600.0
INVALID_KEY_COOLDOWN_S = 600.0
NO_CREDIT_COOLDOWN_S = 600.0  # credit can be added at any time, so ask again after a while
# how providers say "this account cannot pay", by the status they say it with (402 always means it)
OUT_OF_CREDIT = {
    400: re.compile(r"credit balance is too low|reached your specified .{0,20}usage limits", re.I),  # Anthropic
    429: re.compile(r"insufficient_quota|enforced_spend_limit_reached|credit balance is too low", re.I),
}


async def post_json(client: httpx.AsyncClient, url: str, headers: dict, body: dict,
                    timeout: float | None = None) -> dict:
    options = {} if timeout is None else {"timeout": timeout}
    return await _json(client, "POST", url, headers=headers, json=body, **options)


async def get_json(client: httpx.AsyncClient, url: str, headers: dict) -> dict:
    return await _json(client, "GET", url, headers=headers)


async def _json(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> dict:
    try:
        resp = await client.request(method, url, **kwargs)
    except httpx.HTTPError as e:  # DNS, connect, read timeout, protocol errors
        raise ProviderError(f"network error: {type(e).__name__}: {e}"[:200]) from e
    if resp.status_code != 200:
        invalid = resp.status_code == 401 or (  # Gemini answers 400 for a wrong key
            resp.status_code == 400 and bool(re.search(r"API_KEY_INVALID|API key (not valid|expired)", resp.text)))
        pattern = OUT_OF_CREDIT.get(resp.status_code)
        broke = resp.status_code == 402 or bool(pattern and pattern.search(resp.text))
        if invalid:
            wait = INVALID_KEY_COOLDOWN_S
        elif broke:
            wait = _retry_after(resp) or NO_CREDIT_COOLDOWN_S
        else:
            wait = _cooldown(resp)
        raise ProviderError(f"HTTP {resp.status_code}: {resp.text[:200]}", resp.status_code, wait, invalid, broke)
    try:
        return resp.json()
    except ValueError as e:
        raise ProviderError("provider returned non-JSON body") from e


def _retry_after(resp: httpx.Response) -> float | None:
    """The wait the provider asked for, in the header or (Gemini) in the body."""
    match = re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', resp.text)
    for value in (resp.headers.get("retry-after", ""), match.group(1) if match else ""):
        try:
            return max(1.0, float(value))
        except ValueError:
            continue
    return None


def _cooldown(resp: httpx.Response) -> float:
    status = resp.status_code
    if status == 429:
        if re.search(r"per ?day|\((RPD|TPD)\)", resp.text, re.I):  # daily quota: retrying soon is pointless
            return DAILY_COOLDOWN_S
        return _retry_after(resp) or 30.0
    if status in (403, 404):  # not allowed or unknown model: rest for a long time
        return 600.0
    if status >= 500:  # includes Anthropic's 529 "overloaded"
        return 15.0
    return 5.0
