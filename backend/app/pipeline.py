"""Execute one claimed run: personas -> findings -> report, persisting progress as it happens."""
import asyncio
import logging
import os
import time

from playwright.async_api import async_playwright

from . import config, findings
from .agent.agent import run_persona
from .agent.deciders import LLMDecider, MockDecider
from .behaviour import memory
from .store import Store

log = logging.getLogger("pipeline")
BROWSER_ARGS = ["--disable-dev-shm-usage", "--disable-gpu"]  # small containers
HEARTBEAT_S = 30
SUMMARY_KEYS = ("persona", "journey", "outcome", "reason", "steps", "duration_s")


async def _heartbeat(store: Store, run_id: str):
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            await store.update_run(run_id, heartbeat_at=time.time())
        except Exception as e:
            log.warning("heartbeat failed: %s", e)


async def _run_personas(store, run_id, personas, journey, decider, base_url) -> list[dict]:
    # one persona at a time by default: the Render free plan has 512 MB of RAM
    slots = asyncio.Semaphore(max(1, int(os.environ.get("MAX_CONCURRENT_PERSONAS", "1"))))

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=BROWSER_ARGS)

        async def one(persona):
            async with slots:
                pid = persona["id"]
                base = {"persona": pid, "journey": journey["id"], "snapshot": persona,
                        "outcome": None, "reason": "", "steps": 0, "duration_s": 0, "a11y": {}}
                await store.save_persona_run(run_id, base)

                async def save_shot(name, data):
                    await store.save_screenshot(run_id, pid, name, data)

                async def on_step(event):
                    await store.add_step(run_id, pid, event)

                result = await run_persona(browser, persona, journey, decider, base_url, save_shot, on_step)
                await store.save_persona_run(run_id, {**base, **result})
                return result

        try:
            done = await asyncio.gather(*(one(x) for x in personas), return_exceptions=True)
        finally:
            await browser.close()
    for item in done:
        if isinstance(item, BaseException):
            raise item
    return done


async def execute_run(store: Store, run: dict, gateway, base_url: str) -> None:
    """Never raises: failures are written to the run record."""
    run_id, req = run["id"], run["request"]
    beat = asyncio.create_task(_heartbeat(store, run_id))
    try:
        journey = config.journeys()[req["journey"]]
        snapshots = req.get("twin_snapshots")
        if snapshots:  # frozen when the run was created
            personas = [{**snapshots[i]["persona"], "history_context": snapshots[i]["context"]} for i in req["twins"]]
        else:
            library = config.personas()
            personas = [library[i] for i in req["personas"]]
        decider = MockDecider() if req["decider"] == "mock" else LLMDecider(gateway)
        results = await asyncio.wait_for(
            _run_personas(store, run_id, personas, journey, decider, base_url),
            timeout=float(os.environ.get("RUN_TIMEOUT_S", "1800")))
        summary = [{k: r[k] for k in SUMMARY_KEYS} for r in results]
        await store.update_run(run_id, status="analyzing", summary=summary, heartbeat_at=time.time())

        if all(r["outcome"] == "error" for r in results):
            raise RuntimeError(f"every persona hit an error, e.g. {results[0]['reason']}")
        if snapshots:
            try:  # learning from a run must never make the run itself fail
                await memory.record_run(store, run, results, journey)
            except Exception:
                log.exception("behaviour processing failed for run %s", run_id)
        report = await findings.build(results, config.journeys(),
                                      gateway=None if req["decider"] == "mock" else gateway)
        await store.save_report(run_id, report)
        await store.update_run(run_id, status="done", finding_count=report["total_findings"], finished_at=time.time())
    except Exception as e:
        log.exception("run %s failed", run_id)
        try:
            await store.update_run(run_id, status="failed", finished_at=time.time(),
                                   error=(f"{type(e).__name__}: {e}")[:400])
        except Exception:
            log.exception("could not record the failure of run %s", run_id)
    finally:
        beat.cancel()
