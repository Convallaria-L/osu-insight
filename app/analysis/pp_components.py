from __future__ import annotations

import json
import logging
import subprocess
import time
from collections.abc import Callable
from typing import Any

import httpx

from app.bridge import bridge_available, bridge_command
from app.config import ROOT
from app.ingest import Bundle
from app.osu.map_cache import resolve_maps

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
log = logging.getLogger("osu_insight.pp_components")

Progress = Callable[[float, str], None]


def _stats(score: dict[str, Any]) -> dict[str, int]:
    return {
        "great": int(score.get("n300") or 0),
        "ok": int(score.get("n100") or 0),
        "meh": int(score.get("n50") or 0),
        "miss": int(score.get("nmiss") or 0),
    }


def enrich_bundle_pp_components(
    bundle: Bundle,
    progress: Progress | None = None,
    *,
    cancelled: Callable[[], bool] | None = None,
    map_client: httpx.Client | None = None,
    map_progress: Callable[[int, int], None] | None = None,
) -> None:
    """Attach official pp_aim / pp_speed / pp_reading to API scores.

    Local bundles already receive these fields from import_lazer.py. API best
    scores do not expose pp components, so compute them with the same official
    C# engine used for reconciliation.
    """
    if bundle.source != "api":
        return

    scores = [
        score
        for score in bundle.scores
        if not score.get("pp_aim") and score.get("beatmap_id")
    ]
    if not scores:
        return
    if not bridge_available():
        bundle.warnings.append("官方引擎不可用，API 三维技能模型不可用。")
        return

    beatmap_ids = {int(score["beatmap_id"]) for score in scores}
    if progress:
        progress(0.40, f"解析 {len(beatmap_ids)} 张谱面（缺失并发下载）")

    started = time.perf_counter()
    stable_index = None
    index_path = ROOT / "data" / "beatmap_index.json"
    if index_path.exists():
        try:
            loaded = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                stable_index = loaded
        except (OSError, json.JSONDecodeError):
            stable_index = None
    def update_maps(done: int, total: int) -> None:
        if map_progress:
            map_progress(done, total)
        if progress and total and (done % 5 == 0 or done == total):
            progress(0.40 + 0.14 * done / total, f"准备谱面 {done}/{total}")

    maps = resolve_maps(
        beatmap_ids, index=stable_index, cancelled=cancelled, client=map_client,
        progress=update_maps,
    )
    if cancelled and cancelled():
        return
    log.info(
        "resolved %d/%d beatmaps in %.1fs",
        len(maps),
        len(beatmap_ids),
        time.perf_counter() - started,
    )

    payload: list[dict[str, Any]] = []
    valid_scores: list[dict[str, Any]] = []
    for score in scores:
        beatmap_id = int(score["beatmap_id"])
        map_path = maps.get(beatmap_id)
        if not map_path:
            continue
        payload.append(
            {
                "beatmap_path": str(map_path),
                "beatmap_id": beatmap_id,
                "mods_json": json.dumps(score.get("mods") or [], ensure_ascii=False),
                "statistics": _stats(score),
                "max_combo": int(score.get("max_combo") or 0),
                "total_score": int(score.get("total_score") or 0),
                "accuracy": (float(score.get("accuracy") or 0.0) / 100.0),
                "is_legacy": not bool(score.get("is_lazer")),
            }
        )
        valid_scores.append(score)

    resolved_ids = {int(score["beatmap_id"]) for score in valid_scores}
    missing_ids = sorted(beatmap_ids - resolved_ids)
    missing = len(missing_ids)
    if missing:
        sample = ", ".join(str(value) for value in missing_ids[:5])
        suffix = "…" if missing > 5 else ""
        bundle.warnings.append(
            f"{missing} 张谱面无法获取，对应成绩没有 pp 分量（IDs: {sample}{suffix}）。请点刷新重试。"
        )
        log.warning("unresolved beatmaps: %s", ", ".join(str(value) for value in missing_ids))

    if not payload:
        bundle.warnings.append("没有可解析的谱面，API 三维技能模型不可用。")
        return

    if progress:
        progress(0.55, f"计算官方 pp 分量 {len(payload)} 条")

    # Background searches for separate players can reach this point together.
    # Use the bridge's stdin so each process gets its own immutable batch.
    result = subprocess.run(
        bridge_command([]),
        input=json.dumps({"scores": payload}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1200,
        creationflags=NO_WINDOW,
    )
    if result.returncode not in (0, 1):
        bundle.warnings.append(f"官方 pp 分量计算失败：{result.stderr[-300:]}")
        return

    start = result.stdout.find("{")
    if start < 0:
        bundle.warnings.append("官方 pp 分量计算没有输出 JSON。")
        return
    output = json.loads(result.stdout[start:])
    results = output.get("results") or []
    errors = 0
    error_messages: list[str] = []

    for score, item in zip(valid_scores, results):
        if item.get("error"):
            errors += 1
            if len(error_messages) < 5:
                error_messages.append(
                    f"{score.get('beatmap_id')} ({score.get('mods_sig')}): {item.get('error')}"
                )
            continue
        score["pp_aim"] = item.get("pp_aim")
        score["pp_speed"] = item.get("pp_speed")
        score["pp_accuracy"] = item.get("pp_accuracy")
        score["pp_reading"] = item.get("pp_reading")
        score["pp_fc"] = item.get("pp_fc")
        # Difficulty attributes in the same bridge result replace the
        # per-(beatmap, mods) API /attributes calls for API analyses.
        bundle.attributes[(int(score["beatmap_id"]), str(score["mods_sig"]))] = {
            "star_rating": item.get("stars"),
            "aim": item.get("aim"),
            "speed": item.get("speed"),
            "reading": item.get("reading"),
            "flashlight": item.get("flashlight"),
            "slider_factor": item.get("slider_factor"),
            "max_combo": item.get("max_combo"),
        }

    if errors:
        bundle.warnings.append(f"{errors} 条成绩无法计算官方 pp 分量。")
        log.warning("bridge pp errors: %s", " | ".join(error_messages))
    if progress:
        progress(0.60, "官方 pp 分量完成")
