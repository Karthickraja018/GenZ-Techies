"""Deterministic per-run behaviour metrics. Definitions: design doc, section 6.

None means "not measurable" (zero denominator or missing data). It is never replaced by zero.
"""
from .observations import analyse

RATIOS = ("retry_frequency", "repeated_action_ratio", "exploration_ratio", "recovery_rate", "task_efficiency")


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def compute(result: dict, journey: dict) -> dict:
    if result["outcome"] == "error":
        return {"status": "excluded", "reason": result["reason"], "outcome": "error",
                **{name: None for name in RATIOS}, "interaction_count": None, "abandoned": None,
                "abandonment": None, "counts": {}}
    facts = analyse(result, journey)
    actions = len(facts["actions"])
    completed = result["outcome"] == "completed"
    reference = journey.get("reference_actions")
    abandoned = result["outcome"] in ("abandoned", "blocked")
    last = result["events"][-1] if result["events"] else None
    return {
        "status": "measured", "outcome": result["outcome"],
        "retry_frequency": _ratio(len(facts["retries"]), actions),
        "repeated_action_ratio": _ratio(len(facts["repeats"]), actions),
        "exploration_ratio": _ratio(len(facts["off_path"]), len(facts["moves"])) if journey.get("direct_path") else None,
        "recovery_rate": _ratio(len(facts["recovered"]), len(facts["failures"])),
        "task_efficiency": min(1.0, _ratio(reference, actions)) if completed and reference and actions else None,
        "interaction_count": actions,
        "abandoned": abandoned,
        "abandonment": {"reason": result["reason"], "last_step": last and last["step"],
                        "last_action": last and last["action"]} if abandoned else None,
        "counts": {name: len(facts[name]) for name in
                   ("actions", "retries", "repeats", "failures", "recovered", "moves", "off_path", "revisits")},
    }
