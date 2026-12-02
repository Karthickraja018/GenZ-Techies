"""One safe way to start Chromium, shared by runs, site scans and success checks.

For an external site every connection goes through the egress proxy (egress.py), which refuses non-public addresses,
and WebRTC may not open a direct UDP route around it. Only a local demo may switch the proxy off, with
ALLOW_PRIVATE_TARGETS. Callers still pass `HostGuard.allows` as a request guard on their pages.
"""
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator

from playwright.async_api import Browser, async_playwright

from . import security
from .egress import EgressProxy

BROWSER_ARGS = ["--disable-dev-shm-usage", "--disable-gpu"]  # small containers
# Never let the browser open a direct UDP route around the egress proxy (WebRTC).
EGRESS_ARGS = ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
               "--webrtc-ip-handling-policy=disable_non_proxied_udp"]


@dataclass
class Session:
    browser: Browser
    egress: EgressProxy | None

    @property
    def blocked(self) -> list[str]:
        return list(self.egress.blocked) if self.egress else []


@asynccontextmanager
async def open_browser(external: bool) -> AsyncIterator[Session]:
    egress = await EgressProxy().start() if external and not security.private_targets_allowed() else None
    try:
        async with async_playwright() as p:
            launch: dict = {"args": BROWSER_ARGS}
            if egress:
                launch = {"args": [*BROWSER_ARGS, *EGRESS_ARGS],
                          "proxy": {"server": egress.url, "bypass": "<-loopback>"}}  # loopback goes through it too
            browser = await p.chromium.launch(**launch)
            try:
                yield Session(browser, egress)
            finally:
                await browser.close()
    finally:
        if egress:
            await egress.close()
