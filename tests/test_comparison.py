from __future__ import annotations

import asyncio
import json
import threading
import time

import pytest

from app import comparison, services
from app.analysis.comparison import (
    compare,
    compatible,
    demo_examples,
    nearest,
    rank_window,
    summarize,
)
from app.analysis.pipeline import analyze
from app.comparison import ComparisonRequest, ComparisonTasks, comparison_result
from app.config import Settings
from app.db import Database
from app.demo import load_demo_bundle
from app.osu.auth import OsuNotFound
from app.osu.peer_search import PeerSearch, ranking_pages


def record(uid, username, total, *, share=0.4, sample=200, mode="official", local=False, rank=0):
    return {
        "user": {
            "id": uid,
            "username": username,
            "pp": total,
            "global_rank": uid + 50 if rank == 0 else rank,
        },
        "skills3": {
            "pp": {"aim": total * share, "speed": total * 0.3, "reading": total * (0.7 - share)},
            "sample": sample,
        },
        "meta": {
            "source": "local-lazer" if local else "api",
            "local": local,
            "mode": mode,
            "algorithm_epoch": "2026-07",
            "generated_at": "2026-01-01",
        },
        "career": {"best_map_count": sample, "pp_total_estimate": total},
    }


@pytest.fixture
def db(tmp_path, monkeypatch):
    for attr in ("LOCAL_INDEX", "LOCAL_PLAYERS_DIR", "LOCAL_PLAYER", "LOCAL_OFFICIAL", "LOCAL_ALL"):
        monkeypatch.setattr(services, attr, tmp_path / getattr(services, attr).name)
    db = Database(str(tmp_path / "db.sqlite"))
    db.init()
    db.init()
    save(db, record(1, "Here", 1000))
    return db


def save(db, data):
    db.upsert_user(data["user"])
    db.save_analysis(data["user"]["id"], "profile", "test", data)


def run(db, *, kind="peers", source="api", player="1", **kwargs):
    request = ComparisonRequest(source=source, player=player, kind=kind, **kwargs)
    settings = Settings(_env_file=None, osu_client_id="test", osu_client_secret="test")
    return asyncio.run(comparison_result(db, settings, request, threading.Event(), lambda *_: None))


def test_peer_math_and_eligibility():
    base = summarize(record(1, "One", 1000))
    cases = [
        record(1, "Name changed", 1001),
        record(4, "ONE", 1005),
        record(3, "Too far", 1000, rank=102),
        record(5, "Unranked", 1000, rank=None),
        record(6, "A", 950, share=0.3, rank=1),
        record(6, "A", 950, share=0.3, rank=1),
        record(7, "B", 1050, share=0.5, rank=101),
        record(8, "C", 1100, share=0.1),
        record(14, "Duplicate rank", 990, rank=101),
        record(15, "Duplicate base rank", 990, rank=51),
        record(9, "Tiny", 1000, sample=2),
        record(10, "All", 1000, mode="all", local=True),
        record(11, "Partial", 1000, sample=42),
        record(12, "Older", 1000),
    ]
    cases[-2]["career"]["best_map_count"] = 200
    cases[-1]["meta"]["algorithm_epoch"] = "old"
    pool = [summarize(d) for d in cases] + demo_examples()
    players = nearest(base, pool)
    assert {p["name"] for p in players} == {"A", "B", "C"}
    result = compare(base, players, group=True)
    axis = result["shares"][0]
    assert sum(axis["histogram"]["counts"]) == 3
    assert {k: v for k, v in axis.items() if k != "histogram"} == {
        "axis": "aim",
        "base": 40,
        "reference": 30,
        "delta": 10,
        "q1": 20,
        "q3": 40,
        "below": 2,
        "values": [10, 30, 50],
    }
    assert result["pp"][0]["reference"] == 285
    assert result["pp"][0]["delta"] == 115
    assert len(nearest(base, [summarize(record(i, str(i), 1000)) for i in range(2, 200)])) == 50
    assert rank_window(1) == (1, 101)
    assert rank_window(50) == (1, 101)
    assert rank_window(13045) == (12995, 13095)
    assert compatible(base, demo_examples()) == []
    with pytest.raises(ValueError):
        compare(base, players[:2], group=True)


