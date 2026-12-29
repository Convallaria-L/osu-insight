"""The desktop can send multiple batches to the pp bridge at the same time."""

from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest

from app.analysis import pp_components
from app.bridge import bridge_available, bridge_command


def test_concurrent_searches_send_independent_batches(tmp_path, monkeypatch):
    sync = Barrier(2, timeout=5)
    monkeypatch.setattr(pp_components, "ROOT", tmp_path)
    monkeypatch.setattr(pp_components, "bridge_available", lambda: True)
    monkeypatch.setattr(pp_components, "bridge_command", lambda args: ["bridge", *args])
    monkeypatch.setattr(
        pp_components,
        "resolve_maps",
        lambda ids, **kwargs: {i: tmp_path / f"玩家 {i}.osu" for i in ids},
    )

    def run(command, **options):
        assert command == ["bridge"]
        sync.wait()
        (row,) = json.loads(options["input"])["scores"]
        assert str(tmp_path / f"玩家 {row['beatmap_id']}.osu") == row["beatmap_path"]
        output = {"results": [{"pp_aim": row["beatmap_id"], "stars": 6.25}]}
        return subprocess.CompletedProcess(command, 0, json.dumps(output), "")

    def analyze(beatmap_id):
        score = {"beatmap_id": beatmap_id, "mods_sig": "NM"}
        bundle = SimpleNamespace(source="api", scores=[score], attributes={}, warnings=[])
        pp_components.enrich_bundle_pp_components(bundle)
        assert bundle.attributes[(beatmap_id, "NM")]["star_rating"] == 6.25
        assert not bundle.warnings
        return score["pp_aim"]

    monkeypatch.setattr(pp_components.subprocess, "run", run)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(analyze, (123, 456))) == [123, 456]


@pytest.mark.skipif(not bridge_available(), reason="build the C# bridge to test redirected JSON")
def test_redirected_bridge_roundtrips_unicode_paths(tmp_path):
    # An intentionally missing map exercises the per-score error payload offline.
    path = str(tmp_path / "未找到 谱面 かな.osu")
    payload = {"scores": [{"beatmap_path": path}]}
    result = subprocess.run(
        bridge_command([]),
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=45,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 1
    (row,) = json.loads(result.stdout)["results"]
    assert row["beatmap_path"] == path and row["error"]


@pytest.mark.skipif(not bridge_available(), reason="build pp bridge to verify incremental batches")
def test_streamed_bridge_preserves_order_and_distinct_clock_rates(tmp_path):
    from app.local_progress import stream_scores
    from scripts.import_lazer import run_bridge

    chart = tmp_path / "测试谱面.osu"
    chart.write_text(
        "osu file format v14\n[General]\nMode:0\n"
        "[Metadata]\nTitle:Fixture\nArtist:Synthetic\nCreator:Test\nVersion:Standard\n"
        "[Difficulty]\nCircleSize:4\nOverallDifficulty:6\nApproachRate:8\n"
        "[TimingPoints]\n0,500,4,2,1,100,1,0\n[HitObjects]\n"
        + "".join(
            f"{64 + (i * 177) % 380},{50 + (i * 197) % 280},{1000 + i * 250},1,0,0:0:0:0:\n"
            for i in range(30)
        ),
        encoding="utf8",
    )
    src = tmp_path / "input.json"
    rows = [
        {
            "beatmap_path": str(chart), "beatmap_id": i,
            "n300": 30, "max_combo": 30, "is_legacy": True, "mods": 64,
            "clock_rate": (1.2, 1.5)[i % 2],
        }
        for i in range(180)
    ]
    rows[73] = {"beatmap_path": str(tmp_path / "missing.osu")}
    src.write_text(json.dumps({"scores": rows}), encoding="utf8")
    ordinary = run_bridge([str(src)])
    sizes = []
    streamed = stream_scores(
        bridge_command([str(src)]), len(rows), lambda start, part: sizes.append(start + len(part))
    )
    assert sizes == [20, 75, 175, 180]
    assert streamed == ordinary
    results = streamed["results"]
    assert results[73]["error"]
    assert results[0]["stars"] < results[1]["stars"]
    assert [row.get("beatmap_id") for row in results] == [row.get("beatmap_id") for row in rows]
    for i in (0, 1):
        src.write_text(json.dumps({"scores": [rows[i]]}), encoding="utf8")
        assert run_bridge([str(src)])["results"][0] == results[i]
