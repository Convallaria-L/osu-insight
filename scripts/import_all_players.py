"""Import every local lazer player into data/local_players/<id>/.

This is a thin wrapper around import_lazer.py:
  1. read client.realm once from a private copy
  2. run the importer for each player in the same isolated process
  3. copy official/all/player JSON into data/local_players/<id>/
  4. write data/local_players.json index and refresh the default root files

Usage:
    python scripts/import_all_players.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import ROOT  # noqa: E402
from app.local_progress import ImportProgress  # noqa: E402
from app.setup import lazer_realm_path  # noqa: E402
from scripts import import_lazer  # noqa: E402

PLAYERS_DIR = ROOT / "data" / "local_players"
INDEX = ROOT / "data" / "local_players.json"
DATA = ROOT / "data"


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

    realm = lazer_realm_path()
    try:
        with import_lazer.realm_scores(realm) as (copy, scores):
            return import_players(args, realm, copy, scores, ImportProgress())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def import_players(args, realm, copy, scores, progress: ImportProgress) -> int:
    players = import_lazer.player_table(scores)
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

    for number, (user_id, username, total_scores) in enumerate(players):
        progress.player(number, len(players))
        print(f"\n== {username} ({user_id}), {total_scores} scores ==")
        params = import_lazer.parse_args(["--player", str(user_id)])
        params.offline = args.offline
        try:
            code = import_lazer.import_player(params, realm, copy, scores, progress)
        except Exception as exc:  # one malformed account must not block other players
            traceback.print_exc()
            failures.append(f"{username} ({user_id}): {exc}")
            continue
        if code:
            failures.append(f"{username} ({user_id}): import exited with {code}")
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
