"""Fetch a public osu! score page, build the bridge input, compute pp, compare.

Usage:
    python scripts/public_score_pp.py 7872075703
    python scripts/public_score_pp.py 7872075703 --json

The score page (https://osu.ppy.sh/scores/<id>) embeds the official score JSON
in <script id="json-show">, including `pp`, `statistics`, `mods`, `max_combo`
and `accuracy`.  That makes it a perfect no-OAuth validation set.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
MAP_CACHE = ROOT / "data" / "lazer_maps"
OUT_DIR = ROOT / "data" / "public_scores"
DEFAULT_DLL = ROOT / "tools" / "osu-pp-bridge" / "bin" / "Debug" / "net10.0" / "osu-pp-bridge.dll"
USER_AGENT = "osu-insight/0.1 (public score validation)"


def fetch_score(score_id: int) -> dict:
    url = f"https://osu.ppy.sh/scores/{score_id}"
    response = httpx.get(url, timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    response.raise_for_status()

    match = re.search(
        r'<script id="json-show" type="application/json">\s*(.*?)\s*</script>',
        response.text,
        re.S,
    )
    if not match:
        raise RuntimeError(f"score JSON not found in {url}")
    return json.loads(html.unescape(match.group(1)))


def fetch_beatmap(beatmap_id: int) -> Path:
    MAP_CACHE.mkdir(parents=True, exist_ok=True)
    path = MAP_CACHE / f"{beatmap_id}.osu"
    if path.exists() and path.stat().st_size > 500:
        return path
    response = httpx.get(
        f"https://osu.ppy.sh/osu/{beatmap_id}",
        timeout=30,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def build_input(score: dict) -> tuple[dict, Path]:
    beatmap = score.get("beatmap") or {}
    beatmap_id = int(beatmap.get("id") or score.get("beatmap_id"))
    beatmap_path = fetch_beatmap(beatmap_id)

    statistics = {
        str(key): int(value)
        for key, value in (score.get("statistics") or {}).items()
        if isinstance(value, (int, float))
    }

    is_legacy = bool(score.get("legacy_score_id")) or (score.get("legacy_total_score") or 0) > 0

    payload = {
        "scores": [
            {
                "beatmap_path": str(beatmap_path),
                "mods_json": json.dumps(score.get("mods") or [], ensure_ascii=False),
                "statistics": statistics,
                "max_combo": int(score.get("max_combo") or 0),
                "total_score": int(score.get("total_score") or 0),
                "accuracy": score.get("accuracy"),
                "is_legacy": is_legacy,
            }
        ]
    }
    return payload, beatmap_path


def find_dotnet() -> str:
    dotnet = shutil.which("dotnet")
    if dotnet:
        return dotnet
    local = Path.home() / "AppData" / "Local" / "Microsoft" / "dotnet" / "dotnet.exe"
    if local.exists():
        return str(local)
    raise RuntimeError("dotnet not found; install .NET 10 SDK first")


def run_bridge(payload: dict, score_id: int) -> dict:
    if not DEFAULT_DLL.exists():
        raise RuntimeError(
            f"bridge not built: {DEFAULT_DLL}\n"
            "run: dotnet build tools/osu-pp-bridge"
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    input_path = OUT_DIR / f"{score_id}.input.json"
    input_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    result = subprocess.run(
        [find_dotnet(), str(DEFAULT_DLL), str(input_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        creationflags=NO_WINDOW,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"bridge failed ({result.returncode}):\n{result.stderr}\n{result.stdout}")

    text = result.stdout
    start = text.find("{")
    if start < 0:
        raise RuntimeError(f"bridge produced no JSON:\n{text}\n{result.stderr}")
    parsed = json.loads(text[start:])
    results = parsed.get("results") or []
    if not results:
        raise RuntimeError("bridge returned no results")
    item = results[0]
    if item.get("error"):
        raise RuntimeError(item["error"])
    return item


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("score_id", type=int)
    parser.add_argument("--json", action="store_true", help="print the raw bridge output")
    args = parser.parse_args()

    score = fetch_score(args.score_id)
    expected = score.get("pp")
    beatmap = score.get("beatmap") or {}

    print(
        f"score {args.score_id} | beatmap {beatmap.get('id')} "
        f"({beatmap.get('difficulty_rating')}*) | mods {score.get('mods')}"
    )
    print(
        f"expected pp={expected} acc={score.get('accuracy'):.6f} "
        f"combo={score.get('max_combo')} total={score.get('total_score')}"
    )

    payload, beatmap_path = build_input(score)
    print(f"beatmap file: {beatmap_path}")

    try:
        result = run_bridge(payload, args.score_id)
    except Exception as exc:  # noqa: BLE001 - surface the message
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    computed = result.get("pp")
    print(
        f"computed pp={computed} stars={result.get('stars')} "
        f"acc={result.get('accuracy')} aim={result.get('aim')} speed={result.get('speed')}"
    )

    if expected is not None and computed is not None:
        delta = computed - expected
        print(f"delta={delta:+.2f} pp")
        return 0 if abs(delta) <= 0.1 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
