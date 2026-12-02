"""SEC-01 and SEC-03: a participant testing an external site can reach only public addresses, by any route, and
cannot wander off the tested site.

Loopback addresses stand in for the internet: 127.0.0.1 is "public", 127.0.0.3 is a second public site, and
127.0.0.2 is "private" (what the filter must never reach). Everything else is the real code: the egress proxy,
Chromium and the agent loop.
"""
import asyncio
import http.server
import ipaddress
import socket
import threading

import pytest
from playwright.async_api import async_playwright

from app import pipeline, security
from app.agent.agent import run_persona
from app.egress import EgressProxy

PUBLIC = {ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("127.0.0.3")}
PERSONA = {"id": "p", "browser": {"zoom": 1.0, "keyboard_only": False}, "limits": {"max_steps": 3, "max_same_action": 3}}


class Servers:
    """A private server that records every request it receives, a public site that points at it, a second site."""

    def __init__(self):
        self.private_hits: list[str] = []
        self.sockets_seen = 0
        self.private = self._serve("127.0.0.2", self._private())
        self.public = self._serve("127.0.0.1", self._public())
        self.other = self._serve("127.0.0.3", self._other())
        self.raw = self._raw_listener()

    def _serve(self, host, handler) -> int:
        server = http.server.ThreadingHTTPServer((host, 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_address[1]

    def _raw_listener(self) -> int:
        """Counts bare TCP connections to the private host (what a WebSocket handshake would be)."""
        listener = socket.socket()
        listener.bind(("127.0.0.2", 0))
        listener.listen()

        def accept():
            while True:
                try:
                    conn, _ = listener.accept()
                except OSError:
                    return
                self.sockets_seen += 1
                conn.close()

        threading.Thread(target=accept, daemon=True).start()
        return listener.getsockname()[1]

    def _private(self):
        servers = self

        class Private(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                servers.private_hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<body>PRIVATE-DATA-MARKER</body>")

        return Private

    def _public(self):
        servers = self

        class Public(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                private = f"http://127.0.0.2:{servers.private}"
                redirects = {"/go": "/redirected-document", "/img": "/redirected-subresource"}
                if self.path in redirects:
                    self.send_response(302)
                    self.send_header("Location", f"{private}{redirects[self.path]}")
                    self.end_headers()
                    return
                page = f"""<body><p>PUBLIC-PAGE</p><img src="/img">
<img src="{private}/direct-subresource">
<script>
fetch("{private}/fetch").catch(() => {{}});
try {{ new WebSocket("ws://127.0.0.2:{servers.raw}/socket"); }} catch (e) {{}}
</script>
<a href="http://127.0.0.3:{servers.other}/">Other site</a></body>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(page.encode())

        return Public

    def _other(self):
        class Other(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<body>OTHER-SITE</body>")

        return Other


@pytest.fixture(scope="module")
def servers():
    return Servers()


class Look:
    """Reads the first page, then reports a blocker."""

    def __init__(self):
        self.seen = ""

    async def decide(self, persona, journey, state, history, image=None):
        self.seen = state["text"]
        await asyncio.sleep(1.5)  # long enough for scripts and images to try their requests
        return {"action": "report_blocker", "reason": "done looking"}, {}


class ClickLink:
    async def decide(self, persona, journey, state, history, image=None):
        link = next(e["id"] for e in state["elements"] if e["name"] == "Other site")
        return {"action": "click", "target": link}, {}


def public_only(ip) -> bool:
    return ip in PUBLIC


def visit(servers, start: str, decider, *, allowed=None):
    """Run the participant through the egress proxy, as pipeline.py does for an external site."""
    async def noop(*a):
        pass

    async def main():
        proxy = await EgressProxy(public=public_only).start()
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(args=[*pipeline.BROWSER_ARGS, *pipeline.EGRESS_ARGS],
                                                  proxy={"server": proxy.url, "bypass": "<-loopback>"})
                journey = {"id": "j", "start_path": start, "success": {"url_contains": "never"}, "max_steps": 3}
                options = {"allowed_hosts": allowed} if allowed else {}
                try:
                    result = await run_persona(browser, PERSONA, journey, decider, f"http://127.0.0.1:{servers.public}",
                                               noop, noop, options=options)
                finally:
                    await browser.close()
        finally:
            await proxy.close()
        return result, proxy

    return asyncio.run(main())


def test_public_page_loads_and_private_requests_are_refused(servers):
    servers.private_hits.clear()
    servers.sockets_seen = 0
    look = Look()
    result, proxy = visit(servers, "page", look)
    assert "PUBLIC-PAGE" in look.seen, result
    assert servers.private_hits == [], "a subresource or fetch reached the private host"
    assert servers.sockets_seen == 0, "a WebSocket reached the private host"
    assert any("127.0.0.2" in b for b in proxy.blocked)


def test_redirect_from_the_start_page_to_a_private_host_is_refused(servers):
    servers.private_hits.clear()
    look = Look()
    result, proxy = visit(servers, "go", look)
    assert servers.private_hits == []
    assert "PRIVATE-DATA-MARKER" not in look.seen
    assert any("127.0.0.2" in b for b in proxy.blocked)


def test_redirected_subresource_is_refused(servers):
    servers.private_hits.clear()
    visit(servers, "page", Look())
    assert "/redirected-subresource" not in servers.private_hits


def test_https_tunnel_to_a_private_host_is_refused(servers):
    servers.private_hits.clear()

    async def main():
        proxy = await EgressProxy(public=public_only).start()
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(proxy={"server": proxy.url, "bypass": "<-loopback>"})
                page = await browser.new_page()
                try:
                    await page.goto(f"https://127.0.0.2:{servers.private}/", timeout=10_000)
                    return None
                except Exception as e:
                    return str(e)
                finally:
                    await browser.close()
        finally:
            await proxy.close()

    error = asyncio.run(main())
    assert error and "ERR_" in error
    assert servers.private_hits == []


def test_the_real_public_check_blocks_loopback_and_private_ranges():
    for ip in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1", "::1", "fd00::1", "::ffff:10.0.0.1"):
        assert not security.is_public_address(ipaddress.ip_address(ip)), ip
    assert security.is_public_address(ipaddress.ip_address("93.184.216.34"))


def test_leaving_the_tested_site_ends_the_session(servers):
    result, _ = visit(servers, "page", ClickLink(), allowed={"127.0.0.1"})
    assert result["outcome"] == "abandoned"
    assert "left the tested site" in result["reason"] and "127.0.0.3" in result["reason"]
    assert result["events"][-1]["left_site"] == "127.0.0.3"


def test_site_confinement_rules():
    allowed = security.site_hosts("https://www.shop.example.com/app", ["pay.example.net"])
    assert security.within_site("https://shop.example.com/x", allowed)
    assert security.within_site("https://www.shop.example.com/", allowed)
    assert security.within_site("https://eu.shop.example.com/", allowed)
    assert security.within_site("https://pay.example.net/checkout", allowed)
    assert security.within_site("about:blank", allowed)
    assert not security.within_site("https://evil-shop.example.com/", allowed)
    assert not security.within_site("https://example.com/", allowed)
