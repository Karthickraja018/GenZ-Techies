"""Cross-persona issue clusters (M15) and Jira export (REPORT-12, SET-09)."""
import asyncio
import re
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import aggregate, integrations, llm_keys, security
from .auth import Principal, audit, owner, principal, writer
from .projects import project
from .routes import _report, _run, run_workspace

router = APIRouter()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ClusterReview(Strict):
    status: Literal["pending", "accepted", "rejected", "resolved", "verified"]
    comment: str = Field("", max_length=1000)
    title: str | None = Field(None, min_length=1, max_length=160)
    remove_findings: list[str] = Field(default_factory=list, max_length=50)
    restore_findings: list[str] = Field(default_factory=list, max_length=50)


class JiraSettings(Strict):
    base_url: str = Field(min_length=10, max_length=200)
    email: str = Field(min_length=3, max_length=200)
    project_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,19}$")
    issue_type: str = Field("Bug", min_length=1, max_length=40)
    api_token: str | None = Field(None, min_length=8, max_length=400)


class JiraExport(Strict):
    finding_ids: list[str] = Field(min_length=1, max_length=25)
    again: bool = Field(False, description="Create a new issue even for a finding that already has one.")


async def _aggregation(request: Request, run_id: str, who: Principal) -> dict:
    run = await _run(request, run_id, who)
    store = request.app.state.store
    record = await store.get_record("aggregation", run_id)
    if record is None:
        if run["status"] != "done":
            raise HTTPException(409, "clusters are built when the run has finished")
        if who.role == "viewer":  # building calls the model: only people who may make changes cause that
            raise HTTPException(409, "the clusters of this run have not been built yet; a member can build them")
        record = await _build(request, run, await _report(request, run_id, who))
    return record


async def _build(request: Request, run: dict, report: dict, force: bool = False) -> dict:
    store = request.app.state.store
    gateway = await llm_keys.gateway_for(store, request.app.state.gateway, run_workspace(run))
    try:
        return await aggregate.aggregate(store, run, report, gateway, force)
    except aggregate.AggregationError as e:
        raise HTTPException(503, str(e))


async def _reviewed(store, record: dict) -> list[dict]:
    reviews = await asyncio.gather(*(store.get_record("cluster_review", c["id"]) for c in record["clusters"]))
    return [aggregate.with_reviews(c, r) for c, r in zip(record["clusters"], reviews)]


@router.post("/api/runs/{run_id}/aggregate")
async def run_aggregate(run_id: str, request: Request, force: bool = False, who: Principal = Depends(writer)):
    """Batch synthesis. Reuses the stored result when the findings have not changed (no LLM call)."""
    run = await _run(request, run_id, who)
    if run["status"] != "done":
        raise HTTPException(409, "the run has not finished")
    record = await _build(request, run, await _report(request, run_id, who), force)
    await audit(request.app.state.store, who, "clusters.built", f"run:{run_id}",
                "reused" if record["reused"] else f"{len(record['clusters'])} clusters, {record['llm_call_count']} LLM calls")
    return {k: v for k, v in record.items() if k != "clusters"} | {"clusters": len(record["clusters"])}


@router.get("/api/runs/{run_id}/issue-clusters")
async def list_clusters(run_id: str, request: Request, who: Principal = Depends(principal)):
    record = await _aggregation(request, run_id, who)
    return {**{k: v for k, v in record.items() if k != "clusters"},
            "clusters": await _reviewed(request.app.state.store, record)}


async def _cluster(request: Request, cluster_id: str, who: Principal) -> tuple[dict, dict]:
    run_id, sep, _ = cluster_id.rpartition("--")
    if not sep or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}--[0-9a-f]{10}", cluster_id):
        raise HTTPException(404, "cluster not found")
    record = await _aggregation(request, run_id, who)
    cluster = next((c for c in record["clusters"] if c["id"] == cluster_id), None)
    if not cluster:
        raise HTTPException(404, "cluster not found (the findings may have changed; rebuild the clusters)")
    return record, cluster


