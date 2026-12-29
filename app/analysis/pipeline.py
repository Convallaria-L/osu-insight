from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any

from app.analysis.archetype import classify
from app.analysis.features import build_rows
from app.analysis.mod_filter import (
    BONUS_BASE,
    BONUS_DECAY,
    BONUS_MAX_N,
    available_mods as mod_available_mods,
    available_platforms as mod_available_platforms,
    bonus_pp as calc_bonus_pp,
    split_mods,
    without_classic,
)
from app.analysis.monthly import monthly_top_pp
from app.analysis.skills import compute_skills
from app.analysis.skills3 import compute_skills3
from app.ingest import Bundle

# Rows shown in the "Top 成绩" table (API: all available best scores, 200).
TOP_LIMIT = 200


def _r(value: float | None, digits: int = 2) -> float | None:
    return round(float(value), digits) if value is not None else None


def mod_combination_name(row: dict[str, Any]) -> str:
    """Combination label with CL stripped (HDCL -> HD, CL -> NM)."""
    acronyms = row.get("mod_list") or split_mods(row.get("mods"))
    return "".join(without_classic(acronyms)) or "NM"


def tag_statistics(rows: list[dict[str, Any]]) -> tuple[int, int, list[dict[str, Any]]]:
    """Top-200 tag frequencies with the denominator being tagged maps only.

    A map contributes each tag at most once.  Maps without related_tags do not
    count in the share denominator.  Example: three maps (tag1, tag1+tag2, no
    tags) gives tag1 = 2/2, tag2 = 1/2.

    Returns (total_maps, tagged_maps, frequencies).
    """
    tags_by_map: dict[Any, set[str]] = {}
    for index, row in enumerate(rows):
        key = row.get("beatmap_id")
        if key is None:
            key = ("row", index)
        tags = tags_by_map.setdefault(key, set())
        for tag in row.get("related_tags") or []:
            name = str(tag).strip()
            if name:
                tags.add(name)
    total_maps = len(tags_by_map)
    tagged_maps = sum(1 for tags in tags_by_map.values() if tags)
    counts: Counter[str] = Counter()
    for tags in tags_by_map.values():
        counts.update(tags)
    frequencies = (
        [
            {
                "tag": tag,
                "count": count,
                "share": round(count / tagged_maps, 3) if tagged_maps else 0.0,
            }
            for tag, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:10]
        ]
        if total_maps
        else []
    )
    return total_maps, tagged_maps, frequencies


