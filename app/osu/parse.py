"""Normalize osu! API payloads into the flat dicts used across the app.

The API mixes optional fields, legacy field names and nested objects depending
on the ``x-api-version`` header.  All of that is contained here.
"""

from __future__ import annotations

from typing import Any


def _f(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _i(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def rank_history(raw: Any) -> list[int]:
    if isinstance(raw, list):
        return [int(v) for v in raw if isinstance(v, (int, float))]
    if isinstance(raw, dict):
        data = raw.get("data")
        if isinstance(data, list):
            return [int(v) for v in data if isinstance(v, (int, float))]
        for value in raw.values():
            if isinstance(value, list):
                return [int(v) for v in value if isinstance(v, (int, float))]
    return []


def parse_user(raw: dict[str, Any]) -> dict[str, Any]:
    stats = raw.get("statistics") or {}
    level = stats.get("level")
    if isinstance(level, dict):
        level = level.get("current")
    return {
        "id": _i(raw.get("id")),
        "username": raw.get("username") or "",
        "country_code": raw.get("country_code"),
        "avatar_url": raw.get("avatar_url"),
        "cover_url": (raw.get("cover") or {}).get("url") if isinstance(raw.get("cover"), dict) else None,
        "pp": _f(stats.get("pp")),
        "global_rank": _i(stats.get("global_rank")),
        "country_rank": _i(stats.get("country_rank")),
        "accuracy": _f(stats.get("hit_accuracy") or stats.get("accuracy")),
        "play_count": _i(stats.get("play_count")),
        "play_time": _i(stats.get("play_time")),
        "level": _f(level),
        "total_hits": _i(stats.get("total_hits")),
        "maximum_combo": _i(stats.get("maximum_combo")),
        "is_restricted": bool(raw.get("is_restricted")),
        "rank_history": rank_history(raw.get("rank_history")),
        "monthly_playcounts": raw.get("monthly_playcounts") or [],
    }


def parse_beatmap(raw: dict[str, Any]) -> dict[str, Any]:
    beatmapset = raw.get("beatmapset") or {}
    return {
        "id": _i(raw.get("id")),
        "beatmapset_id": _i(raw.get("beatmapset_id") or beatmapset.get("id")),
        "mode": raw.get("mode") or "osu",
        "status": raw.get("status"),
        "artist": beatmapset.get("artist"),
        "title": beatmapset.get("title"),
        "creator": beatmapset.get("creator"),
        "version": raw.get("version"),
        "star_rating": _f(raw.get("difficulty_rating")),
        "bpm": _f(raw.get("bpm")),
        "ar": _f(raw.get("ar") if raw.get("ar") is not None else raw.get("approach_rate")),
        "od": _f(
            raw.get("accuracy")
            if raw.get("accuracy") is not None
            else raw.get("od", raw.get("overall_difficulty"))
        ),
        "cs": _f(raw.get("cs") if raw.get("cs") is not None else raw.get("circle_size")),
        "hp": _f(raw.get("drain") if raw.get("drain") is not None else raw.get("hp")),
        "drain_time": _i(raw.get("hit_length")),
        "total_length": _i(raw.get("total_length")),
        "max_combo": _i(raw.get("max_combo")),
        "count_circles": _i(raw.get("count_circles")),
        "count_sliders": _i(raw.get("count_sliders")),
        "count_spinners": _i(raw.get("count_spinners")),
        "ranked_date": beatmapset.get("ranked_date") or raw.get("ranked_date"),
        "tags": beatmapset.get("tags"),
    }


def parse_score(raw: dict[str, Any]) -> dict[str, Any]:
    stats = raw.get("statistics") or {}
    beatmap = raw.get("beatmap") or {}

    def stat(*keys: str) -> int:
        for key in keys:
            if key in stats and stats[key] is not None:
                return _i(stats[key])
        return 0

    # API score accuracy is 0..1; the rest of the pipeline uses percentages.
    accuracy = _f(raw.get("accuracy"))
    if accuracy is not None and 0 <= accuracy <= 1:
        accuracy *= 100

    # Platform origin. Every API v2 score is typed "solo_score", so `type`
    # alone cannot tell stable from lazer. The reliable signal is
    # `legacy_score_id`: non-null means the score was originally submitted from
    # osu!stable (or migrated from a legacy score); lazer-native plays have it
    # null. On osu!web those legacy scores also carry the CL mod, so CL is a
    # good fallback when the field is absent (but a lazer player can also pick
    # Classic manually, which is why legacy_score_id is preferred).
    mods = raw.get("mods") or []
    legacy_score_id = _i(raw.get("legacy_score_id"))
    has_cl = any(str(m.get("acronym") or "").upper() == "CL" for m in mods)
    is_solo = str(raw.get("type") or "").lower() == "solo_score"
    if "legacy_score_id" in raw:
        is_lazer = legacy_score_id is None and is_solo
    else:
        is_lazer = is_solo and not has_cl
    platform = "lazer" if is_lazer else "stable"

    return {
        "id": _i(raw.get("id")),
        "user_id": _i(raw.get("user_id")),
        "beatmap_id": _i(beatmap.get("id") or raw.get("beatmap_id")),
        "ruleset": beatmap.get("mode") or raw.get("mode") or "osu",
        "mods": mods,
        "pp": _f(raw.get("pp")),
        "accuracy": accuracy,
        "max_combo": _i(raw.get("max_combo")),
        # lazer API scores use great/ok/meh/miss; legacy scores use count_*.
        "n300": stat("count_300", "great"),
        "n100": stat("count_100", "ok"),
        "n50": stat("count_50", "meh"),
        "nmiss": stat("count_miss", "miss"),
        "nkatu": stat("count_katu", "small_tick_miss"),
        "ngeki": stat("count_geki", "large_bonus"),
        "rank": raw.get("rank"),
        "total_score": _i(raw.get("total_score") if raw.get("total_score") is not None else raw.get("score")),
        "is_perfect_combo": bool(raw.get("is_perfect_combo") or raw.get("perfect")),
        "legacy_score_id": legacy_score_id,
        "is_lazer": is_lazer,
        "platform": platform,
        "ended_at": raw.get("ended_at"),
        "weight": _f(raw.get("weight")),
        "beatmap": beatmap,
        "beatmapset": raw.get("beatmapset") or {},
    }


def parse_attributes(raw: dict[str, Any]) -> dict[str, Any]:
    attrs = raw.get("attributes") if isinstance(raw.get("attributes"), dict) else raw
    return {
        "star_rating": _f(attrs.get("star_rating") or attrs.get("stars")),
        "max_combo": _i(attrs.get("max_combo")),
        "aim": _f(attrs.get("aim_difficulty")),
        "speed": _f(attrs.get("speed_difficulty")),
        "reading": _f(attrs.get("reading_difficulty")),
        "flashlight": _f(attrs.get("flashlight_difficulty")),
        "slider_factor": _f(attrs.get("slider_factor")),
        "speed_note_count": _f(attrs.get("speed_note_count")),
        "aim_slider_factor": _f(attrs.get("aim_top_weighted_slider_factor")),
        "speed_slider_factor": _f(attrs.get("speed_top_weighted_slider_factor")),
        "ar": _f(attrs.get("approach_rate")),
        "od": _f(attrs.get("overall_difficulty")),
    }