@router.get("/api/issue-clusters/{cluster_id}")
async def get_cluster(cluster_id: str, request: Request, who: Principal = Depends(principal)):
    record, cluster = await _cluster(request, cluster_id, who)
    store = request.app.state.store
    report = await _report(request, record["run_id"], who)
    by_id = {f["id"]: f for f in report["findings"]}
    view = aggregate.with_reviews(cluster, await store.get_record("cluster_review", cluster_id))
    return {**view, "findings": [by_id[m["finding_id"]] for m in cluster["members"] if m["finding_id"] in by_id],
            "aggregation": {k: record[k] for k in ("aggregation_version", "input_fingerprint", "completed_at",
                                                   "llm_call_count")}}


@router.patch("/api/issue-clusters/{cluster_id}/review")
async def review_cluster(cluster_id: str, body: ClusterReview, request: Request, who: Principal = Depends(writer)):
    """Changes the cluster only: member findings keep their own reviews and evidence (AGG-09, AGG-14)."""
    _, cluster = await _cluster(request, cluster_id, who)
    if body.status == "rejected" and not body.comment:
        raise HTTPException(422, "say why the cluster is rejected")
    store = request.app.state.store
    review = await store.get_record("cluster_review", cluster_id) or {
        "id": cluster_id, "created_at": time.time(), "history": [], "removed_findings": []}
    members = {m["finding_id"] for m in cluster["members"]}
    unknown = set(body.remove_findings + body.restore_findings) - members
    if unknown:
        raise HTTPException(400, f"not members of this cluster: {', '.join(sorted(unknown))}")
    removed = (set(review["removed_findings"]) | set(body.remove_findings)) - set(body.restore_findings)
    if removed == members:
        raise HTTPException(400, "a cluster needs at least one finding; reject it instead")
    entry = {"status": body.status, "comment": body.comment, "title": body.title, "removed": body.remove_findings,
             "restored": body.restore_findings, "by": who.actor, "at": time.time()}
    review = {**review, "status": body.status, "title": body.title or review.get("title"),
              "removed_findings": sorted(removed), "history": [*review["history"], entry]}
    await store.save_record("cluster_review", review)
    await audit(store, who, f"cluster.{body.status}", f"cluster:{cluster_id}", body.comment)
    return aggregate.with_reviews(cluster, review)


@router.get("/api/projects/{project_id}/recurring-issues")
async def recurring(project_id: str, request: Request, who: Principal = Depends(principal)):
    """Clusters that reappear across runs of a project, by journey and version (AGG-15)."""
    await project(request, project_id, who)
    store = request.app.state.store
    runs = await store.list_runs(20, workspace_id=who.workspace_id, project_id=project_id, status="done")
    latest = {}
    seen: list[dict] = []
    runs.sort(key=lambda r: r["created_at"])
    records = await asyncio.gather(*(store.get_record("aggregation", r["id"]) for r in runs))
    for run, record in zip(runs, records):
        if not record:
            continue
        journey = run["request"]["journey"]
        latest[journey] = run["id"]
        for c in record["clusters"]:
            keys = set(c["key"])  # the same problem keeps its finding key across runs
            entry = next((e for e in seen if e["journey"] == journey and e["keys"] & keys), None)
            if entry is None:
                entry = {"title": c["title"], "journey": journey, "keys": set(), "occurrences": []}
                seen.append(entry)
            entry["keys"] |= keys
            entry["occurrences"].append({"run_id": run["id"], "cluster_id": c["id"], "version": run["request"]["version"],
                                         "participants": c["frequency"]["participants"], "at": run["created_at"]})
    out = []
    for entry in seen:
        journey, found_in = entry.pop("journey"), {o["run_id"] for o in entry["occurrences"]}
        if len(found_in) < 2:
            continue
        del entry["keys"]
        last = entry["occurrences"][-1]
        out.append({**entry, "journey": journey, "runs": len(found_in),
                    "versions": sorted({o["version"] for o in entry["occurrences"]}),
                    "in_latest_run": last["run_id"] == latest.get(journey),
                    "note": None if last["run_id"] == latest.get(journey) else
                    "not seen in the latest run of this journey: may be fixed, verify before closing"})
    return sorted(out, key=lambda e: (-e["runs"], e["title"]))


