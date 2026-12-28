"""Reconcile osu! API top scores against the official C# engine.

OAuth flow:
    set OSU_CLIENT_ID / OSU_CLIENT_SECRET in .env
    python scripts/reconcile_api.py --player Uzsoft

For local fixture testing (no OAuth):
    python scripts/reconcile_api.py --scores-json data/fixture_scores.json

The report is written to data/api_reconcile_<user_id>.json.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import statistics
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
from pathlib import Path
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.osu.map_cache import resolve_maps  # noqa: E402
from scripts.import_lazer import build_index  # noqa: E402

DLL = ROOT / "tools" / "osu-pp-bridge" / "bin" / "Debug" / "net10.0" / "osu-pp-bridge.dll"
OUT_DIR = ROOT / "data"
USER_AGENT = "osu-insight/0.1 (api reconciliation)"


def find_dotnet() -> str:
    dotnet = shutil.which("dotnet")
    if dotnet:
        return dotnet
    local = Path.home() / "AppData" / "Local" / "Microsoft" / "dotnet" / "dotnet.exe"
    if local.exists():
        return str(local)
    raise RuntimeError("dotnet not found")


def get_token(client_id: str, client_secret: str) -> str:
    response = httpx.post(
        "https://osu.ppy.sh/oauth/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "client_credentials",
            "scope": "public",
        },
        timeout=30,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    return response.json()["access_token"]


def api_get(token: str, path: str, **params):
    response = httpx.get(
        f"https://osu.ppy.sh/api/v2{path}",
        params=params,
        timeout=30,
        headers={
            "Authorization": f"Bearer {token}",
            "x-api-version": "20220705",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    response.raise_for_status()
    return response.json()


def score_stats(score: dict) -> dict[str, int]:
    raw = score.get("statistics") or {}
    aliases = {
        "count_300": "great",
        "count_100": "ok",
        "count_50": "meh",
        "count_miss": "miss",
        "count_katu": "small_tick_miss",
        "count_geki": "large_bonus",
    }

    mapped: dict[str, int] = {}
    for key, value in raw.items():
        try:
            mapped[aliases.get(key, key)] = int(value or 0)
        except (TypeError, ValueError):
            continue

    # Legacy API objects may only contain the four basic counts.
    if not mapped:
        mapped = {"great": 0, "ok": 0, "meh": 0, "miss": 0}
    return mapped


def is_legacy(score: dict) -> bool:
    return bool(score.get("legacy_score_id")) or bool(score.get("legacy_total_score"))


def run_bridge(payload: dict) -> list[dict]:
    if not DLL.exists():
        raise RuntimeError(f"bridge not built: {DLL}\nrun: dotnet build tools/osu-pp-bridge")
    input_path = OUT_DIR / "api_reconcile_input.json"
    input_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    result = subprocess.run(
        [find_dotnet(), str(DLL), str(input_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1200,
        creationflags=NO_WINDOW,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"bridge failed ({result.returncode}):\n{result.stderr}\n{result.stdout}")
    start = result.stdout.find("{")
    if start < 0:
        raise RuntimeError(f"bridge produced no JSON:\n{result.stdout}\n{result.stderr}")
    return json.loads(result.stdout[start:]).get("results") or []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--player", help="username or numeric user id")
    parser.add_argument("--client-id", default=settings.osu_client_id)
    parser.add_argument("--client-secret", default=settings.osu_client_secret)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offline", action="store_true", help="only use data/offline_maps / stable Songs")
    parser.add_argument("--scores-json", type=Path, help="test with a local API-shaped score fixture")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    if args.scores_json:
        fixture = json.loads(args.scores_json.read_text(encoding="utf-8"))
        if isinstance(fixture, list):
            scores = fixture
            user = {"id": 0, "username": "fixture"}
        else:
            scores = fixture.get("scores") or []
            user = fixture.get("user") or {"id": 0, "username": "fixture"}
    else:
        if not args.player:
            print("ERROR: --player is required (or use --scores-json)", file=sys.stderr)
            return 2
        if not args.client_id or not args.client_secret:
            print(
                "ERROR: missing OAuth credentials.\n"
                "Put OSU_CLIENT_ID / OSU_CLIENT_SECRET in .env, or pass "
                "--client-id/--client-secret.",
                file=sys.stderr,
            )
            return 2

        token = get_token(args.client_id, args.client_secret)
        raw_user = api_get(token, f"/users/{quote(str(args.player), safe='@')}/osu")
        user = {"id": raw_user["id"], "username": raw_user["username"]}
        raw_scores = api_get(
            token,
            f"/users/{user['id']}/scores/best",
            mode="osu",
            limit=max(1, min(100, args.limit)),
            legacy_only=0,
        )
        scores = raw_scores if isinstance(raw_scores, list) else []

    print(f"player: {user.get('username')} ({user.get('id')}) | scores: {len(scores)}")
    if not scores:
        print("no scores", file=sys.stderr)
        return 2

    index = build_index()
    maps = resolve_maps(
        [
            int((score.get("beatmap") or {}).get("id") or score.get("beatmap_id") or 0)
            for score in scores
        ],
        index=index,
        allow_download=not args.offline,
    )
    payload = {"scores": []}
    bridge_meta: list[dict] = []
    skipped: list[dict] = []

    for score in scores:
        beatmap = score.get("beatmap") or {}
        beatmap_id = int(beatmap.get("id") or score.get("beatmap_id") or 0)
        if beatmap_id <= 1:
            continue
        map_path = maps.get(beatmap_id)
        if not map_path:
            skipped.append(
                {
                    "score_id": score.get("id"),
                    "beatmap_id": beatmap_id,
                    "api_pp": score.get("pp"),
                    "engine_pp": None,
                    "delta": None,
                    "error": "missing local .osu",
                }
            )
            continue

        payload["scores"].append(
            {
                "beatmap_path": str(map_path),
                "beatmap_id": beatmap_id,
                "mods_json": json.dumps(score.get("mods") or [], ensure_ascii=False),
                "statistics": score_stats(score),
                "max_combo": int(score.get("max_combo") or 0),
                "total_score": int(score.get("total_score") or score.get("score") or 0),
                "accuracy": score.get("accuracy"),
                "is_legacy": is_legacy(score),
            }
        )
        bridge_meta.append({"score": score, "beatmap_id": beatmap_id})

    print(f"maps for engine: {len(payload['scores'])} / {len(scores)}")
    if not payload["scores"]:
        print("no maps resolved", file=sys.stderr)
        return 2

    results = run_bridge(payload)
    rows: list[dict] = list(skipped)
    errors = len(skipped)

    for item, result in zip(bridge_meta, results):
        score = item["score"]
        if result.get("error"):
            errors += 1
            rows.append(
                {
                    "score_id": score.get("id"),
                    "beatmap_id": item["beatmap_id"],
                    "api_pp": score.get("pp"),
                    "engine_pp": None,
                    "delta": None,
                    "error": result["error"],
                }
            )
            continue

        api_pp = score.get("pp")
        engine_pp = result.get("pp")
        delta = None
        if api_pp is not None and engine_pp is not None:
            delta = round(engine_pp - api_pp, 2)

        rows.append(
            {
                "score_id": score.get("id"),
                "beatmap_id": item["beatmap_id"],
                "beatmapset_id": (score.get("beatmap") or {}).get("beatmapset_id"),
                "beatmap": (score.get("beatmap") or {}).get("version"),
                "mods": score.get("mods"),
                "accuracy": score.get("accuracy"),
                "max_combo": score.get("max_combo"),
                "api_pp": api_pp,
                "engine_pp": engine_pp,
                "pp_aim": result.get("pp_aim"),
                "pp_speed": result.get("pp_speed"),
                "pp_reading": result.get("pp_reading"),
                "delta": delta,
                "is_legacy": is_legacy(score),
                "error": None,
            }
        )

    deltas = [abs(row["delta"]) for row in rows if row["delta"] is not None]
    summary = {
        "count": len(rows),
        "matched": len(deltas),
        "errors": errors,
        "within_0_1": sum(1 for value in deltas if value <= 0.1),
        "within_0_5": sum(1 for value in deltas if value <= 0.5),
        "within_1": sum(1 for value in deltas if value <= 1.0),
        "median_abs_delta": round(statistics.median(deltas), 3) if deltas else None,
        "max_abs_delta": round(max(deltas), 3) if deltas else None,
    }

    report = {
        "user": user,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "engine": "ppy.osu.Game@2026.1204.0",
        "summary": summary,
        "rows": rows,
    }

    out = args.out or OUT_DIR / f"api_reconcile_{user.get('id')}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"matched {summary['matched']}/{summary['count']} | "
        f"within 0.1 pp: {summary['within_0_1']} | "
        f"median |d|: {summary['median_abs_delta']} | max |d|: {summary['max_abs_delta']}"
    )
    for row in sorted(
        (row for row in rows if row["delta"] is not None),
        key=lambda row: abs(row["delta"]),
        reverse=True,
    )[:5]:
        print(
            f"  {row['beatmap_id']} {row['mods']} api={row['api_pp']} "
            f"engine={row['engine_pp']} d={row['delta']:+.2f}"
        )
    print(f"wrote: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
