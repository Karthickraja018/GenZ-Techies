"""Findings engine.

1. Deterministic detectors turn recorded evidence (events + axe results) into candidate findings.
2. Candidates are merged across personas (same issue, same place).
3. The LLM (optional) only WRITES the explanation / fix / business impact. Severity is rule-based.
4. Each finding gets a priority score: 0.4*S + 0.3*I + 0.2*F + 0.1*C (weights are configurable starting values).
"""
import json
import logging
import re
from collections import defaultdict
from urllib.parse import urlparse

from pydantic import BaseModel

log = logging.getLogger("findings")

WEIGHTS = {"S": 0.4, "I": 0.3, "F": 0.2, "C": 0.1}
SEVERITY_SCORE = {"critical": 100, "high": 75, "medium": 50, "low": 25}
AXE_IMPACT = {"critical": "critical", "serious": "high", "moderate": "medium", "minor": "low"}
MIN_TARGET_PX = 24  # WCAG 2.2 SC 2.5.8 minimum target size
FIELD_WORDS = re.compile(r"name|e-?mail|password|address|city|zip|postal|card|expir|phone|field|required|must|at least|characters|symbol", re.I)

# Template text used when the LLM is unavailable, and as a fallback per finding.
TEMPLATES = {
    "dead_end": ("The action failed, so the persona could not move forward.",
                 "Make the control reachable and functional; show a clear message if an action is not possible."),
    "no_feedback": ("The click produced no visible change, so the persona cannot tell whether it worked.",
                    "Confirm the result (message, updated count, state change) immediately after the action."),
    "unclear_error": ("The error message does not say which field is wrong or how to fix it.",
                      "Show inline messages next to the failing field, highlight it, and state the expected format."),
    "too_many_steps": ("The journey needs more pages than a simple task should.",
                       "Merge steps, remove the review-only page, and keep the primary action reachable in fewer screens."),
    "repeated_info": ("The persona is asked for information it already gave.",
                      "Reuse earlier answers (e.g. 'billing same as shipping') and only ask for what is new."),
    "abandonment": ("The persona gave up before reaching the goal.",
                    "Remove the blocking step or confusing wording shown in the linked evidence."),
    "small_target": (f"The control is smaller than {MIN_TARGET_PX}px, which is hard to hit for low-vision or motor-impaired users.",
                     f"Make interactive targets at least {MIN_TARGET_PX}x{MIN_TARGET_PX}px, ideally 44px, with padding."),
    "focus_invisible": ("A keyboard user cannot see which control has focus.",
                        "Add a clear focus indicator (outline of 2px or more with sufficient contrast)."),
    "llm_friction": ("The persona found this element confusing.", "Rewrite the label or message in plain, specific language."),
    "axe": ("An automated accessibility check failed.", "Follow the linked guidance for this rule."),
    "repeated_submit": ("The control gave no sign that the first submission was in progress, so it was submitted again.",
                        "Frontend: disable the control and show accessible progress (aria-busy, a status message) "
                        "as soon as it is pressed. Backend: accept an idempotency key and refuse duplicate writes."),
    "delayed_feedback": ("The request was sent but nothing visible changed within the feedback window.",
                         "Show immediate progress feedback, then a clear success or error state when the reply arrives."),
    "request_failed": ("A request made by the page failed, so the persona may not get what it asked for.",
                       "Fix the failing endpoint and show the user a clear, actionable error when a request fails."),
    "page_error": ("The page raised a JavaScript error while the persona used it.",
                   "Fix the script error; check the browser console evidence for the failing line."),
    "keyboard_unreachable": ("A mouse user can activate this control but the Tab key never reaches it.",
                             "Use a real <button> or <a href>, or add tabindex=0 plus Enter/Space handling."),
    "zoom_overflow": ("At this zoom the page is wider than the window, so content needs horizontal scrolling.",
                      "Use flexible widths (max-width, wrapping, relative units) so content reflows at 200% zoom."),
    "error_not_linked": ("An error appeared but no field is marked invalid or linked to it, so screen readers do not "
                         "announce which field is wrong.",
                         "Set aria-invalid on the field and point aria-describedby at the error text."),
}

