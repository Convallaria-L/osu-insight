"""No personal scores or network needed for these first-run checks."""

from __future__ import annotations

import json
import os
import sys
from itertools import pairwise
from pathlib import Path

from app import local_progress
from app.osu import map_cache, related_tags
from scripts import import_all_players as batch
from scripts import import_lazer as lazer


def test_windowless_progress_relay_and_cleanup(tmp_path):
    stages, previews = [], []
    code = """
from app.local_progress import ImportProgress
from pathlib import Path

progress = ImportProgress()
print(progress.path)
assert progress.mode == 'all'
progress.player(0, 2)
progress.profile({
    'meta': {'local': True, 'user_file': 'private-path'},
    'career': {'pp_total_estimate': 888},
    'user': {'id': 1, 'username': 'One', 'secret': 'private-field'},
    'top_plays': [{'title': 'First', 'local_file': 'private-map'}],
    'score_index': [{'path': 'secret'}],
}, .6, 'ready')
progress.player(1, 2)
progress.profile({'user': {'id': 2}}, .8, 'saving')
"""
    result = local_progress.run_import(
        [sys.executable, "-c", code],
        mode="all",
        progress=lambda n, msg: stages.append((n, msg)),
        publish=previews.append,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert stages[-1][1] == "2/2 · saving"
    assert 0.5 < stages[-1][0] < 1
    assert previews[-1]["user"]["pp"] == 888
    assert previews[-1]["user"]["id"] == 1
    assert "private-" not in json.dumps(previews) and "secret" not in json.dumps(previews)
    assert not Path(result.stdout.strip()).parent.exists()
    assert local_progress._CHANNEL not in os.environ


def test_local_multi_player_reads_realm_once_and_previews_before_tags(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(lazer, "ROOT", tmp_path)
    monkeypatch.setattr(batch, "ROOT", tmp_path)
    monkeypatch.setattr(batch, "DATA", data)
    monkeypatch.setattr(batch, "INDEX", data / "local_players.json")
    monkeypatch.setattr(batch, "PLAYERS_DIR", data / "local_players")
    for key, path in vars(lazer).copy().items():
        if key.startswith("OUT_") or key in ("PUBLIC_CACHE", "INDEX_CACHE", "OFFLINE_MAPS"):
            monkeypatch.setattr(lazer, key, data / path.name)
    monkeypatch.setattr(map_cache, "OFFLINE_MAPS", lazer.OFFLINE_MAPS)
    monkeypatch.setattr(map_cache, "MAP_CACHE", data / "maps")
    monkeypatch.setattr(related_tags, "CACHE", data / "tags.json")
    lazer.OFFLINE_MAPS.mkdir()
    fixture = "osu file format v14\n[Metadata]\nTitle:Example\nArtist:Test\nBeatmapID:123\nBeatmapSetID:45\n"
    (lazer.OFFLINE_MAPS / "123.osu").write_text(fixture + " " * 550, encoding="utf8")
    realm = tmp_path / "source.realm"
    realm.write_bytes(b"fixture")
    monkeypatch.setattr(batch, "lazer_realm_path", lambda: realm)
    monkeypatch.setattr(lazer, "import_stable_records", lambda *a, **kw: ([], {}))
    monkeypatch.setattr(lazer, "fetch_public_pp", lambda *a: 1 / 0)
    monkeypatch.setattr(lazer, "build_index", lambda **kw: 1 / 0)
    monkeypatch.setenv(local_progress._CHANNEL, str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["import_all_players", "--offline"])
    scores = [
        {
            "user_id": uid,
            "username": f"Player{uid}",
            "online_id": i,
            "beatmap": "Test - Example",
            "beatmap_id": 123,
            "ruleset": "osu",
            "star_rating": 5.0,
            "accuracy": 97.0,
            "pp": 100 + i,
            "beatmap_status": "Ranked",
            "rank": "A",
            "date": "2026-01-01T00:00:00Z",
            "statistics_json": '{"great":100}',
            "mods_json": "[]",
        }
        for i, uid in enumerate((42, 42, 43), 1)
    ]
    copies, stages = [], []

    def bridge(args):
        if args[0] == "--realm":
            copies.append(Path(args[1]))
            return {"scores": scores}
        count = len(json.loads(Path(args[0]).read_text(encoding="utf8"))["scores"])
        return {
            "results": [
                {
                    "pp": 201,
                    "accuracy": 99,
                    "pp_aim": 60,
                    "pp_speed": 50,
                    "pp_reading": 20,
                    "pp_accuracy": 30,
                    "max_combo": 100,
                    "stars": 5.5,
                }
            ]
            * count
        }

    def observe(self, *args, **kw):
        report(self, *args, **kw)
        stages.append(json.loads(self.path.read_text(encoding="utf8")))

    report = local_progress.ImportProgress.report
    monkeypatch.setattr(local_progress.ImportProgress, "report", observe)
    monkeypatch.setattr(lazer, "run_bridge", bridge)
    assert batch.main() == 0
    assert len(copies) == 1 and not copies[0].exists()
    assert realm.read_bytes() == b"fixture"
    assert len(json.loads(batch.INDEX.read_text(encoding="utf8"))) == 2
    assert all(a["progress"] <= b["progress"] for a, b in pairwise(stages))
    previews = [s["preview"] for s in stages if s.get("preview")]
    assert all(p["user"]["id"] == 42 for p in previews)
    assert previews[0]["raw_local"] and len(previews[0]["top_plays"]) == 1
    assert previews[0]["top_plays"][0]["pp"] == 102
    assert previews[-1]["top_plays"][0]["pp"] == 201
    assert previews[-1]["skills3"]["sample"] == 1
    assert "raw_local" not in previews[-1]