def test_demo_offline_and_no_cross_contamination(db):
    data = analyze(load_demo_bundle(), engine_version="demo", algorithm_epoch="test", demo=True)
    save(db, data)
    group = run(db, source="demo", online=True)
    assert group["demo"] and len(group["members"]) == 100
    assert group["window"] == (130, 230) and group["rank"] == 180
    assert {p["rank"] for p in group["members"]} == set(range(130, 231)) - {180}
    assert group["shares"][0]["base"] == 39.17
    for unit in ("pp", "shares"):
        axis = group[unit]
        assert len({r["histogram"]["start"] for r in axis}) == 1
        assert len({r["histogram"]["step"] for r in axis}) == 1
        for row in axis:
            h = row["histogram"]
            assert sum(h["counts"]) == 100
            assert h["start"] <= min(row["base"], *row["values"])
            assert h["end"] >= max(row["base"], *row["values"])
            assert row["q1"] <= row["reference"] <= row["q3"]
    assert not group["online"]
    assert run(db, source="demo", kind="player", target="Sora")["members"][0]["name"] == "Sora"
    assert run(db, source="demo", kind="player", target="Here")["reason"] == "demo_only"
    assert run(db)["count"] == 0
    assert not run(db, kind="player")["choices"]


def test_cache_and_identity(db):
    save(db, record(2, "Another User", 1070))
    save(db, record(2, "Another User", 1015))
    save(db, record(3, "Third", 987))
    assert run(db)["count"] == 2
    assert run(db, kind="player", target="@Here")["reason"] == "self"
    assert run(db, kind="player", target="https://osu.ppy.sh/users/1")["reason"] == "self"
    assert run(db, kind="player", target="https://foo.test/user")["reason"] == "invalid"
    assert run(db, stamp="different")["reason"] == "changed"
    for raw in ["@Another User", "Another_User", "https://osu.ppy.sh/users/2/osu", "2"]:
        result = run(db, kind="player", target=raw)
        assert result["members"][0]["total"] == 1015
    save(db, record(4, "Fourth", 1025))
    assert len(run(db)["members"]) == 3
    data = record(5, "Invalid", 1001)
    data["skills3"]["pp"]["speed"] = None
    assert summarize(data) is None
    data["skills3"]["pp"]["speed"] = float("inf")
    assert summarize(data) is None
    data["skills3"]["pp"]["speed"] = 200
    data["skills3"]["proxy"] = True
    assert summarize(data) is None


def test_local_scope_separate_and_no_api_for_all(db):
    entries = [{"id": i, "username": f"Local {i}"} for i in range(5, 9)]
    services.LOCAL_INDEX.write_text(json.dumps(entries), encoding="utf-8")
    for u in entries:
        directory = services.LOCAL_PLAYERS_DIR / str(u["id"])
        directory.mkdir(parents=True)
        for mode, total in [("official", 1010), ("all", 1400)]:
            payload = record(u["id"], u["username"], total, local=True, mode=mode)
            (directory / (mode + ".json")).write_text(json.dumps(payload), encoding="utf-8")
    assert len(run(db)["members"]) == 4
    assert len(run(db, source="local", player="5")["members"]) == 4
    group = run(db, source="local", player="5", mode="all", online=True)
    assert len(group["members"]) == 3 and group["members"][0]["total"] == 1400
    assert not group["online"]
    assert (
        run(db, source="local", player="5", mode="all", kind="player", target="Here")["reason"]
        == "uncached"
    )


