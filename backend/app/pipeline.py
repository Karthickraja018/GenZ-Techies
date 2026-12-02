"""Execute one claimed run: participants -> findings -> knowledge links -> clusters, persisting progress.

The run request is a frozen snapshot: participants (twin versions), journey definition, target URL and
the pre-run briefing. External targets get a request guard that blocks private addresses on every
request, including redirects. A cancel request stops future actions and keeps recorded evidence.
"""
import asyncio
import logging
import os
import time
from urllib.parse import urlsplit

import httpx
from playwright.async_api import async_playwright

from . import aggregate, config, findings, knowledge, llm_keys, security
from .agent.agent import run_persona
from .egress import EgressProxy
from .findings.digest import usable_events
from .agent.deciders import LLMDecider
from .llm import ledger as ledgers
from .behaviour import memory
from .store import Store

log = logging.getLogger("pipeline")
BROWSER_ARGS = ["--disable-dev-shm-usage", "--disable-gpu"]  # small containers
# Never let the browser open a direct UDP route around the egress proxy (WebRTC).
EGRESS_ARGS = ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
               "--webrtc-ip-handling-policy=disable_non_proxied_udp"]
CANCEL_POLL_S = 2.0
HEARTBEAT_S = 30
SUMMARY_KEYS = ("persona", "journey", "outcome", "reason", "steps", "duration_s")


async def _heartbeat(store: Store, run_id: str):
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            await store.update_run(run_id, heartbeat_at=time.time())
        except Exception as e:
            log.warning("heartbeat failed: %s", e)


async def _ground_truth(base_url: str, session: str) -> dict | None:
    """Demo shop only: how many orders did the server record for this participant?"""
    parts = urlsplit(base_url)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{parts.scheme}://{parts.netloc}/demo-api/orders", params={"session": session})
            resp.raise_for_status()
            return {"orders": resp.json()["count"], "source": "demo backend order count", "session": session}
    except Exception as e:
        log.warning("ground truth unavailable: %s", e)
        return None


async def _run_personas(store, run, personas, journey, decider, base_url, external: bool,
                        allowed_hosts: list[str] | None = None) -> list[dict]:
    """Every participant's result. A failure of one participant (storage, browser) never discards the others."""
    run_id = run["id"]
    # one persona at a time by default: the Render free plan has 512 MB of RAM
    slots = asyncio.Semaphore(max(1, int(os.environ.get("MAX_CONCURRENT_PERSONAS", "1"))))
    guard = security.HostGuard() if external else None
    sites = security.site_hosts(base_url, allowed_hosts) if external else None
    # External sites are reached through the egress proxy, which refuses non-public addresses on every connection
    # (redirects, scripts and WebSockets included). Only a local demo may switch it off, with ALLOW_PRIVATE_TARGETS.
    egress = await EgressProxy().start() if external and not security.private_targets_allowed() else None

    async def cancelled() -> bool:
        current = await store.get_run(run_id)
        return bool(current and current.get("cancel_requested"))

    async def session_of(browser, persona) -> dict:
        pid = persona["id"]
        base = {"persona": pid, "journey": journey["id"], "snapshot": persona,
                "outcome": None, "reason": "", "steps": 0, "duration_s": 0}
        if await cancelled():
            result = {**base, "outcome": "error", "reason": "run cancelled before this participant started",
                      "events": []}
            await store.save_persona_run(run_id, result)
            return result
        await store.save_persona_run(run_id, base)

        async def save_shot(name, data):
            await store.save_screenshot(run_id, pid, name, data)

        async def on_step(event):
            await store.add_step(run_id, pid, event)

        session = f"{run_id}.{pid}"
        options = {"should_stop": cancelled}
        if guard:
            options["guard"] = guard.allows
            options["allowed_hosts"] = sites
        else:
            options["headers"] = {"X-PP-Session": session}  # only ever sent to our own demo shop
        result = await run_persona(browser, persona, journey, decider, base_url, save_shot, on_step, options=options)
        blocked = [*(guard.blocked if guard else []), *(egress.blocked if egress else [])]
        if blocked:
            result["blocked_requests"] = blocked[:20]
        if not external:
            result["ground_truth"] = await _ground_truth(base_url, session)
        await store.save_persona_run(run_id, {**base, **result})
        return result

    async def one(browser, persona) -> dict:
        async with slots:
            try:
                return await session_of(browser, persona)
            except Exception as e:  # e.g. a storage error: this participant ends as an error, the others go on
                log.exception("participant %s failed", persona["id"])
                failed = {"persona": persona["id"], "journey": journey["id"], "snapshot": persona, "outcome": "error",
                          "reason": f"{type(e).__name__}: {e}"[:300], "steps": 0, "duration_s": 0, "events": []}
                try:
                    await store.save_persona_run(run_id, failed)
                except Exception:
                    log.exception("could not record the failure of participant %s", persona["id"])
                return failed

    try:
        async with async_playwright() as p:
            launch: dict = {"args": BROWSER_ARGS}
            if egress:
                launch = {"args": [*BROWSER_ARGS, *EGRESS_ARGS],
                          "proxy": {"server": egress.url, "bypass": "<-loopback>"}}  # loopback goes through it too
            browser = await p.chromium.launch(**launch)
            try:
                return list(await asyncio.gather(*(one(browser, x) for x in personas)))
            finally:
                await browser.close()
    finally:
        if egress:
            await egress.close()


