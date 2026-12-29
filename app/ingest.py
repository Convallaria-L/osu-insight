from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.db import Database
from app.osu.client import OsuClient
from app.osu.mods import canonical, from_sig
from app.osu.parse import parse_attributes, parse_beatmap, parse_score, parse_user
from app.osu.related_tags import extract_tags, load_cache, save_cache

Progress = Callable[[float, str], None]


@dataclass
class Bundle:
    user: dict[str, Any]
    scores: list[dict[str, Any]]
    beatmaps: dict[int, dict[str, Any]]
    attributes: dict[tuple[int, str], dict[str, Any]]
    source: str = "api"
    warnings: list[str] = field(default_factory=list)


def _attrs_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "star_rating": row.get("star_rating"),
        "aim": row.get("aim"),
        "speed": row.get("speed"),
        "reading": row.get("reading"),
        "flashlight": row.get("flashlight"),
        "speed_note_count": row.get("speed_note_count"),
        "slider_factor": row.get("slider_factor"),
        "aim_slider_factor": row.get("aim_top_weighted_slider_factor"),
        "speed_slider_factor": row.get("speed_top_weighted_slider_factor"),
        "max_combo": row.get("max_combo"),
        "ar": row.get("ar"),
        "od": row.get("od"),
    }


async def fetch_missing_attributes(
    client: OsuClient,
    db: Database,
    bundle: Bundle,
    *,
    engine_version: str,
    progress: Progress | None = None,
) -> None:
    """Fetch API difficulty attributes only for scores the bridge could not do.

    The bridge normally returns stars/aim/speed/reading in the same pass as the
    pp components.  If a map download or bridge calculation fails, API
    /beatmaps/{id}/attributes still gives the modded SR and difficulty shape;
    without this fallback those rows would show the pre-mod beatmap SR.
    """
    needed: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()
    for score in bundle.scores:
        beatmap_id = int(score.get("beatmap_id") or 0)
        mods_sig = str(score.get("mods_sig") or "")
        if not beatmap_id:
            continue
        key = (beatmap_id, mods_sig)
        if key in seen:
            continue
        attrs = bundle.attributes.get(key) or {}
        if attrs.get("star_rating") is not None:
            continue
        seen.add(key)
        needed.append(key)
    if not needed:
        return

    if progress:
        progress(0.61, f"补取难度属性 {len(needed)} 条")

    semaphore = asyncio.Semaphore(4)

    async def fetch_one(beatmap_id: int, mods_sig: str) -> tuple[int, str, dict[str, Any] | None, str]:
        async with semaphore:
            cached = db.get_difficulty(beatmap_id, "osu", mods_sig)
            if cached and cached.get("engine_version") == engine_version:
                return beatmap_id, mods_sig, _attrs_from_row(cached), ""
            try:
                payload = await client.get_attributes(beatmap_id, from_sig(mods_sig))
                attrs = parse_attributes(payload)
                db.save_difficulty(
                    beatmap_id,
                    "osu",
                    mods_sig,
                    attrs,
                    source="api",
                    engine_version=engine_version,
                )
                return beatmap_id, mods_sig, attrs, ""
            except Exception as exc:  # noqa: BLE001
                return beatmap_id, mods_sig, None, str(exc)

    tasks = [asyncio.create_task(fetch_one(bid, sig)) for bid, sig in needed]
    failures = 0
    for index, task in enumerate(asyncio.as_completed(tasks), 1):
        beatmap_id, mods_sig, attrs, error = await task
        if attrs:
            bundle.attributes[(beatmap_id, mods_sig)] = attrs
        else:
            failures += 1
            if failures <= 3:
                bundle.warnings.append(
                    f"谱面 {beatmap_id} ({mods_sig}) 的 API 难度属性补取失败：{error}"
                )
        if progress:
            progress(0.61 + 0.04 * index / len(needed), f"补取难度属性 {index}/{len(needed)}")
    if failures > 3:
        bundle.warnings.append(
            f"共 {failures} 条成绩的难度属性补取失败（SR 可能退回无 mod 值）。"
        )


