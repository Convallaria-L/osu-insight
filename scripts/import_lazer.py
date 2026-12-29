"""Import local osu!lazer scores for a specific player and compute official pp.

Pipeline:
    client.realm (copy)
      -> osu-pp-bridge --realm          (scores + stats + mods + user)
      -> select --player
      -> map beatmap ids to local .osu
      -> osu-pp-bridge <batch.json>     (official pp for every score)
      -> two analysis payloads:
           data/local_official.json     only website-pp-eligible scores
           data/local_all.json          all local scores (with eligibility flags)

Usage:
    python scripts/import_lazer.py --list-players
    python scripts/import_lazer.py --player 12345
    python scripts/import_lazer.py --player "PlayerName" --limit 3000
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import shutil
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis.pipeline import analyze, tag_statistics  # noqa: E402
from app.analysis.skills3 import compute_skills3  # noqa: E402
from app.bridge import bridge_command  # noqa: E402
from app.config import ROOT, settings  # noqa: E402
from app.ingest import Bundle, fetch_tags  # noqa: E402
from app.local_progress import ImportProgress, stream_scores  # noqa: E402
from app.osu.client import OsuClient  # noqa: E402
from app.osu.map_cache import cached_map, resolve_maps  # noqa: E402
from app.osu.mods import canonical  # noqa: E402
from app.osu.related_tags import load_cache  # noqa: E402
from app.osu.stable_db import (  # noqa: E402
    default_stable_dir,
    load_stable,
    mods_acronyms,
    rank_letter,
    score_accuracy,
    stable_beatmap_path,
)
from app.setup import lazer_realm_path  # noqa: E402

OFFLINE_MAPS = ROOT / "data" / "offline_maps"
OUT_OFFICIAL = ROOT / "data" / "local_official.json"
OUT_ALL = ROOT / "data" / "local_all.json"
OUT_DEFAULT = ROOT / "data" / "local_analysis.json"
OUT_PLAYER = ROOT / "data" / "local_player.json"
OUT_PLAYS_OFFICIAL = ROOT / "data" / "local_plays_official.json"
OUT_PLAYS_ALL = ROOT / "data" / "local_plays_all.json"

# ppy.osu.Game package version compiled into tools/osu-pp-bridge. Must be >= the
# installed lazer Realm schema version, otherwise Realm migrates to an older
# schema and dumpRealm() returns 0 scores.
ENGINE_VERSION = "2026.1204.0"
INDEX_CACHE = ROOT / "data" / "beatmap_index.json"
PUBLIC_CACHE = ROOT / "data" / "public_pp_cache.json"
USER_AGENT = "osu-insight/0.1 (local lazer import)"

PP_MODS = {"HD", "HR", "DT", "NC", "HT", "FL", "EZ", "NF", "SD", "PF", "SO", "TD", "CL", "V2", "AL"}
UNRANKED_MODS = {"DA", "RX", "BR", "DP", "WU", "WD", "AS", "NR", "DC", "MR", "MG", "RP", "TR"}
DEFAULT_RATES = {"DT": 1.5, "NC": 1.5, "HT": 0.75}
RANKED_STATUSES = {"Ranked", "Approved"}


def copy_realm(source: Path, target: Path) -> Path:
    for attempt in range(1, 4):
        try:
            shutil.copy2(source, target)
            return target
        except OSError as exc:
            if attempt < 3:
                time.sleep(1.0 * attempt)
                continue
            raise RuntimeError(
                f"无法复制 client.realm（{source}）：{exc}。"
                "如果 osu!lazer 正在运行，请先退出 osu!lazer 再重试本地分析。"
            ) from exc
    raise RuntimeError(f"无法复制 client.realm：{source}")


def export_local_maps(realm_copy: Path, lazer_dir: Path, missing: dict[int, str | None]) -> None:
    """Read only the requested beatmaps from the same private Realm snapshot."""
    if not missing or not lazer_dir.is_dir():
        return
    command = ["--export-maps", str(realm_copy), str(lazer_dir), str(OFFLINE_MAPS)]
    try:
        if all(missing.values()):
            # Keep the keys beside the temporary Realm, out of analysis data and logs.
            manifest = realm_copy.with_name("selected-maps.json")
            manifest.write_text(json.dumps(missing), encoding="utf8")
            command.append(str(manifest))
        elif OFFLINE_MAPS.is_dir() and any(OFFLINE_MAPS.glob("*.osu")):
            # Old bridges without beatmap keys can only do a full export once.
            return
        payload = run_bridge(command)
        print(
            f"local maps exported: {payload.get('exported', '?')} "
            f"(missing {payload.get('missing', '?')})",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 - stable and downloads remain available
        print(f"WARNING: could not export local lazer maps: {exc}", file=sys.stderr)


def run_bridge(args: list[str], timeout: int = 3600) -> dict:
    command = bridge_command(args)
    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=NO_WINDOW,
    )
    text = result.stdout or ""
    if result.returncode not in (0, 1):
        raise RuntimeError(
            f"bridge failed ({result.returncode}):\n{text}\n{result.stderr or ''}"
        )
    if not text.strip():
        # A detached/parentless server can hand the child unusable stdio; make
        # the failure explicit instead of crashing on None.
        detail = f"rc={result.returncode}, stderr={result.stderr or '(empty)'}"
        log_path = ROOT / "data" / "import_lazer_error.log"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(
                f"command: {command}\n{detail}\n", encoding="utf-8"
            )
        except OSError:
            pass
        raise RuntimeError(f"bridge produced no output ({detail})\n见 {log_path}")

    start = text.find("{")
    if start < 0:
        raise RuntimeError(f"bridge produced no JSON:\n{text}\n{result.stderr or ''}")
    return json.loads(text[start:])


def play_index(records: list[dict]) -> list[dict]:
    """Compact per-score rows used by the mod-filter endpoint."""
    rows = []
    for record in records:
        beatmap = record.get("beatmap") or {}
        mods = record.get("mods") or []
        rows.append(
            {
                "score_id": record["id"],
                "beatmap_id": record["beatmap_id"],
                "title": beatmap.get("title"),
                "artist": beatmap.get("artist"),
                "version": beatmap.get("version"),
                "sr": record.get("attributes", {}).get("star_rating"),
                "mods": "".join(
                    str(item.get("acronym") or "") for item in mods
                ) or "NM",
                "acc": record.get("accuracy"),
                "pp": record.get("pp"),
                "combo": record.get("max_combo"),
                "max_combo": int(record.get("attributes", {}).get("max_combo") or 0),
                "miss": record.get("nmiss"),
                "rank": record.get("rank"),
                "ended_at": record.get("ended_at"),
                "platform": record.get("platform", "lazer"),
            }
        )
    return rows


def read_osu(path: Path) -> dict:
    # Per-score metadata (stars, mods, IDs) is added by the caller.
    return _read_osu(path).copy()


@lru_cache(maxsize=4096)
def _read_osu(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    section = ""
    metadata: dict[str, str] = {}
    difficulty: dict[str, str] = {}
    bpm = 0.0
    last_time = 0
    circles = sliders = spinners = 0

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            continue
        if not stripped or stripped.startswith("//"):
            continue

        if section == "Metadata" and ":" in stripped:
            key, value = stripped.split(":", 1)
            metadata[key.strip()] = value.strip()
        elif section == "Difficulty" and ":" in stripped:
            key, value = stripped.split(":", 1)
            difficulty[key.strip()] = value.strip()
        elif section == "TimingPoints":
            parts = stripped.split(",")
            if len(parts) >= 2 and bpm <= 0:
                try:
                    beat_length = float(parts[1])
                except ValueError:
                    continue
                if beat_length > 0:
                    bpm = 60000.0 / beat_length
        elif section == "HitObjects":
            parts = stripped.split(",")
            if len(parts) < 4:
                continue
            try:
                time_ms = int(parts[2])
                object_type = int(parts[3])
            except ValueError:
                continue
            last_time = max(last_time, time_ms)
            if object_type & 8:
                spinners += 1
            elif object_type & 2:
                sliders += 1
            elif object_type & 1:
                circles += 1

    def number(key: str, fallback: float = 0.0) -> float:
        try:
            return float(difficulty.get(key, fallback))
        except ValueError:
            return fallback

    od = number("OverallDifficulty")
    ar = number("ApproachRate", od)
    total_length = max(1, last_time // 1000 + 3)
    beatmap_id = metadata.get("BeatmapID", "")
    beatmapset_id = metadata.get("BeatmapSetID", "")

    return {
        "id": int(beatmap_id) if beatmap_id.isdigit() else None,
        "beatmapset_id": int(beatmapset_id) if beatmapset_id.isdigit() else None,
        "mode": "osu",
        "status": "ranked",
        "artist": metadata.get("Artist") or "Unknown",
        "title": metadata.get("Title") or path.stem,
        "creator": metadata.get("Creator") or "",
        "version": metadata.get("Version") or "",
        "star_rating": 0.0,
        "bpm": round(bpm, 2),
        "ar": round(ar, 2),
        "od": round(od, 2),
        "cs": round(number("CircleSize"), 2),
        "hp": round(number("HPDrainRate"), 2),
        "drain_time": total_length,
        "total_length": total_length,
        "max_combo": 0,
        "count_circles": circles,
        "count_sliders": sliders,
        "count_spinners": spinners,
        "ranked_date": None,
        "tags": metadata.get("Tags") or "",
    }


def build_index(refresh: bool = False) -> dict[str, str]:
    if (not refresh and INDEX_CACHE.is_file()
            and INDEX_CACHE.stat().st_mtime >= settings.local_directories_changed_at):
        return json.loads(INDEX_CACHE.read_text(encoding="utf-8"))

    songs = default_stable_dir() / "Songs"
    index: dict[str, str] = {}
    if songs.exists():
        for path in songs.rglob("*.osu"):
            try:
                # Only the metadata header matters. Never scan the hit object list here.
                with path.open(encoding="utf-8-sig", errors="replace") as source:
                    for line in source:
                        if line.startswith("[HitObjects]"):
                            break
                        if line.startswith("BeatmapID:"):
                            number = line.partition(":")[2].strip()
                            if number.isdigit():
                                index[str(int(number))] = str(path)
                            break
            except OSError:
                continue

    INDEX_CACHE.parent.mkdir(parents=True, exist_ok=True)
    INDEX_CACHE.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return index


def mods_of(score: dict) -> list[dict]:
    try:
        mods = json.loads(score.get("mods_json") or "[]")
    except json.JSONDecodeError:
        return []
    return mods if isinstance(mods, list) else []


def eligibility(score: dict) -> tuple[bool, str]:
    """Whether osu!web would count this score for pp, and why not."""
    status = score.get("beatmap_status")
    if status not in RANKED_STATUSES:
        return False, f"map {status or 'unknown'}"
    if (score.get("online_id") or -1) <= 0:
        return False, "no online score"

    for mod in mods_of(score):
        acronym = str(mod.get("acronym") or "").upper()
        if acronym in UNRANKED_MODS:
            return False, f"mod {acronym}"
        if acronym not in PP_MODS:
            return False, f"mod {acronym}"
        if acronym in DEFAULT_RATES:
            settings = mod.get("settings") or {}
            rate = settings.get("speed_change")
            if rate is not None:
                try:
                    if abs(float(rate) - DEFAULT_RATES[acronym]) > 1e-6:
                        return False, f"custom rate {acronym} {rate}"
                except (TypeError, ValueError):
                    return False, f"custom rate {acronym}"

    return True, ""


def stable_eligibility(status: str, online_id: int, acronyms: list[str]) -> tuple[bool, str]:
    """Same pp-eligibility rules, for osu!stable scores.db rows."""
    if status not in RANKED_STATUSES:
        return False, f"map {status or 'unknown'}"
    if (online_id or 0) <= 0:
        return False, "no online score"
    for acronym in acronyms:
        if acronym in UNRANKED_MODS:
            return False, f"mod {acronym}"
        if acronym not in PP_MODS:
            return False, f"mod {acronym}"
    return True, ""


def fetch_missing_related_tags(
    ids: set[int], *, offline: bool, on_tags
) -> tuple[dict[str, list[str]], int]:
    """Use the online analysis client's pooled connections, throttling and tag cache."""
    cache = load_cache()
    missing = [mid for mid in sorted(ids) if str(mid) not in cache]
    if offline or not settings.api_configured or not missing:
        on_tags(cache, sorted(ids))
        return cache, len(missing)

    async def fetch():
        client = OsuClient(settings)
        try:
            warnings = []
            await fetch_tags(
                client, {mid: {"beatmapset_id": mid} for mid in ids}, warnings, on_tags=on_tags
            )
            for warning in warnings:
                print(warning, file=sys.stderr)
        finally:
            await client.close()

    try:
        asyncio.run(fetch())
    except Exception as exc:
        print(f"WARNING: related tags unavailable ({type(exc).__name__})", file=sys.stderr)
    cache = load_cache()
    return cache, sum(str(mid) not in cache for mid in ids)


