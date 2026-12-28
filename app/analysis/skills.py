from __future__ import annotations

import math
from typing import Any

AXES: tuple[str, ...] = ("aim", "speed", "reading", "precision", "stamina", "tech")

AXIS_LABELS = {
    "aim": "Aim 瞄准",
    "speed": "Speed 手速",
    "reading": "Reading 读谱",
    "precision": "Precision 准度",
    "stamina": "Stamina 耐力",
    "tech": "Tech 技巧",
}


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _value(row: dict[str, Any], axis: str) -> float:
    """Map each axis onto a rough 0..1 scale.

    These scales are deliberately simple and documented in the design doc:
    they are for *shape*, not for absolute claims.  The unit mismatch is the
    reason the UI labels this chart as experimental.
    """
    if axis == "aim":
        return _clamp((row.get("aim") or 0.0) / 8.0)
    if axis == "speed":
        return _clamp((row.get("speed") or 0.0) / 8.0)
    if axis == "reading":
        return _clamp((row.get("reading") or 0.0) / 6.0)
    if axis == "precision":
        return _clamp(((row.get("acc") or 0.0) - 90.0) / 10.0)
    if axis == "stamina":
        return _clamp((row.get("drain_time") or 0.0) / 300.0)
    if axis == "tech":
        return _clamp(((row.get("slider_factor") or 0.90) - 0.90) / 0.10)
    return 0.0


def compute_skills(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    usable = [r for r in rows if (r.get("pp") or 0) > 0]
    if not usable:
        return {
            axis: {"raw": 0.0, "share": 0.0, "label": AXIS_LABELS[axis]}
            for axis in AXES
        }

    weights = [math.sqrt(float(r["pp"])) for r in usable]
    total_weight = sum(weights) or 1.0

    raw: dict[str, float] = {}
    for axis in AXES:
        raw[axis] = sum(w * _value(r, axis) for w, r in zip(weights, usable)) / total_weight

    total = sum(raw.values()) or 1.0
    return {
        axis: {
            "raw": round(raw[axis], 3),
            "share": round(raw[axis] / total, 3),
            "label": AXIS_LABELS[axis],
        }
        for axis in AXES
    }
