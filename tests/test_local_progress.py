"""No personal scores or network needed for these first-run checks."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import pytest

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


def test_local_play_preview_keeps_unknown_pp_unranked():
    pool = [
        {"beatmap_id": 1, "pp": None, "beatmap": "Pending", "accuracy": 91},
        {"beatmap_id": 2, "pp": 0, "accuracy": 95},
        {"beatmap_id": 3, "pp": 3, "accuracy": 96},
        {"beatmap_id": 3, "pp": 8, "accuracy": 99},
        {"beatmap_id": 4, "pp": None, "beatmap_key": "private"},
    ]
    result = lazer.preview_lazer_scores(pool)
    assert [(p["beatmap_id"], p["position"], p["pp"]) for p in result] == [
        (3, 1, 8), (1, None, None), (2, None, None), (4, None, None)
    ]
    assert result[1]["title"] == "Pending" and result[1]["acc"] == 91
    assert "private" not in json.dumps(result)
    assert len(lazer.preview_lazer_scores([{"beatmap_id": i} for i in range(1, 250)])) == 200


def test_selective_map_export_uses_the_private_snapshot_and_handles_warm_cache(tmp_path, monkeypatch):
    dest = tmp_path / "maps"
    dest.mkdir()
    already = dest / "100.osu"
    already.write_bytes(b"existing map")
    monkeypatch.setattr(lazer, "OFFLINE_MAPS", dest)
    source = tmp_path / "game"
    source.mkdir()
    snapshot = tmp_path / "copy"
    snapshot.mkdir()
    copy = snapshot / "client.realm"
    calls = []

    def bridge(args):
        assert args[:4] == ["--export-maps", str(copy), str(source), str(dest)]
        assert Path(args[4]).parent == snapshot
        calls.append(json.loads(Path(args[4]).read_text(encoding="utf8")))
        return {"exported": 1, "missing": 0}

    monkeypatch.setattr(lazer, "run_bridge", bridge)
    lazer.export_local_maps(copy, source, {})
    lazer.export_local_maps(copy, source, {123: "test-key"})
    lazer.export_local_maps(copy, source, {124: None})  # older bridges cannot filter
    assert calls == [{"123": "test-key"}]
    assert not list(source.iterdir()) and already.read_bytes() == b"existing map"


def test_stream_rejects_partial_results_and_supports_old_bridge():
    def read(code, count=2, timeout=8):
        seen = []
        data = local_progress.stream_scores(
            [sys.executable, "-c", "import json\n" + code],
            count,
            lambda start, batch: seen.append((start, len(batch))),
            timeout=timeout,
        )
        return data["results"], seen

    assert read('print(json.dumps({"results":[1,2]}, indent=2))') == ([1, 2], [(0, 2)])
    assert read('for i in (1,2): print(json.dumps({"results":[i]}))') == (
        [1, 2], [(0, 1), (1, 1)]
    )
    with pytest.raises(RuntimeError, match="1/2 scores"):
        read('print(json.dumps({"results":[1]}))')
    with pytest.raises(ValueError, match="length"):
        read('print(json.dumps({"results":[1,2,3]}))')
    with pytest.raises(subprocess.TimeoutExpired):
        read("import time\ntime.sleep(15)", timeout=0.25)


def test_streamed_local_skills_follow_best_play_and_scope(tmp_path, monkeypatch):
    monkeypatch.setenv(local_progress._CHANNEL, str(tmp_path))
    progress = local_progress.ImportProgress()
    progress.profile({"user": {"id": 7}, "top_plays": []}, 0.03, "raw", raw_local=True)
    rows = [
        ({"beatmap_id": i, "accuracy": 99, "beatmap": f"Map {i}"}, None, True, "")
        for i in range(1, 21)
    ]
    rows.extend([rows[0], rows[1], ({"beatmap_id": 55}, None, False, "excluded")])
    results = [
        {"pp": p, "pp_aim": p / 2, "pp_speed": p / 4, "pp_reading": p / 8}
        for p in [*range(10, 30), 99, 4, 150]
    ]
    results[3] = {"error": "bad map"}
    updates = []

    def batches(command, size, show):
        assert size == len(rows)
        for start, part in [(0, results[:20]), (20, results[20:])]:
            show(start, part)
            updates.append(progress.preview)
        return {"results": results}

    monkeypatch.setattr(lazer, "stream_scores", batches)
    monkeypatch.setattr(lazer, "bridge_command", lambda args: args)
    assert lazer.calculate_lazer(tmp_path / "scores.json", rows, progress)["results"] == results
    assert updates[0]["skills3"]["sample"] == updates[1]["skills3"]["sample"] == 19
    assert updates[0]["top_plays"][0]["pp"] == 29
    final = {r["beatmap_id"]: r["pp"] for r in updates[1]["top_plays"]}
    assert final[1] == 99 and final[2] == 11 and 55 not in final
