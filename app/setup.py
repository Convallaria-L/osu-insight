"""API credential verification and local game folder selection."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import httpx

from app.bridge import bridge_available
from app.config import APP_VERSION, ROOT, save_settings, settings
from app.osu.stable_db import default_stable_dir

TOKEN_URL = "https://osu.ppy.sh/oauth/token"


def lazer_realm_path() -> Path:
    directory = os.environ.get("OSU_LAZER_DIR") or settings.lazer_directory
    base = Path(directory) if directory else Path(os.environ.get("APPDATA", "")) / "osu"
    return base / "client.realm"


def set_local_directory(kind: str, directory: str) -> None:
    """Save a folder chosen by the desktop file picker. Empty restores the default."""
    if kind not in {"lazer", "stable"}:
        raise ValueError("无效的游戏目录。")
    if os.environ.get(f"OSU_{kind.upper()}_DIR"):
        raise ValueError("目录由环境变量指定。")
    key = f"{kind}_directory"
    if directory:
        path = Path(directory).resolve()
        if kind == "lazer" and not (path / "client.realm").is_file():
            raise ValueError("该目录中没有 client.realm，请选择 lazer 数据目录。")
        if kind == "stable" and not (path / "scores.db").is_file():
            raise ValueError("该目录中没有 scores.db，请选择 stable 游戏目录。")
        directory = str(path)
    if directory != getattr(settings, key):
        save_settings(settings, **{key: directory}, local_directories_changed_at=time.time())


def local_paths() -> dict:
    realm = lazer_realm_path()
    stable = default_stable_dir()
    return {
        "lazer": {
            "path": str(realm),
            "available": realm.is_file(),
            "custom": bool(settings.lazer_directory),
            "managed": bool(os.environ.get("OSU_LAZER_DIR")),
        },
        "stable": {
            "path": str(stable),
            "available": (stable / "scores.db").is_file(),
            "custom": bool(settings.stable_directory),
            "managed": bool(os.environ.get("OSU_STABLE_DIR")),
            "songs": (stable / "Songs").exists(),
        },
    }


def status(api_configured: bool) -> dict:
    paths = local_paths()
    return {
        "version": APP_VERSION,
        "algorithm_epoch": settings.algorithm_epoch,
        "rate_limit_per_minute": settings.rate_limit_per_minute,
        "api_configured": bool(api_configured),
        "onboarded": bool(settings.onboarded),
        # API binding is stored in <home>/settings.json; .env is still honoured.
        "settings_file": str(ROOT / "settings.json"),
        "lazer": paths["lazer"],
        "stable": paths["stable"],
        "engine_ready": bridge_available(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "home": str(ROOT),
        "stable_env": bool(os.environ.get("OSU_STABLE_DIR")),
    }


async def verify_credentials(client_id: str, client_secret: str) -> tuple[bool, str]:
    """Check the client-credentials grant against osu! before saving."""
    async with httpx.AsyncClient(timeout=20.0) as http:
        try:
            response = await http.post(
                TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "client_credentials",
                    "scope": "public",
                },
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            return False, f"无法连接 osu! API：{exc}"
    if response.status_code >= 400:
        detail = response.text[:200].replace("\n", " ")
        return False, f"验证失败（HTTP {response.status_code}）：{detail}"
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not payload.get("access_token"):
        return False, "token 响应中没有 access_token"
    return True, ""
