"""Storage contract. The API, worker and CLI only use these methods.

A run record: {id, status, request, summary, finding_count, error, created_at, claimed_by,
heartbeat_at, finished_at}. Status: queued -> running -> analyzing -> done | failed.
A persona run: {persona, journey, snapshot, outcome, reason, steps, duration_s} plus `events` on read.
"""
from typing import Protocol

ACTIVE = ("queued", "running", "analyzing")


class Store(Protocol):
    async def create_run(self, run: dict) -> None: ...
    async def get_run(self, run_id: str) -> dict | None: ...
    async def list_runs(self, limit: int = 50, *, workspace_id: str | None = None, project_id: str | None = None,
                        status: str | None = None, before: float | None = None) -> list[dict]:
        """Newest first. Filters are applied by the store, not by the caller. A run without a workspace belongs
        to "default"."""

    async def delete_run(self, run_id: str) -> None:
        """Remove a run with its participants, steps, report, reviews and screenshots."""

    async def update_run(self, run_id: str, **fields) -> None: ...
    async def claim_run(self, worker: str) -> dict | None:
        """Atomically move the oldest queued run to running and return it."""

    async def fail_stale_runs(self, older_than_s: float) -> None:
        """Fail running/analyzing runs whose worker stopped sending heartbeats."""

    async def save_persona_run(self, run_id: str, persona_run: dict) -> None: ...
    async def add_step(self, run_id: str, persona_id: str, event: dict) -> None: ...
    async def get_persona_runs(self, run_id: str) -> list[dict]: ...
    async def save_screenshot(self, run_id: str, persona_id: str, name: str, data: bytes) -> None: ...
    async def get_screenshot(self, run_id: str, persona_id: str, name: str) -> bytes | None: ...
    async def save_report(self, run_id: str, report: dict) -> None: ...
    async def get_report(self, run_id: str) -> dict | None: ...
    async def save_review(self, run_id: str, finding_id: str, review: dict) -> None: ...
    async def get_reviews(self, run_id: str) -> dict[str, dict]: ...

    # --- behavioural intelligence (docs/BEHAVIOURAL_INTELLIGENCE.md) ---
    # A twin: {id, source, current_version, profile, created_at, updated_at}. Versions are append-only.
    async def create_twin(self, twin: dict, version: dict) -> bool:
        """Write twin and version 1 together. False if the id exists."""

    async def delete_twin(self, twin_id: str) -> None:
        """Remove a twin with its versions, observations, metrics and proposals."""

    async def get_twin(self, twin_id: str) -> dict | None: ...
    async def list_twins(self) -> list[dict]: ...
    async def add_twin_version(self, twin_id: str, expected_version: int, version: dict) -> bool:
        """Atomically append a version if the twin is still at `expected_version`."""

    async def get_twin_versions(self, twin_id: str) -> list[dict]: ...
    async def set_twin_flags(self, twin_id: str, fields: dict) -> None:
        """Change fields outside the profile (e.g. `active`). Never touches versions."""

    async def add_observations(self, observations: list[dict]) -> None:
        """Insert new observations; existing ids (and their reviews) are left untouched."""

    async def list_observations(self, twin_id: str) -> list[dict]: ...
    async def update_observation(self, observation: dict) -> None: ...
    async def save_twin_metrics(self, row: dict) -> None:
        """Upsert by (twin_id, run_id)."""

    async def list_twin_metrics(self, twin_id: str) -> list[dict]: ...
    async def add_proposal_decision(self, proposal: dict) -> bool:
        """Record a decided proposal once. False if it was already decided."""

    async def list_proposal_decisions(self, twin_id: str) -> list[dict]: ...

    # --- records: JSON documents grouped by kind (projects) ---
    async def save_record(self, kind: str, record: dict) -> None:
        """Upsert by (kind, record["id"]). Records have `id` and `created_at`."""

    async def create_record(self, kind: str, record: dict) -> bool:
        """Insert only if (kind, id) does not exist yet. False if it does. Use for uniqueness (accounts, invitations)."""

    async def replace_record(self, kind: str, record: dict, expected_rev: int) -> bool:
        """Optimistic update: save `record` (with rev = expected_rev + 1) only if the stored copy still has revision
        `expected_rev` (a record never revised has 0). False if it changed in the meantime."""

    async def get_record(self, kind: str, record_id: str) -> dict | None: ...
    async def list_records(self, kind: str, *, workspace_id: str | None = None,
                           contains: dict | None = None, latest: int | None = None) -> list[dict]:
        """Oldest first (with `latest`, only the newest N, still oldest first). `workspace_id` keeps one workspace's records (a record without one is in "default").
        `contains` keeps records that include this JSON fragment, e.g. {"email": "a@b.c"} or
        {"members": [{"user_id": "usr_1"}]} (objects match when they hold these fields, lists when each item matches
        some item). Both are applied by the store, so only matching rows are read."""

    async def delete_record(self, kind: str, record_id: str) -> None:
        """Remove for good (stored secrets). Deleting a missing record is not an error."""

    async def schema_problems(self) -> list[str]:
        """What the database is missing (an SQL migration that was not run). Empty when it is complete."""

    async def close(self) -> None: ...