class RunCancelled(Exception):
    """The user cancelled while the run was being analysed."""


async def _until_cancelled(store: Store, run_id: str, work):
    """Await `work`, but stop it within CANCEL_POLL_S of a cancel request. Evidence recorded so far is kept."""
    task = asyncio.ensure_future(work)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=CANCEL_POLL_S)
            if done:
                return task.result()
            if (await store.get_run(run_id) or {}).get("cancel_requested"):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise RunCancelled()
    except asyncio.CancelledError:
        task.cancel()
        raise


async def _stopped_results(store: Store, run_id: str, personas: list[dict], journey: dict, reason: str) -> list[dict]:
    """After the run time limit: what each participant recorded so far. Unfinished sessions end as errors,
    which are never findings, but the steps they did take are still evidence."""
    stored = {p["persona"]: p for p in await store.get_persona_runs(run_id)}
    results = []
    for persona in personas:
        row = stored.get(persona["id"]) or {"persona": persona["id"], "journey": journey["id"], "snapshot": persona,
                                            "outcome": None, "reason": "", "steps": 0, "duration_s": 0, "events": []}
        if not row.get("outcome"):
            row = {**row, "outcome": "error", "reason": reason, "steps": len(row.get("events", []))}
            await store.save_persona_run(run_id, row)
        results.append(row)
    return results


def journey_of(req: dict) -> dict:
    return req.get("journey_snapshot") or config.journeys()[req["journey"]]


def participants(req: dict) -> list[dict]:
    """The participants a run used, as frozen when it was created."""
    snapshots, brief = req.get("twin_snapshots"), req.get("briefing")
    if snapshots:
        personas = [{**snapshots[i]["persona"], "history_context": snapshots[i]["context"]} for i in req["twins"]]
    else:
        library = config.personas()
        personas = [library[i] for i in req["personas"]]
    return [{**p, "briefing": brief} if brief and brief.get("text") else p for p in personas]


async def analyse_and_save(store: Store, run: dict, results: list[dict], llm, partial: str | None = None) -> dict:
    """Findings, knowledge links and clusters for a finished run. Raises FindingsError when nothing was analysed.
    `partial` says why the evidence is incomplete; it is written into the report."""
    run_id = run["id"]
    try:
        earlier = await knowledge.earlier_issues(store, run)
    except Exception:
        log.exception("earlier issues unavailable for run %s", run_id)
        earlier = []

    async def load_shot(persona_id, name):
        return await store.get_screenshot(run_id, persona_id, name)

    people = {p["id"]: p for p in participants(run["request"])}
    report = await findings.build(results, journey_of(run["request"]), llm, people, earlier, load_shot)
    if partial:
        report["partial"] = partial
        report["warnings"] = [partial, *report.get("warnings", [])]
    try:
        report["knowledge"] = await knowledge.link_findings(store, run, report, results)
    except Exception:
        log.exception("knowledge linking failed for run %s", run_id)
    await store.save_report(run_id, report)
    try:
        await aggregate.aggregate(store, run, report, llm, force=True)
    except Exception:
        log.exception("aggregation failed for run %s", run_id)
    return report


