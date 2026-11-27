"""Cross-persona issue clusters: one consolidated view of findings that share a root cause (M15).

Batch only: run once after a run finishes, or on request. Deterministic grouping first; the LLM (if
any) only rewrites the hypothesis and recommendation of mixed clusters, in one call per aggregation.
Source findings are never changed or deleted; reviews of clusters live in their own records.

Grouping keys (documented, version AGG_VERSION):
  feedback family (no_feedback, delayed_feedback, repeated_submit, dead_end, and persona friction notes
  that talk about feedback): page + control
  keyboard family (keyboard_unreachable, focus_invisible): page + control
  error messages (unclear_error, error_not_linked): page
  the same axe rule on several pages: rule (likely one shared template or stylesheet)
  small targets anywhere: one cluster (likely one shared button style)
  anything else: the finding alone

Priority: highest member priority, +5 per additional affected participant (max +15), +10 if a member
blocked the journey; accessibility findings of high or critical severity never score below 70, so a
barrier met by one participant stays visible. Capped at 100.
"""
import hashlib
import json
import logging
import re
import time

from pydantic import BaseModel

from .findings.engine import element_of

log = logging.getLogger("aggregate")
AGG_VERSION = "agg-1"
FEEDBACK_WORDS = re.compile(r"feedback|nothing happen|no response|unresponsive|again|wait|loading|confirm|sure if|did it",
                            re.I)
FAMILY = {"no_feedback": "feedback", "delayed_feedback": "feedback", "repeated_submit": "feedback",
          "dead_end": "feedback", "keyboard_unreachable": "keyboard", "focus_invisible": "keyboard",
          "unclear_error": "errors", "error_not_linked": "errors"}
HYPOTHESIS = {
    "feedback": "The control does not confirm that it is working, so participants cannot tell whether their action "
                "registered and try again or stop.",
    "keyboard": "The control is not built as a native focusable element or its focus style is removed, so keyboard "
                "users cannot reach or see it.",
    "errors": "Validation reports a generic message that is not tied to a field.",
    "axe": "The same markup or stylesheet problem repeats on several pages, probably in a shared template.",
    "target_size": "A shared button style makes several controls too small.",
}
BLOCKING = {"dead_end", "abandonment"}


def _key(f: dict) -> tuple[tuple, float]:
    """(cluster key, membership confidence)."""
    element = element_of(f).lower()
    if f["rule"] == "llm_friction" and FEEDBACK_WORDS.search(f.get("detail", "")):
        return ("feedback", f["page"], element), 0.6  # heuristic: the persona describes missing feedback
    family = FAMILY.get(f["rule"])
    if family in ("feedback", "keyboard"):
        return (family, f["page"], element), 1.0
    if family == "errors":
        return ("errors", f["page"]), 0.9
    if f["rule"].startswith("axe:"):
        return ("axe", f["rule"]), 1.0
    if f["rule"] == "small_target":
        return ("target_size",), 0.8
    return ("single", f["id"]), 1.0


def fingerprint(report: dict) -> str:
    rows = sorted((f["id"], f["rule"], f["page"], f["title"], tuple(f["personas"]), f["priority"])
                  for f in report["findings"])
    return hashlib.sha256(json.dumps([AGG_VERSION, rows]).encode()).hexdigest()[:24]


def _title(key: tuple, members: list[dict]) -> str:
    if len(members) == 1:
        return members[0]["title"]
    if key[0] == "feedback":
        return f"'{element_of(members[0]) or key[2]}' on {key[1]} gives late or no feedback"
    if key[0] == "keyboard":
        return f"Keyboard access to '{element_of(members[0]) or key[2]}' on {key[1]}"
    if key[0] == "errors":
        return f"Error messages on {key[1]} do not identify the field"
    if key[0] == "axe":
        return f"{members[0]['title'].rsplit(' (', 1)[0]} ({len({m['page'] for m in members})} pages)"
    if key[0] == "target_size":
        return f"Click targets below 24 px ({len(members)} controls)"
    return members[0]["title"]


def _score(members: list[dict], personas: set, outcomes: dict) -> tuple[float, dict]:
    base = max(m["priority"] for m in members)
    spread = min(15, 5 * (len(personas) - 1))
    blocking = 10 if any(m["rule"] in BLOCKING for m in members) or any(
        outcomes.get(p) in ("abandoned", "blocked") and any(e["persona"] == p for m in members for e in m["evidence"])
        for p in personas) else 0
    score = base + spread + blocking
    floor = any(m["category"] == "accessibility" and m["severity"] in ("critical", "high") for m in members)
    if floor:
        score = max(score, 70)
    factors = {"highest_member_priority": base, "affected_participants": len(personas),
               "participant_bonus": spread, "blocking_bonus": blocking, "accessibility_floor_70": floor}
    return round(min(score, 100), 1), factors


