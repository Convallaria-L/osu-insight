from __future__ import annotations

from typing import Any

AXES3: tuple[str, ...] = ("aim", "speed", "reading")
TOP_LIMIT = 200


def compute_skills3(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pure three-way pp decomposition for the top 200 unique beatmaps.

    The inputs are official performance-component pp values from the C# bridge
    (pp_aim / pp_speed / pp_reading), not the raw difficulty attributes.  The
    three axes stay pure: Accuracy pp and bonus pp are reported separately and
    are not folded into the radar chart.

    ``accuracy_pp`` is the weighted official Accuracy component when available;
    for old/mocked rows without per-score ``pp_accuracy`` it falls back to
    (weighted total pp - weighted three-axis sum).
    """
    usable: list[dict[str, Any]] = []
    for row in rows:
        if (row.get("pp") or 0) <= 0:
            continue
        if any(row.get(f"pp_{axis}") is None for axis in AXES3):
            continue
        usable.append(row)

    if not usable:
        return None

    top = sorted(usable, key=lambda row: float(row["pp"]), reverse=True)[:TOP_LIMIT]
    totals = {axis: 0.0 for axis in AXES3}
    weighted_total = 0.0
    weighted_accuracy = 0.0
    all_accuracy = True
    for index, row in enumerate(top):
        weight = 0.95**index
        for axis in AXES3:
            totals[axis] += weight * max(0.0, float(row.get(f"pp_{axis}") or 0.0))
        weighted_total += weight * float(row.get("pp") or 0.0)
        accuracy_value = row.get("pp_accuracy")
        if accuracy_value is None:
            all_accuracy = False
        else:
            weighted_accuracy += weight * max(0.0, float(accuracy_value))

    total = sum(totals.values())
    if total <= 0:
        return None

    if all_accuracy:
        accuracy_pp = weighted_accuracy
        accuracy_source = "official"
    else:
        accuracy_pp = max(0.0, weighted_total - total)
        accuracy_source = "derived"

    shares = {axis: totals[axis] / total for axis in AXES3}
    dominant = max(shares, key=shares.get)

    return {
        "axes": list(AXES3),
        "pp": {axis: round(totals[axis], 2) for axis in AXES3},
        "total_pp": round(total, 2),
        "accuracy_pp": round(accuracy_pp, 2),
        "accuracy_source": accuracy_source,
        "weighted_total_pp": round(weighted_total, 2),
        "bonus_pp": None,  # filled in by the pipeline from career bonus
        "shares": {axis: round(shares[axis], 4) for axis in AXES3},
        "center": {axis: 0.3333 for axis in AXES3},
        "dominant": dominant,
        "sample": len(top),
        "weighting": "0.95^i",
    }
