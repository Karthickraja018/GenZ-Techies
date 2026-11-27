"""Behaviour Memory: write what a run showed, and record human validation."""
import time

from ..store import Store
from .metrics import compute
from .observations import extract


async def record_run(store: Store, run: dict, results: list[dict], journey: dict) -> int:
    """Store observations (pending) and metrics for the twins in a finished run. Safe to repeat."""
    snapshots = run["request"].get("twin_snapshots") or {}
    count = 0
    for result in results:
        snapshot = snapshots.get(result["persona"])
        if not snapshot:
            continue
        twin = snapshot["persona"]["twin"]
        common = {"twin_id": twin["id"], "run_id": run["id"], "decider": run["request"]["decider"],
                  "shop_version": run["request"]["version"]}
        observations = extract(result, journey, twin_version=twin["version"], **common)
        await store.add_observations(observations)
        await store.save_twin_metrics({
            **common, "twin_version": twin["version"], "journey": result["journey"],
            "history_used": bool(snapshot["context"] and snapshot["context"]["patterns"]),
            "metrics": compute(result, journey), "created_at": time.time()})
        count += len(observations)
    return count


async def validate(store: Store, twin_id: str, observation_id: str, decision: str, reason: str,
                   reviewer: str) -> dict | None:
    """Set the validation status, keeping every earlier decision. None if not found."""
    observation = next((o for o in await store.list_observations(twin_id) if o["id"] == observation_id), None)
    if observation is None:
        return None
    observation["validation_status"] = decision
    observation["reviews"].append({"decision": decision, "reason": reason, "reviewer": reviewer, "at": time.time()})
    await store.update_observation(observation)
    return observation
