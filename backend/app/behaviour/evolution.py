"""Twin Evolution: propose trait changes from accepted evidence; apply only when a person approves."""
import hashlib
import time

from ..store import Store
from . import registry
from .context import usable
from .models import TwinProfile
from .observations import STEP_CAP_REASON

LEVELS = ["low", "medium", "high"]
MIN_RUNS = 2


def _step(level: str, by: int) -> str:
    return LEVELS[max(0, min(2, LEVELS.index(level) + by))]


def candidates(twin: dict, observations: list[dict], decided: list[dict]) -> list[dict]:
    """Proposals supported by accepted evidence that no earlier decision on that trait has used."""
    tendencies = twin["profile"]["tendencies"]
    spent: dict[str, set] = {}
    for d in decided:
        spent.setdefault(d["trait"], set()).update(d["observation_ids"])
    accepted = [o for o in observations if usable(o)]

    def of(trait: str, kind: str) -> list[dict]:
        return [o for o in accepted if o["observation_type"] == kind and o["id"] not in spent.get(trait, set())
                and not (kind == "abandonment" and o["measurement"].get("reason") == STEP_CAP_REASON)]

    def runs(items):
        return {o["run_id"] for o in items}

    out = []

    def propose(trait, proposed, evidence, why):
        current = tendencies[trait]
        if proposed == current:
            return
        ids = sorted(o["id"] for o in evidence)
        mean = sum(o["confidence"] for o in evidence) / len(evidence)
        key = f"{twin['id']}|{twin['current_version']}|{trait}|{proposed}|{ids}"
        out.append({
            "id": f"prop_{hashlib.sha256(key.encode()).hexdigest()[:20]}", "twin_id": twin["id"],
            "base_version": twin["current_version"], "trait": trait, "current": current, "proposed": proposed,
            "explanation": why, "observation_ids": ids, "runs": len(runs(evidence)),
            "confidence": round(mean * min(1.0, len(runs(evidence)) / 3), 2), "status": "pending",
        })

    gave_up = of("patience", "abandonment")
    if len(runs(gave_up)) >= MIN_RUNS:
        propose("patience", max(5, tendencies["patience"] - 10), gave_up,
                f"Gave up in {len(runs(gave_up))} validated sessions.")

    quit_ = of("error_recovery", "abandonment")
    broke = of("error_recovery", "interaction_failure")
    recovered = of("error_recovery", "error_recovery")
    struggled = runs(quit_) & runs(broke)  # both in the same session
    if len(struggled) >= MIN_RUNS:
        evidence = [o for o in quit_ + broke if o["run_id"] in struggled]
        propose("error_recovery", _step(tendencies["error_recovery"], -1), evidence,
                f"Gave up after unsuccessful actions in {len(struggled)} validated sessions.")
    elif not any(o["observation_type"] == "abandonment" for o in accepted) and len(runs(recovered)) >= MIN_RUNS:
        propose("error_recovery", _step(tendencies["error_recovery"], 1), recovered,
                f"Got past unsuccessful actions in {len(runs(recovered))} validated sessions.")

    wandered = of("exploration", "exploration")
    if len(runs(wandered)) >= MIN_RUNS:
        propose("exploration", _step(tendencies["exploration"], 1), wandered,
                f"Left the direct task path in {len(runs(wandered))} validated sessions.")
    return out


async def list_proposals(store: Store, twin: dict) -> list[dict]:
    decided = await store.list_proposal_decisions(twin["id"])
    return candidates(twin, await store.list_observations(twin["id"]), decided) + decided


async def decide(store: Store, twin: dict, proposal_id: str, decision: str, reason: str, reviewer: str):
    """Returns (status, proposal). status: ok | not_found | conflict."""
    decided = await store.list_proposal_decisions(twin["id"])
    if any(d["id"] == proposal_id for d in decided):
        return "conflict", None
    pending = candidates(twin, await store.list_observations(twin["id"]), decided)
    proposal = next((p for p in pending if p["id"] == proposal_id), None)
    if proposal is None:  # unknown, or stale because the twin or its evidence changed
        return "not_found", None
    record = {**proposal, "status": decision, "reason": reason, "reviewer": reviewer, "decided_at": time.time()}
    if decision == "approved":
        data = {**twin["profile"], "tendencies": {**twin["profile"]["tendencies"],
                                                  proposal["trait"]: proposal["proposed"]}}
        version = await registry.add_version(
            store, twin, TwinProfile.model_validate(data),
            f"{proposal['trait']}: {proposal['current']} -> {proposal['proposed']}. {reason} (approved by {reviewer})",
            proposal["observation_ids"])
        if version is None:
            return "conflict", None
        record["new_version"] = version
    if not await store.add_proposal_decision(record):
        return "conflict", None
    return "ok", record