# --- Jira ---

@router.get("/api/integrations/jira")
async def jira_settings(request: Request, who: Principal = Depends(principal)):
    return integrations.public(await request.app.state.store.get_record("integration",
                                                                        integrations.jira_id(who.workspace_id)))


@router.put("/api/integrations/jira")
async def save_jira(body: JiraSettings, request: Request, who: Principal = Depends(owner)):
    store = request.app.state.store
    try:
        await security.check_url(body.base_url.rstrip("/"))
    except security.UnsafeURL as e:
        raise HTTPException(400, str(e))
    if not body.base_url.startswith("https://"):
        raise HTTPException(400, "Jira must be reached over https")
    old = await store.get_record("integration", integrations.jira_id(who.workspace_id))
    if not body.api_token and not old:
        raise HTTPException(400, "an API token is required")
    try:
        sealed = security.encrypt(body.api_token) if body.api_token else old["token_enc"]
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    record = {"id": integrations.jira_id(who.workspace_id), "workspace_id": who.workspace_id,
              "base_url": body.base_url.rstrip("/"), "email": body.email, "project_key": body.project_key,
              "issue_type": body.issue_type, "token_enc": sealed,
              "token_hint": security.mask(body.api_token) if body.api_token else old["token_hint"],
              "updated_by": who.name, "updated_at": time.time(), "created_at": (old or {}).get("created_at", time.time())}
    await store.save_record("integration", record)
    await audit(store, who, "integration.jira.saved", "integration:jira", "token replaced" if body.api_token else "")
    return integrations.public(record)


@router.post("/api/runs/{run_id}/jira")
async def export_to_jira(run_id: str, body: JiraExport, request: Request, who: Principal = Depends(writer)):
    """One issue per accepted finding; per-ticket results (REPORT-12, REPORT-13)."""
    store = request.app.state.store
    settings = await store.get_record("integration", integrations.jira_id(who.workspace_id))
    if not settings:
        raise HTTPException(400, "Jira is not connected; a workspace owner can set it up under Settings")
    run = await _run(request, run_id, who)
    report = await _report(request, run_id, who)
    by_id = {f["id"]: f for f in report["findings"]}
    missing = [i for i in body.finding_ids if i not in by_id]
    if missing:
        raise HTTPException(404, f"unknown findings: {', '.join(missing)}")
    not_accepted = [i for i in body.finding_ids if by_id[i]["review_status"] != "accepted"]
    if not_accepted:
        raise HTTPException(400, f"only accepted findings can be exported: {', '.join(not_accepted)}")
    origin = request.headers.get("origin") or ""
    made = {t["finding_id"]: t for t in await store.list_records("jira_ticket", contains={"run_id": run_id})}
    todo = [i for i in body.finding_ids if body.again or i not in made]
    created = await integrations.export(settings, run, [by_id[i] for i in todo],
                                        lambda f: f"{origin}/runs/{run_id}/findings?finding={f['id']}")
    for r in created:  # remember each ticket, so exporting again skips it instead of duplicating it
        if r["ok"]:
            await store.save_record("jira_ticket", {"id": f"{run_id}--{r['finding_id']}", "run_id": run_id,
                                                    "finding_id": r["finding_id"], "key": r["key"], "url": r["url"],
                                                    "workspace_id": who.workspace_id, "created_at": time.time(),
                                                    "created_by": who.name})
    fresh = {r["finding_id"]: r for r in created}
    results = [fresh[i] if i in fresh else {"finding_id": i, "ok": True, "key": made[i]["key"], "url": made[i]["url"],
                                            "already_exported": True} for i in body.finding_ids]
    ok = sum(r["ok"] and not r.get("already_exported") for r in results)
    skipped = sum(bool(r.get("already_exported")) for r in results)
    await audit(store, who, "export.jira", f"run:{run_id}", f"{ok} created, {skipped} already exported, "
                f"{sum(not r['ok'] for r in results)} failed: " + ", ".join(r.get("key") or r["finding_id"] for r in results))
    return {"results": results, "created": ok, "already_exported": skipped, "failed": sum(not r["ok"] for r in results)}
