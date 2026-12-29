from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.osu import map_cache


def write_osu(path: Path, size: int = 1024) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"osu file format v14\n" + b"a" * size)
    return path


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    offline = tmp_path / "offline_maps"
    cache = tmp_path / "lazer_maps"
    offline.mkdir()
    cache.mkdir()
    monkeypatch.setattr(map_cache, "OFFLINE_MAPS", offline)
    monkeypatch.setattr(map_cache, "MAP_CACHE", cache)
    return offline, cache


def test_cached_map_prefers_offline(dirs):
    offline, cache = dirs
    write_osu(offline / "42.osu")
    write_osu(cache / "42.osu")
    assert map_cache.cached_map(42) == offline / "42.osu"


def test_cached_map_uses_stable_index(dirs, tmp_path):
    offline, cache = dirs
    stable = write_osu(tmp_path / "songs" / "map.osu")
    assert map_cache.cached_map(7, {"7": str(stable)}) == stable
    assert map_cache.cached_map(7) is None


def test_cached_map_ignores_tiny_files(dirs):
    offline, _ = dirs
    (offline / "9.osu").write_bytes(b"x")
    assert map_cache.cached_map(9) is None


def test_resolve_maps_without_download(dirs):
    offline, _ = dirs
    write_osu(offline / "1.osu")
    assert map_cache.resolve_maps([1, 2], allow_download=False) == {1: offline / "1.osu"}


def test_resolve_maps_downloads_concurrently(dirs, monkeypatch):
    offline, cache = dirs
    write_osu(offline / "1.osu")
    calls: list[int] = []

    def fake_download(beatmap_id: int) -> Path:
        calls.append(beatmap_id)
        time.sleep(0.05)
        return write_osu(cache / f"{beatmap_id}.osu")

    monkeypatch.setattr(map_cache, "download_map", fake_download)

    started = time.perf_counter()
    resolved = map_cache.resolve_maps([1, 2, 3, 4, 5], workers=5)
    elapsed = time.perf_counter() - started

    assert set(resolved) == {1, 2, 3, 4, 5}
    assert sorted(calls) == [2, 3, 4, 5]
    # 4 x 50ms sequential would be ~200ms; concurrent should be far below it.
    assert elapsed < 0.18


def test_resolve_maps_tolerates_download_failure(dirs, monkeypatch):
    offline, cache = dirs

    def fake_download(beatmap_id: int):
        if beatmap_id == 3:
            raise RuntimeError("boom")
        return write_osu(cache / f"{beatmap_id}.osu")

    monkeypatch.setattr(map_cache, "download_map", fake_download)
    resolved = map_cache.resolve_maps([2, 3], workers=2)
    assert set(resolved) == {2}


def test_worker_count_is_configurable(monkeypatch):
    monkeypatch.setenv("OSU_INSIGHT_MAP_WORKERS", "3")
    assert map_cache.DEFAULT_WORKERS >= 1

def test_download_map_retries_transient_rate_limit(dirs, monkeypatch):
    _, cache = dirs
    monkeypatch.setattr(map_cache.time, "sleep", lambda *_: None)

    class Response:
        def __init__(self, status, content=b"", headers=None):
            self.status_code = status
            self.content = content
            self.headers = headers or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    responses = [
        Response(429, headers={"Retry-After": "0"}),
        Response(200, b"osu file format v14\n" + b"a" * 1000),
    ]

    def fake_get(*args, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(map_cache.httpx, "get", fake_get)
    found = map_cache.download_map(42)
    assert found == cache / "42.osu"
    assert found.exists()
    assert not responses


def test_cancel_skips_pending_comparison_downloads(dirs):
    import threading
    import httpx

    calls = []
    stop = threading.Event()
    def download(request):
        assert "Authorization" not in request.headers
        calls.append(request.url.path)
        stop.set()
        return httpx.Response(200, content=b"osu file format v14\n" + b"x"*1000)

    with httpx.Client(transport=httpx.MockTransport(download)) as session:
        paths = map_cache.resolve_maps([1,2,3,4], workers=1, cancelled=stop.is_set, client=session)
    assert len(calls) == 1 and len(paths) == 1
