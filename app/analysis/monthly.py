from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.analysis.mod_filter import BONUS_MAX_N, bonus_pp


def _parse_month(value: Any) -> tuple[int, int] | None:
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.year, moment.month


def _month_index(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def _month_label(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def weighted_top_pp(pps: list[float], limit: int = 200) -> float:
    ordered = sorted(pps, reverse=True)[:limit]
    return sum(pp * (0.95**i) for i, pp in enumerate(ordered))


def monthly_top_pp(
    rows: list[dict[str, Any]],
    *,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Cumulative Top 200 pp (with bonus pp) at the end of every month.

    For month M, consider every score dated up to the end of M, keep only the
    best score per beatmap (same rule as the official best list), take the top
    ``limit`` and apply the ``0.95^i`` weighting.  The official bonus pp
    (416.6667 * (1 - 0.995^N), N = de-duplicated maps up to 1000) is added on
    top, matching the total pp shown in the player card.
    """
    dated: list[tuple[int, float, Any]] = []
    for row in rows:
        pp = row.get("pp")
        if not pp or float(pp) <= 0:
            continue
        month = _parse_month(row.get("ended_at"))
        if month is None:
            continue
        dated.append((_month_index(*month), float(pp), row.get("beatmap_id")))

    if not dated:
        return []

    dated.sort(key=lambda item: item[0])
    first = dated[0][0]
    last = dated[-1][0]
    if last < first:
        return []

    series: list[dict[str, Any]] = []
    cursor = 0
    for month in range(first, last + 1):
        while cursor < len(dated) and dated[cursor][0] <= month:
            cursor += 1

        best: dict[Any, float] = {}
        for index in range(cursor):
            _, pp, beatmap_id = dated[index]
            key = beatmap_id if beatmap_id is not None else index
            if pp > best.get(key, 0.0):
                best[key] = pp

        weighted = weighted_top_pp(list(best.values()), limit)
        bonus = bonus_pp(min(BONUS_MAX_N, len(best)))
        series.append(
            {
                "month": _month_label(month),
                "pp": round(weighted + bonus, 2),
                "weighted_pp": round(weighted, 2),
                "bonus_pp": round(bonus, 2),
                "scores": len(best),
            }
        )

    return series