async def fetch_tags(
    client: OsuClient,
    beatmaps: dict[int, dict[str, Any]],
    warnings: list[str],
    *,
    progress: Progress | None = None,
    on_tags: Callable[[dict[str, list[str]], list[int]], None] | None = None,
) -> None:
    report = progress or (lambda *_: None)
    # related_tags are not included in score/beatmap payloads and are cached
    # separately.  Fetch any missing mapsets so API analyses don't silently
    # under-count tagged (or untagged) maps.  Successful empty results are also
    # cached to avoid re-fetching mapsets that genuinely have no tags.
    tag_cache = load_cache()
    mapsets = sorted(
        {
            int(beatmap["beatmapset_id"])
            for beatmap in beatmaps.values()
            if beatmap.get("beatmapset_id")
        }
    )
    missing_mapsets = [mid for mid in mapsets if str(mid) not in tag_cache]
    def report_tags() -> None:
        if on_tags:
            on_tags(tag_cache, mapsets)

    report_tags()
    tag_errors = 0
    if missing_mapsets:
        report(0.18, f"补全谱面标签（{len(missing_mapsets)} 个谱面集）…")
        # Use the client's 60/min limiter with a few concurrent requests so the
        # 1-second spacing is actually utilized instead of waiting for each
        # response serially.  The limiter still keeps us within API limits.
        semaphore = asyncio.Semaphore(4)

        async def fetch_one(beatmapset_id: int) -> tuple[int, list[str] | None, str]:
            async with semaphore:
                try:
                    data = await client.get_beatmapset(beatmapset_id)
                    return beatmapset_id, extract_tags(data), ""
                except Exception as exc:  # noqa: BLE001 - keep the analysis running
                    return beatmapset_id, None, str(exc)

        tasks = [asyncio.create_task(fetch_one(mid)) for mid in missing_mapsets]
        try:
            for index, task in enumerate(asyncio.as_completed(tasks), 1):
                beatmapset_id, tags, error = await task
                if tags is None:
                    tag_errors += 1
                    if tag_errors <= 3:
                        warnings.append(
                            f"谱面集 {beatmapset_id} 的 related_tags 获取失败：{error}"
                        )
                else:
                    tag_cache[str(beatmapset_id)] = tags
                if index % 10 == 0 or index == len(missing_mapsets):
                    save_cache(tag_cache)
                if index == 1 or index % 5 == 0 or index == len(missing_mapsets):
                    report_tags()
                report(
                    0.18 + 0.06 * index / len(missing_mapsets),
                    f"补全谱面标签 {index}/{len(missing_mapsets)}",
                )
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if tag_errors > 3:
            warnings.append(
                f"共 {tag_errors} 个谱面集的 related_tags 获取失败，下次分析会重试。"
            )
    for beatmap in beatmaps.values():
        beatmap["related_tags"] = tag_cache.get(str(beatmap.get("beatmapset_id")), [])


