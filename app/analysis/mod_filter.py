"""Filtered 表现分 (weighted best scores + bonus).

The mod dialog allows a per-mod choice for every mod:

    ✓  require the mod   (score must contain it)
    ✗  forbid the mod    (score must not contain it)
    blank               (don't care)

and a platform choice (all / stable / lazer).  Matching rule for a score:

    every ✓ mod is present  AND  no ✗ mod is present
    AND platform matches (when not "all")

With no ✓/✗ at all the result is the complete scored pool.
``DT``/``NC`` share one bucket (the UI shows ``DT(NC)``); ``CL`` is a normal
mod bucket.  Afterwards the usual official aggregation is applied:

    best score per beatmap -> all matched maps weighted by 0.95^i (up to 1000)
    -> + bonus pp = 416.6667 * (1 - 0.995^N), N = matched unique maps (<=1000)

When the API result is completely unfiltered (no mods, platform=all) the
profile's official pp is authoritative, so the bonus is derived from it.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from app.osu.mods import KNOWN
from app.osu.stable_db import rank_letter

def _rank(play: dict[str, Any]) -> str | None:
    exact = play.get("rank")
    if exact:
        return str(exact)
    accuracy = play.get("acc")
    if accuracy is None:
        return None
    miss = int(play.get("miss") or 0)
    return rank_letter(float(accuracy), miss, float(accuracy) >= 100.0 and miss == 0)


BONUS_BASE = 416.6667
BONUS_DECAY = 0.995
BONUS_MAX_N = 1000
LIMIT = 200  # rows shown in the result table

# NC is the nightcore variant of DT; the UI reports one bucket for both.
_SPEED_MODS = {"DT", "NC"}
PLATFORMS = ("all", "stable", "lazer")


def split_mods(text: Any) -> list[str]:
    """Split a display string such as ``HDDTALDA`` into acronyms."""
    raw = str(text or "").upper().strip()
    if not raw or raw == "NM":
        return []
    if re.search(r"[+\s,/|]", raw):
        return [part for part in re.split(r"[+\s,/|]+", raw) if part]

    out: list[str] = []
    index = 0
    while index < len(raw):
        for size in (3, 2):
            candidate = raw[index : index + size]
            if candidate in KNOWN:
                out.append(candidate)
                index += size
                break
        else:
            out.append(raw[index : index + 2])
            index += 2
    return out


def bucket_mods(mods: Iterable[str]) -> set[str]:
    """Normalise NC into the DT bucket; CL stays a normal mod; NM is empty."""
    buckets = set()
    for acronym in mods:
        acronym = str(acronym).upper().strip()
        if not acronym or acronym == "NM":
            continue
        buckets.add("DT" if acronym in _SPEED_MODS else acronym)
    return buckets


def bucket_id(bucket: str) -> str:
    """Display id of a bucket: DT -> DT(NC)."""
    return "DT(NC)" if bucket == "DT" else bucket


def normalise_filter(items: Iterable[str]) -> set[str]:
    result = set()
    for item in items:
        text = str(item).strip().upper()
        if not text:
            continue
        # "DT(NC)" is the display label of the merged speed-mod bucket.
        if text in {"DT(NC)", "DTNC", "DT"}:
            result.add("DT")
            continue
        result.update(bucket_mods(split_mods(text)))
    return result


def without_classic(acronyms: Iterable[str]) -> list[str]:
    """Drop the lazer-only CL (Classic) mod from a mod list.

    The Mods distribution ignores CL: single-mod shares don't count it, and
    combination labels merge it into the plain combination (HDCL -> HD).
    """
    return [
        str(acronym).upper()
        for acronym in acronyms
        if str(acronym).upper() not in {"", "CL", "NM"}
    ]


def available_mods(plays: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mod buckets present in the scored pool, with their score counts."""
    counts: dict[str, int] = {}
    for play in plays:
        if (play.get("pp") or 0) <= 0:
            continue
        for bucket in bucket_mods(split_mods(play.get("mods"))):
            counts[bucket] = counts.get(bucket, 0) + 1

    return [
        {"id": bucket_id(bucket), "count": count}
        for bucket, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def available_platforms(plays: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"lazer": 0, "stable": 0}
    for play in plays:
        if (play.get("pp") or 0) <= 0:
            continue
        platform = play.get("platform") or (
            "lazer" if play.get("is_lazer") else "stable"
        )
        if platform in counts:
            counts[platform] += 1
    return counts


def bonus_pp(n_scores: int | None) -> float:
    """Official bonus pp: 416.6667 * (1 - 0.995^N), N capped at 1000."""
    try:
        count = int(n_scores or 0)
    except (TypeError, ValueError):
        count = 0
    count = max(0, min(BONUS_MAX_N, count))
    return BONUS_BASE * (1 - BONUS_DECAY**count) if count > 0 else 0.0


def compute(
    plays: list[dict[str, Any]],
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    *,
    platform: str = "all",
    play_count: int | None = None,
    official_pp: float | None = None,
) -> dict[str, Any]:
    include_set = normalise_filter(include)
    exclude_set = normalise_filter(exclude)
    platform = platform if platform in PLATFORMS else "all"
    total_count = len(plays)

    matched: list[dict[str, Any]] = []
    for play in plays:
        if (play.get("pp") or 0) <= 0:
            continue
        play_platform = play.get("platform") or (
            "lazer" if play.get("is_lazer") else "stable"
        )
        if platform != "all" and play_platform != platform:
            continue
        mods = bucket_mods(split_mods(play.get("mods")))
        if not include_set.issubset(mods):
            continue
        if exclude_set & mods:
            continue
        matched.append(play)

    best: dict[Any, dict[str, Any]] = {}
    for play in matched:
        key = play.get("beatmap_id") or play.get("score_id")
        current = best.get(key)
        if current is None or float(play["pp"]) > float(current["pp"]):
            best[key] = play

    # Official weighting: every matched preserved map counts (up to 1000 rows).
    ordered = sorted(best.values(), key=lambda item: float(item["pp"]), reverse=True)
    weighted_rows = ordered[:BONUS_MAX_N]
    weighted = sum(
        float(item["pp"]) * (0.95**index) for index, item in enumerate(weighted_rows)
    )
    bonus = bonus_pp(len(ordered))
    bonus_source = "estimated"
    if (
        official_pp
        and not include_set
        and not exclude_set
        and platform == "all"
    ):
        implied = float(official_pp) - weighted
        if 0.0 <= implied < BONUS_BASE:
            bonus = implied
            bonus_source = "derived"
    total = weighted + bonus
    ranked = weighted_rows[:LIMIT]

    rows = []
    for position, play in enumerate(ranked, 1):
        rows.append(
            {
                "position": position,
                "score_id": play.get("score_id"),
                "beatmap_id": play.get("beatmap_id"),
                "title": play.get("title"),
                "artist": play.get("artist"),
                "version": play.get("version"),
                "platform": play.get("platform")
                or ("lazer" if play.get("is_lazer") else "stable"),
                "sr": play.get("sr"),
                "mods": play.get("mods"),
                "acc": play.get("acc"),
                "pp": play.get("pp"),
                "rank": _rank(play),
                "weight": round(0.95 ** (position - 1), 6),
                "combo": play.get("combo"),
                "max_combo": play.get("max_combo"),
                "miss": play.get("miss"),
                "ended_at": play.get("ended_at"),
            }
        )

    return {
        "include": [bucket_id(bucket) for bucket in sorted(include_set)],
        "exclude": [bucket_id(bucket) for bucket in sorted(exclude_set)],
        "platform": platform,
        "available_mods": available_mods(plays),
        "available_platforms": available_platforms(plays),
        "pp": {
            "weighted": round(weighted, 2),
            "bonus": round(bonus, 2),
            "total": round(total, 2),
            "bonus_source": bonus_source,
        },
        "counts": {
            "scores": total_count,
            "matched": len(matched),
            "unique_maps": len(best),
            "used": len(weighted_rows),
            "displayed": len(ranked),
        },
        "play_count": play_count,
        "top_plays": rows,
    }
