"""Files under runs/<run_id>/. For development and tests; assumes a single process."""
import asyncio
import json
import os
import time
from pathlib import Path

from .base import ACTIVE


class LocalStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()  # guards read-modify-write

    def _read(self, path: Path, default=None):
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    def _write(self, path: Path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)  # readers never see a half-written file

    def _run_file(self, run_id: str) -> Path:
        return self.root / run_id / "run.json"

    async def create_run(self, run):
        self._write(self._run_file(run["id"]), run)

    async def get_run(self, run_id):
        return self._read(self._run_file(run_id))

    async def list_runs(self, limit=50):
        runs = [self._read(f) for f in self.root.glob("*/run.json")]
        return sorted(runs, key=lambda r: r["created_at"], reverse=True)[:limit]

    async def update_run(self, run_id, **fields):
        async with self._lock:
            self._write(self._run_file(run_id), {**self._read(self._run_file(run_id)), **fields})

    async def claim_run(self, worker):
        async with self._lock:
            queued = [r for r in await self.list_runs(1000) if r["status"] == "queued"]
            if not queued:
                return None
            run = {**queued[-1], "status": "running", "claimed_by": worker, "heartbeat_at": time.time()}
            self._write(self._run_file(run["id"]), run)
            return run

    async def fail_stale_runs(self, older_than_s):
        for r in await self.list_runs(1000):
            if r["status"] in ACTIVE[1:] and time.time() - (r.get("heartbeat_at") or 0) > older_than_s:
                await self.update_run(r["id"], status="failed", finished_at=time.time(),
                                      error="worker stopped before the run finished (restart or crash)")

    async def save_persona_run(self, run_id, persona_run):
        data = {k: v for k, v in persona_run.items() if k != "events"}
        self._write(self.root / run_id / persona_run["persona"] / "result.json", data)

    async def add_step(self, run_id, persona_id, event):
        path = self.root / run_id / persona_id / "events.json"
        events = [e for e in self._read(path, []) if e["step"] != event["step"]]
        self._write(path, events + [event])

    async def get_persona_runs(self, run_id):
        return [{**self._read(f), "events": self._read(f.parent / "events.json", [])}
                for f in sorted((self.root / run_id).glob("*/result.json"))]

    async def save_screenshot(self, run_id, persona_id, name, data):
        path = self.root / run_id / persona_id / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def get_screenshot(self, run_id, persona_id, name):
        path = self.root / run_id / persona_id / name
        return path.read_bytes() if path.is_file() else None

    async def save_report(self, run_id, report):
        self._write(self.root / run_id / "findings.json", report)

    async def get_report(self, run_id):
        return self._read(self.root / run_id / "findings.json")

    async def save_review(self, run_id, finding_id, review):
        async with self._lock:
            path = self.root / run_id / "reviews.json"
            self._write(path, {**self._read(path, {}), finding_id: review})

    async def get_reviews(self, run_id):
        return self._read(self.root / run_id / "reviews.json", {})

    # --- digital twins: one folder per twin under _twins/ ---
    def _twin_file(self, twin_id: str, name: str) -> Path:
        return self.root / "_twins" / twin_id / f"{name}.json"

    async def create_twin(self, twin, version):
        async with self._lock:
            if self._twin_file(twin["id"], "twin").exists():
                return False
            self._write(self._twin_file(twin["id"], "versions"), [version])
            self._write(self._twin_file(twin["id"], "twin"), twin)  # written last: marks the twin complete
            return True

    async def get_twin(self, twin_id):
        return self._read(self._twin_file(twin_id, "twin"))

    async def list_twins(self):
        twins = [self._read(f) for f in self.root.glob("_twins/*/twin.json")]
        return sorted(twins, key=lambda t: (t["created_at"], t["id"]))

    async def add_twin_version(self, twin_id, expected_version, version):
        async with self._lock:
            twin = self._read(self._twin_file(twin_id, "twin"))
            if not twin or twin["current_version"] != expected_version or version["version"] != expected_version + 1:
                return False
            path = self._twin_file(twin_id, "versions")
            kept = [v for v in self._read(path, []) if v["version"] <= expected_version]
            self._write(path, kept + [version])
            self._write(self._twin_file(twin_id, "twin"), {
                **twin, "current_version": version["version"], "profile": version["profile"],
                "updated_at": version["created_at"]})
            return True

    async def set_twin_flags(self, twin_id, fields):
        async with self._lock:
            path = self._twin_file(twin_id, "twin")
            self._write(path, {**self._read(path), **fields})

    async def get_twin_versions(self, twin_id):
        return self._read(self._twin_file(twin_id, "versions"), [])

    async def add_observations(self, observations):
        async with self._lock:
            for twin_id in {o["twin_id"] for o in observations}:
                path = self._twin_file(twin_id, "observations")
                rows = self._read(path, [])
                known = {o["id"] for o in rows}
                self._write(path, rows + [o for o in observations if o["twin_id"] == twin_id and o["id"] not in known])

    async def list_observations(self, twin_id):
        return self._read(self._twin_file(twin_id, "observations"), [])

    async def update_observation(self, observation):
        async with self._lock:
            path = self._twin_file(observation["twin_id"], "observations")
            self._write(path, [observation if o["id"] == observation["id"] else o for o in self._read(path, [])])

    async def save_twin_metrics(self, row):
        async with self._lock:
            path = self._twin_file(row["twin_id"], "metrics")
            rows = [m for m in self._read(path, []) if m["run_id"] != row["run_id"]]
            self._write(path, rows + [row])

    async def list_twin_metrics(self, twin_id):
        return self._read(self._twin_file(twin_id, "metrics"), [])

    async def add_proposal_decision(self, proposal):
        async with self._lock:
            path = self._twin_file(proposal["twin_id"], "proposals")
            rows = self._read(path, [])
            if any(p["id"] == proposal["id"] for p in rows):
                return False
            self._write(path, rows + [proposal])
            return True

    async def list_proposal_decisions(self, twin_id):
        return self._read(self._twin_file(twin_id, "proposals"), [])

    # --- records: one file per kind under _records/ ---
    def _records_file(self, kind: str) -> Path:
        return self.root / "_records" / f"{kind}.json"

    async def save_record(self, kind, record):
        async with self._lock:
            path = self._records_file(kind)
            self._write(path, {**self._read(path, {}), record["id"]: record})

    async def get_record(self, kind, record_id):
        return self._read(self._records_file(kind), {}).get(record_id)

    async def list_records(self, kind):
        return sorted(self._read(self._records_file(kind), {}).values(), key=lambda r: (r["created_at"], r["id"]))

    async def delete_record(self, kind, record_id):
        async with self._lock:
            path = self._records_file(kind)
            self._write(path, {k: v for k, v in self._read(path, {}).items() if k != record_id})

    async def close(self):
        pass
