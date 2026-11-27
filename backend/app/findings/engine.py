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
}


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
                cands.append(Cand("dead_end", (tname, page), f"'{tname}' does not work on {page}", "friction", "high",
                                  "rule", ev["result"], p, j, page, after, step))
            if ev.get("no_visible_change") and ev["result"] == "ok":
                cands.append(Cand("no_feedback", (tname, page), f"Clicking '{tname}' on {page} gives no visible feedback",
                                  "friction", "medium", "rule", "URL and page text unchanged after click", p, j, page, shot, step))
            for msg in ev.get("new_errors", []):
                if not FIELD_WORDS.search(msg):
                    cands.append(Cand("unclear_error", (msg, page), f"Unclear error on {page}: \"{msg}\"", "friction", "high",
                                      "rule", f"Error shown: \"{msg}\" (no field named)", p, j, page, after, step))
            size = ev.get("target_size")
            if size and min(size) < MIN_TARGET_PX and ev["action"] in ("click", "type"):
                cands.append(Cand("small_target", (tname, page), f"'{tname}' is a very small click target on {page}",
                                  "accessibility", "medium", "rule", f"Rendered size {size[0]}x{size[1]}px (min {MIN_TARGET_PX})",
                                  p, j, page, shot, step))
            foc = ev.get("focus")
            if foc is not None and not foc["visible"]:
                cands.append(Cand("focus_invisible", (tname, page), f"No visible keyboard focus on '{tname}' ({page})",
                                  "accessibility", "high", "rule", "Focused element has no outline or shadow", p, j, page, shot, step))
            if ev.get("friction_note") and (ev.get("clarity") or 5) <= 3:
                cands.append(Cand("llm_friction", (tname, page), f"Confusing '{tname}' on {page}", "friction", "medium",
                                  "llm", ev["friction_note"], p, j, page, shot, step))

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
            cands.append(Cand("abandonment", (j,), f"{p} did not finish '{journeys[j]['name']}'", "journey", "high", "rule",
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
                c.extra = {"help_url": v["helpUrl"], "node_count": v["node_count"],
                           "examples": [n["html"] for n in v["nodes"][:3]], "fix_hint": v["nodes"][0]["summary"] if v["nodes"] else ""}
                cands.append(c)
    return cands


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
        })
    findings.sort(key=lambda f: -f["priority"])
    for i, f in enumerate(findings, 1):
        f["id"] = f"F-{i:03d}"
        f["text_source"] = "template"
    mode = await enrich(findings, gateway)
    return {"text_mode": mode, "weights": WEIGHTS, "total_findings": len(findings), "findings": findings}
