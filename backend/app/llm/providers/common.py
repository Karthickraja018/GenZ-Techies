"""HTTP handling shared by the adapters."""
import re

import httpx

from ..base import ProviderError

DAILY_COOLDOWN_S = 3600.0
INVALID_KEY_COOLDOWN_S = 600.0


async def post_json(client: httpx.AsyncClient, url: str, headers: dict, body: dict) -> dict:
    return await _json(client, "POST", url, headers=headers, json=body)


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
        raise ProviderError(f"HTTP {resp.status_code}: {resp.text[:200]}", resp.status_code,
                            INVALID_KEY_COOLDOWN_S if invalid else _cooldown(resp), invalid)
    try:
        return resp.json()
    except ValueError as e:
        raise ProviderError("provider returned non-JSON body") from e


def _cooldown(resp: httpx.Response) -> float:
    status, text = resp.status_code, resp.text
    if status == 429:
        if re.search(r"per ?day|\((RPD|TPD)\)", text, re.I):  # daily quota: retrying soon is pointless
            return DAILY_COOLDOWN_S
        header = resp.headers.get("retry-after", "")
        match = re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', text)  # Gemini puts the delay in the body
        for value in (header, match.group(1) if match else ""):
            try:
                return max(1.0, float(value))
            except ValueError:
                continue
        return 30.0
    if status in (403, 404):  # not allowed or unknown model: rest for a long time
        return 600.0
    if status >= 500:
        return 15.0
    return 5.0
