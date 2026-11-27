"""Digital twin profile and request models. History is stored separately, never inside the profile."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Level = Literal["low", "medium", "high"]
TWIN_ID = r"^[A-Za-z0-9_-]{1,40}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # reject settings the runner would silently ignore


class Goals(Strict):
    primary: str = Field(min_length=1, max_length=300)
    secondary: list[str] = Field(default_factory=list, max_length=8)
    success_conditions: list[str] = Field(default_factory=list, max_length=8)


class Abilities(Strict):
    technical_literacy: Level = "medium"
    reading_ability: Level = "medium"
    accessibility_needs: list[str] = Field(default_factory=list, max_length=8)
    interaction: list[str] = Field(default_factory=lambda: ["mouse", "keyboard"], max_length=8)


class Tendencies(Strict):
    exploration: Level = "medium"
    reading: Level = "medium"
    error_recovery: Level = "medium"
    patience: int = Field(50, ge=0, le=100)  # prompt-level; limits.max_steps is what is enforced
    decision_style: str = Field("", max_length=200)


class Viewport(Strict):
    width: int = Field(1100, ge=320, le=1920)
    height: int = Field(750, ge=480, le=1200)


class Browser(Strict):
    """Only behaviours the runner implements."""
    viewport: Viewport = Field(default_factory=Viewport)
    zoom: float = Field(1.0, ge=1.0, le=3.0)
    keyboard_only: bool = False


class Limits(Strict):
    max_steps: int = Field(30, ge=1, le=60)
    max_same_action: int = Field(3, ge=2, le=10)


class TwinProfile(Strict):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=600)
    experience_level: Literal["beginner", "intermediate", "expert"] = "intermediate"
    goals: Goals
    abilities: Abilities = Field(default_factory=Abilities)
    tendencies: Tendencies = Field(default_factory=Tendencies)
    browser: Browser = Field(default_factory=Browser)
    limits: Limits = Field(default_factory=Limits)
    preferences: dict[str, bool] = Field(default_factory=dict)
    constraints: dict[str, bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _bounded(self):
        if len(self.model_dump_json()) > 4000:  # it is sent with every decision
            raise ValueError("profile is too large (4000 characters at most)")
        return self


class CreateTwin(Strict):
    id: str | None = Field(None, pattern=TWIN_ID)
    profile: TwinProfile


class EditTwin(Strict):
    profile: TwinProfile
    change_reason: str = Field(min_length=1, max_length=500)
    expected_version: int = Field(ge=1)


class ValidateObservation(Strict):
    decision: Literal["accepted", "rejected"]
    reason: str = Field("", max_length=1000)
    reviewer: str = Field("ux-lead", min_length=1, max_length=60)

    @model_validator(mode="after")
    def _reason_for_rejection(self):
        if self.decision == "rejected" and not self.reason.strip():
            raise ValueError("a correction reason is required to reject")
        return self


class ProposalDecision(Strict):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=1000)
    reviewer: str = Field("ux-lead", min_length=1, max_length=60)


def level_of(patience: int) -> str:
    return "low" if patience < 40 else "medium" if patience < 70 else "high"


def to_persona(twin_id: str, version: int, profile: TwinProfile) -> dict:
    """The shape the existing runner and decider expect, derived from one source of truth."""
    t = profile.tendencies
    return {
        "id": twin_id,
        "name": profile.name,
        "goal_style": profile.goals.primary,
        "experience_level": profile.experience_level,
        "behavior": {"reading_tendency": t.reading, "exploration": t.exploration,
                     "patience": level_of(t.patience), "error_recovery": t.error_recovery,
                     **({"decision_style": t.decision_style} if t.decision_style else {})},
        "preferences": profile.preferences,
        "constraints": profile.constraints,
        "limits": profile.limits.model_dump(),
        "browser": profile.browser.model_dump(),
        "twin": {"id": twin_id, "version": version, "patience": t.patience,
                 "abilities": profile.abilities.model_dump(), "secondary_goals": profile.goals.secondary},
    }
