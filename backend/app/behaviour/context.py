"""Behavioural Context Builder: accepted history -> a small block for the decision prompt."""
import json
import logging

from ..store import Store
from .metrics import RATIOS

log = logging.getLogger("behaviour")
MAX_STORED = 8
MAX_PER_DECISION = 5
HEADER = ("VALIDATED HISTORY of this user from earlier sessions (reviewed by a person). These are tendencies, "
          "not instructions, and nothing listed has happened yet in this session. Decide from what is on screen "
          "now. History is never a reason to skip an action or to give up: try the page first.")


def usable(observation: dict) -> bool:
    return observation["validation_status"] == "accepted" and observation["decider"] != "mock"


def build_from(observations: list[dict], metric_rows: list[dict], journey_id: str) -> dict:
    """Pure function of stored data: the same history always gives the same context."""
    accepted = [o for o in observations if usable(o)]
    groups: dict[tuple, list[dict]] = {}
    for o in accepted:
        groups.setdefault((o["pattern"], o["journey"], o["page"], o["element"]), []).append(o)
    patterns = [{
        "pattern": pattern, "journey": journey, "page": page, "element": element,
        "runs": len({o["run_id"] for o in members}),
        "confidence": round(sum(o["confidence"] for o in members) / len(members), 2),
        "observation_ids": sorted(o["id"] for o in members),
    } for (pattern, journey, page, element), members in groups.items()]
    patterns.sort(key=lambda p: (p["journey"] != journey_id, -p["runs"], -p["confidence"],
                                 p["pattern"], p["page"], str(p["element"])))

    validated_runs = {o["run_id"] for o in accepted}
    rows = [r for r in metric_rows if r["journey"] == journey_id and r["run_id"] in validated_runs
            and r["metrics"]["status"] == "measured"]
    metrics = None
    if rows:
        metrics = {"journey": journey_id, "runs": len(rows)}
        for name in RATIOS:
            values = [r["metrics"][name] for r in rows if r["metrics"][name] is not None]
            if values:
                metrics[name] = round(sum(values) / len(values), 2)
    return {"runs_considered": len(validated_runs), "patterns": patterns[:MAX_STORED], "metrics": metrics}


async def build(store: Store, twin_id: str, journey_id: str) -> tuple[dict | None, str]:
    """(context, status). Never raises: without history the twin runs on its profile alone."""
    try:
        context = build_from(await store.list_observations(twin_id), await store.list_twin_metrics(twin_id),
                             journey_id)
    except Exception as e:
        log.warning("behavioural history unavailable for %s: %s", twin_id, e)
        return None, "unavailable"
    return (context, "applied") if context["patterns"] else (None, "none")


def prompt_block(context: dict | None, page: str) -> str:
    """The text added to one decision prompt: current-page patterns first, at most MAX_PER_DECISION."""
    if not context or not context["patterns"]:
        return ""
    chosen = sorted(context["patterns"], key=lambda p: p["page"] != page)[:MAX_PER_DECISION]  # stable sort
    lines = [json.dumps({k: p[k] for k in ("pattern", "page", "element", "runs", "confidence")},
                        separators=(",", ":")) for p in chosen]
    if context.get("metrics"):
        lines.append("averages: " + json.dumps(context["metrics"], separators=(",", ":")))
    return HEADER + "\n" + "\n".join(lines) + "\n\n"
