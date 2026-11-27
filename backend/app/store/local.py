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

    async def close(self):
        pass
