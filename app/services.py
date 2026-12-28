"""Transport-agnostic operations shared by the optional FastAPI server and the
Qt desktop app.  Nothing here knows about HTTP; errors carry a status code so
both front-ends can present the same messages.
"""

from __future__ import annotations

import json
from typing import Any

from app.analysis import mod_filter
from app.bridge import bridge_available
from app.config import APP_VERSION, ROOT, settings
from app.db import Database
from app.demo import DEMO_USER_ID

LOCAL_ANALYSIS = ROOT / "data" / "local_analysis.json"
LOCAL_OFFICIAL = ROOT / "data" / "local_official.json"
LOCAL_ALL = ROOT / "data" / "local_all.json"
LOCAL_PLAYER = ROOT / "data" / "local_player.json"
LOCAL_PLAYERS_DIR = ROOT / "data" / "local_players"
LOCAL_INDEX = ROOT / "data" / "local_players.json"
RECONCILE_DIR = ROOT / "data"


class ServiceError(Exception):
    """A user-facing failure with an HTTP-like status code."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _json(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _refresh_tag_fields(payload: dict) -> dict:
    """Recompute Top 200 tag stats from the current related_tags cache.

    Old analyses (and cached API payloads) only knew the mapsets whose tags
    were cached at analysis time.  Recomputing on load makes newly fetched
    cache entries apply immediately, without forcing a full re-analysis.
    """
    if not isinstance(payload, dict) or (payload.get("meta") or {}).get("demo"):
        return payload
    plays = payload.get("top_plays") or []
    if not plays or not any(play.get("beatmapset_id") for play in plays):
        return payload

    from app.analysis.pipeline import tag_statistics
    from app.osu.related_tags import load_cache

    cache = load_cache()
    rows = [
        {
            "beatmap_id": play.get("beatmap_id"),
            "related_tags": cache.get(str(play.get("beatmapset_id")), []),
        }
        for play in plays
    ]
    total, tagged, frequencies = tag_statistics(rows)
    payload["tag_total"] = total
    payload["tag_sample"] = tagged
    payload["tag_base"] = total
    payload["tag_frequencies"] = frequencies
    return payload


def meta(db: Database, api_configured: bool) -> dict:
    return {
        "name": "osu-insight",
        "version": APP_VERSION,
        "api_configured": bool(api_configured),
        "onboarded": bool(settings.onboarded),
        "home": str(ROOT),
        "frozen": bool(getattr(__import__("sys"), "frozen", False)),
        "engine_ready": bridge_available(),
        "demo_available": (ROOT / "demo" / "bundle.json").exists(),
        "local_available": LOCAL_INDEX.exists()
        or LOCAL_PLAYERS_DIR.exists()
        or LOCAL_OFFICIAL.exists()
        or LOCAL_ALL.exists()
        or LOCAL_ANALYSIS.exists(),
        "local_modes": [
            mode
            for mode, path in (("official", LOCAL_OFFICIAL), ("all", LOCAL_ALL))
            if path.exists()
        ],
        "local_player": _json(LOCAL_PLAYER) if LOCAL_PLAYER.exists() else None,
        "local_players": _json(LOCAL_INDEX) if LOCAL_INDEX.exists() else [],
        "algorithm_epoch": settings.algorithm_epoch,
        "rate_limit_per_minute": settings.rate_limit_per_minute,
        "mode": "osu",
        "capabilities": [
            "profile",
            "top_scores",
            "beatmap_attributes",
            "skills",
            "archetype",
        ],
        "db": str(settings.database_path),
    }


def player_payload(db: Database, user: str) -> dict:
    """Latest stored analysis for a username / user id (raises 404)."""
    if user.lower() in {"demo", "demo_player"}:
        payload = db.latest_analysis(DEMO_USER_ID)
    elif user.isdigit():
        stored = db.find_user_by_id(int(user))
        payload = db.latest_analysis(int(stored["id"])) if stored else None
    else:
        payload = db.latest_analysis_by_username(user)
    if not payload:
        raise ServiceError("还没有分析结果，请先调用 analyze", 404)
    return _refresh_tag_fields(payload)


def _split_csv(text: str | None) -> list[str]:
    return [item.strip() for item in str(text or "").split(",") if item.strip()]


def player_mod_filter(
    db: Database,
    user: str,
    include: str = "",
    exclude: str = "",
    platform: str = "all",
    mods: str = "",
) -> dict:
    payload = player_payload(db, user)
    include_list = _split_csv(include or mods)
    exclude_list = _split_csv(exclude)
    extended = payload.get("score_index") or []
    plays = extended or (payload.get("top_plays") or [])
    result = mod_filter.compute(
        plays,
        include_list,
        exclude_list,
        platform=platform,
        play_count=(payload.get("career") or {}).get("play_count_total")
        or (payload.get("career") or {}).get("play_count"),
        official_pp=(payload.get("user") or {}).get("pp"),
    )
    result["player"] = {
        "id": (payload.get("user") or {}).get("id"),
        "username": (payload.get("user") or {}).get("username"),
    }
    result["source"] = "api"
    # Best scores only (up to 200); recent plays are excluded from the pool.
    result["scope"] = "extended" if extended else "top100-only"
    return result


def local_payload(mode: str, player: str | None = None) -> dict:
    if mode not in {"official", "all"}:
        raise ServiceError("mode 必须是 official 或 all", 400)

    if player:
        if not str(player).isdigit():
            raise ServiceError("player 必须是数字 user id", 400)
        path = LOCAL_PLAYERS_DIR / str(player) / ("all.json" if mode == "all" else "official.json")
        if not path.exists():
            raise ServiceError(
                f"没有 player {player} 的 {mode} 分析；先运行 scripts/import_all_players.py",
                404,
            )
    else:
        path = LOCAL_ALL if mode == "all" else LOCAL_OFFICIAL
        if not path.exists() and mode == "official":
            path = LOCAL_ANALYSIS
        if not path.exists():
            raise ServiceError(
                "还没有本地分析结果。先运行：python scripts/import_all_players.py",
                404,
            )

    payload = _json(path)
    payload.setdefault("meta", {})["mode"] = mode
    return _refresh_tag_fields(payload)


def local_plays(mode: str, player: str | None = None) -> list[dict] | None:
    """Full scored list for the mod filter (None when no full index exists)."""
    if player:
        base = LOCAL_PLAYERS_DIR / str(player)
    elif LOCAL_PLAYER.exists():
        info = _json(LOCAL_PLAYER)
        base = LOCAL_PLAYERS_DIR / str(info.get("id")) if info.get("id") else None
    else:
        base = None

    if base is None or not base.exists():
        return None

    path = base / ("plays_all.json" if mode == "all" else "plays_official.json")
    if not path.exists():
        return None
    return _json(path)


def local_mod_filter(
    mode: str = "official",
    player: str | None = None,
    include: str = "",
    exclude: str = "",
    platform: str = "all",
    mods: str = "",
) -> dict:
    payload = local_payload(mode, player)
    include_list = _split_csv(include or mods)
    exclude_list = _split_csv(exclude)
    full_plays = local_plays(mode, player)
    plays = full_plays or (payload.get("top_plays") or [])
    result = mod_filter.compute(
        plays,
        include_list,
        exclude_list,
        platform=platform,
        play_count=(payload.get("career") or {}).get("play_count_total")
        or (payload.get("career") or {}).get("play_count"),
    )
    result["player"] = payload.get("meta", {}).get("player")
    result["source"] = "local"
    result["mode"] = payload.get("meta", {}).get("mode", mode)
    result["scope"] = "all-scored" if full_plays else "top100-only"
    return result


def local_players() -> list:
    if LOCAL_INDEX.exists():
        return _json(LOCAL_INDEX)
    if LOCAL_PLAYER.exists():
        return [_json(LOCAL_PLAYER)]
    return []


def local_player_info() -> dict:
    if not LOCAL_PLAYER.exists():
        raise ServiceError("还没有本地玩家信息", 404)
    return _json(LOCAL_PLAYER)


def reconcile_report(user: str) -> dict:
    """Latest API-vs-engine reconciliation report for a user (raises 404)."""
    wanted = user.lstrip("@").lower()
    for path in sorted(RECONCILE_DIR.glob("api_reconcile_*.json")):
        try:
            payload = _json(path)
        except (OSError, json.JSONDecodeError):
            continue
        info = payload.get("user") or {}
        if str(info.get("id")) == wanted or str(info.get("username", "")).lower() == wanted:
            return payload
    raise ServiceError(
        "还没有对账报告。先运行：python scripts/reconcile_api.py --player <name>",
        404,
    )
