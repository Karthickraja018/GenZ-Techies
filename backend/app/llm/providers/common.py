"""HTTP handling shared by the adapters."""
import re

import httpx

from ..base import ProviderError

DAILY_COOLDOWN_S = 3600.0


async def post_json(client: httpx.AsyncClient, url: str, headers: dict, body: dict) -> dict:
    try:
        resp = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:  # DNS, connect, read timeout, protocol errors
        raise ProviderError(f"network error: {type(e).__name__}: {e}"[:200]) from e
    if resp.status_code != 200:
        raise ProviderError(f"HTTP {resp.status_code}: {resp.text[:200]}", resp.status_code, _cooldown(resp))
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
    if status in (401, 403, 404):  # bad key or unknown model: rest the lane for a long time
        return 600.0
    if status >= 500:
        return 15.0
    return 5.0