def build_clusters(run: dict, report: dict) -> list[dict]:
    groups: dict[tuple, list[tuple[dict, float]]] = {}
    for f in report["findings"]:
        key, confidence = _key(f)
        groups.setdefault(key, []).append((f, confidence))
    total = {s["persona"] for s in run["summary"]}
    outcomes = {s["persona"]: s["outcome"] for s in run["summary"]}
    clusters = []
    for key, grouped in groups.items():
        members = [f for f, _ in grouped]
        personas = {p for f in members for p in f["personas"]}
        score, factors = _score(members, personas, outcomes)
        impacts = {}
        for p in sorted(personas):
            mine = [f for f in members if p in f["personas"]]
            impacts[p] = {"findings": [f["id"] for f in mine],
                          "evidence": [{"finding_id": f["id"], "step": e["step"]} for f in mine for e in f["evidence"]
                                       if e["persona"] == p][:6],
                          "summary": "; ".join(dict.fromkeys(f["title"] for f in mine))[:400],
                          "outcome": outcomes.get(p)}
        family = key[0]
        cluster_id = f"{run['id']}--{hashlib.sha256(repr(key).encode()).hexdigest()[:10]}"
        accessibility_only = all(m["category"] == "accessibility" for m in members)
        clusters.append({
            "id": cluster_id, "run_id": run["id"], "key": list(key), "title": _title(key, members),
            "members": [{"finding_id": f["id"], "rule": f["rule"], "title": f["title"], "page": f["page"],
                         "personas": f["personas"], "severity": f["severity"], "membership_confidence": c}
                        for f, c in grouped],
            "pages": sorted({f["page"] for f in members}), "categories": sorted({f["category"] for f in members}),
            "personas": sorted(personas), "frequency": {"participants": len(personas), "of": len(total)},
            "impacts": impacts, "priority_score": score, "priority_factors": factors,
            "root_cause_hypothesis": HYPOTHESIS.get(family) if len(members) > 1 else None,
            "hypothesis_source": "rule template" if len(members) > 1 else None,
            "recommendation": " ".join(dict.fromkeys(f["suggested_fix"] for f in members))[:900],
            "divergence": ("only one participant met this" if len(personas) == 1 and len(total) > 1 else None),
            "accessibility_specific": accessibility_only,
            "uncertain": any(c < 0.8 for _, c in grouped),
        })
    clusters.sort(key=lambda c: (-c["priority_score"], c["title"]))
    return clusters


class ClusterText(BaseModel):
    id: str
    root_cause_hypothesis: str = ""
    recommendation: str = ""


class ClusterTexts(BaseModel):
    clusters: list[ClusterText]


SYSTEM = ("You consolidate UX test findings. For each cluster, using ONLY the evidence given, write a short root "
          "cause hypothesis (say it is a hypothesis) and one prioritised recommendation covering frontend and "
          'backend where relevant. Reply with JSON {"clusters":[{"id":..., "root_cause_hypothesis":..., '
          '"recommendation":...}]}')


async def aggregate(store, run: dict, report: dict, gateway=None, force: bool = False) -> dict:
    """Build or reuse the clusters for one run. Idempotent for unchanged input."""
    print_ = fingerprint(report)
    existing = await store.get_record("aggregation", run["id"])
    if existing and existing["input_fingerprint"] == print_ and not force:
        return {**existing, "reused": True}
    started = time.time()
    clusters = build_clusters(run, report)
    calls, tokens, error = 0, 0, None
    mixed = [c for c in clusters if len({m["rule"] for m in c["members"]}) > 1][:8]
    if gateway is not None and mixed and gateway.available("write"):
        items = [{"id": c["id"], "title": c["title"], "members": [m["title"] for m in c["members"]],
                  "impacts": {p: i["summary"] for p, i in c["impacts"].items()}} for c in mixed]
        try:
            calls = 1
            out, meta = await gateway.complete("write", ClusterTexts, SYSTEM, json.dumps(items), max_output_tokens=2048)
            tokens = meta.tokens or 0
            by_id = {c.id: c for c in out.clusters}
            for c in mixed:
                text = by_id.get(c["id"])
                if text and text.root_cause_hypothesis:
                    c["root_cause_hypothesis"] = text.root_cause_hypothesis[:600]
                    c["hypothesis_source"] = f"LLM inference ({meta.model})"
                if text and text.recommendation:
                    c["recommendation"] = text.recommendation[:900]
        except Exception as e:  # keep the rule templates
            error = str(e)[:200]
            log.warning("cluster text failed: %s", e)
    record = {"id": run["id"], "workspace_id": run["request"].get("workspace_id") or "default",
              "run_id": run["id"], "aggregation_version": AGG_VERSION, "input_fingerprint": print_,
              "status": "done", "llm_call_count": calls, "token_usage": tokens, "error": error,
              "source_findings": len(report["findings"]), "started_at": started, "completed_at": time.time(),
              "created_at": existing["created_at"] if existing else started, "clusters": clusters,
              "runs": (existing or {}).get("runs", 0) + 1}
    await store.save_record("aggregation", record)
    return {**record, "reused": False}


def with_reviews(cluster: dict, review: dict | None) -> dict:
    if not review:
        return {**cluster, "review_status": "pending", "review_history": []}
    removed = set(review.get("removed_findings", []))
    return {**cluster, "title": review.get("title") or cluster["title"], "review_status": review["status"],
            "review_history": review["history"],
            "members": [m for m in cluster["members"] if m["finding_id"] not in removed],
            "removed_members": [m for m in cluster["members"] if m["finding_id"] in removed]}
