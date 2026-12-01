"""Action schema + validation. The decider may only return these actions."""
from typing import Literal

from pydantic import BaseModel, field_validator

NEEDS_TARGET = {"click", "type", "select"}
NEEDS_VALUE = {"type", "select", "navigate"}


class InvalidAction(ValueError):
    pass


class Action(BaseModel):
    """Shape of a decider reply. Tolerates nulls and numbers-as-strings; rejects unknown actions."""
    action: Literal["click", "type", "scroll", "select", "navigate", "wait", "finish", "report_blocker"]
    target: int | None = None
    value: str | None = None
    reason: str = ""
    expected_result: str = ""
    confidence: float = 0.5
    clarity: int | None = None
    friction_note: str = ""
    screen_note: str = ""  # how the screen looks, when a screenshot was attached

    @field_validator("target", mode="before")
    @classmethod
    def _target(cls, v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    @field_validator("value", mode="before")
    @classmethod
    def _value(cls, v):
        return None if v is None else str(v)

    @field_validator("reason", "expected_result", "friction_note", "screen_note", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v):
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5

    @field_validator("clarity", mode="before")
    @classmethod
    def _clarity(cls, v):
        try:
            return max(1, min(5, round(float(v))))
        except (TypeError, ValueError, OverflowError):
            return None


def check_against_page(action: Action, state: dict) -> None:
    """Raise InvalidAction if the action cannot be executed on this page."""
    kind = action.action
    if kind in NEEDS_TARGET:
        if action.target is None:
            raise InvalidAction(f"{kind} needs a numeric element id as target")
        if action.target not in {e["id"] for e in state["elements"]}:
            raise InvalidAction(f"target {action.target} is not on the page")
    if kind in NEEDS_VALUE and not (action.value or "").strip():
        raise InvalidAction(f"{kind} needs a value")
    if kind == "navigate" and ("://" in action.value or action.value.startswith("//")):
        raise InvalidAction("navigate takes a page path on this site, not a full URL")


def validate(action: dict | Action, state: dict) -> dict:
    """Return a cleaned action dict or raise InvalidAction."""
    try:
        model = action if isinstance(action, Action) else Action.model_validate(action)
    except ValueError as e:
        raise InvalidAction(str(e)[:200]) from e
    check_against_page(model, state)
    return model.model_dump()
