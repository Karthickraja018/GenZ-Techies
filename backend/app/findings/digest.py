"""Session digest: the recorded evidence of one participant, compacted for the analysis prompt.

Only compaction, no judgement: nothing here decides what is a problem. Repeated identical steps become one row
that lists every step number (so the model can still cite any of them), requests with the same method, path and
answer become one line, and console messages are listed once with the steps they appeared at. Successful requests to
other sites (ads, analytics) are counted, not listed; failed ones are listed. Anything recorded while the first page
loaded (step 0) is shown as step 1, the first step the model can cite. An executed action that sent no request to the
site, did not change the address and changed nothing visible is marked `no_effect` (a recorded fact, not a verdict).

`compact=True` is a smaller digest for models with small limits: shorter texts, fewer requests and messages.
"""
import json
from urllib.parse import urlsplit

from ..behaviour.observations import page_of

STEP_KEYS = ("step", "action", "target_name", "value", "result", "reason", "friction_note", "screen_note", "clarity",
             "errors_visible", "new_errors", "empty_fields", "feedback_ms", "feedback_window_ms", "control_after",
             "focus", "target_size", "tab_presses", "keyboard", "mouse_only_control", "left_site", "a11y")
TEXT_LIMIT = 240
MAX_REQUESTS = 40
MAX_CONSOLE = 20
COMPACT = {"text": 90, "requests": 12, "console": 6}


def usable_events(result: dict) -> list[dict]:
    """Steps that show the application. Failures of our own decider are not evidence about it."""
    return [e for e in result.get("events", []) if e.get("action") != "invalid_decision"]


def host_of(result: dict) -> str:
    events = result.get("events") or []
    return urlsplit(events[0]["url"]).hostname or "" if events else ""


def _no_effect(e: dict, reached: set[int]) -> bool:
    """The action ran, but nothing happened: no request to the site, same address, nothing visible changed."""
    return (e.get("action") in ("click", "select") and e.get("result") == "ok" and bool(e.get("no_visible_change"))
            and e.get("url_after", e["url"]) == e["url"] and e["step"] not in reached)


def _row(e: dict, limit: int = TEXT_LIMIT, no_effect: bool = False) -> dict:
    row = {}
    for k in STEP_KEYS:
        value = e.get(k)
        if value in (None, "", []):
            continue
        row[k] = value[:limit] if isinstance(value, str) else value
    row["page"] = page_of(e["url"])
    if e.get("url_after"):
        row["page_after"] = page_of(e["url_after"])
    if e.get("no_visible_change"):
        row["no_visible_change"] = True
    if no_effect:
        row["no_effect"] = True
    return row


def _same(e: dict, no_effect: bool = False) -> tuple:
    return (no_effect, e.get("action"), e.get("target_name"), e.get("value"), e.get("result"), page_of(e["url"]),
            page_of(e.get("url_after") or e["url"]), bool(e.get("no_visible_change")), tuple(e.get("new_errors") or ()))


def step_rows(events: list[dict], compact: bool = False, network: list[dict] | None = None,
              host: str = "") -> list[str]:
    """One row per step (identical steps share one). `network` and `host` enable the no_effect mark."""
    reached = {n["step"] for n in network or () if n["type"] == "request"
               and (not host or urlsplit(n["url"]).hostname == host)}
    rows: list[tuple[tuple, dict]] = []
    for e in events:
        none = network is not None and _no_effect(e, reached)
        if rows and rows[-1][0] == _same(e, none):
            rows[-1][1].setdefault("repeated_at_steps", []).append(e["step"])
        else:
            rows.append((_same(e, none), _row(e, COMPACT["text"] if compact else TEXT_LIMIT, none)))
    return [json.dumps(row, separators=(",", ":"), ensure_ascii=False) for _, row in rows]


def _steps(numbers: list[int]) -> str:
    numbers = sorted({max(n, 1) for n in numbers})  # step 0: while the first page loaded
    return f"step {numbers[0]}" if len(numbers) == 1 else "steps " + ", ".join(map(str, numbers))


def request_lines(result: dict, compact: bool = False) -> list[str]:
    net = result.get("network", [])
    replies = {n["request_id"]: n for n in net if n["type"] in ("response", "request_failed")}
    own = host_of(result)
    groups: dict[tuple, dict] = {}
    elsewhere = 0
    for q in (n for n in net if n["type"] == "request"):
        reply = replies.get(q["id"], {})
        failed = reply.get("type") == "request_failed" or (reply.get("status") or 0) >= 400
        if own and not failed and urlsplit(q["url"]).hostname != own:
            elsewhere += 1  # ads, analytics, fonts: only their failures matter here
            continue
        if not (failed or q.get("resource_type") in ("xhr", "fetch") or q.get("method") != "GET"):
            continue  # pages, styles and images loading normally tell the model nothing
        if reply.get("status"):
            answer = f"HTTP {reply['status']}"
        else:
            answer = f"failed ({reply.get('failure_category')})" if reply else "no reply recorded"
        group = groups.setdefault((q.get("method"), urlsplit(q["url"]).path, answer), {"steps": [], "ms": []})
        group["steps"].append(q["step"])
        if reply.get("duration_ms") is not None:
            group["ms"].append(reply["duration_ms"])
    lines = []
    for (method, path, answer), g in groups.items():
        ms = g["ms"]
        took = "" if not ms else f" after {ms[0]} ms" if len(ms) == 1 else f" after {min(ms)}-{max(ms)} ms"
        times = f" ({len(g['steps'])} times)" if len(g["steps"]) > 1 else ""
        lines.append(f"{_steps(g['steps'])}: {method} {path} -> {answer}{took}{times}")
    lines = lines[:COMPACT["requests"] if compact else MAX_REQUESTS]
    if elsewhere:
        lines.append(f"({elsewhere} successful requests to other sites, such as ads and analytics, not listed)")
    return lines


def console_lines(result: dict, compact: bool = False) -> list[str]:
    seen: dict[tuple, list[int]] = {}
    for c in result.get("console", []):
        seen.setdefault((c["level"], c["text"][:120 if compact else 200]), []).append(c["step"])
    lines = [f"{_steps(steps)}: {level}: {text}" for (level, text), steps in seen.items()]
    return lines[:COMPACT["console"] if compact else MAX_CONSOLE]