RATIONALE = {
    "dead_end": "high: the action failed and the persona could not continue",
    "no_feedback": "medium: the task can continue, but users cannot tell whether the action worked",
    "unclear_error": "high: users cannot fix the problem without knowing which field is wrong",
    "too_many_steps": "high: more pages than the journey's stated limit raise drop-off risk",
    "repeated_info": "high: re-entering data is a known drop-off cause in checkout",
    "abandonment": "high: the persona did not finish the journey",
    "small_target": "medium: below the WCAG 2.2 minimum target size",
    "focus_invisible": "high: keyboard users lose track of where they are",
    "llm_friction": "medium: judgement of the simulated persona, not a measurement",
    "repeated_submit": "high, critical if the demo backend confirms duplicate records",
    "delayed_feedback": "medium: users wait without knowing that anything is happening",
    "request_failed": "high for server and transport errors, medium for other HTTP errors",
    "page_error": "low: an error in the console is not always visible to users",
    "keyboard_unreachable": "high: keyboard-only users cannot use the control at all",
    "zoom_overflow": "medium: horizontal scrolling at 200% zoom fails WCAG 1.4.10 reflow",
    "error_not_linked": "medium: assistive technology users are not told which field failed",
}
NON_GET = {"POST", "PUT", "PATCH", "DELETE"}
QUOTED = re.compile(r"'([^']{1,80})'")


def element_of(finding: dict) -> str:
    """The control a finding is about, when its title names one ('...')."""
    match = QUOTED.search(finding.get("title", ""))
    return match.group(1) if match else ""


def finding_key(finding: dict) -> str:
    """Stable across runs and versions: rule, page and element. Used for known issues and rejections."""
    return f"{finding['rule']}|{finding['page']}|{element_of(finding).lower()}"


class Cand:
    """A candidate finding before merging."""

    def __init__(self, rule, key, title, category, severity, source, detail, persona, journey, page, shot, step):
        self.rule, self.key, self.title, self.category = rule, key, title, category
        self.severity, self.source, self.detail = severity, source, detail
        self.personas = {persona}
        self.journey, self.page = journey, page
        self.evidence = [{"persona": persona, "screenshot": shot, "step": step, "url": page}]
        self.extra = {}


def _path(url):
    path = re.sub(r"^/?(shop/)?v\d+/?", "", urlparse(url).path)  # drop the /shop/vN/ or /vN/ serving prefix
    return path.lstrip("/") or "/"


def _control(name: str | None) -> str:
    """How a finding title names a control; icon-only buttons have no name."""
    return f"'{name}'" if name else "an unnamed control"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _shot(persona, name):
    return f"{persona}/{name}" if name else None