async def reanalyse(store: Store, run: dict, gateway) -> dict:
    """New findings for a finished run from its stored evidence. No browser runs and no decision is repeated."""
    llm = await llm_keys.gateway_for(store, gateway, run["request"].get("workspace_id") or "default")
    results = [p for p in await store.get_persona_runs(run["id"]) if p.get("outcome")]
    ledger = ledgers.TokenLedger(kind="reanalysis")
    with ledgers.use(ledger):
        try:
            report = await analyse_and_save(store, run, results, llm)
        finally:
            await ledgers.save(store, run["id"], ledger)
    await store.update_run(run["id"], finding_count=report["total_findings"])
    return report


async def execute_run(store: Store, run: dict, gateway, base_url: str) -> None:
    """Never raises: failures are written to the run record. `base_url` is used for built-in targets."""
    with ledgers.use(ledgers.TokenLedger()) as ledger:
        await _execute(store, run, gateway, base_url, ledger)


async def _execute(store: Store, run: dict, gateway, base_url: str, ledger) -> None:
    run_id, req = run["id"], run["request"]
    beat = asyncio.create_task(_heartbeat(store, run_id))
    decider = None
    try:
        journey = journey_of(req)
        target = req.get("target")
        personas = participants(req)
        llm = await llm_keys.gateway_for(store, gateway, req.get("workspace_id") or "default")
        decider = LLMDecider(llm)
        limit = float(os.environ.get("RUN_TIMEOUT_S", "1800"))
        partial = None
        try:
            results = await asyncio.wait_for(
                _run_personas(store, run, personas, journey, decider, target["base_url"] if target else base_url,
                              external=bool(target), allowed_hosts=(target or {}).get("allowed_hosts")),
                timeout=limit)
        except asyncio.TimeoutError:  # keep what was recorded and analyse it, marked as incomplete
            partial = (f"The run time limit ({int(limit)} s) was reached. Sessions still in progress were stopped, "
                       "so these findings come from incomplete evidence.")
            results = await _stopped_results(store, run_id, personas, journey, "run time limit reached")
        summary = [{k: r[k] for k in SUMMARY_KEYS} for r in results]
        if (await store.get_run(run_id) or {}).get("cancel_requested"):
            await store.update_run(run_id, status="cancelled", summary=summary, finished_at=time.time())
            return
        await store.update_run(run_id, status="analyzing", summary=summary, heartbeat_at=time.time())

        # sessions that ended in a tool error but recorded real steps (a time limit, a lost model) are still evidence
        if all(r["outcome"] == "error" for r in results) and not any(usable_events(r) for r in results):
            raise RuntimeError(f"every persona hit an error, e.g. {results[0]['reason']}")
        if req.get("twin_snapshots"):
            try:  # learning from a run must never make the run itself fail
                await memory.record_run(store, run, results, journey)
            except Exception:
                log.exception("behaviour processing failed for run %s", run_id)
        report = await _until_cancelled(store, run_id,
                                        analyse_and_save(store, {**run, "summary": summary}, results, llm, partial))
        await store.update_run(run_id, status="done", finding_count=report["total_findings"], finished_at=time.time())
    except RunCancelled:  # asked for while the findings were being written: keep the evidence, write no report
        log.info("run %s cancelled during analysis", run_id)
        try:
            await store.update_run(run_id, status="cancelled", finished_at=time.time())
        except Exception:
            log.exception("could not record the cancellation of run %s", run_id)
    except Exception as e:
        log.exception("run %s failed", run_id)
        try:
            await store.update_run(run_id, status="failed", finished_at=time.time(),
                                   error=(f"{type(e).__name__}: {e}")[:400])
        except Exception:
            log.exception("could not record the failure of run %s", run_id)
    finally:
        beat.cancel()
        try:
            await ledgers.save(store, run_id, ledger, getattr(decider, "notes", None))
        except Exception:
            log.exception("token usage of run %s was not saved", run_id)
