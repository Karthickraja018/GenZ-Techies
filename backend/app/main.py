"""PersonaPilot API.  Run from backend/:  uvicorn app.main:app --port 8000

Also serves the demo shop at /shop/v1 (and /shop/v2 when it exists) and runs the queue worker,
so one service is enough. If you change the port, set PORT to match. Don't use --reload on Windows.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, security
from . import demo_api
from .api.auth import router as auth_router
from .api.clusters import router as cluster_router
from .api.insights import router as insights_router
from .api.knowledge import router as knowledge_router
from .api.llm import router as llm_router
from .api.projects import router as project_router
from .api.routes import router
from .api.targets import router as target_router
from .api.twins import router as twin_router
from .behaviour import registry
from .llm import Gateway
from .store import StoreError, make_store
from .worker import work_forever

config.load_env()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = make_store()
    app.state.gateway = Gateway.from_config()
    try:
        await registry.ensure_presets(app.state.store)
    except Exception as e:  # e.g. migration not applied yet: persona runs must keep working
        logging.getLogger("api").warning("digital twins unavailable: %s", e)
    worker = None
    if os.environ.get("WORKER_ENABLED", "1") == "1":
        shop = os.environ.get("SHOP_BASE_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/shop"
        if not security.has_stable_key():
            logging.getLogger("api").warning("SECRET_KEY is not set: screenshot links expire on restart and "
                                             "integration credentials cannot be stored")
        worker = asyncio.create_task(work_forever(app.state.store, app.state.gateway, shop.rstrip("/")))
    yield
    if worker:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
    await app.state.gateway.aclose()
    await app.state.store.close()


app = FastAPI(title="PersonaPilot API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
    allow_origin_regex=os.environ.get("CORS_ORIGIN_REGEX") or None,
    allow_methods=["*"], allow_headers=["*"])
app.include_router(auth_router)
app.include_router(target_router)  # before `router`: /api/journeys lives here now
app.include_router(router)
app.include_router(twin_router)
app.include_router(project_router)
app.include_router(insights_router)
app.include_router(knowledge_router)
app.include_router(cluster_router)
app.include_router(llm_router)
app.include_router(demo_api.router)
for _v in ("v1", "v2"):
    if (config.SHOP / _v).exists():
        app.mount(f"/shop/{_v}", StaticFiles(directory=config.SHOP / _v, html=True), name=f"shop-{_v}")


@app.exception_handler(StoreError)
async def store_error(request: Request, exc: StoreError):
    logging.getLogger("api").error("%s", exc)
    return JSONResponse({"detail": "storage is unavailable"}, status_code=503)
