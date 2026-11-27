"""Supabase over its REST APIs (PostgREST + Storage). Schema: backend/supabase/schema.sql.

Uses the secret / service_role key, which bypasses row-level security: backend only, never the frontend.
"""
import asyncio
import time

import httpx

BUCKET = "screenshots"


class StoreError(RuntimeError):
    pass


class SupabaseStore:
    def __init__(self, url: str, key: str, client: httpx.AsyncClient | None = None, retry_delay: float = 1.0):
        self.url = url.rstrip("/")
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self.client = client or httpx.AsyncClient(timeout=30)
        self.retry_delay = retry_delay

    async def _request(self, method: str, path: str, *, headers=None, allow=(), **kwargs) -> httpx.Response:
        """All calls here are safe to repeat (reads, upserts, idempotent updates), except claim_run."""
        attempts = 1 if path.endswith("/rpc/claim_run") else 3
        for attempt in range(1, attempts + 1):
            try:
                resp = await self.client.request(method, self.url + path, headers={**self.headers, **(headers or {})},
                                                 **kwargs)
            except httpx.HTTPError as e:
                error = f"{type(e).__name__}: {e}"
            else:
                if resp.status_code < 300 or resp.status_code in allow:
                    return resp
                error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                if resp.status_code < 500 and resp.status_code != 429:
                    raise StoreError(f"supabase {method} {path}: {error}")
            if attempt < attempts:
                await asyncio.sleep(self.retry_delay * attempt)
        raise StoreError(f"supabase {method} {path}: {error}")

    async def _select(self, table: str, **params) -> list[dict]:
        return (await self._request("GET", f"/rest/v1/{table}", params=params)).json()

    async def _upsert(self, table: str, row: dict, on_conflict: str):
        await self._request("POST", f"/rest/v1/{table}", params={"on_conflict": on_conflict}, json=row,
                            headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    async def _patch(self, table: str, fields: dict, **params):
        await self._request("PATCH", f"/rest/v1/{table}", params=params, json=fields,
                            headers={"Prefer": "return=minimal"})

    async def create_run(self, run):
        await self._upsert("runs", run, "id")

    async def get_run(self, run_id):
        rows = await self._select("runs", id=f"eq.{run_id}", select="*")
        return rows[0] if rows else None

    async def list_runs(self, limit=50):
        return await self._select("runs", select="*", order="created_at.desc", limit=limit)

    async def update_run(self, run_id, **fields):
        await self._patch("runs", fields, id=f"eq.{run_id}")

    async def claim_run(self, worker):
        rows = (await self._request("POST", "/rest/v1/rpc/claim_run", json={"worker": worker})).json()
        return rows[0] if rows else None

    async def fail_stale_runs(self, older_than_s):
        await self._patch(
            "runs", {"status": "failed", "finished_at": time.time(),
                     "error": "worker stopped before the run finished (restart or crash)"},
            status="in.(running,analyzing)", heartbeat_at=f"lt.{time.time() - older_than_s}")

    async def save_persona_run(self, run_id, persona_run):
        row = {"run_id": run_id, "persona_id": persona_run["persona"],
               "data": {k: v for k, v in persona_run.items() if k != "events"}}
        await self._upsert("persona_runs", row, "run_id,persona_id")

    async def add_step(self, run_id, persona_id, event):
        await self._upsert("steps", {"run_id": run_id, "persona_id": persona_id, "step": event["step"], "data": event},
                           "run_id,persona_id,step")

    async def get_persona_runs(self, run_id):
        personas, steps = await asyncio.gather(
            self._select("persona_runs", run_id=f"eq.{run_id}", select="persona_id,data", order="persona_id"),
            self._select("steps", run_id=f"eq.{run_id}", select="persona_id,data", order="persona_id,step"))
        return [{**p["data"], "events": [s["data"] for s in steps if s["persona_id"] == p["persona_id"]]}
                for p in personas]

    async def save_screenshot(self, run_id, persona_id, name, data):
        await self._request("POST", f"/storage/v1/object/{BUCKET}/{run_id}/{persona_id}/{name}", content=data,
                            headers={"Content-Type": "image/jpeg", "x-upsert": "true"})

    async def get_screenshot(self, run_id, persona_id, name):
        resp = await self._request("GET", f"/storage/v1/object/{BUCKET}/{run_id}/{persona_id}/{name}",
                                   allow=(400, 404))  # Storage reports a missing object as 400 or 404
        return resp.content if resp.status_code == 200 else None

    async def save_report(self, run_id, report):
        await self._upsert("reports", {"run_id": run_id, "data": report}, "run_id")

    async def get_report(self, run_id):
        rows = await self._select("reports", run_id=f"eq.{run_id}", select="data")
        return rows[0]["data"] if rows else None

    async def save_review(self, run_id, finding_id, review):
        await self._upsert("reviews", {"run_id": run_id, "finding_id": finding_id, "data": review},
                           "run_id,finding_id")

    async def get_reviews(self, run_id):
        rows = await self._select("reviews", run_id=f"eq.{run_id}", select="finding_id,data")
        return {r["finding_id"]: r["data"] for r in rows}

    async def close(self):
        await self.client.aclose()
