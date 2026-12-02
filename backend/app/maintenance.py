"""Housekeeping: records that are no longer needed, retention of old runs, and deleting data on request.

`sweep` runs on a schedule inside the API process (see main.py). Everything here is safe to run twice.
"""
import asyncio
import logging
import os
import time
from collections import Counter

log = logging.getLogger("maintenance")
SWEEP_EVERY_S = 6 * 3600
# Records with an `expires_at`: sessions, attempt counters, used invitation claims.
EXPIRING = ("session", "throttle", "invite_used")
RUN_RECORDS = ("aggregation", "llm_usage")  # keyed by run id
ACTIVE_STATES = ("queued", "running", "analyzing")


def retention_days() -> int:
    """RETENTION_DAYS: runs (with their evidence and screenshots) older than this are deleted. 0: keep everything."""
    try:
        return max(0, int(os.environ.get("RETENTION_DAYS", "0")))
    except ValueError:
        return 0


async def delete_run(store, run_id: str) -> None:
    """The run, its evidence, report, reviews and screenshots, and the records derived from it."""
    aggregation = await store.get_record("aggregation", run_id)
    for cluster in (aggregation or {}).get("clusters", []):
        await store.delete_record("cluster_review", cluster["id"])
    for ticket in await store.list_records("jira_ticket", contains={"run_id": run_id}):
        await store.delete_record("jira_ticket", ticket["id"])
    await store.delete_run(run_id)
    for kind in RUN_RECORDS:
        await store.delete_record(kind, run_id)


# Kinds of records that belong to one workspace and nothing else.
WORKSPACE_KINDS = ("project", "application", "journey", "knowledge", "llm_key", "audit", "reanalysis")


async def purge_workspace(store, workspace_id: str) -> dict:
    """Everything a workspace owns: runs and their evidence, projects, applications, journeys, knowledge, stored
    keys, settings, its activity log and its twins. The workspace record itself is removed last."""
    counts: Counter = Counter()
    for run in await store.list_runs(1000, workspace_id=workspace_id):
        await delete_run(store, run["id"])
        counts["run"] += 1
    for kind in WORKSPACE_KINDS:
        for record in await store.list_records(kind, workspace_id=workspace_id):
            await store.delete_record(kind, record["id"])
            counts[kind] += 1
    for kind, record_id in (("llm_settings", workspace_id), ("integration", f"{workspace_id}-jira"),
                            ("workspace", workspace_id)):
        await store.delete_record(kind, record_id)
    for twin in await store.list_twins():
        if (twin.get("workspace_id") or "default") == workspace_id:
            await store.delete_twin(twin["id"])
            counts["twin"] += 1
    return dict(counts)


async def sweep(store, now: float | None = None) -> dict:
    """Remove expired sessions, counters and invitation claims, and runs past the retention period."""
    now = now or time.time()
    removed: Counter = Counter()
    for kind in EXPIRING:
        for record in await store.list_records(kind):
            if record.get("expires_at", now + 1) < now:
                await store.delete_record(kind, record["id"])
                removed[kind] += 1
    days = retention_days()
    if days:
        for run in await store.list_runs(1000, before=now - days * 86400):
            if run["status"] not in ACTIVE_STATES:
                await delete_run(store, run["id"])
                removed["run"] += 1
    if removed:
        log.info("sweep removed %s", dict(removed))
    return dict(removed)


async def maintain_forever(store, first_delay: float = 60.0):
    await asyncio.sleep(first_delay)
    while True:
        try:
            await sweep(store)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("maintenance sweep failed")
        await asyncio.sleep(SWEEP_EVERY_S)
