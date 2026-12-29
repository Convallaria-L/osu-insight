from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import services
from app import setup as setup_state
from app.comparison import ComparisonRequest, ComparisonTasks
from app.config import APP_VERSION, ASSET_ROOT, save_settings, settings
from app.db import Database
from app.jobs import JobManager
from app.osu.auth import OsuApiError, OsuAuthError, OsuNotFound
from app.osu.client import OsuClient
from app.services import ServiceError

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("osu_insight")

WEB_DIR = ASSET_ROOT / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(settings.database_path)
    db.init()
    db.mark_stale_jobs()
    client = OsuClient(settings)
    jobs = JobManager(db, client, settings)
    app.state.db = db
    app.state.client = client
    app.state.jobs = jobs
    app.state.comparisons = ComparisonTasks(db, settings)
    log.info(
        "osu-insight ready | api_configured=%s | demo=%s | db=%s",
        client.configured,
        (ASSET_ROOT / "demo" / "bundle.json").exists(),
        settings.database_path,
    )
    try:
        yield
    finally:
        app.state.comparisons.shutdown()
        await jobs.shutdown()
        await client.close()


app = FastAPI(title="osu-insight", version=APP_VERSION, lifespan=lifespan)


@app.exception_handler(OsuAuthError)
async def _auth_error(_: Request, exc: OsuAuthError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(OsuNotFound)
async def _not_found(_: Request, exc: OsuNotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(OsuApiError)
async def _api_error(_: Request, exc: OsuApiError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.get("/api/v1/meta")
async def meta(request: Request) -> dict:
    db: Database = request.app.state.db
    return services.meta(db, request.app.state.client.configured)


@app.get("/api/v1/ui")
@lru_cache(maxsize=1)
def interface_catalog() -> dict:
    """One static vocabulary for both interfaces. Importing it does not require Qt."""
    from desktop.i18n import language_catalog

    terms = json.loads((WEB_DIR / "terms.json").read_text(encoding="utf-8"))
    labels = json.loads((WEB_DIR / "labels.json").read_text(encoding="utf-8"))
    return {**language_catalog(labels), **terms}


@app.get("/api/v1/setup")
async def setup_status(request: Request) -> dict:
    """First-run guide / settings status: API binding, local dirs, engine."""
    return setup_state.status(request.app.state.client.configured)


@app.post("/api/v1/setup/api")
async def setup_bind_api(request: Request, payload: dict = Body(default={})) -> dict:
    """Verify osu! OAuth credentials, then persist them and hot-reload the client."""
    client_id = str(payload.get("client_id") or "").strip()
    client_secret = str(payload.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(status_code=400, detail="请填写 Client ID 和 Client Secret")
    ok, message = await setup_state.verify_credentials(client_id, client_secret)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    save_settings(
        settings,
        osu_client_id=client_id,
        osu_client_secret=client_secret,
        onboarded=True,
    )
    request.app.state.client.update_credentials(client_id, client_secret)
    log.info("osu! API credentials bound through setup guide")
    return {"ok": True, "api_configured": True, "message": "API 绑定成功"}


@app.post("/api/v1/setup/onboarded")
async def setup_mark_onboarded() -> dict:
    """Remember that the guide was shown (user chose to set it up later)."""
    save_settings(settings, onboarded=True)
    return {"ok": True, "onboarded": True}


@app.post("/api/v1/players/{user}/analyze")
async def analyze_player(
    request: Request,
    user: str,
    demo: bool = Query(default=False),
    refresh: bool = Query(default=False),
) -> dict:
    jobs: JobManager = request.app.state.jobs
    is_demo = demo or user.lower() in {"demo", "demo_player"}
    if not is_demo and not request.app.state.client.configured:
        raise OsuAuthError(
            "搜索在线玩家需要绑定 osu! API。请打开「设置」绑定，或先查看演示。"
        )
    if not refresh:
        existing = request.app.state.db.find_user(user)
        if existing:
            cached = request.app.state.db.latest_analysis(int(existing["id"]))
            if cached:
                return {"job_id": None, "status": "cached", "user_id": existing["id"]}
    job_id = await jobs.start(user, demo=is_demo)
    return {"job_id": job_id, "status": "queued", "demo": is_demo}


@app.get("/api/v1/jobs/{job_id}")
async def get_job(request: Request, job_id: str, since: int = 0) -> dict:
    job = request.app.state.jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job 不存在")
    return {
        "id": job["id"],
        "status": job["status"],
        "progress": job["progress"],
        "message": job.get("message"),
        "error": job.get("error"),
        "user_id": job.get("user_id"),
        "created_at": job.get("created_at"),
        "finished_at": job.get("finished_at"),
        **({"preview": job["preview"]} if job.get("preview", {}).get("revision", 0) > since else {}),
    }


@app.get("/api/v1/players/{user}")
async def get_player(request: Request, user: str) -> dict:
    db: Database = request.app.state.db
    try:
        return services.player_payload(db, user)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/players/{user}/mod-filter")
async def player_mod_filter(
    request: Request,
    user: str,
    include: str = Query(default="", description="comma separated mods required, e.g. HR,HD"),
    exclude: str = Query(default="", description="comma separated mods forbidden, e.g. DT"),
    platform: str = Query(default="all", description="all | stable | lazer"),
    mods: str = Query(default="", description="legacy alias for include"),
) -> dict:
    """表现分 restricted by per-mod include/exclude rules and platform."""
    db: Database = request.app.state.db
    try:
        return services.player_mod_filter(db, user, include, exclude, platform, mods)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/local")
async def local_analysis(
    mode: str = Query(default="official"),
    player: str | None = Query(default=None),
) -> dict:
    try:
        return services.local_payload(mode, player)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/local/plan")
async def local_plan(mode: str = "official", player: str | None = None) -> dict:
    try:
        return services.local_plan(mode, player)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/local/mod-filter")
async def local_mod_filter(
    mode: str = Query(default="official"),
    player: str | None = Query(default=None),
    include: str = Query(default="", description="comma separated mods required, e.g. HR,HD"),
    exclude: str = Query(default="", description="comma separated mods forbidden, e.g. DT"),
    platform: str = Query(default="all", description="all | stable | lazer"),
    mods: str = Query(default="", description="legacy alias for include"),
) -> dict:
    try:
        return services.local_mod_filter(mode, player, include, exclude, platform, mods)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/local/players")
async def local_players() -> list:
    return services.local_players()


@app.post("/api/v1/local/import")
async def local_import_all(request: Request, mode: str = Query("official", pattern="^(official|all)$")) -> dict:
    """First run: discover local lazer/stable players and import all of them."""
    jobs: JobManager = request.app.state.jobs
    job_id = await jobs.start_local_recompute(None, mode)
    return {"job_id": job_id, "status": "queued"}


@app.post("/api/v1/local/{player}/recompute")
async def local_recompute(
    request: Request, player: str, mode: str = Query("official", pattern="^(official|all)$")
) -> dict:
    if not player.isdigit():
        raise HTTPException(status_code=400, detail="player 必须是数字 user id")
    jobs: JobManager = request.app.state.jobs
    job_id = await jobs.start_local_recompute(int(player), mode)
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/v1/local/player")
async def local_player() -> dict:
    try:
        return services.local_player_info()
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/reconcile/{user}")
async def reconcile_report(user: str) -> dict:
    try:
        return services.reconcile_report(user)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/players/{user}/top-plays")
async def get_top_plays(request: Request, user: str) -> dict:
    payload = await get_player(request, user)
    return {"user": payload.get("user"), "top_plays": payload.get("top_plays", [])}


@app.post("/api/v1/comparisons")
async def compare_skills(request: Request, options: ComparisonRequest) -> dict:
    try:
        return request.app.state.comparisons.start(options)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/v1/comparisons/{key}")
async def comparison_status(request: Request, key: str) -> dict:
    return request.app.state.comparisons.read(key)


@app.delete("/api/v1/comparisons/{key}")
async def cancel_comparison(request: Request, key: str) -> dict:
    request.app.state.comparisons.cancel(key)
    return {"ok": True}


@app.get("/api/v1/health")
async def health() -> dict:
    return {"ok": True}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.middleware("http")
async def no_cache_for_shell(request: Request, call_next):
    """Keep the local UI in sync after edits (no stale js/css in the browser)."""
    response = await call_next(request)
    if request.url.path in {"/", "/index.html"} or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
