from __future__ import annotations

import asyncio
import logging
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
import uuid
from pathlib import Path

import httpx

from app.analysis.pipeline import analyze
from app.analysis.pp_components import enrich_bundle_pp_components
from app.bridge import bridge_available
from app.config import ROOT, Settings
from app.db import Database
from app.demo import DEMO_ENGINE, load_demo_bundle
from app.ingest import Bundle, fetch_bundle, fetch_missing_attributes, fetch_tags
from app.live import LiveProfile
from app.local_progress import run_import
from app.osu.client import OsuClient

log = logging.getLogger("osu_insight.jobs")

LOCAL_IMPORT = Path(__file__).resolve().parents[1] / "scripts" / "import_all_players.py"
FROZEN = bool(getattr(sys, "frozen", False))


def local_import_command(player_id: int | None) -> list[str]:
    """Command that re-runs the local lazer/stable import in this environment."""
    if FROZEN:
        command = [sys.executable, "--cli", "import-all"]
    else:
        command = [sys.executable, "-u", str(LOCAL_IMPORT)]
    if player_id is not None:
        command += ["--player", str(player_id)]
    return command


def create_local_job(db: Database, player_id: int | None) -> str:
    """Create a ``recompute_local`` job row.

    ``jobs.user_id`` has a foreign key to ``users(id)``.  Local lazer/stable
    players are not rows in ``users`` (that table holds API profiles), so a
    local job must keep ``user_id`` NULL - otherwise SQLite rejects the insert
    with "FOREIGN KEY constraint failed" on a fresh database.
    """
    job_id = uuid.uuid4().hex
    db.create_job(job_id, "recompute_local", user_id=None)
    return job_id


def _progress_cb(db: Database, job_id: str):
    def progress(pct: float, message: str) -> None:
        try:
            db.update_job(job_id, progress=max(0.01, min(0.99, pct)), message=message)
        except Exception:  # noqa: BLE001 - progress must never break a job
            log.debug("progress update failed for %s", job_id, exc_info=True)

    return progress