def test_fetch_minimal_reference_reuse_and_no_overwrite(db, monkeypatch):
    calls = []

    class Client:
        def __init__(self, settings):
            pass

        async def get_user(self, name):
            if name == "missing":
                raise OsuNotFound("")
            return {
                "id": 1 if name == "alias" else 44,
                "username": "Online",
                "statistics": {"pp": 985},
            }

        async def get_performance_ranking(self, page, country):
            calls.append((page, country))
            return (
                [
                    {"user": {"id": i, "username": f"U{i}"}, "pp": 1000 + i, "global_rank": i + 50}
                    for i in range(1, 11)
                ]
                if page == 2
                else []
            )

        async def get_scores_extended(self, uid, **kw):
            calls.append(uid)
            return [{"id": i, "beatmap": {"id": i}, "pp": 50} for i in range(1, 23)]

        async def close(self):
            pass

    def fill(bundle, **kw):
        for row in bundle.scores:
            row.update(pp_aim=20, pp_speed=10, pp_reading=10)

    monkeypatch.setattr(comparison, "OsuClient", Client)
    monkeypatch.setattr(comparison, "bridge_available", lambda: True)
    monkeypatch.setattr(comparison, "enrich_bundle_pp_components", fill)
    group = run(db, online=True)
    assert calls == [(1, None), (2, None), (3, None), *range(2, 11)]
    assert len(group["members"]) == 9
    assert group["window"] == (1, 101)
    calls.clear()
    assert run(db, online=True)["count"] == 9
    assert calls == [(1, None), (2, None), (3, None)]
    assert group["shares"][0]["delta"] == -10
    assert len(run(db)["members"]) == 9
    assert run(db, kind="player", online=True, target="missing")["reason"] == "not_found"
    assert run(db, kind="player", online=True, target="alias")["reason"] == "self"
    assert run(db, kind="player", online=True, target="Online")["members"][0]["id"] == "44"
    assert run(db, kind="player", target="44")["members"][0]["name"] == "Online"
    assert db.latest_analysis(44) is None
    assert db.latest_analysis(1)["user"]["username"] == "Here"
    assert ranking_pages(20000, {"country_rank": 23, "country_code": "ca"}) == ([1, 2, 3], "CA")
    assert ranking_pages(20000, {}) == ([], None)
    assert ranking_pages(10000, {}) == ([199, 200], None)


def test_live_hundred_has_correct_positions_and_previews(db, monkeypatch):
    class Client:
        def __init__(self, settings):
            pass

        async def get_performance_ranking(self, page, country):
            start = (page - 1) * 50 + 1
            return [
                {"user": {"id": 1 if i == 51 else i + 100, "username": f"N{i}"}, "pp": 1000 + i}
                for i in range(start, start + 50)
            ]

        async def close(self):
            pass

    async def calculate(client, user, epoch, stop, map_client, **kwargs):
        return record(user["id"], user["username"], user["pp"], rank=user["global_rank"])

    monkeypatch.setattr(comparison, "OsuClient", Client)
    monkeypatch.setattr(comparison, "bridge_available", lambda: True)
    monkeypatch.setattr(comparison, "_calculate", calculate)
    settings = Settings(_env_file=None, osu_client_id="test", osu_client_secret="test")
    req = ComparisonRequest(source="api", player="1", kind="peers", online=True)
    previews = []

    def progress(stage, i, count, data=None):
        if data:
            previews.append(data["count"])

    result = asyncio.run(comparison_result(db, settings, req, threading.Event(), progress))
    assert previews == list(range(100))
    assert result["count"] == result["capacity"] == 100
    assert {p["rank"] for p in result["members"]} == set(range(1, 102)) - {51}
    assert len(run(db)["members"]) == 100


def test_region_never_substitutes_country_ranks_or_similar_pp(db, monkeypatch):
    save(db, record(1, "Here", 1000, rank=12150))
    data = run(db)
    assert data["window"] == (12100, 12200) and data["online"]
    assert data["flexible"] and not data["searched"]

    class Client:
        async def get_performance_ranking(self, page, country):
            return [
                {
                    "user": {"id": i, "username": f"Other {i}"},
                    "pp": 1000,
                    "country_rank": i,
                    "global_rank": rank,
                }
                for i, rank in enumerate(
                    [12100, 12120, 12149, 12150, 12200, 12201, 30500, None], 20
                )
            ]

    lookup = PeerSearch(Client(), summarize(record(1, "Here", 1000, rank=12150)), threading.Event())
    asyncio.run(lookup.page(1, "CA"))
    assert {p["global_rank"] for p in lookup.people} == {12100, 12120, 12149, 12200, 12201}


