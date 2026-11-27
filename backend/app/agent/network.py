"""Browser instrumentation: requests, responses, failures, console errors and navigations.

Uses Playwright events, never the DevTools UI. Stored data is redacted: no headers, cookies or bodies;
sensitive query values are replaced. A failure inside a listener is counted and never stops the agent.

Correlation: each request gets the step whose action (or feedback window) was active when it started,
with `correlation` = "action" (started during the action or its feedback window) or "between_steps"
(started while the persona was deciding; attributed to the previous step with lower confidence).
"""
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CAPTURED_TYPES = {"document", "xhr", "fetch"}  # images, styles, fonts and scripts are counted, not stored
SENSITIVE = re.compile(r"pass|pwd|secret|token|auth|session|sid|key|card|cvv|cvc|iban|ssn|email|phone|code", re.I)
LOOKS_PRIVATE = re.compile(r"@|\d{8,}")
MAX_EVENTS = 400
MAX_CONSOLE = 80


def sanitize_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return parts.scheme + ":"
    query = [(k, "[redacted]" if SENSITIVE.search(k) or LOOKS_PRIVATE.search(v) else v[:40])
             for k, v in parse_qsl(parts.query, keep_blank_values=True)]
    host = parts.hostname or ""
    netloc = f"{host}:{parts.port}" if parts.port else host
    return urlunsplit((parts.scheme, netloc, parts.path[:300], urlencode(query), ""))


def _ms() -> int:
    return int(time.time() * 1000)


class Recorder:
    def __init__(self, persona_id: str):
        self.persona = persona_id
        self.events: list[dict] = []
        self.console: list[dict] = []
        self.ignored = 0
        self.errors = 0
        self.step = 0
        self.in_action = False
        self._ids: dict[int, dict] = {}
        self._n = 0

    # --- the agent tells the recorder what it is doing ---
    def begin(self, step: int):
        self.step, self.in_action = step, True

    def end(self):
        self.in_action = False

    def attach(self, page):
        page.on("request", self._guard(self._request))
        page.on("response", self._guard(self._response))
        page.on("requestfailed", self._guard(self._failed))
        page.on("requestfinished", self._guard(self._finished))
        page.on("console", self._guard(self._console))
        page.on("pageerror", self._guard(self._pageerror))
        page.on("framenavigated", self._guard(self._navigated))

    def _guard(self, handler):
        def safe(arg):
            try:
                handler(arg)
            except Exception:  # telemetry must never break a run (NET-18)
                self.errors += 1
        return safe

    def _add(self, event: dict) -> dict | None:
        if len(self.events) >= MAX_EVENTS:
            self.ignored += 1
            return None
        self._n += 1
        event = {"id": f"{self.persona}-n{self._n}", "t": _ms(), "step": self.step, **event}
        self.events.append(event)
        return event

    def _request(self, request):
        if request.resource_type not in CAPTURED_TYPES:
            self.ignored += 1
            return
        event = self._add({"type": "request", "method": request.method, "url": sanitize_url(request.url),
                           "resource_type": request.resource_type, "is_navigation": request.is_navigation_request(),
                           "correlation": "action" if self.in_action else "between_steps"})
        if event:
            self._ids[id(request)] = event

    def _response(self, response):
        start = self._ids.get(id(response.request))
        if start:
            self._add({"type": "response", "request_id": start["id"], "method": start["method"], "url": start["url"],
                       "status": response.status, "duration_ms": _ms() - start["t"], "step": start["step"]})

    def _finished(self, request):
        start = self._ids.pop(id(request), None)
        if start:
            start["finished_ms"] = _ms() - start["t"]

    def _failed(self, request):
        start = self._ids.pop(id(request), None)
        if not start:
            return
        text = (request.failure or "")[:120]
        category = "aborted" if "ABORTED" in text.upper() else "transport"
        self._add({"type": "request_failed", "request_id": start["id"], "method": start["method"], "url": start["url"],
                   "failure_category": category, "error": text, "duration_ms": _ms() - start["t"],
                   "step": start["step"]})

    def _console(self, message):
        if message.type in ("error", "warning") and len(self.console) < MAX_CONSOLE:
            self.console.append({"t": _ms(), "step": self.step, "level": message.type, "text": message.text[:300]})

    def _pageerror(self, error):
        if len(self.console) < MAX_CONSOLE:
            self.console.append({"t": _ms(), "step": self.step, "level": "pageerror", "text": str(error)[:300]})

    def _navigated(self, frame):
        if frame.parent_frame is None:
            self._add({"type": "navigation", "url": sanitize_url(frame.url)})

    def result(self) -> dict:
        return {"network": self.events, "console": self.console,
                "capture": {"stored": len(self.events), "ignored": self.ignored, "listener_errors": self.errors,
                            "captured_types": sorted(CAPTURED_TYPES)}}