async def _complete_bundle(client, db, bundle, engine, live, progress, use_bridge):
    """Tags use the API rate limiter while the independent map/pp work runs in batches."""
    loop = asyncio.get_running_loop()
    ordered = sorted(bundle.scores, key=lambda row: row.get("pp") or 0, reverse=True)
    count = len(ordered)
    done = 0
    tag_fraction = 0.0
    closed = False

    def refresh():
        if closed:
            return
        fraction = done / count if count else 1
        progress(
            0.16 + 0.38 * fraction + 0.25 * tag_fraction,
            f"准备谱面 {done}/{count}" if done < count else "正在补全谱面标签",
        )

    def tags(cache, sets):
        nonlocal tag_fraction
        live.tags(cache, sets)
        tag_fraction = live.state["tags_done"] / len(sets) if sets else 1
        refresh()

    def maps(n):
        nonlocal done
        if not closed and n >= done and (n == count or n // 5 > done // 5):
            done = n
            refresh()

    async def calculate():
        nonlocal done
        if not use_bridge:
            await asyncio.to_thread(enrich_bundle_pp_components, bundle, None)
            done = count
            refresh()
            return
        # Full best-score records go to the regular calculation, including duplicate maps.
        # Only their independent per-score pp work is split into batches.
        with httpx.Client(limits=httpx.Limits(max_connections=4)) as maps_http:
            start = 0
            for end in (20, 75, count):
                end = min(end, count)
                if end <= start:
                    continue
                batch = Bundle(bundle.user, ordered[start:end], bundle.beatmaps,
                               bundle.attributes, warnings=bundle.warnings)
                await asyncio.to_thread(
                    enrich_bundle_pp_components, batch, lambda *_: None, map_client=maps_http,
                    map_progress=lambda n, total, off=start: loop.call_soon_threadsafe(maps, off + n),
                )
                done = start = end
                live.components(ordered[:end])
                refresh()

    workers = [asyncio.create_task(calculate()), asyncio.create_task(
        fetch_tags(client, bundle.beatmaps, bundle.warnings, on_tags=tags)
    )]
    try:
        await asyncio.gather(*workers)
    finally:
        closed = True
        for worker in workers:
            if not worker.done():
                worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
    await fetch_missing_attributes(
        client, db, bundle, engine_version=engine,
        progress=lambda pct, msg: progress(0.80 + max(0, min(0.08, (pct - 0.61) * 2)), msg),
    )


async def analyze_process(
    db: Database,
    settings: Settings,
    job_id: str,
    username: str,
    demo: bool = False,
) -> None:
    """Whole analysis job (API or demo): fetch → pp components → analyze → store.

    Used by both the FastAPI JobManager and the Qt desktop app's LocalApi.
    """
    db.update_job(job_id, status="running", progress=0.01, message="开始")
    progress = _progress_cb(db, job_id)
    client: OsuClient | None = None

    try:
        if demo:
            bundle = load_demo_bundle()
            engine_version = DEMO_ENGINE
        else:
            engine_version = f"api-{settings.algorithm_epoch}"
            client = OsuClient(settings)
            live = LiveProfile(db, job_id)
            saved_user = (db.find_user_by_id(int(username))
                          if username.isascii() and username.isdigit() and len(username) <= 18
                          else db.find_user(username))
            if saved_user:
                live.cached(db.latest_analysis(int(saved_user["id"])))
            bundle = await fetch_bundle(
                client, db, username, engine_version=engine_version,
                progress=lambda pct, msg: progress(
                    pct * 0.15, "成绩读取完成" if pct >= 1 else msg
                ),
                fetch_attributes=False, defer_tags=True, on_user=live.user, on_scores=live.scores,
            )
            await _complete_bundle(client, db, bundle, engine_version, live, progress,
                                   bridge_available())

        # The API ingestion phase has already written the user and snapshot.
        if demo:
            db.upsert_user(bundle.user)
            db.add_snapshot(bundle.user)
        progress(0.90, "汇总成绩与技能分布")
        result = analyze(
            bundle,
            engine_version=engine_version,
            algorithm_epoch=settings.algorithm_epoch,
            demo=demo,
        )
        progress(0.94, "保存分析结果")
        db.save_analysis(int(bundle.user["id"]), "profile", engine_version, result)
        db.update_job(
            job_id,
            status="done",
            progress=1.0,
            message="完成",
            user_id=int(bundle.user["id"]),
        )
    except Exception as exc:  # noqa: BLE001 - surface the message to the UI
        log.exception("analysis job %s failed", job_id)
        db.update_job(job_id, status="failed", error=str(exc), message="失败")
    finally:
        db.clear_preview(job_id)
        if client is not None:
            try:
                await client.close()
            except Exception:  # noqa: BLE001 - best effort
                pass


def local_import_hint(detail: str) -> str:
    """Keep the full diagnostic in error and the suggested next step in message."""
    text = detail.casefold()
    if "returned 0 scores" in text or "realm schema" in text:
        return "无法读取 lazer 成绩。请检查游戏目录和 pp 引擎版本。"
    if "无法复制 client.realm" in text or "winerror 32" in text:
        return "无法复制成绩库。请先退出 osu!lazer，再重试。"
    if "no space left" in text or "winerror 112" in text:
        return "磁盘空间不足。请清理空间后重试。"
    if "no players found" in text or "not found in client.realm" in text:
        return "没有找到对应玩家。请确认登录过 osu!lazer，并检查所选目录。"
    if "client.realm not found" in text:
        return "未找到 client.realm。请在设置里选择 lazer 数据目录，或先登录 osu!lazer 并游玩。"
    return "本地成绩导入失败。请检查游戏目录与 pp 引擎，或展开详情查看日志。"


def run_local_import(
    db: Database, job_id: str, player_id: int | None, mode: str = "official"
) -> None:
    """Re-run scripts/import_all_players.py (one player or all) as a subprocess."""
    db.update_job(job_id, status="running", progress=0.05, message="读取 Realm")
    from app import services

    live = LiveProfile(db, job_id)
    if player_id is not None:
        try:
            saved = services.local_payload(mode, str(player_id), refresh_tags=False)
            if (saved.get("user") or {}).get("id") == player_id:
                live.cached(saved)
        except services.ServiceError:
            pass

    def preview(data):
        # Keep the richer cached breakdown until the fresh calculations arrive.
        if data.get("raw_local") and live.state.get("cached"):
            return
        live.state = {}
        live.update(**data)

    command = local_import_command(player_id)
    attempts = 2
    last_error = ""
    log_path = ROOT / "logs" / "local_import.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("", encoding="utf-8")
        # Avoid showing a stale traceback from an earlier attempt.
        (ROOT / "logs" / "cli_error.log").unlink(missing_ok=True)
    except OSError:
        pass

    def append_log(text: str) -> None:
        try:
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(text)
                if not text.endswith("\n"):
                    handle.write("\n")
        except OSError:
            pass

    def run() -> subprocess.CompletedProcess:
        return run_import(
            command,
            mode=mode,
            progress=_progress_cb(db, job_id),
            publish=preview,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1800,
            creationflags=NO_WINDOW,
        )

    try:
        for attempt in range(1, attempts + 1):
            db.update_job(
                job_id,
                progress=0.05,
                message=(
                    "正在读取本地数据库…"
                    if attempt == 1
                    else f"重算失败，正在重试（{attempt}/{attempts}）"
                ),
            )
            append_log(f"===== attempt {attempt}/{attempts}: {' '.join(command)} =====")
            try:
                result = run()
            except Exception as exc:  # noqa: BLE001
                last_error = f"本地导入子进程启动/执行失败：{exc}（日志：{log_path}）"
                append_log(last_error)
                log.warning("local recompute %s attempt %d/%d: %s", job_id, attempt, attempts, last_error)
                continue
            append_log(f"returncode: {result.returncode}")
            if result.stdout:
                append_log("--- stdout ---\n" + result.stdout)
            if result.stderr:
                append_log("--- stderr ---\n" + result.stderr)
            if result.returncode == 0:
                db.update_job(job_id, status="done", progress=1.0, message="完成")
                return
            tail = (result.stderr or result.stdout).strip().splitlines()[-25:]
            extra = ""
            if not tail:
                cli_log = ROOT / "logs" / "cli_error.log"
                if cli_log.exists():
                    try:
                        extra = cli_log.read_text(encoding="utf-8", errors="replace")[-2000:].strip()
                    except OSError:
                        extra = ""
                if extra:
                    append_log("--- cli_error.log ---\n" + extra)
            last_error = "；".join(tail) or extra or f"exit {result.returncode}（无输出）"
            last_error += f"（完整日志：{log_path}）"
            if result.returncode == 1 and not (tail or extra):
                last_error += "；常见原因：osu!lazer 正在运行占用 Realm、lazer 版本与官方引擎不匹配、磁盘空间不足。"
            log.warning(
                "local recompute %s attempt %d/%d failed: %s",
                job_id,
                attempt,
                attempts,
                last_error,
            )
        raise RuntimeError(last_error)
    except Exception as exc:  # noqa: BLE001 - surface to UI
        log.exception("local recompute %s failed", job_id)
        db.update_job(job_id, status="failed", error=str(exc), message=local_import_hint(str(exc)))


class JobManager:
    def __init__(self, db: Database, client: OsuClient, settings: Settings) -> None:
        self._db = db
        self._client = client
        self._settings = settings
        self._tasks: dict[str, asyncio.Task] = {}

    async def start(self, username: str, *, demo: bool = False) -> str:
        job_id = uuid.uuid4().hex
        self._db.create_job(job_id, "analyze_player")
        task = asyncio.create_task(
            analyze_process(self._db, self._settings, job_id, username, demo)
        )
        self._tasks[job_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job_id, None))
        return job_id

    async def start_local_recompute(self, player_id: int | None, mode: str = "official") -> str:
        """Re-run scripts/import_all_players.py (one player, or all players)."""
        job_id = create_local_job(self._db, player_id)
        task = asyncio.create_task(
            asyncio.to_thread(run_local_import, self._db, job_id, player_id, mode)
        )
        self._tasks[job_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job_id, None))
        return job_id

    def get(self, job_id: str) -> dict | None:
        return self._db.get_job(job_id)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