def refresh_tag_fields(result: dict, cache: dict[str, list[str]]) -> None:
    rows = [
        {
            "beatmap_id": play.get("beatmap_id"),
            "related_tags": cache.get(str(play.get("beatmapset_id")), []),
        }
        for play in result.get("top_plays") or []
    ]
    total, tagged, frequencies = tag_statistics(rows)
    result["tag_total"] = total
    result["tag_sample"] = tagged
    result["tag_base"] = tagged
    result["tag_frequencies"] = frequencies


def fetch_public_pp(score_id: int, cache: dict[str, float | None]) -> float | None:
    key = str(score_id)
    if key in cache:
        return cache[key]

    try:
        response = httpx.get(
            f"https://osu.ppy.sh/scores/{score_id}",
            timeout=30,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        response.raise_for_status()
        match = re.search(
            r'<script id="json-show" type="application/json">\s*(.*?)\s*</script>',
            response.text,
            re.S,
        )
        value = None
        if match:
            payload = json.loads(html.unescape(match.group(1)))
            value = payload.get("pp")
    except Exception:
        value = None

    cache[key] = value
    return value


def player_table(scores: list[dict]) -> list[tuple[int, str, int]]:
    counts: Counter[tuple[int, str]] = Counter()
    for score in scores:
        user_id = int(score.get("user_id") or 0)
        username = str(score.get("username") or "")
        if username:
            counts[(user_id, username)] += 1
    return [(uid, name, count) for (uid, name), count in counts.most_common()]


def select_player(scores: list[dict], query: str | None) -> tuple[int, str, list[dict]]:
    players = player_table(scores)
    if not players:
        raise RuntimeError("client.realm contains no scores with a username")

    if query:
        needle = query.strip().lstrip("@")
        for user_id, username, _ in players:
            if needle.isdigit() and user_id == int(needle):
                return user_id, username, [s for s in scores if int(s.get("user_id") or 0) == user_id]
            if username.lower() == needle.lower():
                return user_id, username, [s for s in scores if int(s.get("user_id") or 0) == user_id]
        listing = ", ".join(f"{username}({uid})" for uid, username, _ in players)
        raise RuntimeError(f"player not found: {query}; available: {listing}")

    user_id, username, _ = players[0]
    print(f"no --player given; selected most active player: {username} ({user_id})")
    return user_id, username, [s for s in scores if int(s.get("user_id") or 0) == user_id]


def build_bundle(
    user: dict,
    records: list[dict],
    *,
    warnings: list[str],
) -> Bundle:
    beatmaps: dict[int, dict] = {}
    attributes: dict[tuple[int, str], dict] = {}
    scores: list[dict] = []

    for record in records:
        beatmap_id = int(record["beatmap_id"])
        beatmaps[beatmap_id] = record["beatmap"]
        attributes[(beatmap_id, record["mods_sig"])] = record["attributes"]
        scores.append(
            {
                "id": record["id"],
                "user_id": user["id"],
                "beatmap_id": beatmap_id,
                "ruleset": "osu",
                "mods": record["mods"],
                "mods_sig": record["mods_sig"],
                "pp": record["pp"],
                "accuracy": record["accuracy"],
                # Per-score official pp components (the attributes map is keyed
                # by beatmap + mods and is shared by all attempts on the map, so
                # score-dependent values like pp_accuracy / pp_fc must live on
                # the score itself).
                "pp_aim": (record.get("attributes") or {}).get("pp_aim"),
                "pp_speed": (record.get("attributes") or {}).get("pp_speed"),
                "pp_reading": (record.get("attributes") or {}).get("pp_reading"),
                "pp_accuracy": (record.get("attributes") or {}).get("pp_accuracy"),
                "pp_fc": (record.get("attributes") or {}).get("pp_fc"),
                "max_combo": record["max_combo"],
                "n300": record["n300"],
                "n100": record["n100"],
                "n50": record["n50"],
                "nmiss": record["nmiss"],
                "nkatu": 0,
                "ngeki": 0,
                "rank": record["rank"],
                "total_score": record["total_score"],
                "is_perfect_combo": False,
                "is_lazer": record.get("is_lazer", True),
                "platform": record.get("platform", "lazer"),
                "ended_at": record["ended_at"],
                "pp_eligible": record["pp_eligible"],
                "exclude_reason": record["exclude_reason"],
            }
        )

    return Bundle(
        user=dict(user),
        scores=scores,
        beatmaps=beatmaps,
        attributes=attributes,
        source="local-lazer",
        warnings=list(warnings),
    )


def postprocess(result: dict, records: list[dict], *, mode: str, user: dict) -> dict:
    by_id = {record["id"]: record for record in records}
    recomputed = result["career"]["pp_recomputed"] or 0

    result["user"]["pp"] = recomputed
    result["user"]["username"] = user["username"]
    result["career"]["pp"] = recomputed
    result["career"]["pp_delta_pct"] = None
    result["career"]["global_rank"] = None
    result["career"]["country_rank"] = None
    result["career"]["play_count"] = user.get("play_count")
    result["meta"]["source"] = "local-lazer"
    result["meta"]["local"] = True
    result["meta"]["mode"] = mode
    result["meta"]["player"] = {"id": user["id"], "username": user["username"]}

    for play in result["top_plays"]:
        record = by_id.get(play["score_id"], {})
        play["engine_pp"] = play["pp"]
        play["api_pp"] = None
        play["pp_delta"] = None
        play["pp_eligible"] = bool(record.get("pp_eligible", True))
        play["exclude_reason"] = record.get("exclude_reason", "")
        play["beatmap_status"] = record.get("beatmap_status")
        play["platform"] = record.get("platform") or (
            "lazer" if play.get("is_lazer") else "stable"
        )

    return result


def import_stable_records(
    username: str,
    *,
    stable_dir: Path | None = None,
    no_stable: bool = False,
    progress: ImportProgress | None = None,
) -> tuple[list[dict], dict]:
    """Read osu!stable scores.db + osu!.db, run the engine, return records + info."""
    info: dict = {
        "available": False,
        "dir": "",
        "scores": 0,
        "resolved": 0,
        "computed": 0,
        "eligible": 0,
        "missing_maps": 0,
        "errors": 0,
    }
    if no_stable:
        return [], info

    data = load_stable(stable_dir)
    info["dir"] = data.get("dir") or ""
    info["available"] = bool(data.get("available"))
    maps = data.get("maps") or {}
    raw = [
        s
        for s in (data.get("scores") or [])
        if s.get("mode") == 0
        and str(s.get("username") or "").strip().lower() == username.strip().lower()
    ]
    info["scores"] = len(raw)
    if not raw:
        return [], info

    stable_root = Path(info["dir"])
    prepared: list[tuple] = []
    bridge_input: dict = {"scores": []}
    for idx, sc in enumerate(raw):
        meta_info = maps.get(sc.get("map_hash") or "")
        if not meta_info:
            info["missing_maps"] += 1
            continue
        path = stable_beatmap_path(stable_root, meta_info)
        if not path:
            info["missing_maps"] += 1
            continue
        online_id = int(sc.get("online_id") or 0)
        status = meta_info.get("status") or "Unknown"
        acronyms = mods_acronyms(sc.get("mods") or 0)
        eligible, reason = stable_eligibility(status, online_id, acronyms)
        bm_id = int(meta_info.get("beatmap_id") or 0)
        if bm_id <= 0:
            # Unsubmitted maps (BeatmapID 0): keep a stable synthetic key.
            bm_id = -abs(int(str(sc.get("map_hash") or "0")[:8], 16) or (idx + 1))
        bridge_input["scores"].append(
            {
                "beatmap_path": str(path),
                "beatmap_id": bm_id,
                "mods": int(sc.get("mods") or 0),
                "n300": int(sc.get("count300") or 0),
                "n100": int(sc.get("count100") or 0),
                "n50": int(sc.get("count50") or 0),
                "nmiss": int(sc.get("countmiss") or 0),
                "max_combo": int(sc.get("maxcombo") or 0),
                "total_score": int(sc.get("score") or 0),
                "is_legacy": True,
            }
        )
        prepared.append(
            (idx, sc, meta_info, path, bm_id, status, eligible, reason, acronyms, online_id)
        )

    info["resolved"] = len(prepared)
    if not prepared:
        return [], info

    input_path = ROOT / "data" / "local_stable_bridge_input.json"
    input_path.write_text(json.dumps(bridge_input, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"stable: {info['scores']} scores, {len(prepared)} resolved; running engine...")
    if progress and progress.path and len(prepared) > 20:
        def stable_batch(start, batch):
            done = start + len(batch)
            progress.report(
                0.51 + 0.09 * done / len(prepared),
                f"合并 stable 成绩 {done}/{len(prepared)}",
            )

        output = stream_scores(bridge_command([str(input_path)]), len(prepared), stable_batch)
    else:
        output = run_bridge([str(input_path)])
    results = output.get("results") or []
    (ROOT / "data" / "local_stable_bridge_results.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    records: list[dict] = []
    tag_cache = load_cache()
    for i, item in enumerate(prepared):
        if i >= len(results):
            break
        result = results[i]
        if result.get("error"):
            info["errors"] += 1
            continue
        idx, sc, meta_info, path, bm_id, status, eligible, reason, acronyms, online_id = item
        meta = read_osu(path)
        meta["id"] = bm_id
        set_id = int(meta_info.get("beatmapset_id") or 0)
        meta["beatmapset_id"] = set_id if set_id > 0 else None
        meta["related_tags"] = tag_cache.get(str(meta.get("beatmapset_id")), [])
        meta["star_rating"] = result.get("stars") or 0
        meta["max_combo"] = int(result.get("max_combo") or 0)
        acc = score_accuracy(
            int(sc.get("count300") or 0),
            int(sc.get("count100") or 0),
            int(sc.get("count50") or 0),
            int(sc.get("countmiss") or 0),
        )
        timestamp = sc.get("timestamp")
        ended_at = timestamp.isoformat() if hasattr(timestamp, "isoformat") else None
        records.append(
            {
                "id": online_id if online_id > 0 else -(100000 + idx),
                "beatmap_id": bm_id,
                "mods": [{"acronym": a} for a in acronyms],
                "mods_sig": canonical(acronyms).sig,
                "pp": result.get("pp"),
                "accuracy": round(acc, 2),
                "max_combo": int(sc.get("maxcombo") or 0),
                "n300": int(sc.get("count300") or 0),
                "n100": int(sc.get("count100") or 0),
                "n50": int(sc.get("count50") or 0),
                "nmiss": int(sc.get("countmiss") or 0),
                "rank": rank_letter(acc, int(sc.get("countmiss") or 0), bool(sc.get("perfect"))),
                "total_score": int(sc.get("score") or 0),
                "ended_at": ended_at,
                "pp_eligible": eligible,
                "exclude_reason": reason,
                "beatmap_status": status,
                "platform": "stable",
                "is_lazer": False,
                "beatmap": meta,
                "attributes": {
                    "star_rating": result.get("stars"),
                    "aim": result.get("aim"),
                    "speed": result.get("speed"),
                    "reading": result.get("reading"),
                    "flashlight": result.get("flashlight"),
                    "slider_factor": result.get("slider_factor"),
                    "max_combo": result.get("max_combo"),
                    "ar": meta.get("ar"),
                    "od": meta.get("od"),
                    "pp_aim": result.get("pp_aim"),
                    "pp_speed": result.get("pp_speed"),
                    "pp_accuracy": result.get("pp_accuracy"),
                    "pp_reading": result.get("pp_reading"),
                    "pp_fc": result.get("pp_fc"),
                },
            }
        )
    info["computed"] = len(records)
    info["eligible"] = sum(1 for record in records if record["pp_eligible"])
    return records, info


@contextmanager
def realm_scores(realm: Path):
    """Read a private copy exactly once per scan, even for multiple accounts."""
    if not realm.is_file():
        raise RuntimeError(f"client.realm not found: {realm}")
    with tempfile.TemporaryDirectory(prefix="osu-insight-realm-", ignore_cleanup_errors=True) as temp:
        copy = copy_realm(realm, Path(temp) / "client.realm")
        dump = run_bridge(["--realm", str(copy)])
        scores = dump.get("scores") or []
        if not scores:
            raise RuntimeError(
                "client.realm returned 0 scores. Check the lazer version, Realm schema "
                "and official engine, or try again after closing osu!lazer."
            )
        yield copy, scores


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--player", help="username or numeric user id")
    parser.add_argument("--list-players", action="store_true")
    parser.add_argument(
        "--list-output",
        type=Path,
        default=None,
        help="also write the --list-players table to this file (windowed builds)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="max scores to compute (0 = all candidates; default)",
    )
    parser.add_argument("--realm", type=Path, default=None)
    parser.add_argument("--refresh-index", action="store_true")
    parser.add_argument("--no-reconcile", action="store_true")
    parser.add_argument("--offline", action="store_true", help="only use data/offline_maps / stable Songs")
    parser.add_argument("--no-stable", action="store_true", help="skip osu!stable (scores.db) merge")
    parser.add_argument(
        "--stable-dir",
        type=Path,
        default=None,
        help="osu!stable folder (default %%LOCALAPPDATA%%\\osu!)",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args()
    realm = args.realm or lazer_realm_path()
    try:
        with realm_scores(realm) as (copy, scores):
            return import_player(args, realm, copy, scores, ImportProgress())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def local_play(score: dict, pp: float | None, position: int | None) -> dict:
    bid = int(score["beatmap_id"])
    return {
        "position": position,
        "beatmap_id": bid,
        "title": score.get("beatmap") or f"#{bid}",
        "platform": "lazer",
        "mods": canonical(mods_of(score)).display_str,
        "pp": pp,
        "acc": score.get("accuracy"),
    }


def preview_lazer_scores(pool: list[dict]) -> list[dict]:
    """Show local plays even when lazer hasn't stored pp. Never invent a pending rank."""
    rows = {}
    for score in sorted(pool, key=lambda s: s.get("pp") or 0, reverse=True):
        bid = int(score["beatmap_id"])
        if bid in rows:
            continue
        pp = score.get("pp")
        ranked = pp is not None and pp > 0
        rows[bid] = local_play(score, pp if ranked else None, len(rows) + 1 if ranked else None)
        if len(rows) == 200:
            break
    return list(rows.values())


def calculate_lazer(input_path: Path, prepared: list[tuple], progress: ImportProgress) -> dict:
    total = len(prepared)
    if not progress.path or total <= 20:
        return run_bridge([str(input_path)])

    # Only publish the selected scope. A raw row remains visible until the
    # engine has a result for its map. Later attempts can improve that result.
    snapshot = progress.preview if progress.index == 0 else None
    best = {row["beatmap_id"]: row for row in (snapshot or {}).get("top_plays", [])}
    last = 0.0

    def batch_ready(start, batch):
        nonlocal last
        done = start + len(batch)
        if snapshot:
            for i, result in enumerate(batch, start):
                score, _, eligible, _ = prepared[i]
                if (progress.mode == "official" and not eligible) or result.get("error"):
                    continue
                pp = result.get("pp") or 0
                bid = int(score["beatmap_id"])
                previous = best.get(bid) or {}
                if pp <= 0 or (previous.get("pp_aim") is not None and previous["pp"] >= pp):
                    continue
                row = local_play(score, pp, None)
                for key in ("pp_aim", "pp_speed", "pp_reading", "pp_accuracy", "pp_fc"):
                    row[key] = result.get(key)
                best[bid] = row

        now = time.monotonic()
        if done not in (20, 75, total) and now - last < 0.5:
            return
        last = now
        preview = None
        if snapshot:
            ordered = sorted(best.values(), key=lambda row: row.get("pp") or 0, reverse=True)[:200]
            plays = [dict(row, position=i if row.get("pp") else None)
                     for i, row in enumerate(ordered, 1)]
            preview = {**snapshot, "top_plays": plays, "skills3": compute_skills3(plays)}
        progress.report(0.34 + 0.16 * done / total, f"计算官方 pp 分量 {done}/{total}", preview)

    return stream_scores(bridge_command([str(input_path)]), total, batch_ready)


def import_player(args, realm, copy, all_scores, progress: ImportProgress) -> int:
    players = player_table(all_scores)
    print(f"local scores: {len(all_scores)}; players: {len(players)}")

    if args.list_players:
        lines = []
        for user_id, username, count in players:
            line = f"  {user_id:>10}  {username:<24}  {count} scores"
            print(line)
            lines.append(line)
        if args.list_output is not None:
            try:
                args.list_output.parent.mkdir(parents=True, exist_ok=True)
                args.list_output.write_text("\n".join(lines) + "\n", encoding="utf-8")
            except OSError:
                pass
        return 0

    try:
        user_id, username, player_scores = select_player(all_scores, args.player)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"player: {username} ({user_id}), {len(player_scores)} scores")

    candidates = []
    for score in player_scores:
        if score.get("ruleset") != "osu":
            continue
        if score.get("is_legacy"):
            continue
        if not score.get("beatmap_id") or int(score["beatmap_id"]) <= 1:
            continue
        if not score.get("star_rating"):
            continue
        candidates.append(score)

    candidates.sort(
        key=lambda s: (s.get("star_rating") or 0) * ((s.get("accuracy") or 0) / 100.0) ** 2,
        reverse=True,
    )
    eligible_candidates, ineligible_candidates = [], []
    for score in candidates:
        (eligible_candidates if eligibility(score)[0] else ineligible_candidates).append(score)
    if args.limit and args.limit > 0:
        # Keep all eligible scores first, then fill with ineligible ones.
        selected = eligible_candidates[: args.limit]
        if len(selected) < args.limit:
            selected += ineligible_candidates[: args.limit - len(selected)]
        if len(candidates) > args.limit:
            print(
                f"WARNING: --limit {args.limit} truncated {len(candidates) - args.limit} "
                f"of {len(candidates)} candidate scores (use --limit 0 for all)"
            )
    else:
        selected = eligible_candidates + ineligible_candidates
    official_count = min(len(eligible_candidates), len(selected))
    print(f"candidates: {len(candidates)}; selected: {len(selected)}; officially eligible: {official_count}")

    if progress.path and progress.index == 0:
        # Show pp already stored by lazer while the official engine recomputes it.
        pool = selected[:official_count] if progress.mode == "official" else selected
        progress.profile(
            {"user": {"id": user_id, "username": username, "play_count": len(player_scores)},
             "top_plays": preview_lazer_scores(pool)},
            0.03, "正在整理本地谱面…", raw_local=True,
        )
    keys = {int(s["beatmap_id"]): s.get("beatmap_key") for s in selected}
    map_ids = set(keys)
    missing = {bid: key for bid, key in keys.items() if not cached_map(bid)}
    export_local_maps(copy, realm.parent, missing)
    index = {}
    if args.refresh_index or any(not cached_map(bid) for bid in missing):
        index = build_index(refresh=args.refresh_index)

    def maps_done(done, total):
        if done in (0, total) or done % max(5, total // 50) == 0:
            progress.report(0.07 + 0.25 * done / max(1, total), f"准备谱面 {done}/{total}")

    with httpx.Client() as http:
        resolved = resolve_maps(
            map_ids, index=index, allow_download=not args.offline,
            client=http, progress=maps_done,
        )
    print(f"maps resolved: {len(resolved)} / {len(map_ids)}")

    bridge_input = {"scores": []}
    selected_meta: list[tuple[dict, Path, bool, str]] = []

    for score in selected:
        beatmap_path = resolved.get(int(score["beatmap_id"]))
        if not beatmap_path:
            continue
        stats = json.loads(score.get("statistics_json") or "{}")
        eligible, reason = eligibility(score)
        bridge_input["scores"].append(
            {
                "beatmap_path": str(beatmap_path),
                "beatmap_id": int(score["beatmap_id"]),
                "mods_json": score.get("mods_json") or "[]",
                "statistics": stats,
                "max_combo": int(score.get("max_combo") or 0),
                "total_score": int(score.get("total_score") or 0),
                "accuracy": (score.get("accuracy") or 0) / 100.0,
                "is_legacy": False,
            }
        )
        selected_meta.append((score, beatmap_path, eligible, reason))

    print(f"maps resolved for pp: {len(bridge_input['scores'])}")
    if not bridge_input["scores"]:
        print("ERROR: no scores selected", file=sys.stderr)
        return 2

    input_path = ROOT / "data" / "local_bridge_input.json"
    input_path.write_text(json.dumps(bridge_input, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"bridge input: {input_path} ({input_path.stat().st_size} bytes)")

    progress.report(0.34, f"计算官方 pp 分量 {len(selected_meta)} 条")
    print("running official engine (this may take a while)...")
    output = calculate_lazer(input_path, selected_meta, progress)
    results = output.get("results") or []
    (ROOT / "data" / "local_bridge_results.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"bridge results: {len(results)}")

    records: list[dict] = []
    errors = 0
    tag_cache = load_cache()

    for i, (score, beatmap_path, eligible, reason) in enumerate(selected_meta):
        if i >= len(results):
            break
        result = results[i]
        if result.get("error"):
            errors += 1
            continue

        beatmap_id = int(score["beatmap_id"])
        meta = read_osu(beatmap_path)
        meta["id"] = beatmap_id
        meta["related_tags"] = tag_cache.get(str(meta.get("beatmapset_id")), [])
        meta["star_rating"] = result.get("stars") or 0
        meta["max_combo"] = int(result.get("max_combo") or 0)

        mods = mods_of(score)
        mods_sig = canonical(mods).sig
        stats = json.loads(score.get("statistics_json") or "{}")

        records.append(
            {
                "id": int(score.get("online_id")) if (score.get("online_id") or -1) > 0 else -(i + 1),
                "beatmap_id": beatmap_id,
                "mods": mods,
                "mods_sig": mods_sig,
                "pp": result.get("pp"),
                "accuracy": result.get("accuracy"),
                "max_combo": int(score.get("max_combo") or 0),
                "n300": int(stats.get("great") or 0),
                "n100": int(stats.get("ok") or 0),
                "n50": int(stats.get("meh") or 0),
                "nmiss": int(stats.get("miss") or 0),
                "rank": score.get("rank"),
                "total_score": int(score.get("total_score") or 0),
                "ended_at": score.get("date"),
                "pp_eligible": eligible,
                "exclude_reason": reason,
                "beatmap_status": score.get("beatmap_status"),
                "platform": "lazer",
                "is_lazer": True,
                "beatmap": meta,
                "attributes": {
                    "star_rating": result.get("stars"),
                    "aim": result.get("aim"),
                    "speed": result.get("speed"),
                    "reading": result.get("reading"),
                    "flashlight": result.get("flashlight"),
                    "slider_factor": result.get("slider_factor"),
                    "max_combo": result.get("max_combo"),
                    "ar": meta.get("ar"),
                    "od": meta.get("od"),
                    "pp_aim": result.get("pp_aim"),
                    "pp_speed": result.get("pp_speed"),
                    "pp_accuracy": result.get("pp_accuracy"),
                    "pp_reading": result.get("pp_reading"),
                    "pp_fc": result.get("pp_fc"),
                },
            }
        )

    progress.report(0.51, "正在合并 stable 成绩…")
    # Merge osu!stable local scores (scores.db + osu!.db) for the same username.
    try:
        stable_records, stable_info = import_stable_records(
            username,
            stable_dir=args.stable_dir,
            no_stable=args.no_stable,
            progress=progress,
        )
    except Exception as exc:  # keep lazer results even if the stable db is odd
        print(f"WARNING: stable merge failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        stable_records, stable_info = [], {
            "available": False,
            "dir": "",
            "scores": 0,
            "resolved": 0,
            "computed": 0,
            "eligible": 0,
            "missing_maps": 0,
            "errors": 0,
            "error": f"{type(exc).__name__}: {exc}",
        }
    if stable_records:
        records.extend(stable_records)
        print(
            f"stable merged: {len(stable_records)} computed "
            f"({stable_info.get('eligible', 0)} pp-eligible)"
        )

    if not records:
        print("ERROR: no pp results", file=sys.stderr)
        return 2

    progress.report(0.61, "正在生成本地分析…")
    official_records = [record for record in records if record["pp_eligible"]]
    excluded_reasons = Counter(record["exclude_reason"] for record in records if not record["pp_eligible"])

    base_user = {
        "id": user_id,
        "username": username,
        "country_code": next((s.get("country_code") for s in player_scores if s.get("country_code")), None),
        "avatar_url": None,
        "pp": None,
        "global_rank": None,
        "country_rank": None,
        "accuracy": None,
        "play_count": len(player_scores) + int(stable_info.get("scores") or 0),
        "play_time": None,
        "level": None,
        "rank_history": [],
    }

    def user_for(records_for_mode: list[dict]) -> dict:
        result = dict(base_user)
        result["accuracy"] = round(
            sum(record["accuracy"] for record in records_for_mode) / max(1, len(records_for_mode)), 2
        )
        return result

    official_user = user_for(official_records)
    all_user = user_for(records)

    common_warnings = [
        f"本地成绩：lazer {len(player_scores)} 条 + stable {int(stable_info.get('scores') or 0)} 条"
        f"（合并后参与计算 {len(records)} 条）。",
        "career.pp 是这些本地成绩按官网规则重算的结果，不是账号官方总分。",
        f"官方引擎：ppy.osu.Game {ENGINE_VERSION}。",
    ]
    if stable_info.get("missing_maps"):
        common_warnings.append(
            f"stable 有 {stable_info['missing_maps']} 条成绩找不到本地谱面文件（osu!.db / Songs），已跳过。"
        )
    if stable_info.get("error"):
        common_warnings.append(f"stable 读取失败：{stable_info['error']}")

    official_bundle = build_bundle(
        official_user,
        official_records,
        warnings=common_warnings
        + [f"按官网口径排除了 {len(records) - len(official_records)} 条不可计 pp 的成绩。"],
    )
    official_result = analyze(
        official_bundle,
        engine_version=f"ppy.osu.Game@{ENGINE_VERSION}",
        algorithm_epoch="2026-07",
        demo=False,
    )
    official_result = postprocess(official_result, official_records, mode="official", user=official_user)
    official_result["meta"].update(
        {
            "pp_policy": "official",
            "total_local_scores": len(player_scores) + int(stable_info.get("scores") or 0),
            "computed": len(records),
            "pp_eligible": len(official_records),
            "excluded": len(records) - len(official_records),
            "excluded_reasons": dict(excluded_reasons),
            "bridge_errors": errors,
            "sources": ["lazer"] + (["stable"] if stable_info.get("scores") else []),
            "stable": stable_info,
            "lazer_scores": len(player_scores),
        }
    )

    all_bundle = build_bundle(
        all_user,
        records,
        warnings=common_warnings
        + [
            f"当前为“包含全部成绩”模式：{len(records) - len(official_records)} 条官网不计 pp 的成绩也纳入了表现分统计，结果仅作本地参考。"
        ],
    )
    all_result = analyze(
        all_bundle,
        engine_version=f"ppy.osu.Game@{ENGINE_VERSION}",
        algorithm_epoch="2026-07",
        demo=False,
    )
    all_result = postprocess(all_result, records, mode="all", user=all_user)
    all_result["meta"].update(
        {
            "pp_policy": "all",
            "total_local_scores": len(player_scores) + int(stable_info.get("scores") or 0),
            "computed": len(records),
            "pp_eligible": len(official_records),
            "excluded": len(records) - len(official_records),
            "excluded_reasons": dict(excluded_reasons),
            "bridge_errors": errors,
            "sources": ["lazer"] + (["stable"] if stable_info.get("scores") else []),
            "stable": stable_info,
            "lazer_scores": len(player_scores),
        }
    )

    # Complete related_tags for the Top 200 mapsets.  API mode does this in
    # fetch_bundle; local mode fetches here so tags don't silently stay partial.
    tag_mapsets: set[int] = set()
    for result in (official_result, all_result):
        for play in result.get("top_plays") or []:
            if play.get("beatmapset_id"):
                tag_mapsets.add(int(play["beatmapset_id"]))
    visible = all_result if progress.mode == "all" else official_result

    def tag_update(cache, sets):
        refresh_tag_fields(visible, cache)
        done = sum(str(mid) in cache for mid in sets)
        progress.profile(
            visible, 0.65 + 0.25 * done / max(1, len(sets)),
            f"补全谱面标签 {done}/{len(sets)}", tags_done=done, tags_total=len(sets),
        )

    progress.profile(visible, 0.65, "正在读取标签…")
    tag_cache, tag_unresolved = fetch_missing_related_tags(
        tag_mapsets, offline=args.offline, on_tags=tag_update
    )
    for result in (official_result, all_result):
        refresh_tag_fields(result, tag_cache)
        if tag_unresolved:
            result.setdefault("warnings", []).append(
                f"{tag_unresolved} 个谱面集的 related_tags 尚未缓存，标签统计可能不完整；"
                "下次重新分析会重试。"
            )

    if not args.no_reconcile:
        progress.report(0.91, "正在核对公开成绩…")
        cache: dict[str, float | None] = {}
        if PUBLIC_CACHE.exists():
            try:
                cache = json.loads(PUBLIC_CACHE.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cache = {}

        checked = requested = 0
        for play in official_result["top_plays"][:8]:
            score_id = play.get("score_id")
            if not score_id or score_id <= 0:
                continue
            if str(score_id) not in cache:
                if args.offline:
                    continue
                if requested:
                    time.sleep(1.05)
                requested += 1
            official = fetch_public_pp(int(score_id), cache)
            if official is not None:
                play["api_pp"] = official
                play["pp_delta"] = round(play["engine_pp"] - official, 2)
                checked += 1

        by_id = {play["score_id"]: play for play in official_result["top_plays"]}
        for play in all_result["top_plays"]:
            source = by_id.get(play["score_id"])
            if source and source.get("api_pp") is not None:
                play["api_pp"] = source["api_pp"]
                play["pp_delta"] = round(play["engine_pp"] - source["api_pp"], 2)

        official_result["meta"]["public_pp_checked"] = checked
        all_result["meta"]["public_pp_checked"] = checked
        PUBLIC_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    progress.report(0.98, "正在保存本地结果…")
    OUT_OFFICIAL.write_text(json.dumps(official_result, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_ALL.write_text(json.dumps(all_result, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_DEFAULT.write_text(json.dumps(official_result, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_PLAYS_OFFICIAL.write_text(
        json.dumps(play_index(official_records), ensure_ascii=False), encoding="utf-8"
    )
    OUT_PLAYS_ALL.write_text(
        json.dumps(play_index(records), ensure_ascii=False), encoding="utf-8"
    )
    OUT_PLAYER.write_text(
        json.dumps(
            {
                "id": user_id,
                "username": username,
                "total_scores": len(player_scores) + int(stable_info.get("scores") or 0),
                "lazer_scores": len(player_scores),
                "stable_scores": int(stable_info.get("scores") or 0),
                "computed": len(records),
                "pp_eligible": len(official_records),
                "excluded": len(records) - len(official_records),
                "excluded_reasons": dict(excluded_reasons),
                "stable": stable_info,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"official: {len(official_records)} scores, career {official_result['career']['pp']:.2f}")
    print(f"all:      {len(records)} scores, career {all_result['career']['pp']:.2f}")
    print(f"excluded: {len(records) - len(official_records)} ({dict(excluded_reasons)})")
    print(f"errors:   {errors}")
    print(f"wrote:    {OUT_OFFICIAL}")
    print(f"wrote:    {OUT_ALL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
