from __future__ import annotations

import asyncio

import httpx
import pytest

from app.config import Settings
from app.db import Database
from app.ingest import fetch_bundle
from app.osu.client import OsuClient

USER = {
    "id": 1,
    "username": "tester",
    "country_code": "CN",
    "avatar_url": None,
    "statistics": {
        "pp": 1234.5,
        "global_rank": 100,
        "country_rank": 5,
        "hit_accuracy": 98.1,
        "play_count": 1000,
        "play_time": 36000,
        "level": {"current": 50},
    },
    "rank_history": {"data": [200, 150, 100]},
}

SCORES = [
    {
        "id": 11,
        "user_id": 1,
        "accuracy": 99.0,
        "mods": [{"acronym": "HD"}],
        "pp": 300.0,
        "max_combo": 900,
        "statistics": {
            "count_300": 900,
            "count_100": 0,
            "count_50": 0,
            "count_miss": 0,
        },
        "rank": "S",
        "total_score": 1_000_000,
        "ended_at": "2026-01-01T00:00:00+00:00",
        "beatmap": {"id": 1, "mode": "osu"},
    },
    {
        "id": 12,
        "user_id": 1,
        "accuracy": 98.0,
        "mods": [],
        "pp": 200.0,
        "max_combo": 950,
        "statistics": {
            "count_300": 950,
            "count_100": 0,
            "count_50": 0,
            "count_miss": 0,
        },
        "rank": "S",
        "total_score": 900_000,
        "ended_at": "2026-01-02T00:00:00+00:00",
        "beatmap": {"id": 1, "mode": "osu"},
    },
]

BEATMAPS = {
    "beatmaps": [
        {
            "id": 1,
            "beatmapset_id": 10,
            "mode": "osu",
            "status": "ranked",
            "difficulty_rating": 6.5,
            "bpm": 180.0,
            "ar": 9.3,
            "accuracy": 9.0,
            "cs": 4.0,
            "drain": 5.0,
            "hit_length": 120,
            "total_length": 130,
            "max_combo": 1000,
            "count_circles": 900,
            "count_sliders": 100,
            "count_spinners": 0,
            "version": "Insane",
            "beatmapset": {
                "artist": "Artist",
                "title": "Title",
                "creator": "Mapper",
                "ranked_date": "2020-01-01T00:00:00+00:00",
            },
        }
    ]
}

ATTRS = {
    "attributes": {
        "star_rating": 6.6,
        "aim_difficulty": 3.2,
        "speed_difficulty": 3.1,
        "reading_difficulty": 1.5,
        "flashlight_difficulty": 0.0,
        "slider_factor": 0.98,
        "speed_note_count": 400.0,
        "max_combo": 1000,
        "approach_rate": 9.6,
        "overall_difficulty": 9.2,
    }
}


