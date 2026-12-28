"""Import every local lazer player into data/local_players/<id>/.

This is a thin wrapper around import_lazer.py:
  1. list players from client.realm
  2. run import_lazer.py --player <id> for each
  3. copy official/all/player JSON into data/local_players/<id>/
  4. write data/local_players.json index and refresh the default root files

Usage:
    python scripts/import_all_players.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ROOT as HOME  # noqa: E402

ROOT = HOME
IMPORT = Path(__file__).resolve().with_name("import_lazer.py")
PLAYERS_DIR = ROOT / "data" / "local_players"
INDEX = ROOT / "data" / "local_players.json"
DATA = ROOT / "data"
FROZEN = bool(getattr(sys, "frozen", False))
ENV = os.environ.copy()
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONUTF8"] = "1"


def child_args(user_id: int, offline: bool) -> list[str]:
    if FROZEN:
        args = [sys.executable, "--cli", "import-lazer", "--player", str(user_id)]
    else:
        args = [sys.executable, "-u", str(IMPORT), "--player", str(user_id)]
    if offline:
        args.append("--offline")
    return args


def list_command(output: Path) -> list[str]:
    if FROZEN:
        return [
            sys.executable, "--cli", "import-lazer", "--list-players", "--list-output", str(output)
        ]
    return [sys.executable, "-u", str(IMPORT), "--list-players", "--list-output", str(output)]

PLAYER_RE = re.compile(r"^\s*(\d+)\s+(.+?)\s+(\d+) scores\s*$")


def list_players() -> list[tuple[int, str, int]]:
    output = DATA / "import_list_players.txt"
    try:
        output.unlink()
    except OSError:
        pass
    result = subprocess.run(
        list_command(output),
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=ENV,
        timeout=300,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(f"list players failed:\n{result.stderr}\n{result.stdout}")

    # Windowed (no-console) builds may have no usable stdout in the child;
    # --list-output writes the same table to a file, which we prefer.
    text = result.stdout
    if output.exists():
        try:
            file_text = output.read_text(encoding="utf-8")
            if file_text.strip():
                text = file_text
        except OSError:
            pass
        finally:
            try:
                output.unlink()
            except OSError:
                pass

    players: list[tuple[int, str, int]] = []
    for line in text.splitlines():
        match = PLAYER_RE.match(line)
        if match:
            players.append((int(match.group(1)), match.group(2).strip(), int(match.group(3))))
    return players


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--player",
        type=int,
        default=None,
        help="only recompute this user id (keeps the existing index entries)",
    )
    args = parser.parse_args()

    players = list_players()
    if not players:
        print("no players found", file=sys.stderr)
        return 2

    if args.player is not None:
        players = [player for player in players if player[0] == args.player]
        if not players:
            print(f"player {args.player} not found in client.realm", file=sys.stderr)
            return 2

    print(f"players: {len(players)}")
    PLAYERS_DIR.mkdir(parents=True, exist_ok=True)

    index: list[dict] = []
    failures: list[str] = []

    for user_id, username, total_scores in players:
        print(f"\n== {username} ({user_id}), {total_scores} scores ==")
        result = subprocess.run(
            child_args(user_id, args.offline),
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=ENV,
            timeout=1800,
            creationflags=NO_WINDOW,
        )
        if result.returncode != 0:
            print(f"  skip (exit {result.returncode})")
            tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
            for line in tail:
                print(f"  {line}")
            failures.append(
                f"{username} ({user_id}) exit {result.returncode}: "
                + (" | ".join(tail) or "no output")
            )
            continue

        official_path = DATA / "local_official.json"
        all_path = DATA / "local_all.json"
        player_path = DATA / "local_player.json"
        if not official_path.exists() or not all_path.exists():
            print("  skip (missing analysis files)")
            continue

        official = read_json(official_path)
        all_result = read_json(all_path)

        target = PLAYERS_DIR / str(user_id)
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(official_path, target / "official.json")
        shutil.copy2(all_path, target / "all.json")
        if player_path.exists():
            shutil.copy2(player_path, target / "player.json")
        for source_name, target_name in (
            ("local_plays_official.json", "plays_official.json"),
            ("local_plays_all.json", "plays_all.json"),
        ):
            plays_path = DATA / source_name
            if plays_path.exists():
                shutil.copy2(plays_path, target / target_name)

        official_meta = official.get("meta", {})
        stable_meta = official_meta.get("stable", {}) or {}
        entry = {
            "id": user_id,
            "username": username,
            "total_scores": official_meta.get("total_local_scores", total_scores),
            "lazer_scores": official_meta.get("lazer_scores", total_scores),
            "stable_scores": stable_meta.get("scores", 0),
            "stable_computed": stable_meta.get("computed", 0),
            "stable_eligible": stable_meta.get("eligible", 0),
            "stable_available": bool(stable_meta.get("available")),
            "computed": official_meta.get("computed"),
            "pp_eligible": official_meta.get("pp_eligible"),
            "excluded": official_meta.get("excluded"),
            "official_pp": official.get("career", {}).get("pp"),
            "official_top": (official.get("top_plays") or [{}])[0].get("pp"),
            "all_pp": all_result.get("career", {}).get("pp"),
            "all_top": (all_result.get("top_plays") or [{}])[0].get("pp"),
            "generated_at": official.get("meta", {}).get("generated_at"),
        }
        index.append(entry)
        print(
            f"  official {entry['pp_eligible']} / all {entry['computed']} | "
            f"official pp {entry['official_pp']} | all pp {entry['all_pp']}"
        )

    if not index:
        if failures:
            for failure in failures:
                print(f"FAILED: {failure}", file=sys.stderr)
        print("no player analyses generated", file=sys.stderr)
        return 2

    if args.player is not None:
        # Single-player refresh: keep the other entries from the existing index.
        previous: list[dict] = []
        if INDEX.exists():
            try:
                previous = json.loads(INDEX.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                previous = []
        merged = {int(item["id"]): item for item in previous if item.get("id") is not None}
        for entry in index:
            merged[entry["id"]] = entry
        index = list(merged.values())

    index.sort(key=lambda item: item.get("total_scores") or 0, reverse=True)
    pending = INDEX.with_suffix(".json.tmp")
    pending.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(INDEX)

    # Keep the root files pointing at the most active player for backwards compatibility.
    default = index[0]
    default_dir = PLAYERS_DIR / str(default["id"])
    for source, target_name in (
        ("official.json", "local_official.json"),
        ("all.json", "local_all.json"),
        ("official.json", "local_analysis.json"),
        ("player.json", "local_player.json"),
    ):
        source_path = default_dir / source
        if source_path.exists():
            shutil.copy2(source_path, DATA / target_name)

    print(f"\nwrote {INDEX} ({len(index)} players)")
    print(f"default player: {default['username']} ({default['id']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
