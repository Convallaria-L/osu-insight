"""Check the shared services used by simultaneous desktop and browser tasks."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest

from app import jobs
from app.config import Settings
from app.db import Database
from app.demo import load_demo_bundle
from app.osu import map_cache, related_tags


@pytest.mark.parametrize("engine", [True, False])
def test_progress_reaches_completion_once_after_saving(tmp_path, monkeypatch, engine):
    settings = Settings(database_path=str(tmp_path / "jobs.db"))
    db = Database(settings.database_path)
    db.init()
    db.create_job("flow", "analyze_player")
    updates = []
    snapshots = []
    update, snapshot = db.update_job, db.add_snapshot

    def record(job_id, **fields):
        updates.append((fields.get("progress"), fields.get("message")))
        update(job_id, **fields)

    def remember(user):
        snapshots.append(user["id"])
        snapshot(user)

    async def fetch(client, db, username, *, progress, **kwargs):
        data = load_demo_bundle()
        progress(0.1, "读取玩家资料")
        progress(0.97, "写入数据库")
        db.upsert_user(data.user)
        db.add_snapshot(data.user)
        progress(1, "完成")
        return data

    def enrich(bundle, progress):
        if engine:
            progress(0.4, "解析谱面")
            progress(0.6, "官方 pp 分量完成")

    async def extra(client, db, bundle, *, progress, **kwargs):
        progress(0.65, "补取难度属性")

    monkeypatch.setattr(db, "update_job", record)
    monkeypatch.setattr(db, "add_snapshot", remember)
    monkeypatch.setattr(
        jobs, "OsuClient", lambda _: SimpleNamespace(close=lambda: asyncio.sleep(0))
    )
    monkeypatch.setattr(jobs, "bridge_available", lambda: engine)
    monkeypatch.setattr(jobs, "fetch_bundle", fetch)
    monkeypatch.setattr(jobs, "enrich_bundle_pp_components", enrich)
    monkeypatch.setattr(jobs, "fetch_missing_attributes", extra)
    asyncio.run(jobs.analyze_process(db, settings, "flow", "username"))
    assert db.get_job("flow")["status"] == "done"
    assert len(snapshots) == 1
    assert db.latest_analysis(snapshots[0])
    assert updates[-1] == (1, "完成")
    assert all(0 < a[0] <= b[0] <= 1 for a, b in zip(updates, updates[1:]))
    assert all(pct < 1 and message != "完成" for pct, message in updates[:-1])


def test_parallel_tag_cache_saves_keep_each_others_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(related_tags, "CACHE", tmp_path / "related_tags.json")
    batches = [{"1": ["streams"]}, {"2": ["jumps"]}, {"3": []}]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(related_tags.save_cache, batches))
    assert related_tags.load_cache() == {"1": ["streams"], "2": ["jumps"], "3": []}
    assert not list(tmp_path.glob("*.tmp"))


def test_two_searches_can_cache_the_same_map(tmp_path, monkeypatch):
    monkeypatch.setattr(map_cache, "MAP_CACHE", tmp_path)
    monkeypatch.setattr(map_cache, "OFFLINE_MAPS", tmp_path / "offline")
    sync = Barrier(2, timeout=5)
    data = b"osu file format v14\n" + b"a" * 1024

    def get(*args, **kwargs):
        sync.wait()
        return SimpleNamespace(status_code=200, content=data, raise_for_status=lambda: None)

    monkeypatch.setattr(map_cache.httpx, "get", get)
    with ThreadPoolExecutor(max_workers=2) as pool:
        files = list(pool.map(map_cache.download_map, [42, 42]))
    assert files == [tmp_path / "42.osu"] * 2
    assert files[0].read_bytes() == data
    assert not list(tmp_path.glob("*.part"))