def detect(results: list[dict], journeys: dict) -> list[Cand]:
    cands = []
    for r in results:
        p, j = r["persona"], r["journey"]
        events = [e for e in r["events"] if e["action"] != "invalid_decision"]  # our failures are not UX problems
        pages = []
        for ev in events:
            url = ev["url"]
            if ev["action"] == "arrived":
                continue
            if url not in pages:
                pages.append(url)
            page, tname = _path(url), ev.get("target_name")
            shot, step = _shot(p, ev.get("screenshot")), ev["step"]
            after = _shot(p, ev.get("screenshot_after")) or shot  # the screen the action produced

            if str(ev.get("result", "")).startswith("failed"):
                cands.append(Cand("dead_end", (tname, page), _sentence(f"{_control(tname)} does not work on {page}"), "friction", "high",
                                  "rule", ev["result"], p, j, page, after, step))
            if ev.get("no_visible_change") and ev["result"] == "ok":
                cands.append(Cand("no_feedback", (tname, page), f"Clicking {_control(tname)} on {page} gives no visible feedback",
                                  "friction", "medium", "rule", "URL and page text unchanged after click", p, j, page, shot, step))
            for msg in ev.get("new_errors", []):
                if not FIELD_WORDS.search(msg):
                    empty = ev.get("empty_fields") or []
                    fields = f"; empty fields at the time: {', '.join(empty)}" if empty else ""
                    cands.append(Cand("unclear_error", (msg, page), f"Unclear error on {page}: \"{msg}\"", "friction", "high",
                                      "rule", f"Error shown: \"{msg}\" (no field named){fields}", p, j, page, after, step))
            size = ev.get("target_size")
            if size and min(size) < MIN_TARGET_PX and ev["action"] in ("click", "type"):
                cands.append(Cand("small_target", (tname, page), _sentence(f"{_control(tname)} is a very small click target on {page}"),
                                  "accessibility", "medium", "rule", f"Rendered size {size[0]}x{size[1]}px (min {MIN_TARGET_PX})",
                                  p, j, page, shot, step))
            foc = ev.get("focus")
            if foc is not None and not foc["visible"]:
                cands.append(Cand("focus_invisible", (tname, page), f"No visible keyboard focus on {_control(tname)} ({page})",
                                  "accessibility", "high", "rule", "Focused element has no outline or shadow", p, j, page, shot, step))
            if ev.get("friction_note") and (ev.get("clarity") or 5) <= 3:
                # no target (e.g. giving up): the remark is about the page, not a control
                about = _control(tname) if ev.get("target") is not None or tname else "step"
                cands.append(Cand("llm_friction", (tname, page), f"Confusing {about} on {page}", "friction", "medium",
                                  "llm", ev["friction_note"], p, j, page, shot, step))

        cands += _network(r, p, j)
        for url, audit in r.get("keyboard", {}).items():  # real Tab-key walk (A11Y-04, A11Y-05)
            page = _path(url)
            first = next((e for e in events if e["url"] == url), None)
            shot, step = (_shot(p, first["screenshot"]), first["step"]) if first else (None, 0)
            for el in audit.get("unreachable", []):
                name = el["name"] or el["tag"]
                c = Cand("keyboard_unreachable", (name, page), f"'{name}' cannot be reached with the Tab key on {page}",
                         "accessibility", "high", "rule",
                         f"{audit['tab_stops']} Tab stops reached; this {el['how']} <{el['tag']}> was never focused",
                         p, j, page, shot, step)
                c.extra = {"examples": [el["html"]]}
                cands.append(c)
            for el in audit.get("focus_invisible", []):
                name = el["name"] or el["tag"]
                cands.append(Cand("focus_invisible", (name, page), f"No visible keyboard focus on '{name}' ({page})",
                                  "accessibility", "high", "rule", "Reached with Tab; no outline or shadow while focused",
                                  p, j, page, shot, step))
        for url, fit in r.get("reflow", {}).items():
            if fit["overflow_px"] > 0 and fit["zoom"] > 1:
                page = _path(url)
                first = next((e for e in events if e["url"] == url), None)
                cands.append(Cand("zoom_overflow", (page,), f"Horizontal scrolling at {round(fit['zoom'] * 100)}% zoom on {page}",
                                  "accessibility", "medium", "rule",
                                  f"Content is {fit['overflow_px']}px wider than a {fit['viewport']['width']}px window",
                                  p, j, page, _shot(p, first["screenshot"]) if first else None, first["step"] if first else 0))
        for ev in events:
            link = ev.get("error_link")
            if link and link["inputs"] and not link["flagged"] and not link["described"]:
                page = _path(ev["url"])
                cands.append(Cand("error_not_linked", (page,), f"Error message on {page} is not linked to any field",
                                  "accessibility", "medium", "rule",
                                  f"{link['inputs']} fields; none has aria-invalid or an aria-describedby pointing at the error",
                                  p, j, page, _shot(p, ev.get("screenshot_after")), ev["step"]))

        # journey-level detectors
        last = events[-1] if events else {}
        last_shot = _shot(p, last.get("screenshot_after") or last.get("screenshot"))
        last_step = events[-1]["step"] if events else 0
        limit = journeys[j].get("expected_max_pages")
        if limit and len(pages) > limit:
            c = Cand("too_many_steps", (j,), f"'{journeys[j]['name']}' takes {len(pages)} pages (expected {limit} or fewer)",
                     "friction", "high", "rule", f"Pages visited: {', '.join(_path(u) for u in pages)}", p, j,
                     _path(pages[-1]), last_shot, last_step)
            cands.append(c)
        # repeated information requests
        seen = defaultdict(set)
        for ev in events:
            if ev.get("action") == "type" and ev.get("target_name"):
                norm = re.sub(r"\b(billing|shipping|card|\(.*?\))\b|\(.*?\)", "", ev["target_name"], flags=re.I).strip().lower()
                if norm:
                    seen[norm].add(_path(ev["url"]))
        repeated = sorted(k for k, v in seen.items() if len(v) > 1 and k not in ("name",))
        if repeated:
            cands.append(Cand("repeated_info", (j,), f"Checkout asks again for: {', '.join(repeated)}", "friction", "high", "rule",
                              f"Fields requested on more than one page: {', '.join(repeated)}", p, j, "checkout", last_shot, last_step))
        if r["outcome"] in ("abandoned", "blocked"):
            cands.append(Cand("abandonment", (j,), f"{(r.get('name') or p).replace(chr(39), '')} did not finish '{journeys[j]['name']}'", "journey", "high", "rule",
                              f"Outcome: {r['outcome']} - {r['reason']}", p, j, _path(events[-1]["url"]) if events else "-", last_shot, last_step))

        # accessibility (axe)
        for url, violations in r.get("a11y", {}).items():
            page = _path(url)
            first = next((e for e in events if e["url"] == url), None)
            shot = _shot(p, first["screenshot"]) if first else last_shot
            for v in violations:
                if v["id"] == "scan-error":
                    continue
                c = Cand("axe:" + v["id"], (v["id"], page), f"{v['help']} ({page})", "accessibility",
                         AXE_IMPACT.get(v["impact"], "medium"), "axe", v["description"], p, j, page, shot, first["step"] if first else 0)
                c.extra = {"help_url": v["helpUrl"], "node_count": v["node_count"], "impact": v["impact"],
                           "examples": [n["html"] for n in v["nodes"][:3]], "fix_hint": v["nodes"][0]["summary"] if v["nodes"] else ""}
                cands.append(c)
    return cands


