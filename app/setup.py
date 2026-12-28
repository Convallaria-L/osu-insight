"""First-run setup helpers: API credential verification and local path checks."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

from app.bridge import bridge_available
from app.config import APP_VERSION, ROOT, settings
from app.osu.stable_db import default_stable_dir

TOKEN_URL = "https://osu.ppy.sh/oauth/token"


def lazer_realm_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "osu" / "client.realm"


def local_paths() -> dict:
    realm = lazer_realm_path()
    stable = default_stable_dir()
    return {
        "lazer": {
            "path": str(realm),
            "available": realm.exists(),
        },
        "stable": {
            "path": str(stable),
            "available": (stable / "scores.db").exists(),
            "songs": (stable / "Songs").exists(),
        },
    }


def status(api_configured: bool) -> dict:
    paths = local_paths()
    return {
        "version": APP_VERSION,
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
