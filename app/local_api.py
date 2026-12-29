"""Direct in-process backend for the Qt desktop app (no HTTP server, no port).

The Qt window talks to this object instead of FastAPI.  FastAPI (`app.main`)
remains available as an optional debug / web front-end and shares
``app.services`` + ``app.jobs`` with this module.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid

from app import jobs as job_runner
from app import services
from app import setup as setup_state
from app.comparison import ComparisonTasks
from app.config import save_settings, settings
from app.db import Database
from app.services import ServiceError

log = logging.getLogger("osu_insight.local_api")


class LocalApi:
    def __init__(self, *, database_path: str | None = None) -> None:
        self.settings = settings
        self.db = Database(database_path or self.settings.database_path)
        self.db.init()
        self.db.mark_stale_jobs()
        self.comparisons = ComparisonTasks(self.db, settings)
        self._threads: list[threading.Thread] = []

    # ------------------------------------------------------------------ basics
    @property
    def api_configured(self) -> bool:
        return bool(self.settings.api_configured)

    def meta(self) -> dict:
        return services.meta(self.db, self.api_configured)

    def setup_status(self) -> dict:
        return setup_state.status(self.api_configured)

    def set_local_directory(self, kind: str, directory: str) -> None:
        setup_state.set_local_directory(kind, directory)

    def reconcile(self, user: str):
        try:
            return services.reconcile_report(user)
        except ServiceError:
            return None

    # ------------------------------------------------------------------ setup
    def bind_api(self, client_id: str, client_secret: str) -> dict:
        client_id = str(client_id or "").strip()
        client_secret = str(client_secret or "").strip()
        if not client_id or not client_secret:
            raise ServiceError("请填写 Client ID 和 Client Secret", 400)
        ok, message = asyncio.run(setup_state.verify_credentials(client_id, client_secret))
        if not ok:
            raise ServiceError(message, 400)
        save_settings(
            self.settings,
            osu_client_id=client_id,
            osu_client_secret=client_secret,
            onboarded=True,
        )
        log.info("osu! API credentials bound through the desktop setup guide")
        return {"ok": True, "api_configured": True, "message": "API 绑定成功"}

    def mark_onboarded(self) -> dict:
        save_settings(self.settings, onboarded=True)
        return {"ok": True, "onboarded": True}

    # ------------------------------------------------------------------ reads
    def player_payload(self, user: str) -> dict:
        return services.player_payload(self.db, user)

    def local_players(self) -> list:
        return services.local_players()

    def local_plan(self, mode: str, player: str | None = None) -> dict:
        return services.local_plan(mode, player)

    def local_payload(self, mode: str, player: str | None = None) -> dict:
        return services.local_payload(mode, player)

    def player_mod_filter(
        self,
        user: str,
        include: str = "",
        exclude: str = "",
        platform: str = "all",
    ) -> dict:
        return services.player_mod_filter(self.db, user, include, exclude, platform)

    def local_mod_filter(
        self,
        mode: str,
        player: str | None,
        include: str = "",
        exclude: str = "",
        platform: str = "all",
    ) -> dict:
        return services.local_mod_filter(mode, player, include, exclude, platform)

    # ------------------------------------------------------------------ jobs
    def job(self, job_id: str) -> dict | None:
        return self.db.get_job(job_id)

    def _spawn(self, target) -> None:
        thread = threading.Thread(target=target, daemon=True)
        self._threads = [item for item in self._threads if item.is_alive()]
        self._threads.append(thread)
        thread.start()

    def start_analysis(self, user: str, *, demo: bool = False, refresh: bool = False) -> dict:
        is_demo = demo or user.lower() in {"demo", "demo_player"}
        if not is_demo and not self.api_configured:
            raise ServiceError(
                "未配置 osu! API 凭据。请先点右上角「设置」绑定 API，或分析本地成绩。", 400
            )
        if not refresh:
            existing = self.db.find_user(user)
            if existing:
                cached = self.db.latest_analysis(int(existing["id"]))
                if cached:
                    return {"job_id": None, "status": "cached", "user_id": existing["id"]}

        job_id = uuid.uuid4().hex
        self.db.create_job(job_id, "analyze_player")

        def worker() -> None:
            try:
                asyncio.run(
                    job_runner.analyze_process(
                        self.db, self.settings, job_id, user, is_demo
                    )
                )
            except Exception as exc:  # noqa: BLE001 - surface to the UI
                log.exception("desktop analysis job %s failed", job_id)
                self.db.update_job(job_id, status="failed", error=str(exc), message="失败")

        self._spawn(worker)
        return {"job_id": job_id, "status": "queued", "demo": is_demo}

    def start_local_import(self, player_id: int | None, mode: str = "official") -> dict:
        # user_id stays NULL: local players are not rows in `users` (FK target).
        job_id = job_runner.create_local_job(self.db, player_id)

        def worker() -> None:
            try:
                job_runner.run_local_import(self.db, job_id, player_id, mode)
            except Exception as exc:  # noqa: BLE001 - surface to the UI
                log.exception("desktop local import job %s failed", job_id)
                self.db.update_job(job_id, status="failed", error=str(exc), message="失败")

        self._spawn(worker)
        return {"job_id": job_id, "status": "queued"}
