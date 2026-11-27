"""Run creation helpers shared by the API and the CLI."""
from .behaviour import context, registry
from .behaviour.models import TwinProfile, to_persona
from .store import Store


class UnknownTwin(ValueError):
    pass


async def snapshot_twins(store: Store, twin_ids: list[str], journey_id: str, use_history: bool) -> dict:
    """Freeze each twin's current version and behavioural context for one run."""
    await registry.ensure_presets(store)
    snapshots, unknown = {}, []
    for twin_id in twin_ids:
        twin = await store.get_twin(twin_id)
        if twin is None:
            unknown.append(twin_id)
            continue
        persona = to_persona(twin_id, twin["current_version"], TwinProfile.model_validate(twin["profile"]))
        history, status = await context.build(store, twin_id, journey_id) if use_history else (None, "disabled")
        snapshots[twin_id] = {"persona": persona, "context": history, "history_status": status}
    if unknown:
        raise UnknownTwin(f"unknown twins: {', '.join(unknown)}")
    return snapshots