def _network(r: dict, p: str, j: str) -> list[Cand]:
    """Findings from the click -> request -> response -> visible change sequence (M14)."""
    out, net = [], r.get("network", [])
    steps = {e["step"]: e for e in r["events"] if "t_start" in e}
    requests = {n["id"]: n for n in net if n["type"] == "request"}
    replies = {n["request_id"]: n for n in net if n["type"] in ("response", "request_failed")}

    # repeated equivalent submissions from repeated clicks on one control (NET-05, NET-06, NET-12)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for req in requests.values():
        click = steps.get(req["step"])
        if req["method"] in NON_GET and click and click["action"] == "click" and req["correlation"] == "action":
            groups[(req["method"], urlparse(req["url"]).path, click.get("target_name"), _path(click["url"]))].append(req)
    for (method, path, target, page), reqs in groups.items():
        clicks = sorted({q["step"] for q in reqs})
        if len(reqs) < 2 or len(clicks) < 2:
            continue
        first = steps[clicks[0]]
        timeline = []
        for q in sorted(reqs, key=lambda q: q["t"]):
            reply = replies.get(q["id"], {})
            timeline.append({"step": q["step"], "request_id": q["id"], "method": q["method"], "url": q["url"],
                             "sent_after_first_click_ms": q["t"] - first["t_start"],
                             "status": reply.get("status"), "failure": reply.get("failure_category"),
                             "duration_ms": reply.get("duration_ms")})
        truth = (r.get("ground_truth") or {}).get("orders")
        confirmed = truth is not None and truth >= 2
        if confirmed:
            verdict = f"confirmed: the demo backend recorded {truth} orders for this session"
        elif truth is None:
            verdict = "suspected: browser evidence only; the server's records were not checked"
        else:
            verdict = f"not duplicated: the backend recorded {truth} order(s)"
        controls = [steps[s].get("control_after") for s in clicks]
        present = [c for c in controls if c]  # a control that is gone was replaced by the next page
        stayed = bool(present) and all(not c["disabled"] and not c["busy"] for c in present)
        waited = first.get("feedback_ms")
        seen = f"none within {first.get('feedback_window_ms')} ms" if waited is None else f"after {waited} ms"
        c = Cand("repeated_submit", (target, page), _sentence(f"{_control(target)} was clicked {len(clicks)} times and sent {len(reqs)} "
                 f"{method} {path} requests on {page}"), "friction", "critical" if confirmed else "high", "rule",
                 f"Duplicate side effect {verdict}. Control "
                 f"{'stayed enabled with no busy state' if stayed else 'changed state'}; first visible change {seen}.",
                 p, j, page, _shot(p, first.get("screenshot_after")), first["step"])
        c.extra = {"timeline": timeline, "clicks": clicks, "request_ids": [q["id"] for q in reqs],
                   "duplicate": "confirmed" if confirmed else "suspected" if truth is None else "not_duplicated",
                   "ground_truth": r.get("ground_truth"), "control_after": controls}
        for s in clicks[1:]:
            c.evidence.append({"persona": p, "screenshot": _shot(p, steps[s].get("screenshot_after")), "step": s,
                               "url": page})
        out.append(c)

    # a request went out on click, but the page showed nothing within the window (NET-07, NET-08, NET-11)
    for step, click in steps.items():
        if click["action"] != "click" or click.get("feedback_ms") is not None or click["result"] != "ok":
            continue
        sent = [q for q in requests.values() if q["step"] == step and q["correlation"] == "action"
                and q["resource_type"] in ("xhr", "fetch")]
        if not sent:
            continue
        reply = replies.get(sent[0]["id"], {})
        if reply.get("status"):
            answer = f"answered {reply['status']} after {reply['duration_ms']} ms"
        elif reply:
            answer = f"failed ({reply.get('failure_category')})"
        else:
            answer = "no reply recorded"
        page, name = _path(click["url"]), click.get("target_name")
        c = Cand("delayed_feedback", (name, page), f"No visible feedback within {click['feedback_window_ms']} ms "
                 f"after {_control(name)} on {page}", "friction", "medium", "rule",
                 f"{sent[0]['method']} {urlparse(sent[0]['url']).path} {answer}; the page did not change during the window",
                 p, j, page, _shot(p, click.get("screenshot_after")), step)
        c.extra = {"request_ids": [q["id"] for q in sent]}
        out.append(c)

    # failed requests: transport failures and HTTP errors, never aborts caused by navigation (NET-09)
    for reply in replies.values():
        req = requests.get(reply["request_id"])
        if not req:
            continue
        bad_status = reply["type"] == "response" and reply["status"] >= 400
        transport = reply["type"] == "request_failed" and reply["failure_category"] == "transport"
        if not (bad_status or transport):
            continue
        path, step = urlparse(req["url"]).path, req["step"]
        click = steps.get(step) or next((e for e in r["events"] if e["step"] == step), {})
        page = _path(click.get("url", req["url"]))
        what = f"HTTP {reply['status']}" if bad_status else f"transport failure ({reply['error'][:60]})"
        server = transport or reply.get("status", 0) >= 500
        c = Cand("request_failed", (req["method"], path, what), f"{req['method']} {path} failed: {what}", "technical",
                 "high" if server else "medium", "rule", f"Request {req['id']} at step {step}; {what}",
                 p, j, page, _shot(p, click.get("screenshot_after") or click.get("screenshot")), step)
        c.extra = {"request_ids": [req["id"]]}
        out.append(c)

    for entry in r.get("console", []):  # uncaught script errors (NET-10); warnings stay as raw evidence only
        if entry["level"] != "pageerror":
            continue
        click = next((e for e in r["events"] if e["step"] == entry["step"]), {})
        page = _path(click.get("url", "")) if click else "-"
        out.append(Cand("page_error", (entry["text"][:80], page), f"JavaScript error on {page}", "technical", "low",
                        "rule", entry["text"], p, j, page, _shot(p, click.get("screenshot")), entry["step"]))
    return out