def analyze(
    bundle: Bundle,
    *,
    engine_version: str,
    algorithm_epoch: str,
    demo: bool = False,
) -> dict[str, Any]:
    rows = build_rows(bundle)
    valid = [row for row in rows if (row.get("pp") or 0) > 0]

    # osu! best is one score per beatmap. Local Realm can contain multiple
    # attempts on the same map; deduplicate before the top-100 weighted sum.
    if bundle.source in {"api", "local-lazer"}:
        best_by_map: dict[int, dict[str, Any]] = {}
        for row in valid:
            beatmap_id = row.get("beatmap_id")
            current = best_by_map.get(beatmap_id)
            if current is None or float(row["pp"]) > float(current["pp"]):
                best_by_map[beatmap_id] = row
        candidates = list(best_by_map.values())
    else:
        candidates = valid

    # Official aggregation (osu-queue-score-statistics UserTotalPerformanceAggregateHelper):
    #   * best score per beatmap (preserved user highs), ordered by pp desc
    #   * weighted sum over ALL of them (server reads at most 1000 rows)
    #   * bonus = 416.6667 * (1 - 0.995 ^ N), N = number of those scores (<=1000)
    #   * total accuracy = 0.95^i weighted mean of the same rows
    weighted_rows = sorted(candidates, key=lambda row: float(row["pp"]), reverse=True)[
        :BONUS_MAX_N
    ]
    pps = [float(row["pp"]) for row in weighted_rows]
    pp_recomputed = sum(pp * (0.95**i) for i, pp in enumerate(pps))
    bonus_n = min(BONUS_MAX_N, len(pps))
    bonus_source = "estimated"

    profile_accuracy = bundle.user.get("accuracy")
    accuracy_scope = "profile" if bundle.source == "api" else "local-mean"
    if bundle.source in {"local-lazer", "local"}:
        # Same formula as the official total accuracy: weighted by 0.95^i over
        # the de-duplicated, pp-ordered best scores (up to 1000), then averaged.
        weights = [0.95**i for i in range(len(weighted_rows))]
        denom = sum(weights)
        if denom > 0:
            acc_sum = sum(
                float(row.get("acc") or 0.0) * weight
                for row, weight in zip(weighted_rows, weights)
            )
            profile_accuracy = acc_sum / denom
        accuracy_scope = "official-weighted"

    official_pp = bundle.user.get("pp")
    if bundle.source == "api" and official_pp:
        # The API only exposes the top 200 scores, so N (all preserved highs,
        # up to 1000) is unknown. Derive the bonus the profile total implies.
        implied = float(official_pp) - pp_recomputed
        if 0.0 <= implied < BONUS_BASE:
            bonus_pp = implied
            bonus_source = "derived"
            ratio = 1.0 - implied / BONUS_BASE
            if 0.0 < ratio < 1.0:
                bonus_n = int(round(math.log(ratio) / math.log(BONUS_DECAY)))
        else:
            bonus_pp = calc_bonus_pp(bonus_n)
    else:
        bonus_pp = calc_bonus_pp(bonus_n)

    pp_total_estimate = pp_recomputed + bonus_pp

    delta_pct: float | None = None
    if official_pp:
        delta_pct = (pp_total_estimate - float(official_pp)) / float(official_pp) * 100.0

    # The radar shows the pure Aim / Speed / Reading pp components; the
    # Accuracy component and bonus pp are kept as separate rows in the UI.
    skills = compute_skills(valid)
    skills3 = compute_skills3(candidates)
    if skills3 is None and bundle.source == "demo":
        proxy_rows = []
        for row in candidates:
            components = sum(
                max(0.0, float(row.get(key) or 0.0))
                for key in ("aim", "speed", "reading")
            )
            if components <= 0:
                continue
            scale = max(0.0, float(row.get("pp") or 0.0)) / components
            proxy = dict(row)
            proxy["pp_aim"] = max(0.0, float(row.get("aim") or 0.0)) * scale
            proxy["pp_speed"] = max(0.0, float(row.get("speed") or 0.0)) * scale
            proxy["pp_reading"] = max(0.0, float(row.get("reading") or 0.0)) * scale
            proxy_rows.append(proxy)
        skills3 = compute_skills3(proxy_rows)
        if skills3:
            skills3["proxy"] = True
    if skills3 is not None:
        skills3["bonus_pp"] = _r(bonus_pp)
    archetype = classify(skills, valid)

    generated_at = datetime.now(timezone.utc)
    rank_history = bundle.user.get("rank_history") or []
    # osu! API rank_history is a daily series ordered oldest -> newest; the last
    # value is the current rank.  Attach the corresponding dates so charts use
    # dates instead of 1..N.
    rank_history_dates = [
        (generated_at.date() - timedelta(days=len(rank_history) - 1 - index)).isoformat()
        for index in range(len(rank_history))
    ]

    # All visible "Top" analytics (mods, tags, accuracy, 3-axis model and the
    # score table) use the Top 200 de-duplicated best scores.
    ordered_rows = sorted(candidates, key=lambda row: float(row["pp"]), reverse=True)
    top_rows = ordered_rows[:TOP_LIMIT]
    top = top_rows
    top_plays: list[dict[str, Any]] = []
    for position, row in enumerate(top_rows, 1):
        top_plays.append(
            {
                "position": position,
                "score_id": row["score_id"],
                "beatmap_id": row["beatmap_id"],
                "beatmapset_id": row["beatmapset_id"],
                "title": row["title"],
                "artist": row["artist"],
                "version": row["version"],
                "sr": row["sr"],
                "mods": row["mods"],
                "acc": _r(row["acc"]),
                "pp": _r(row["pp"]),
                "pp_aim": _r(row.get("pp_aim")),
                "pp_speed": _r(row.get("pp_speed")),
                "pp_accuracy": _r(row.get("pp_accuracy")),
                "pp_reading": _r(row.get("pp_reading")),
                "pp_fc": _r(row.get("pp_fc")),
                "combo": row["combo"],
                "max_combo": row["max_combo"],
                "combo_ratio": row["combo_ratio"],
                "miss": row["miss"],
                "rank": row["rank_letter"],
                "ended_at": row["ended_at"],
                "is_lazer": row["is_lazer"],
                "platform": row.get("platform") or ("lazer" if row["is_lazer"] else "stable"),
                "aim": _r(row["aim"]),
                "speed": _r(row["speed"]),
                "reading": _r(row["reading"]),
                "length": row["length"],
            }
        )

    # Counted over the same Top 200 rows the table shows (best score per beatmap),
    # otherwise the panel disagrees with the visible list (e.g. NM rows that
    # exist in the full local archive but never reach Top 200).
    # Combination stats ignore CL: HDCL merges into HD, CL-only becomes NM.
    mod_counts = Counter(mod_combination_name(row) for row in top)
    total_mods = len(top) or 1
    mods = [
        {"mods": name, "count": count, "share": round(count / total_mods, 3)}
        for name, count in mod_counts.most_common(8)
    ]

    # Same Top 200, but each score contributes once per individual mod:
    # "HDDTALDA" -> HD, DT, AL, DA. Shares are per score, so they can sum > 100%.
    # CL is excluded from the breakdown.
    single_counts: Counter[str] = Counter()
    for row in top:
        acronyms = row.get("mod_list") or split_mods(row.get("mods"))
        for acronym in without_classic(acronyms):
            # NC is a 1.5x speed mod just like DT; report them as one bucket.
            single_counts["DT" if acronym == "NC" else acronym] += 1
    mods_breakdown = [
        {
            "mod": "DT(NC)" if name == "DT" else name,
            "count": count,
            "share": round(count / total_mods, 3),
        }
        for name, count in single_counts.most_common(12)
    ]

    tag_total, tag_sample, tag_frequencies = tag_statistics(top)

    def distribution(key: str, digits: int = 2, rows: list[dict[str, Any]] | None = None) -> list[float]:
        values: list[float] = []
        for row in (rows if rows is not None else valid):
            value = row.get(key)
            if value is None:
                continue
            try:
                values.append(round(float(value), digits))
            except (TypeError, ValueError):
                continue
        return values

    sr_values = [row["sr"] for row in top if row.get("sr") is not None]
    all_sr = [row["sr"] for row in valid if row.get("sr") is not None]
    top_acc = [float(row["acc"]) for row in top if row.get("acc") is not None]

    covered = sum(1 for row in valid if row.get("has_attrs"))
    warnings = list(bundle.warnings)
    if valid and covered < len(valid):
        warnings.append(f"{len(valid) - covered} 条成绩缺少难度属性，技能图的可信度下降。")
    if delta_pct is not None and abs(delta_pct) > 1.5:
        warnings.append(
            f"表现分估算（加权和 + bonus）与官方 pp 相差 {delta_pct:+.1f}%，"
            "可能是 best 列表不完整，或成绩口径（lazer/legacy）不同。"
        )
    if len(valid) < 20:
        warnings.append(f"有效成绩只有 {len(valid)} 条，画像仅作方向参考。")
    if demo or bundle.source == "demo":
        warnings.append("当前是演示数据：玩家、成绩和对比样本均为合成示例。")

    return {
        "user": {
            "id": bundle.user.get("id"),
            "username": bundle.user.get("username"),
            "country_code": bundle.user.get("country_code"),
            "avatar_url": bundle.user.get("avatar_url"),
            "cover_url": bundle.user.get("cover_url"),
            "pp": _r(bundle.user.get("pp")),
            "global_rank": bundle.user.get("global_rank"),
            "country_rank": bundle.user.get("country_rank"),
            "accuracy": _r(profile_accuracy),
            "play_count": bundle.user.get("play_count"),
            "play_time": bundle.user.get("play_time"),
            "level": _r(bundle.user.get("level"), 1),
        },
        "career": {
            "pp": _r(official_pp),
            "pp_recomputed": _r(pp_recomputed),
            "bonus_pp": _r(bonus_pp),
            "bonus_n": bonus_n,
            "bonus_source": bonus_source,
            "pp_total_estimate": _r(pp_total_estimate),
            "pp_delta_pct": _r(delta_pct),
            "global_rank": bundle.user.get("global_rank"),
            "country_rank": bundle.user.get("country_rank"),
            "accuracy": _r(profile_accuracy),
            "accuracy_top200": _r(mean(top_acc), 2) if top_acc else None,
            "accuracy_scope": accuracy_scope,
            "play_count": bundle.user.get("play_count"),
            "play_count_total": bundle.user.get("play_count"),
            "scored_count": len(valid),
            "play_time": bundle.user.get("play_time"),
            "level": _r(bundle.user.get("level"), 1),
            "top_play_pp": _r(pps[0]) if pps else None,
            "avg_top_sr": _r(mean(sr_values), 2) if sr_values else None,
            "max_sr": _r(max(all_sr), 2) if all_sr else None,
            "score_count": len(valid),
            "best_map_count": len(candidates),
        },
        "skills": skills,
        "skills3": skills3,
        "archetype": archetype,
        "mods": mods,
        "mods_breakdown": mods_breakdown,
        "tag_frequencies": tag_frequencies,
        "monthly_pp": monthly_top_pp(valid, limit=TOP_LIMIT)
        if bundle.source in {"local-lazer", "local"}
        else [],
        "tag_sample": tag_sample,
        "tag_base": tag_sample,
        "tag_total": tag_total,
        "available_mods": mod_available_mods(valid),
        "pool_platforms": mod_available_platforms(valid),
        "top_plays": top_plays,
        "score_index": [
            {
                "score_id": row["score_id"],
                "beatmap_id": row["beatmap_id"],
                "title": row["title"],
                "artist": row["artist"],
                "version": row["version"],
                "sr": row["sr"],
                "mods": row["mods"],
                "acc": _r(row["acc"]),
                "pp": _r(row["pp"]),
                "combo": row["combo"],
                "max_combo": row["max_combo"],
                "miss": row["miss"],
                "rank": row["rank_letter"],
                "ended_at": row["ended_at"],
                "platform": row.get("platform") or ("lazer" if row["is_lazer"] else "stable"),
            }
            for row in valid
        ],
        "distributions": {
            "sr": distribution("sr"),
            "sr_top100": distribution("sr", rows=top_rows[:100]),
            "sr_top200": distribution("sr", rows=top_rows),
            "pp": distribution("pp", 1),
            "pp_top100": distribution("pp", 1, rows=top_rows[:100]),
            "pp_top200": distribution("pp", 1, rows=top_rows),
            "bpm": distribution("bpm", 1),
            "ar": distribution("ar", 1),
            "od": distribution("od", 1),
            "drain_minutes": [round(v / 60.0, 1) for v in distribution("drain_time", 0)],
            "acc": distribution("acc", 2),
        },
        "rank_history": rank_history,
        "rank_history_dates": rank_history_dates,
        "warnings": warnings,
        "meta": {
            "generated_at": generated_at.isoformat(timespec="seconds"),
            "algorithm_epoch": algorithm_epoch,
            "engine_version": engine_version,
            "source": bundle.source,
            "demo": bool(demo or bundle.source == "demo"),
            "score_count": len(valid),
            "attribute_coverage": round(covered / len(valid), 3) if valid else 0.0,
        },
    }
