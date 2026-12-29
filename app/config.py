from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_VERSION = "0.3.1"


def _default_root() -> Path:
    """Writable home of the app.

    * Development: the repository root (same behaviour as before).
    * Frozen EXE: ``%LOCALAPPDATA%\\osu-insight`` so the EXE can live anywhere.
    * ``OSU_INSIGHT_HOME`` overrides both (used by tests / portable setups).
    """
    override = os.environ.get("OSU_INSIGHT_HOME")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "osu-insight"
    return Path(__file__).resolve().parent.parent


ROOT = _default_root().resolve()
# A source checkout keeps its shipped assets when the writable data directory changes.
ASSET_ROOT = ROOT if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
SETTINGS_FILE = ROOT / "settings.json"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    osu_client_id: str = ""
    osu_client_secret: str = ""
    osu_redirect_uri: str = "http://127.0.0.1:8000/callback"

    database_path: str = str(ROOT / "data" / "osu_insight.db")
    algorithm_epoch: str = "2026-07"

    rate_limit_per_minute: int = 60
    request_timeout_seconds: float = 30.0
    http_retries: int = 5
    cache_ttl_seconds: int = 600

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    # Kept for compatibility with existing settings and API clients.
    onboarded: bool = False

    # Desktop UI preferences (persisted in settings.json).
    theme: str = "dark"
    language: str = "zh_CN"
    lazer_directory: str = ""
    stable_directory: str = ""
    local_directories_changed_at: float = 0.0

    @property
    def api_configured(self) -> bool:
        return bool(self.osu_client_id and self.osu_client_secret)


def _read_saved() -> dict:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def apply_saved_settings(settings: Settings) -> None:
    """Overlay values saved from the in-app guide (settings.json)."""
    saved = _read_saved()
    for key in (
        "osu_client_id",
        "osu_client_secret",
        "onboarded",
        "theme",
        "language",
        "lazer_directory",
        "stable_directory",
        "local_directories_changed_at",
    ):
        if key in saved:
            setattr(settings, key, saved[key])


def save_settings(settings: Settings, **values) -> None:
    """Persist selected values into ``<home>/settings.json``."""
    saved = _read_saved()
    saved.update(values)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(SETTINGS_FILE)
    for key, value in values.items():
        setattr(settings, key, value)


settings = Settings()
apply_saved_settings(settings)