def test_comparison_jobs_can_be_abandoned(db):
    tasks = ComparisonTasks(db, Settings(_env_file=None, osu_client_id="", osu_client_secret=""))
    req = ComparisonRequest(source="api", player="1", kind="peers", online=True)
    key = tasks.start(req)["id"]
    deadline = time.monotonic() + 5
    while tasks.read(key)["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert tasks.read(key)["result"]["reason"] == "credentials"
    tasks.cancel(key)
    assert tasks.read(key)["status"] == "cancelled"
    other = tasks.start(req)["id"]
    tasks.shutdown()
    assert tasks.read(other)["status"] == "cancelled"


@pytest.mark.skipif(not comparison.bridge_available(), reason="build pp bridge for end-to-end test")
def test_real_bridge_matches_profile_on_silent_fixture(db, tmp_path, monkeypatch):
    """A fresh score import and a peer comparison must use the same pp method."""
    import httpx

    from app.analysis import pp_components
    from app.ingest import Bundle
    from app.osu.client import OsuClient
    from app.osu.parse import parse_score

    # No network or game install. All maps are synthetic circles with no audio.
    chart = """osu file format v14

[General]
AudioFilename: none.wav
Mode: 0

[Metadata]
Title:Fixture
Artist:Synthetic
Creator:Test
Version:Standard
BeatmapID:0
BeatmapSetID:-1

[Difficulty]
HPDrainRate:5
CircleSize:4
OverallDifficulty:6
ApproachRate:8
SliderMultiplier:1.4
SliderTickRate:1

[TimingPoints]
0,500,4,2,1,100,1,0

[HitObjects]
"""
    maps = {}
    scores = []
    for bid in range(1, 22):
        path = tmp_path / f"测试 {bid}.osu"
        path.write_text(
            chart
            + "".join(
                f"{64 + (i * 177) % 380},{50 + (i * 197) % 280},{1000 + i * (250 - bid)},1,0,0:0:0:0:\n"
                for i in range(30)
            ),
            encoding="utf8",
        )
        maps[bid] = path
        scores.append(
            {
                "id": bid,
                "beatmap": {"id": bid, "mode": "osu"},
                "pp": 100 + bid,
                "accuracy": 1,
                "max_combo": 30,
                "statistics": {"great": 30},
                "legacy_score_id": bid,
                "mods": [{"acronym": "HD"}] if bid % 2 else [],
            }
        )
    scores.append({**scores[0], "id": 100, "pp": 1})
    monkeypatch.setattr(pp_components, "ROOT", tmp_path)
    monkeypatch.setattr(
        pp_components, "resolve_maps", lambda ids, **kwargs: {i: maps[i] for i in ids}
    )
    pages = []

    def handler(request):
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "fake", "expires_in": 300})
        assert request.headers["Authorization"] == "Bearer fake"
        if request.url.path == "/api/v2/rankings/osu/performance":
            assert "country" not in request.url.params
            page = int(request.url.params["cursor[page]"])
            pages.append(page)
            users = (
                [
                    {"user": {"id": i, "username": f"Test{i}"}, "global_rank": i, "pp": 1000}
                    for i in (45, 46, 47)
                ]
                if page == 1
                else []
            )
            return httpx.Response(200, json={"ranking": users})
        assert request.url.path.endswith("/scores/best")
        return httpx.Response(200, json=scores)

    class MockClient(OsuClient):
        def __init__(self, settings):
            super().__init__(settings)
            self._http = httpx.AsyncClient(
                base_url="https://osu.ppy.sh", transport=httpx.MockTransport(handler)
            )

    monkeypatch.setattr(comparison, "OsuClient", MockClient)
    req = ComparisonRequest(source="api", player="1", kind="peers", online=True)
    config = Settings(
        _env_file=None, osu_client_id="test", osu_client_secret="test", rate_limit_per_minute=6000
    )
    data = asyncio.run(comparison_result(db, config, req, threading.Event(), lambda *_: None))
    assert pages == [1, 2, 3]
    assert data["count"] == 3
    bundle = Bundle(
        user={"id": 45, "username": "Test45", "pp": 1000},
        scores=[parse_score(s) for s in scores],
        beatmaps={i: {"id": i} for i in maps},
        attributes={},
    )
    from app.osu.mods import canonical

    for row in bundle.scores:
        row["mods_sig"] = canonical(row["mods"]).sig
    pp_components.enrich_bundle_pp_components(bundle)
    full = analyze(bundle, engine_version="mock", algorithm_epoch="2026-07")
    assert all(v > 0 for v in full["skills3"]["pp"].values())
    for p in data["members"]:
        assert p["sample"] == 21 and p["pp"] == full["skills3"]["pp"]
        assert p["shares"] == full["skills3"]["shares"]


