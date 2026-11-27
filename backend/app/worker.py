"""In-process queue worker (the Render free plan has no background workers). One run at a time."""
import asyncio
import logging
import os
import socket
import time

from .pipeline import execute_run

log = logging.getLogger("worker")
POLL_S = 2.0
STALE_S = 300
LAST_POLL: float | None = None  # reported by /api/status


async def work_forever(store, gateway, shop_url: str):
    """shop_url is the demo shop root; the run's version is appended."""
    name = f"{socket.gethostname()}:{os.getpid()}"
    global LAST_POLL
    while True:
        LAST_POLL = time.time()
        try:
            await store.fail_stale_runs(STALE_S)
            run = await store.claim_run(name)
            if run:
                log.info("claimed run %s", run["id"])
                await execute_run(store, run, gateway, f"{shop_url}/{run['request']['version']}")
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("worker loop error")
            await asyncio.sleep(10)
        await asyncio.sleep(POLL_S)
