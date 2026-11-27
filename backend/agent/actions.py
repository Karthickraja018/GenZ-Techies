"""Action schema + validation. The decider may only return these actions."""

ALLOWED = {"click", "type", "scroll", "select", "navigate", "wait", "finish", "report_blocker"}
NEEDS_TARGET = {"click", "type", "select"}
NEEDS_VALUE = {"type", "select", "navigate"}


class InvalidAction(ValueError):
    pass


def validate(action: dict, state: dict) -> dict:
    """Return a cleaned action or raise InvalidAction."""
    if not isinstance(action, dict):
        raise InvalidAction("action is not an object")
    kind = action.get("action")
    if kind not in ALLOWED:
        raise InvalidAction(f"unsupported action: {kind!r}")
    if kind in NEEDS_TARGET:
        ids = {e["id"] for e in state["elements"]}
        try:
            target = int(action.get("target"))
        except (TypeError, ValueError):
            raise InvalidAction("target must be an element id")
        if target not in ids:
            raise InvalidAction(f"target {target} is not on the page")
        action["target"] = target
    if kind in NEEDS_VALUE and not str(action.get("value", "")).strip():
        raise InvalidAction(f"{kind} needs a value")
    action.setdefault("reason", "")
    action.setdefault("expected_result", "")
    try:
        action["confidence"] = max(0.0, min(1.0, float(action.get("confidence", 0.5))))
    except (TypeError, ValueError):
        action["confidence"] = 0.5
    return action
