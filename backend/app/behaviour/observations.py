"""Deterministic observations from recorded browser events. Rules and confidences: design doc, section 5."""
import hashlib
import time
from urllib.parse import urlparse

ELIGIBLE = {"click", "type", "select", "scroll", "navigate", "wait"}
FAILURE_CONFIDENCE = {"failed": 1.0, "new_error": 0.95, "no_visible_change": 0.8}
STEP_CAP_REASON = "step limit reached"


def page_of(url: str) -> str:
    """'http://host/shop/v1/cart.html?x=1' -> 'cart.html'."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    if parts and parts[0] == "shop":
        parts = parts[1:]
    if parts and parts[0][:1] == "v" and parts[0][1:].isdigit():
        parts = parts[1:]
    return "/".join(parts) or "index.html"


def failure_cause(event: dict) -> str | None:
    """Why an executed action was unsuccessful, or None."""
    if str(event.get("result", "")).startswith("failed"):
        return "failed"
    if event.get("new_errors"):
        return "new_error"
    if event.get("no_visible_change"):
        return "no_visible_change"
    return None


def signature(event: dict) -> tuple:
    return event["action"], page_of(event["url"]), event.get("target_name"), event.get("value")


def analyse(result: dict, journey: dict) -> dict:
    """Facts shared by the observation rules and the metrics, so the two cannot disagree."""
    actions = [e for e in result["events"] if e["action"] in ELIGIBLE and "url_after" in e]
    seen, retries, repeats = {}, [], []
    for e in actions:
        sig = signature(e)
        if sig in seen:
            repeats.append(e)
            if failure_cause(seen[sig]):
                retries.append((seen[sig], e))
        seen[sig] = e

    failures = [e for e in actions if failure_cause(e)]
    recovered = []  # (failure, the event showing the persona got past it)
    for failed in failures:
        later = next((e for e in actions if e["step"] > failed["step"] and not failure_cause(e)
                      and page_of(e["url_after"]) != page_of(e["url"])), None)
        if later is None and result["outcome"] == "completed":
            later = result["events"][-1]
        if later is not None:
            recovered.append((failed, later))

    moves = [e for e in actions if page_of(e["url_after"]) != page_of(e["url"])]
    direct = journey.get("direct_path")
    off_path = [e for e in moves if direct and page_of(e["url_after"]) not in direct]
    visited, revisits = ({page_of(actions[0]["url"])} if actions else set()), []
    for e in moves:
        destination = page_of(e["url_after"])
        if destination in visited:
            revisits.append(e)
        visited.add(destination)

    return {"actions": actions, "retries": retries, "repeats": repeats, "failures": failures,
            "recovered": recovered, "moves": moves, "off_path": off_path, "revisits": revisits}


def extract(result: dict, journey: dict, *, twin_id: str, twin_version: int, run_id: str,
            decider: str, shop_version: str) -> list[dict]:
    """Observations for one persona run, all pending. A run that hit our own error yields none."""
    if result["outcome"] == "error":
        return []
    facts = analyse(result, journey)
    found: dict[tuple, dict] = {}

    def add(kind_of, pattern, event, kind, confidence, measurement=None, extra_event=None):
        page, element = page_of(event["url"]), event.get("target_name")
        key = (kind_of, pattern, page, element)
        obs = found.get(key)
        if obs is None:
            digest = hashlib.sha256("|".join(map(str, (run_id, twin_id, *key))).encode()).hexdigest()[:20]
            obs = found[key] = {
                "id": f"obs_{digest}", "twin_id": twin_id, "twin_version": twin_version, "run_id": run_id,
                "journey": result["journey"], "shop_version": shop_version, "decider": decider,
                "observation_type": kind_of, "pattern": pattern, "kind": kind, "page": page, "element": element,
                "url": event["url"], "step_ids": [], "evidence": [], "measurement": {"occurrences": 0},
                "confidence": confidence, "validation_status": "pending", "reviews": [], "created_at": time.time(),
            }
        obs["measurement"]["occurrences"] += 1
        obs["measurement"].update(measurement or {})
        for e in (event, extra_event):
            if e and e["step"] not in obs["step_ids"]:
                obs["step_ids"].append(e["step"])
                shot = e.get("screenshot_after") or e.get("screenshot")
                if shot:
                    obs["evidence"].append(f"{result['persona']}/{shot}")

    for e in facts["failures"]:
        cause = failure_cause(e)
        detail = {"errors": e["new_errors"]} if cause == "new_error" else {"result": e["result"]}
        add("interaction_failure", f"interaction_failure:{cause}", e, "measured", FAILURE_CONFIDENCE[cause], detail)
    for previous, e in facts["retries"]:
        add("retry", "retry:after_unsuccessful_action", e, "measured", 0.9,
            {"after": failure_cause(previous)}, previous)
    for failed, later in facts["recovered"]:
        add("error_recovery", f"error_recovery:after_{failure_cause(failed)}", failed, "inferred", 0.7,
            {"recovered_at_step": later["step"]}, later)
    for e in facts["off_path"]:
        add("exploration", "exploration:left_direct_path", e, "inferred", 0.6, {"to": page_of(e["url_after"])})
    for e in facts["revisits"]:
        add("repeated_navigation", "repeated_navigation:revisit", e, "measured", 0.9, {"to": page_of(e["url_after"])})

    if result["outcome"] in ("abandoned", "blocked") and result["events"]:
        last = result["events"][-1]
        capped = result["reason"] == STEP_CAP_REASON
        add("abandonment", "abandonment:step_cap" if capped else f"abandonment:{result['outcome']}", last,
            "measured", 0.6 if capped else 1.0,
            {"reason": result["reason"], "last_action": last["action"], "last_step": last["step"]})
    return list(found.values())