def merge(cands: list[Cand]) -> list[Cand]:
    merged = {}
    for c in cands:
        k = (c.rule, c.key)
        if k not in merged:
            merged[k] = c
        else:
            m = merged[k]
            m.personas |= c.personas
            if len(m.evidence) < 3:
                m.evidence.extend(e for e in c.evidence if e["persona"] not in {x["persona"] for x in m.evidence})
    return list(merged.values())


def business_impact(c: Cand) -> int:
    if c.rule in ("abandonment", "too_many_steps", "repeated_info", "unclear_error", "dead_end"):
        return 85
    if any(w in c.page for w in ("checkout", "register", "cart")):
        return 70
    return 50 if c.category == "accessibility" else 45


def score(c: Cand, total_personas: int) -> dict:
    S = SEVERITY_SCORE[c.severity]
    I = business_impact(c)
    F = round(100 * len(c.personas) / max(total_personas, 1))
    C = {"axe": 90, "rule": 85, "llm": 55}[c.source]
    p = round(WEIGHTS["S"] * S + WEIGHTS["I"] * I + WEIGHTS["F"] * F + WEIGHTS["C"] * C, 1)
    band = "critical" if p >= 80 else "high" if p >= 60 else "medium" if p >= 40 else "low"
    return {"severity_score": S, "business_impact": I, "frequency": F, "confidence": C, "priority": p, "priority_band": band}


