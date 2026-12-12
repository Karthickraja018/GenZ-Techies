"""PersonaPilot API.  Run from backend/:  uvicorn app.main:app --port 8000

Also serves the demo shop at /shop/v1 (and /shop/v2 when it exists) and runs the queue worker,
so one service is enough. If you change the port, set PORT to match. Don't use --reload on Windows.
"""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, maintenance, metrics, security
from . import demo_api
from .api.auth import router as auth_router
from .api.clusters import router as cluster_router
from .api.insights import router as insights_router
from .api.knowledge import router as knowledge_router
from .api.llm import router as llm_router
from .api.ops import router as ops_router
from .api.projects import router as project_router
from .api.quickstart import router as quickstart_router
from .api.routes import router
from .api.targets import router as target_router
from .api.twins import router as twin_router
from .behaviour import registry
from .llm import Gateway
from .store import StoreError, make_store
from .worker import concurrency, shop_url, work_forever
//test
config.load_env()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = make_store()
    app.state.gateway = Gateway.from_config()
    try:
        for problem in await app.state.store.schema_problems():
            logging.getLogger("api").error("DATABASE SCHEMA INCOMPLETE: %s", problem)
    except Exception as e:  # the database may simply be unreachable right now: /api/status reports it
        logging.getLogger("api").warning("schema check skipped: %s", e)
    try:
        await registry.ensure_presets(app.state.store)
    except Exception as e:  # e.g. migration not applied yet: persona runs must keep working
        logging.getLogger("api").warning("digital twins unavailable: %s", e)
    workers = []
    sweeper = asyncio.create_task(maintenance.maintain_forever(app.state.store))
    if not security.has_stable_key():
        logging.getLogger("api").warning("SECRET_KEY is not set: screenshot links expire on restart and "
                                         "integration credentials cannot be stored")
    if os.environ.get("WORKER_ENABLED", "1") == "1":
        workers = [asyncio.create_task(work_forever(app.state.store, app.state.gateway, shop_url(), i))
                   for i in range(concurrency())]
    yield
    for task in (sweeper, *workers):
        task.cancel()
    await asyncio.gather(sweeper, *workers, return_exceptions=True)
    await app.state.gateway.aclose()
    await app.state.store.close()


# The interactive API pages describe every endpoint to anyone who can reach the server: off unless asked for.
_docs = os.environ.get("EXPOSE_API_DOCS") == "1"
app = FastAPI(title="PersonaPilot API", lifespan=lifespan, docs_url="/docs" if _docs else None,
              redoc_url=None, openapi_url="/openapi.json" if _docs else None)


@app.middleware("http")
async def headers_and_metrics(request: Request, call_next):
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
    finally:
        metrics.record_request(request.method, status, time.perf_counter() - started)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if not request.url.path.startswith("/shop/"):  # the demo shop is a page with its own scripts and styles
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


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
app.include_router(quickstart_router)
app.include_router(insights_router)
app.include_router(knowledge_router)
app.include_router(cluster_router)
app.include_router(llm_router)
app.include_router(ops_router)
app.include_router(demo_api.router)
for _v in ("v1", "v2"):
    if (config.SHOP / _v).exists():
        app.mount(f"/shop/{_v}", StaticFiles(directory=config.SHOP / _v, html=True), name=f"shop-{_v}")


@app.exception_handler(StoreError)
async def store_error(request: Request, exc: StoreError):
    logging.getLogger("api").error("%s", exc)
    return JSONResponse({"detail": "storage is unavailable"}, status_code=503)