def test_local_rank_is_opt_in_and_interrupted_group_resumes(db, monkeypatch):
    from app.db import utcnow

    user = {"id": 9001, "username": "Lazer"}
    services.LOCAL_INDEX.write_text(json.dumps([user]), encoding="utf8")
    folder = services.LOCAL_PLAYERS_DIR / "9001"
    folder.mkdir(parents=True)
    source = record(9001, "Lazer", 900, rank=None, local=True)
    (folder / "official.json").write_text(json.dumps(source), encoding="utf8")
    lookups = []
    calls = []
    stopped = threading.Event()

    class Client:
        def __init__(self, settings):
            pass

        async def get_user(self, player_id):
            lookups.append(player_id)
            return {**user, "statistics": {"global_rank": 250, "pp": 980}}

        async def get_performance_ranking(self, page, country):
            assert page in (4, 5, 6) and not country
            return (
                [
                    {"user": {"id": i, "username": f"R{i}"}, "pp": 1200, "global_rank": i}
                    for i in range(251, 259)
                ]
                if page == 6
                else []
            )

        async def close(self):
            pass

    async def calculate(client, player, epoch, stop, map_client, **kwargs):
        if stop.is_set():
            return None
        calls.append(player["id"])
        payload = record(player["id"], player["username"], 1200, rank=player["global_rank"])
        payload["meta"]["generated_at"] = utcnow()
        return payload

    monkeypatch.setattr(comparison, "bridge_available", lambda: True)
    monkeypatch.setattr(comparison, "OsuClient", Client)
    monkeypatch.setattr(comparison, "_calculate", calculate)
    data = run(db, source="local", player="9001")
    assert not lookups and data["reason"] == "no_rank" and data["online"]
    req = ComparisonRequest(source="local", player="9001", kind="peers", online=True)
    settings = Settings(_env_file=None, osu_client_id="test", osu_client_secret="test")

    def cancel_early(stage, i, count, preview=None):
        if preview and preview["count"] == 3:
            stopped.set()

    interrupted = asyncio.run(comparison_result(db, settings, req, stopped, cancel_early))
    assert interrupted["reason"] == "cancelled"
    assert lookups == ["9001"] and calls == [251, 252, 253]
    cached = run(db, source="local", player="9001")
    assert cached["count"] == 3 and cached["rank"] == 250
    assert cached["base"]["total"] == 900
    full = run(db, source="local", player="9001", online=True)
    assert full["count"] == 8 and full["added"] == 5
    assert lookups == ["9001"] and calls == list(range(251, 259))
    assert db.latest_analysis(9001) is None


def test_equal_skills_and_boundary_values_do_not_overcount():
    base = summarize(record(1, "Main", 1000))
    players = [summarize(record(i, f"P{i}", 1000)) for i in range(2, 7)]
    for p in [base, *players]:
        p["shares"] = {"aim": 1, "speed": 0, "reading": 0}
        p["pp"] = {"aim": 550, "speed": 0, "reading": 0}
    data = compare(base, players, group=True)
    for row in data["shares"] + data["pp"]:
        assert row["below"] == 0 and row["delta"] == 0
        assert row["q1"] == row["reference"] == row["q3"] == row["base"]
        assert sum(row["histogram"]["counts"]) == len(players)
    for p in [base, *players]:
        p["shares"] = dict.fromkeys(p["shares"], 1 / 3)
    data = compare(base, players, group=True)
    assert data["shares"][0]["histogram"]["start"] < data["shares"][0]["histogram"]["end"]


def test_deep_rank_prefers_the_closest_verified_global_positions(db, monkeypatch):
    """The HK board can contain zero exact neighbours but many useful nearby ranks."""
    rank, local_rank = 1_030_926, 9060
    here = record(1, "Here", 864, rank=rank)
    here["user"].update(country_code="HK", country_rank=local_rank)
    save(db, here)
    pages = []
    compared = []

    class Client:
        def __init__(self, settings):
            pass

        async def get_performance_ranking(self, page, country):
            pages.append((page, country))
            return [
                {
                    "user": {"id": 1 if pos == local_rank else pos, "username": f"P{pos}"},
                    "country_rank": pos,
                    "global_rank": rank + (pos - local_rank) * 128,
                    "pp": 864,
                }
                for pos in range(50 * (page - 1) + 1, 50 * page + 1)
            ]

        async def close(self):
            pass

    async def calculate(client, user, *args, **kwargs):
        compared.append(user["global_rank"])
        return record(user["id"], user["username"], 864, rank=user["global_rank"]) | {
            "user": user
        }

    monkeypatch.setattr(comparison, "OsuClient", Client)
    monkeypatch.setattr(comparison, "bridge_available", lambda: True)
    monkeypatch.setattr(comparison, "_calculate", calculate)
    result = run(db, online=True)
    assert pages == [(181, "HK"), (182, "HK"), (183, "HK")]
    assert result["searched"] and result["expanded"]
    assert result["exact_count"] == 0 and result["count"] == 100
    assert result["sample_regions"] == ["HK"] and result["discovered"] > 100
    assert result["window"] == (rank - 50 * 128, rank + 50 * 128)
    expected = [rank + i * sign * 128 for i in range(1, 51) for sign in (-1, 1)]
    assert compared == expected
    assert run(db)["expanded"]


