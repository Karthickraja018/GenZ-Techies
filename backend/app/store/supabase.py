"""Supabase over its REST APIs (PostgREST + Storage). Schema: backend/supabase/schema.sql.

Uses the secret / service_role key, which bypasses row-level security: backend only, never the frontend.
"""
import asyncio
import copy
import json
import os
import time

import httpx

BUCKET = "screenshots"
NOT_REPEATABLE = ("/rpc/claim_run", "/rpc/create_twin", "/rpc/add_twin_version")
# Read by every signed-in request. Writes through this store clear them at once; the age limit only bounds
# changes made by another process (a script, a second server).
CACHED_KINDS = ("session", "user", "workspace")
CACHE_S = 15.0
# PostgREST returns at most the project's "Max rows" per request (1,000 by default), silently cutting the rest.
# Lists are read page by page; if your project allows fewer rows, set SUPABASE_PAGE_SIZE to that number.
PAGE = max(1, int(os.environ.get("SUPABASE_PAGE_SIZE", "1000")))
# Reuse connections between page clicks: a new TLS handshake costs several round trips.
LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=60)


class StoreError(RuntimeError):
    pass


class SupabaseStore:
    def __init__(self, url: str, key: str, client: httpx.AsyncClient | None = None, retry_delay: float = 1.0):
        self.url = url.rstrip("/")
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self.client = client or httpx.AsyncClient(timeout=30, limits=LIMITS)
        self.retry_delay = retry_delay
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._writes = {kind: 0 for kind in CACHED_KINDS}

    async def _request(self, method: str, path: str, *, headers=None, allow=(), **kwargs) -> httpx.Response:
        """All calls here are safe to repeat (reads, upserts, idempotent updates), except the NOT_REPEATABLE RPCs."""
        attempts = 1 if path.endswith(NOT_REPEATABLE) else 3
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
        """All matching rows, read in pages so that no list is cut at the server's row cap. Give an `order`: a page
        boundary needs a stable one. `limit` still bounds the total."""
        limit = params.pop("limit", None)
        rows: list[dict] = []
        while limit is None or len(rows) < limit:
            want = PAGE if limit is None else min(PAGE, limit - len(rows))
            page = (await self._request("GET", f"/rest/v1/{table}",
                                        params={**params, "limit": want, "offset": len(rows)})).json()
            rows += page
            if len(page) < want:
                break
        return rows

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

    async def list_runs(self, limit=50, *, workspace_id=None, project_id=None, status=None, before=None):
        params = {"select": "*", "order": "created_at.desc,id", "limit": limit}
        if workspace_id == "default":  # runs from before workspaces existed have none
            params["or"] = "(request->>workspace_id.eq.default,request->>workspace_id.is.null)"
        elif workspace_id:
            params["request->>workspace_id"] = f"eq.{workspace_id}"
        if project_id:
            params["request->>project_id"] = f"eq.{project_id}"
        if status:
            params["status"] = f"eq.{status}"
        if before is not None:
            params["created_at"] = f"lt.{before}"
        return await self._select("runs", **params)

    async def delete_run(self, run_id):
        await self._delete_screenshots(run_id)
        await self._request("DELETE", "/rest/v1/runs", params={"id": f"eq.{run_id}"},
                            headers={"Prefer": "return=minimal"})  # participants, steps, report, reviews cascade

    async def _delete_screenshots(self, run_id: str):
        """Best effort: a leftover image is harmless, a failed delete must not stop the run's rows from going."""
        try:
            folders = (await self._request("POST", f"/storage/v1/object/list/{BUCKET}",
                                           json={"prefix": run_id, "limit": 200})).json()
            paths = []
            for folder in folders:
                inner = (await self._request("POST", f"/storage/v1/object/list/{BUCKET}",
                                             json={"prefix": f"{run_id}/{folder['name']}", "limit": 1000})).json()
                paths += [f"{run_id}/{folder['name']}/{o['name']}" for o in inner]
            for start in range(0, len(paths), 100):
                await self._request("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": paths[start:start + 100]})
        except StoreError as e:
            import logging
            logging.getLogger("store").warning("screenshots of run %s were not all deleted: %s", run_id, e)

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

    # --- digital twins (supabase/migrations/002_behavioural_intelligence.sql) ---
    async def _rpc(self, name: str, **args):
        return (await self._request("POST", f"/rest/v1/rpc/{name}", json=args)).json()

    async def create_twin(self, twin, version):
        return await self._rpc("create_twin", p_twin=twin, p_version=version)

    async def delete_twin(self, twin_id):
        for table in ("twin_proposals", "twin_metrics", "behaviour_observations", "twin_versions"):
            await self._request("DELETE", f"/rest/v1/{table}", params={"twin_id": f"eq.{twin_id}"},
                                headers={"Prefer": "return=minimal"})
        await self._request("DELETE", "/rest/v1/digital_twins", params={"id": f"eq.{twin_id}"},
                            headers={"Prefer": "return=minimal"})

    async def get_twin(self, twin_id):
        rows = await self._select("digital_twins", id=f"eq.{twin_id}", select="data")
        return rows[0]["data"] if rows else None

    async def list_twins(self):
        return [r["data"] for r in await self._select("digital_twins", select="data", order="created_at,id")]

    async def add_twin_version(self, twin_id, expected_version, version):
        return await self._rpc("add_twin_version", p_twin_id=twin_id, p_expected=expected_version, p_version=version)

    async def set_twin_flags(self, twin_id, fields):
        twin = await self.get_twin(twin_id)
        if twin:
            await self._patch("digital_twins", {"data": {**twin, **fields}}, id=f"eq.{twin_id}")

    async def get_twin_versions(self, twin_id):
        rows = await self._select("twin_versions", twin_id=f"eq.{twin_id}", select="data", order="version")
        return [r["data"] for r in rows]

    async def add_observations(self, observations):
        if not observations:
            return
        rows = [{"id": o["id"], "twin_id": o["twin_id"], "run_id": o["run_id"],
                 "observation_type": o["observation_type"], "validation_status": o["validation_status"],
                 "data": o, "created_at": o["created_at"]} for o in observations]
        await self._request("POST", "/rest/v1/behaviour_observations", params={"on_conflict": "id"}, json=rows,
                            headers={"Prefer": "resolution=ignore-duplicates,return=minimal"})

    async def list_observations(self, twin_id):
        rows = await self._select("behaviour_observations", twin_id=f"eq.{twin_id}", select="data",
                                  order="created_at.desc,id", limit=1000)
        return [r["data"] for r in rows]

    async def update_observation(self, observation):
        await self._patch("behaviour_observations",
                          {"validation_status": observation["validation_status"], "data": observation},
                          id=f"eq.{observation['id']}")

    async def save_twin_metrics(self, row):
        await self._upsert("twin_metrics", {"twin_id": row["twin_id"], "run_id": row["run_id"], "data": row,
                                            "created_at": row["created_at"]}, "twin_id,run_id")

    async def list_twin_metrics(self, twin_id):
        rows = await self._select("twin_metrics", twin_id=f"eq.{twin_id}", select="data",
                                  order="created_at.desc", limit=200)
        return [r["data"] for r in rows]

    async def add_proposal_decision(self, proposal):
        resp = await self._request(
            "POST", "/rest/v1/twin_proposals", params={"on_conflict": "id"},
            json={"id": proposal["id"], "twin_id": proposal["twin_id"], "status": proposal["status"], "data": proposal},
            headers={"Prefer": "resolution=ignore-duplicates,return=representation"})
        return bool(resp.json())

    async def list_proposal_decisions(self, twin_id):
        rows = await self._select("twin_proposals", twin_id=f"eq.{twin_id}", select="data")
        return [r["data"] for r in rows]

    # --- records (supabase/migrations/003_records.sql) ---
    def _forget(self, kind: str):
        if kind in CACHED_KINDS:
            self._writes[kind] += 1
            self._cache = {k: v for k, v in self._cache.items() if k[0] != kind}

    async def save_record(self, kind, record):
        self._forget(kind)
        try:
            await self._upsert("records", {"kind": kind, "id": record["id"], "data": record,
                                           "created_at": record["created_at"]}, "kind,id")
        finally:  # even a failed write may have reached the database
            self._forget(kind)

    async def _cached(self, key: tuple, load):
        """`load()` for slow-changing record kinds, remembered for CACHE_S. Callers get their own copy."""
        kind = key[0]
        if kind not in CACHED_KINDS:
            return await load()
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_S:
            return copy.deepcopy(hit[1])
        writes, started = self._writes[kind], time.monotonic()
        value = await load()
        if value is not None and writes == self._writes[kind]:  # not overtaken by a write
            self._cache[key] = (started, value)
        return copy.deepcopy(value)

    async def create_record(self, kind, record):
        self._forget(kind)
        try:
            resp = await self._request(
                "POST", "/rest/v1/records", params={"on_conflict": "kind,id"},
                json={"kind": kind, "id": record["id"], "data": record, "created_at": record["created_at"]},
                headers={"Prefer": "resolution=ignore-duplicates,return=representation"})
            return bool(resp.json())
        finally:
            self._forget(kind)

    async def replace_record(self, kind, record, expected_rev):
        self._forget(kind)
        params = {"kind": f"eq.{kind}", "id": f"eq.{record['id']}"}
        if expected_rev:
            params["data->>rev"] = f"eq.{expected_rev}"
        else:  # never revised: no rev yet, or 0
            params["or"] = "(data->>rev.is.null,data->>rev.eq.0)"
        try:
            resp = await self._request("PATCH", "/rest/v1/records", params=params,
                                       json={"data": {**record, "rev": expected_rev + 1}},
                                       headers={"Prefer": "return=representation"})
            return bool(resp.json())
        finally:
            self._forget(kind)

    async def get_record(self, kind, record_id):
        async def load():
            rows = await self._select("records", kind=f"eq.{kind}", id=f"eq.{record_id}", select="data")
            return rows[0]["data"] if rows else None

        return await self._cached((kind, record_id), load)

    async def list_records(self, kind, *, workspace_id=None, contains=None, latest=None):
        params = {"kind": f"eq.{kind}", "select": "data", "order": "created_at,id"}
        if latest:  # the newest N, read newest first and handed back oldest first
            params.update(order="created_at.desc,id.desc", limit=latest)
        if workspace_id == "default":  # records from before workspaces existed have none
            params["or"] = "(data->>workspace_id.eq.default,data->>workspace_id.is.null)"
        elif workspace_id:
            params["data->>workspace_id"] = f"eq.{workspace_id}"
        if contains:
            params["data"] = "cs." + json.dumps(contains, separators=(",", ":"))

        async def load():
            rows = [r["data"] for r in await self._select("records", **params)]
            return rows[::-1] if latest else rows

        if workspace_id or contains or latest:  # filtered by the database, so not cached
            return await load()
        return await self._cached((kind, None), load)

    async def delete_record(self, kind, record_id):
        self._forget(kind)
        try:
            await self._request("DELETE", "/rest/v1/records", params={"kind": f"eq.{kind}", "id": f"eq.{record_id}"},
                                headers={"Prefer": "return=minimal"})
        finally:
            self._forget(kind)

    # Each probe reads one row of something a migration adds; a missing table or column is a 4xx from PostgREST.
    SCHEMA_PROBES = (
        ("runs", "id", "backend/supabase/schema.sql"),
        ("digital_twins", "id", "migration 002_behavioural_intelligence.sql"),
        ("records", "kind", "migration 003_records.sql"),
        ("runs", "cancel_requested", "migration 005_cancel_requested.sql (cancelling runs fails without it)"),
    )

    async def schema_problems(self):
        problems = []
        for table, column, needed in self.SCHEMA_PROBES:
            try:
                await self._request("GET", f"/rest/v1/{table}", params={"select": column, "limit": 1})
            except StoreError as e:
                if "HTTP 4" in str(e):  # the table or column does not exist (a 5xx or a timeout says nothing)
                    problems.append(f"{table}.{column} is missing: run {needed}")
                else:
                    raise
        return problems

    async def close(self):
        await self.client.aclose()
