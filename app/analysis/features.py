from __future__ import annotations

from typing import Any

from app.ingest import Bundle
from app.osu.mods import canonical


def _effective_ar(base: float | None, mods) -> float | None:
    if base is None:
        return None
    value = base
    if mods.has_hr:
        value = min(10.0, value * 1.4)
    if "EZ" in mods.acronyms:
        value = value * 0.5
    return round(value, 2)


def _effective_od(base: float | None, mods) -> float | None:
    if base is None:
        return None
    value = base
    if mods.has_hr:
        value = min(10.0, value * 1.4)
    if "EZ" in mods.acronyms:
        value = value * 0.5
    return round(value, 2)


def build_rows(bundle: Bundle) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for score in bundle.scores:
        beatmap_id = int(score["beatmap_id"])
        beatmap = bundle.beatmaps.get(beatmap_id) or {}
        mods = canonical(score.get("mods"))
        attrs = bundle.attributes.get((beatmap_id, mods.sig)) or {}

        base_ar = beatmap.get("ar")
        base_od = beatmap.get("od")
        max_combo = beatmap.get("max_combo") or attrs.get("max_combo")
        combo = score.get("max_combo")
        hits = sum(
            int(score.get(k) or 0) for k in ("n300", "n100", "n50", "nmiss")
        )
        sr = attrs.get("star_rating") or beatmap.get("star_rating")

        rows.append(
            {
                "score_id": score.get("id"),
                "beatmap_id": beatmap_id,
                "beatmapset_id": beatmap.get("beatmapset_id"),
                "title": beatmap.get("title") or "未知曲目",
                "artist": beatmap.get("artist") or "未知艺术家",
                "version": beatmap.get("version") or "",
                "creator": beatmap.get("creator") or "",
                "tags": beatmap.get("tags") or "",
                "related_tags": beatmap.get("related_tags") or [],
                "mods": mods.display_str,
                "mod_list": list(mods.display),
                "mods_sig": mods.sig,
                "sr": round(float(sr), 2) if sr is not None else None,
                "aim": attrs.get("aim"),
                "speed": attrs.get("speed"),
                "reading": attrs.get("reading"),
                "flashlight": attrs.get("flashlight"),
                "slider_factor": attrs.get("slider_factor"),
                "speed_note_count": attrs.get("speed_note_count"),
                "pp_aim": score.get("pp_aim") if score.get("pp_aim") is not None else attrs.get("pp_aim"),
                "pp_speed": score.get("pp_speed") if score.get("pp_speed") is not None else attrs.get("pp_speed"),
                "pp_accuracy": score.get("pp_accuracy") if score.get("pp_accuracy") is not None else attrs.get("pp_accuracy"),
                "pp_reading": score.get("pp_reading") if score.get("pp_reading") is not None else attrs.get("pp_reading"),
                "pp_fc": score.get("pp_fc") if score.get("pp_fc") is not None else attrs.get("pp_fc"),
                "bpm": beatmap.get("bpm"),
                "ar": _effective_ar(base_ar, mods),
                "od": _effective_od(base_od, mods),
                "drain_time": beatmap.get("drain_time"),
                "length": beatmap.get("total_length"),
                "pp": score.get("pp"),
                "acc": score.get("accuracy"),
                "combo": combo,
                "max_combo": max_combo,
                "combo_ratio": (
                    round(combo / max_combo, 3)
                    if combo and max_combo and max_combo > 0
                    else None
                ),
                "miss": score.get("nmiss") or 0,
                "hits": hits,
                "miss_rate": round((score.get("nmiss") or 0) / hits, 4) if hits else 0.0,
                "rank_letter": score.get("rank"),
                "ended_at": score.get("ended_at"),
                "is_lazer": bool(score.get("is_lazer")),
                "platform": score.get("platform")
                or ("lazer" if score.get("is_lazer") else "stable"),
                "has_attrs": bool(attrs),
                "has_hd": mods.has_hd,
                "has_dt": mods.has_dt,
                "has_fl": mods.has_fl,
            }
        )
    return rows
