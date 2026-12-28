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