class FindingText(BaseModel):
    id: str
    explanation: str = ""
    suggested_fix: str = ""
    business_impact_note: str = ""


class Enrichment(BaseModel):
    findings: list[FindingText]


WRITER_SYSTEM = (
    "You are a senior UX/accessibility reviewer. For each finding write concise, specific text grounded ONLY in the "
    "evidence given. Do not invent facts. Business impact is a hypothesis, say so briefly. "
    'Return JSON: {"findings":[{"id":..., "explanation":"2 sentences max, why this persona struggles", '
    '"suggested_fix":"concrete UI change", "business_impact_note":"1 sentence hypothesis"}]}')


async def enrich(findings: list[dict], gateway=None) -> str:
    """Add explanation / suggested_fix / business_impact_note. Returns 'llm' or 'templates'."""
    for f in findings:  # template baseline so every finding is complete even if the LLM fails
        f["key"] = finding_key(f)
        base = TEMPLATES.get(f["rule"].split(":")[0], TEMPLATES["axe"])
        f["explanation"] = f["detail"] if f["source"] == "llm" else base[0] + (f" Detail: {f['detail']}" if f["detail"] else "")
        f["suggested_fix"] = (f["extra"].get("fix_hint") or base[1]) if f["source"] == "axe" else base[1]
        f["business_impact_note"] = "Hypothesis: may reduce conversion or exclude users; validate with analytics."
    if gateway is None or not findings or not gateway.available("write"):
        return "templates"
    items = [{"id": f["id"], "title": f["title"], "rule": f["rule"], "category": f["category"], "severity": f["severity"],
              "personas": f["personas"], "page": f["page"], "evidence": f["detail"], "examples": f["extra"].get("examples", [])[:2]}
             for f in findings]
    written = 0
    for start in range(0, len(items), 15):  # small batches fit low token-per-minute limits
        try:
            out, meta = await gateway.complete("write", Enrichment, WRITER_SYSTEM, json.dumps(items[start:start + 15]),
                                               max_output_tokens=4096)
        except Exception as e:  # keep the template text for this batch
            log.warning("enrichment failed, using templates: %s", e)
            continue
        by_id = {x.id: x for x in out.findings}
        for f in findings:
            x = by_id.get(f["id"])
            if x:
                for k in ("explanation", "suggested_fix", "business_impact_note"):
                    if getattr(x, k):
                        f[k] = getattr(x, k)
                f["text_source"] = meta.model
                written += 1
    return "llm" if written else "templates"


async def build(results: list[dict], journeys: dict, gateway=None) -> dict:
    total = len({r["persona"] for r in results})
    merged = merge(detect(results, journeys))
    findings = []
    for c in merged:
        findings.append({
            "rule": c.rule, "title": c.title, "category": c.category, "severity": c.severity, "source": c.source,
            "journey": c.journey, "page": c.page, "personas": sorted(c.personas), "detail": c.detail,
            "evidence": c.evidence, "extra": c.extra, "review_status": "pending", **score(c, total),
            "severity_rationale": RATIONALE.get(c.rule) or (f"{c.severity}: axe impact '{c.extra.get('impact', '')}'"
                                                             if c.source == "axe" else c.severity),
        })
    findings.sort(key=lambda f: -f["priority"])
    for i, f in enumerate(findings, 1):
        f["id"] = f"F-{i:03d}"
        f["text_source"] = "template"
    mode = await enrich(findings, gateway)
    return {"text_mode": mode, "weights": WEIGHTS, "total_findings": len(findings), "findings": findings}