async def fetch_bundle(
    client: OsuClient,
    db: Database,
    username: str,
    *,
    engine_version: str,
    progress: Progress | None = None,
    fetch_attributes: bool = True,
    defer_tags: bool = False,
    on_user: Callable[[dict], None] | None = None,
    on_scores: Callable[[list[dict]], None] | None = None,
) -> Bundle:
    def report(pct: float, message: str) -> None:
        if progress:
            progress(pct, message)

    warnings: list[str] = []

    report(0.03, "读取玩家资料")
    raw_user = await client.get_user(username)
    user = parse_user(raw_user)
    if not user["id"]:
        raise ValueError("无法解析玩家 id")

    if on_user:
        on_user(user)

    report(0.08, "正在读取最佳成绩…")
    raw_scores = await client.get_scores_extended(
        user["id"], best_pages=2, recent_limit=0, on_page=on_scores
    )
    scores: list[dict[str, Any]] = []
    for raw in raw_scores:
        if not raw.get("beatmap"):
            continue
        parsed = parse_score(raw)
        if not parsed.get("beatmap_id"):
            continue
        parsed["user_id"] = parsed.get("user_id") or user["id"]
        mods = canonical(parsed["mods"])
        parsed["mods_sig"] = mods.sig
        scores.append(parsed)

    if not scores:
        warnings.append("该玩家没有可用的 best 成绩（可能未上传成绩或处于 restricted 状态）。")

    beatmap_ids: list[int] = []
    seen_maps: set[int] = set()
    for score in scores:
        bid = int(score["beatmap_id"])
        if bid not in seen_maps:
            seen_maps.add(bid)
            beatmap_ids.append(bid)

    report(0.15, f"读取 {len(beatmap_ids)} 张谱面")
    beatmaps: dict[int, dict[str, Any]] = {}
    for start in range(0, len(beatmap_ids), 50):
        chunk = beatmap_ids[start : start + 50]
        for raw in await client.get_beatmaps(chunk):
            parsed = parse_beatmap(raw)
            if parsed.get("id"):
                beatmaps[int(parsed["id"])] = parsed

    # fall back to the beatmap embedded in each score
    for score in scores:
        bid = int(score["beatmap_id"])
        if bid not in beatmaps:
            embedded = parse_beatmap({
                **(score.get("beatmap") or {}),
                "beatmapset": score.get("beatmapset") or {},
            })
            if embedded.get("id"):
                beatmaps[bid] = embedded
            else:
                warnings.append(f"谱面 {bid} 的元数据缺失。")

    # Commit each group once. A per-row commit leaves the browser's event
    # loop unresponsive while a 200-score profile writes hundreds of rows.
    await asyncio.to_thread(db.upsert_beatmaps, beatmaps.values())
    if not defer_tags:
        await fetch_tags(client, beatmaps, warnings, progress=progress)

    attributes: dict[tuple[int, str], dict[str, Any]] = {}
    if fetch_attributes:
        report(0.25, "读取难度属性（按 谱面 × mods 缓存）")
        unique: list[tuple[int, str]] = []
        seen_keys: set[tuple[int, str]] = set()
        for score in scores:
            key = (int(score["beatmap_id"]), str(score["mods_sig"]))
            if key not in seen_keys:
                seen_keys.add(key)
                unique.append(key)

        attributes: dict[tuple[int, str], dict[str, Any]] = {}
        fetched = 0
        total = max(1, len(unique))
        for idx, (beatmap_id, mods_sig) in enumerate(unique):
            cached = db.get_difficulty(beatmap_id, "osu", mods_sig)
            if cached and cached.get("engine_version") == engine_version:
                attributes[(beatmap_id, mods_sig)] = _attrs_from_row(cached)
                continue

            mods = from_sig(mods_sig)
            try:
                payload = await client.get_attributes(beatmap_id, mods)
            except Exception as exc:  # one bad map must not kill the whole analysis
                warnings.append(f"谱面 {beatmap_id} ({mods_sig}) 难度属性获取失败：{exc}")
                continue

            attrs = parse_attributes(payload)
            attributes[(beatmap_id, mods_sig)] = attrs
            db.save_difficulty(
                beatmap_id,
                "osu",
                mods_sig,
                attrs,
                source="api",
                engine_version=engine_version,
            )
            fetched += 1
            if fetched % 5 == 0 or idx == total - 1:
                report(0.25 + 0.7 * (idx + 1) / total, f"难度属性 {idx + 1}/{total}")

    else:
        report(0.90, "难度属性由官方引擎计算")
    report(0.97, "写入数据库")
    db.upsert_user(user)
    db.add_snapshot(user)
    await asyncio.to_thread(db.upsert_scores, scores)

    report(1.0, "完成")
    return Bundle(
        user=user,
        scores=scores,
        beatmaps=beatmaps,
        attributes=attributes,
        source="api",
        warnings=warnings,
    )
