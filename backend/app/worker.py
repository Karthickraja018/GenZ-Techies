"""Queue worker. By default it runs inside the API process (the Render free plan has no background workers), one
run at a time; WORKER_CONCURRENCY starts more loops. For a server of its own run `python -m app.worker` with
WORKER_ENABLED=0 on the API service, the same database settings, and SHOP_BASE_URL pointing at the API's /shop."""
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


async def work_forever(store, gateway, shop_url: str, index: int = 0):
    """shop_url is the demo shop root; the run's version is appended. `index` tells loops of one process apart."""
    name = f"{socket.gethostname()}:{os.getpid()}:{index}"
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


def concurrency() -> int:
    try:
        return max(1, min(8, int(os.environ.get("WORKER_CONCURRENCY", "1"))))
    except ValueError:
        return 1


def shop_url() -> str:
    return (os.environ.get("SHOP_BASE_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/shop").rstrip("/")


async def main():
    """A worker process of its own: no web server, only the queue."""
    from . import config
    from .llm import Gateway
    from .store import make_store

    config.load_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    store, gateway = make_store(), Gateway.from_config()
    try:
        await asyncio.gather(*(work_forever(store, gateway, shop_url(), i) for i in range(concurrency())))
    finally:
        await gateway.aclose()
        await store.close()


if __name__ == "__main__":
    asyncio.run(main())
