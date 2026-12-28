from __future__ import annotations

from typing import Any

LABELS = {
    "aim": ("aim_jump", "跳跃 / 瞄准型"),
    "speed": ("speed_stream", "连打 / 手速型"),
    "reading": ("reading_hd", "读谱 / HD 型"),
    "precision": ("precision", "准度型"),
    "stamina": ("stamina", "长图耐力型"),
    "tech": ("tech_slider", "技巧 / 滑条型"),
    "fl": ("fl_specialist", "FL 特化型"),
    "balanced": ("balanced", "均衡型"),
}


def classify(skills: dict[str, dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    usable = [r for r in rows if (r.get("pp") or 0) > 0]
    total = len(usable) or 1
    hd_ratio = sum(1 for r in usable if r.get("has_hd")) / total
    fl_ratio = sum(1 for r in usable if r.get("has_fl")) / total

    scores = {key: float(value.get("share") or 0.0) for key, value in skills.items()}
    scores["reading"] = scores.get("reading", 0.0) + 0.10 * hd_ratio
    scores["fl"] = fl_ratio * 0.45

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_key, top_value = ranked[0]
    second_value = ranked[1][1] if len(ranked) > 1 else 0.0

    if top_key == "fl" and fl_ratio < 0.15:
        top_key, top_value = "balanced", 0.0
    if top_value < 0.24:
        top_key = "balanced"

    key, label = LABELS.get(top_key, LABELS["balanced"])
    margin = max(0.0, top_value - second_value)
    confidence = round(min(0.95, max(0.45, 0.5 + margin * 2.5)), 2)
    return {
        "key": key,
        "label": label,
        "confidence": confidence,
        "hd_ratio": round(hd_ratio, 3),
        "fl_ratio": round(fl_ratio, 3),
    }
