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

    def enrich(bundle, progress, **kwargs):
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


def test_interleaved_pages_skills_and_tags_are_live_but_never_saved_early(tmp_path, monkeypatch):
    import json
    from threading import Event

    from app.main import get_job
    from app.osu.client import OsuClient

    cfg = Settings(_env_file=None, database_path=str(tmp_path / "task.db"))
    db = Database(cfg.database_path)
    db.init()
    db.create_job("stream", "analyze_player")
    monkeypatch.setattr(related_tags, "CACHE", tmp_path / "related.json")
    frames = []
    stages = []
    log_frame, log_step = db.publish_preview, db.update_job
    tags_started, maps_started = Event(), Event()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        jobs=SimpleNamespace(get=db.get_job)
    )))

    def publish(key, data):
        log_frame(key, data)
        frames.append(db.get_job(key)["preview"])
        assert db.latest_analysis(17) is None

    def record(key, **step):
        if "progress" in step:
            stages.append(step["progress"])
        log_step(key, **step)

    def score(i):
        return {
            "id": i + 1000, "user_id": 17, "pp": 300 - i, "mods": [{"acronym": "HD"}],
            "statistics": {"count_300": 350}, "accuracy": 0.98, "max_combo": 350,
            "beatmap": {"id": i, "mode": "osu", "beatmapset_id": (i % 6) + 1, "version": "Test"},
            "beatmapset": {"artist": "Test", "title": f"Chart {i}"},
            "ended_at": "2026-01-01T00:00:00Z", "secret": "never publish",
        }

    class Client:
        get_scores_extended = OsuClient.get_scores_extended

        async def close(self):
            pass

        async def get_user(self, name):
            return {"id": 17, "username": name, "statistics": {"global_rank": 360, "pp": 1230},
                    "secret": "never publish"}

        async def get_scores_page(self, uid, kind, *, offset, **kwargs):
            if not offset:
                assert frames[-1]["user"]["username"] == "Here"
                assert "top_plays" not in frames[-1]
                return [score(i) for i in range(1, 101)]
            result = await get_job(request, "stream")
            rev = result["preview"]["revision"]
            assert len(result["preview"]["top_plays"]) == 100
            assert "preview" not in await get_job(request, "stream", since=rev)
            return [score(i) for i in range(101, 121)]

        async def get_beatmaps(self, ids):
            assert len(frames[-1]["top_plays"]) == 120
            return [{**score(i)["beatmap"], "beatmapset": score(i)["beatmapset"]} for i in ids]

        async def get_beatmapset(self, mid):
            tags_started.set()
            assert await asyncio.to_thread(maps_started.wait, 3)
            return {"related_tags": [{"name": "streams/bursts"}]}

    def enrich(bundle, progress, *, map_progress, map_client):
        maps_started.set()
        assert tags_started.wait(3)
        for row in bundle.scores:
            row.update(pp_aim=30.0, pp_speed=16.0, pp_reading=12.0, pp_accuracy=4.0, pp_fc=315.0)
            bundle.attributes[(row["beatmap_id"], row["mods_sig"])] = {"star_rating": 4.0}
        map_progress(len(bundle.scores), len(bundle.scores))

    monkeypatch.setattr(db, "publish_preview", publish)
    monkeypatch.setattr(db, "update_job", record)
    monkeypatch.setattr(jobs, "OsuClient", lambda _: Client())
    monkeypatch.setattr(jobs, "bridge_available", lambda: True)
    monkeypatch.setattr(jobs, "enrich_bundle_pp_components", enrich)
    asyncio.run(jobs.analyze_process(db, cfg, "stream", "Here"))
    job = db.get_job("stream")
    assert job["status"] == "done", job
    assert "preview" not in job
    assert stages == sorted(stages) and stages[-1] == 1
    assert "never publish" not in json.dumps(frames)
    assert [f["revision"] for f in frames] == list(range(1, len(frames) + 1))
    assert {len(f.get("top_plays", [])) for f in frames} == {0, 100, 120}
    assert {f["skills3"]["sample"] for f in frames if f.get("skills3")} == {20, 75, 120}
    assert {f.get("tags_done") for f in frames} >= {0, 1, 5, 6}
    saved = db.latest_analysis(17)
    assert frames[-1]["skills3"]["pp"] == saved["skills3"]["pp"]
    assert frames[-1]["tag_frequencies"] == saved["tag_frequencies"]
    assert frames[1]["top_plays"][0]["title"] == "Chart 1"
    assert frames[-1]["top_plays"][0]["pp_fc"] == saved["top_plays"][0]["pp_fc"] == 315.0
    assert not frames[1]["top_plays"][0].get("pp_aim")


def test_live_cache_is_scoped_to_identity_and_only_to_running_job(tmp_path):
    from app.live import LiveProfile

    db = Database(str(tmp_path / "jobs.db"))
    db.init()
    for end in ("done", "failed", "cancelled"):
        db.create_job(end, "analyze_player")
        db.update_job(end, status="running")
        live = LiveProfile(db, end)
        live.cached({"user": {"id": 2, "username": "Old"}, "top_plays": [{"title": "Old"}]})
        assert db.get_job(end)["preview"]["cached"]
        live.user({"id": 3, "username": "New"})
        assert "top_plays" not in db.get_job(end)["preview"]
        db.update_job(end, status=end)
        assert "preview" not in db.get_job(end)
        assert end not in db._previews