def test_fetch_bundle_parses_and_caches(tmp_path, monkeypatch):
    import app.ingest as ingest

    tag_cache: dict[str, list[str]] = {}
    monkeypatch.setattr(ingest, "load_cache", lambda: tag_cache)
    monkeypatch.setattr(ingest, "save_cache", lambda cache: None)
    calls = {"attributes": 0, "version_headers": 0, "tags": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/oauth/token":
            return httpx.Response(
                200, json={"access_token": "test-token", "expires_in": 86400}
            )
        if request.headers.get("x-api-version") == "20220705":
            calls["version_headers"] += 1
        if path == "/api/v2/users/@tester/osu":
            return httpx.Response(200, json=USER)
        if path == "/api/v2/users/1/scores/best":
            assert request.url.params.get("limit") == "100"
            offset = int(request.url.params.get("offset") or 0)
            # Extended fetch asks for a second page; the mock has only one.
            return httpx.Response(200, json=SCORES if offset == 0 else [])
        if path == "/api/v2/users/1/scores/recent":
            return httpx.Response(200, json=[])  # dedupe/extended collection
        if path == "/api/v2/beatmaps":
            return httpx.Response(200, json=BEATMAPS)
        if path == "/api/v2/beatmapsets/10":
            calls["tags"] += 1
            return httpx.Response(
                200,
                json={
                    "id": 10,
                    "related_tags": [
                        {"name": "skillset/jumps"},
                        {"name": "skillset/jumps"},
                        {"name": "streams/flow aim"},
                    ],
                },
            )
        if path == "/api/v2/beatmaps/1/attributes":
            calls["attributes"] += 1
            return httpx.Response(200, json=ATTRS)
        return httpx.Response(404, json={"error": f"unexpected {path}"})

    async def run() -> None:
        settings = Settings(
            osu_client_id="id",
            osu_client_secret="secret",
            database_path=str(tmp_path / "test.db"),
            rate_limit_per_minute=6000,
            http_retries=2,
        )
        client = OsuClient(settings)
        await client._http.aclose()
        client._http = httpx.AsyncClient(
            base_url="https://osu.ppy.sh",
            transport=httpx.MockTransport(handler),
            headers={"x-api-version": "20220705", "Accept": "application/json"},
        )
        db = Database(settings.database_path)
        db.init()

        bundle = await fetch_bundle(
            client, db, "@tester", engine_version="api-2026-07"
        )

        assert bundle.user["id"] == 1
        assert bundle.user["pp"] == pytest.approx(1234.5)
        assert len(bundle.scores) == 2
        assert bundle.scores[0]["mods_sig"] == "HD"
        assert bundle.scores[1]["mods_sig"] == "NM"
        assert bundle.beatmaps[1]["ar"] == pytest.approx(9.3)
        assert bundle.beatmaps[1]["od"] == pytest.approx(9.0)
        assert bundle.attributes[(1, "HD")]["star_rating"] == pytest.approx(6.6)
        assert bundle.attributes[(1, "NM")]["reading"] == pytest.approx(1.5)
        assert calls["attributes"] == 2
        assert bundle.beatmaps[1]["related_tags"] == ["skillset/jumps", "streams/flow aim"]
        assert calls["tags"] == 1

        cached = db.get_difficulty(1, "osu", "HD")
        assert cached is not None
        assert cached["engine_version"] == "api-2026-07"

        # second run must hit the difficulty cache
        await fetch_bundle(client, db, "@tester", engine_version="api-2026-07")
        assert calls["attributes"] == 2
        assert calls["version_headers"] >= 4

        # When the official bridge computes attributes, skip API /attributes.
        no_attrs = await fetch_bundle(
            client,
            db,
            "@tester",
            engine_version="api-2026-07",
            fetch_attributes=False,
        )
        assert no_attrs.attributes == {}
        assert calls["attributes"] == 2
        assert calls["tags"] == 1

        await client.close()

    asyncio.run(run())


def test_get_scores_extended_pages_best_only():
    """best is paged up to 200 and recent plays are never fetched."""
    seen_paths: list[str] = []

    def make(score_id: int) -> dict:
        return {"id": score_id, "beatmap": {"id": score_id}, "pp": 100.0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        seen_paths.append(path)
        offset = int(request.url.params.get("offset") or 0)
        if path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 86400})
        if path.endswith("/scores/best"):
            # two full pages, then empty
            return httpx.Response(
                200, json=[make(offset + i) for i in range(100)] if offset < 200 else []
            )
        return httpx.Response(404, json={"error": path})

    async def run() -> None:
        settings = Settings(
            osu_client_id="id",
            osu_client_secret="secret",
            database_path=":memory:",
            rate_limit_per_minute=6000,
        )
        client = OsuClient(settings)
        await client._http.aclose()
        client._http = httpx.AsyncClient(
            base_url="https://osu.ppy.sh", transport=httpx.MockTransport(handler)
        )
        rows = await client.get_scores_extended(1, best_pages=2)
        ids = [row["id"] for row in rows]
        await client.close()

        assert len(ids) == 200
        assert len(set(ids)) == len(ids)
        assert not any(path.endswith("/scores/recent") for path in seen_paths)

    asyncio.run(run())

def test_fetch_missing_attributes_fills_only_bridge_gaps():
    from app.ingest import Bundle, fetch_missing_attributes

    calls = []

    class Client:
        async def get_attributes(self, beatmap_id, mods):
            calls.append(beatmap_id)
            return {
                "attributes": {
                    "star_rating": 5.5,
                    "aim_difficulty": 2.5,
                    "speed_difficulty": 2.0,
                    "reading_difficulty": 1.0,
                    "max_combo": 900,
                }
            }

    class DB:
        def __init__(self):
            self.saved = []

        def get_difficulty(self, *args):
            return None

        def save_difficulty(self, *args, **kwargs):
            self.saved.append((args, kwargs))

    bundle = Bundle(
        user={},
        scores=[
            {"beatmap_id": 1, "mods_sig": "NM"},
            {"beatmap_id": 2, "mods_sig": "HD"},
            {"beatmap_id": 3, "mods_sig": "NM"},
        ],
        beatmaps={},
        attributes={(2, "HD"): {"star_rating": 4.0}},
    )
    db = DB()
    asyncio.run(
        fetch_missing_attributes(
            Client(), db, bundle, engine_version="api-test"
        )
    )
    assert sorted(calls) == [1, 3]
    assert bundle.attributes[(1, "NM")]["star_rating"] == 5.5
    assert bundle.attributes[(2, "HD")]["star_rating"] == 4.0
    assert (3, "NM") in bundle.attributes
    assert len(db.saved) == 2


def test_global_and_country_performance_ranking_parameters():
    calls = []

    def handler(req):
        if req.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 86400})
        assert req.url.path == "/api/v2/rankings/osu/performance"
        calls.append(dict(req.url.params))
        return httpx.Response(200, json={"ranking": [{"global_rank": 13570}]})

    async def run():
        settings = Settings(osu_client_id="id", osu_client_secret="secret", rate_limit_per_minute=6000)
        client = OsuClient(settings)
        await client._http.aclose()
        client._http = httpx.AsyncClient(
            base_url="https://osu.ppy.sh", transport=httpx.MockTransport(handler)
        )
        try:
            await client.get_performance_ranking(200)
            assert await client.get_performance_ranking(3, "CN") == [{"global_rank": 13570}]
        finally:
            await client.close()

    asyncio.run(run())
    assert calls == [{"cursor[page]":"200"}, {"cursor[page]":"3", "country":"CN"}]