def test_other_regional_boards_probe_is_bounded_and_not_an_estimate():
    from app.osu.peer_search import EXTRA_BOARDS, REQUESTS_PER_BOARD

    rank = 1_030_926
    calls = []

    class Client:
        async def get_country_ranking(self):
            return [
                {"code": code, "active_users": size}
                for code, size in [("HK", 13000), ("GB", 950_000), ("NZ", 16000), ("?", 1500)]
            ]

        async def get_performance_ranking(self, page, country):
            assert 1 <= page <= 200
            calls.append((page, country))
            return [
                {
                    "user": {"id": pos + 10, "username": f"P{pos}"},
                    # Two countries returning the same players must not double count them.
                    "country_rank": pos,
                    "global_rank": rank + (pos - 6000) * 240 if pos % 11 else None,
                }
                for pos in range(50 * (page - 1) + 1, 50 * page + 1)
            ]

    base = summarize(record(1, "Here", 1000, rank=rank))
    search = PeerSearch(Client(), base, threading.Event())
    assert ranking_pages(rank, {"country_code": "CN", "country_rank": 80_000}) == ([], None)
    people = asyncio.run(search.find([], None))
    assert 3 <= len(people) <= 84
    assert len(set(calls)) == len(calls) <= EXTRA_BOARDS * REQUESTS_PER_BOARD
    assert len({p["id"] for p in people}) == len(people)
    assert all(0 < abs(p["global_rank"] - rank) <= rank // 100 for p in people)


def test_quick_distribution_uses_equal_top20_and_never_saves_partial_peers(db, monkeypatch):
    def plays():
        return [{"beatmap_id": i, "pp": 300 - i, "pp_aim": 25, "pp_speed": 10,
                 "pp_reading": 5, "pp_accuracy": 1} for i in range(1, 41)]

    save(db, {**record(1, "Here", 900, sample=40), "top_plays": plays()})
    seen, lookups, batches = [], [], []

    class Client:
        def __init__(self, settings):
            pass

        async def get_performance_ranking(self, page, country):
            return [
                {"user": {"id": i, "username": f"P{i}"}, "global_rank": i + 50}
                for i in (2, 3, 4)
            ] if page == 2 else []

        async def close(self):
            pass

    async def read(client, player):
        lookups.append(player["id"])
        return plays()

    def enrich(bundle, **kwargs):
        batches.append(len(bundle.scores))
        kwargs["map_progress"](len(bundle.scores), len(bundle.scores))

    def notify(stage, i, n, data=None):
        if stage == "calculate" and i == 1 and data:
            assert not comparison._pool(db, summarize(record(1, "Here", 900)))
            seen.append(data)

    monkeypatch.setattr(comparison, "OsuClient", Client)
    monkeypatch.setattr(comparison, "bridge_available", lambda: True)
    monkeypatch.setattr(comparison, "_best_plays", read)
    monkeypatch.setattr(comparison, "enrich_bundle_pp_components", enrich)
    req = ComparisonRequest(source="api", player="1", kind="peers", online=True)
    conf = Settings(_env_file=None, osu_client_id="test", osu_client_secret="test")
    result = asyncio.run(comparison_result(db, conf, req, threading.Event(), notify))
    assert lookups == [2, 3, 4]
    assert batches == [20, 20, 20, 40, 40, 40]
    assert seen[0]["preview_size"] == 20 and seen[0]["base"]["sample"] == 20
    assert all(p["sample"] == 20 for p in seen[0]["members"])
    assert seen[-1]["maps"] == [40, 40]
    assert "preview_size" not in result and result["count"] == 3
    assert all(p["sample"] == 40 for p in run(db)["members"])
