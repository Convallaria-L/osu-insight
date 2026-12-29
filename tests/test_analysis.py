from __future__ import annotations

import math

import pytest

from app.analysis.pipeline import analyze
from app.analysis.skills import compute_skills
from app.demo import DEMO_ENGINE, load_demo_bundle


def test_demo_pipeline_reconciles_and_shapes():
    bundle = load_demo_bundle()
    result = analyze(
        bundle,
        engine_version=DEMO_ENGINE,
        algorithm_epoch="2026-07",
        demo=True,
    )

    assert result["meta"]["demo"] is True
    assert result["meta"]["score_count"] == len(bundle.scores)
    assert result["career"]["pp"] == pytest.approx(
        result["career"]["pp_recomputed"], abs=0.01
    )
    assert len(result["top_plays"]) == min(200, len(bundle.scores))
    assert result["top_plays"][0]["pp"] >= result["top_plays"][-1]["pp"]
    assert bundle.user["maximum_combo"] == max(s["max_combo"] for s in bundle.scores)
    assert not result["skills3"].get("proxy")
    for play in result["top_plays"]:
        assert all(play[k] is not None for k in (
            "pp_aim", "pp_speed", "pp_reading", "pp_accuracy", "pp_fc",
        ))
    assert any(p["miss"] and p["pp_fc"] > p["pp"] for p in result["top_plays"])
    assert result["archetype"]["key"]
    assert result["archetype"]["label"]
    assert 0.0 <= result["archetype"]["confidence"] <= 1.0
    assert any("演示数据" in warning for warning in result["warnings"])
    # The radar keeps the pure three pp components; Accuracy pp and bonus pp
    # are separate fields (and separate rows in the UI).
    skills3 = result["skills3"]
    assert skills3
    assert "normalized" not in skills3
    assert sum(skills3["pp"].values()) == pytest.approx(skills3["total_pp"], abs=0.02)
    assert "accuracy_pp" in skills3 and "bonus_pp" in skills3


def test_skill_shares_sum_to_one():
    bundle = load_demo_bundle()
    result = analyze(
        bundle,
        engine_version="test",
        algorithm_epoch="2026-07",
        demo=True,
    )
    total = sum(axis["share"] for axis in result["skills"].values())
    assert total == pytest.approx(1.0, abs=0.005)
    for axis in result["skills"].values():
        assert 0.0 <= axis["raw"] <= 1.0


def test_weighted_pp_formula():
    """Mirror osu-queue-score-statistics: best per map, all weighted, official bonus."""
    from app.ingest import Bundle

    def score(score_id: int, beatmap_id: int, pp: float, acc: float) -> dict:
        return {
            "id": score_id, "beatmap_id": beatmap_id, "mods": [{"acronym": "HD"}],
            "pp": pp, "accuracy": acc, "max_combo": 900, "n300": 900, "n100": 0,
            "n50": 0, "nmiss": 0, "rank": "S", "ended_at": "2026-01-01",
            "is_lazer": False, "pp_accuracy": 5.0, "pp_fc": 120.0,
        }

    def beatmap(beatmap_id: int) -> dict:
        return {
            "id": beatmap_id, "beatmapset_id": beatmap_id, "title": "T", "artist": "A",
            "version": "V", "star_rating": 6.0, "bpm": 180.0, "ar": 9.0, "od": 9.0,
            "cs": 4.0, "hp": 5.0, "drain_time": 120, "total_length": 130,
            "max_combo": 1000, "count_circles": 900, "count_sliders": 100,
            "count_spinners": 0,
        }

    attrs = {
        "star_rating": 6.2, "aim": 3.0, "speed": 3.0, "reading": 1.0,
        "flashlight": None, "slider_factor": 0.97, "speed_note_count": 500.0,
        "max_combo": 1000, "ar": 9.0, "od": 9.0,
    }
    # Two maps, one score each -> weighted 100 + 50 * 0.95, bonus for N=2 maps.
    weighted = 100.0 + 50.0 * 0.95
    bonus = 416.6667 * (1 - 0.995**2)
    user = {
        "id": 1, "username": "tester", "pp": weighted + bonus,
        "global_rank": 1, "country_rank": 1, "accuracy": 99.0, "play_count": 10,
        "play_time": 1000, "level": 10.0, "rank_history": [1, 2, 3],
        "country_code": "CN", "avatar_url": None,
    }
    bundle = Bundle(
        user=user,
        scores=[score(1, 1, 100.0, 99.0), score(2, 2, 50.0, 98.0)],
        beatmaps={1: beatmap(1), 2: beatmap(2)},
        attributes={(1, "HD"): attrs, (2, "HD"): attrs},
        source="test",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")
    assert result["career"]["pp_recomputed"] == pytest.approx(weighted, abs=0.01)
    assert result["career"]["bonus_pp"] == pytest.approx(bonus, abs=0.01)
    assert result["career"]["bonus_n"] == 2
    assert result["career"]["pp_total_estimate"] == pytest.approx(
        weighted + bonus, abs=0.01
    )
    assert result["career"]["pp_delta_pct"] == pytest.approx(0.0, abs=0.01)
    assert result["top_plays"][0]["pp_accuracy"] == pytest.approx(5.0)
    assert result["top_plays"][0]["pp_fc"] == pytest.approx(120.0)
    # API rank history is daily and oldest-first; dates are attached and end
    # on the analysis date.
    assert result["rank_history"] == [1, 2, 3]
    dates = result["rank_history_dates"]
    assert len(dates) == 3 and dates == sorted(dates)
    assert dates[-1] == result["meta"]["generated_at"][:10]

def test_empty_skills_are_zero():
    skills = compute_skills([])
    assert set(skills) == {"aim", "speed", "reading", "precision", "stamina", "tech"}
    assert all(axis["share"] == 0.0 for axis in skills.values())


def test_precision_axis_uses_accuracy():
    rows = [
        {"pp": 100.0, "aim": 8.0, "speed": 8.0, "reading": 6.0,
         "acc": 100.0, "drain_time": 300, "slider_factor": 1.0},
    ]
    skills = compute_skills(rows)
    assert skills["precision"]["raw"] == pytest.approx(1.0)
    assert skills["aim"]["raw"] == pytest.approx(1.0)
    assert math.isclose(sum(axis["share"] for axis in skills.values()), 1.0, abs_tol=0.005)


def test_mods_distribution_matches_top200_not_all_scores():
    """Panel says "Top 200"; NM scores outside Top200 must not appear."""
    from app.ingest import Bundle

    scores = []
    for index in range(200):
        scores.append(
            {
                "id": index + 1,
                "beatmap_id": index + 1,
                "mods": [{"acronym": "HR"}],
                "pp": 300.0 - index,
                "accuracy": 99.0,
                "max_combo": 900,
                "n300": 900,
                "n100": 0,
                "n50": 0,
                "nmiss": 0,
                "rank": "S",
                "ended_at": "2026-01-01",
                "is_lazer": False,
            }
        )
    for index in range(20):
        scores.append(
            {
                "id": 1000 + index,
                "beatmap_id": 1000 + index,
                "mods": [],
                "pp": 5.0,
                "accuracy": 90.0,
                "max_combo": 100,
                "n300": 100,
                "n100": 0,
                "n50": 0,
                "nmiss": 0,
                "rank": "A",
                "ended_at": "2026-01-02",
                "is_lazer": False,
            }
        )

    beatmaps = {
        index: {
            "id": index,
            "beatmapset_id": index,
            "title": "T",
            "artist": "A",
            "version": "V",
            "star_rating": 5.0,
            "drain_time": 120,
            "max_combo": 1000,
        }
        for index in list(range(1, 201)) + list(range(1000, 1020))
    }

    bundle = Bundle(
        user={
            "id": 1,
            "username": "tester",
            "pp": None,
            "play_count": 120,
            "accuracy": 95.0,
            "rank_history": [],
        },
        scores=scores,
        beatmaps=beatmaps,
        attributes={},
        source="api",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")

    assert [item["mods"] for item in result["mods"]] == ["HR"]
    assert result["mods"][0]["count"] == 200
    assert result["mods"][0]["share"] == pytest.approx(1.0)


def test_mods_breakdown_splits_individual_mods():
    from app.ingest import Bundle

    def score(index, mods):
        return {
            "id": index,
            "beatmap_id": index,
            "mods": mods,
            "pp": 100.0 - index,
            "accuracy": 97.0,
            "max_combo": 500,
            "n300": 500,
            "n100": 0,
            "n50": 0,
            "nmiss": 0,
            "rank": "S",
            "ended_at": "2026-01-01",
            "is_lazer": False,
        }

    bundle = Bundle(
        user={
            "id": 1,
            "username": "tester",
            "pp": None,
            "play_count": 4,
            "accuracy": 97.0,
            "rank_history": [],
        },
        scores=[
            score(1, [{"acronym": "AL"}, {"acronym": "DA"}]),
            score(2, [{"acronym": "HD"}, {"acronym": "DT"}, {"acronym": "AL"}, {"acronym": "DA"}]),
            score(3, []),
            score(4, [{"acronym": "HR"}]),
        ],
        beatmaps={
            index: {
                "id": index,
                "beatmapset_id": index,
                "title": "T",
                "artist": "A",
                "version": "V",
                "star_rating": 5.0,
                "drain_time": 120,
                "max_combo": 500,
            }
            for index in (1, 2, 3, 4)
        },
        attributes={},
        source="api",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")
    breakdown = {item["mod"]: item["count"] for item in result["mods_breakdown"]}

    assert breakdown == {"AL": 2, "DA": 2, "HD": 1, "DT(NC)": 1, "HR": 1}
    # NM contributes no mods.
    assert "NM" not in breakdown
    assert sum(breakdown.values()) == 7


def test_mods_breakdown_merges_nc_into_dt():
    from app.analysis.pipeline import analyze
    from app.ingest import Bundle

    def score(index, mods):
        return {
            "id": index,
            "beatmap_id": index,
            "mods": mods,
            "pp": 100.0 - index,
            "accuracy": 97.0,
            "max_combo": 300,
            "n300": 300,
            "n100": 0,
            "n50": 0,
            "nmiss": 0,
            "rank": "S",
            "ended_at": "2026-01-01",
            "is_lazer": False,
        }

    bundle = Bundle(
        user={
            "id": 1,
            "username": "tester",
            "pp": None,
            "play_count": 3,
            "accuracy": 97.0,
            "rank_history": [],
        },
        scores=[
            score(1, [{"acronym": "DT"}]),
            score(2, [{"acronym": "NC"}]),
            score(3, [{"acronym": "HD"}, {"acronym": "NC"}]),
        ],
        beatmaps={
            index: {
                "id": index,
                "beatmapset_id": index,
                "title": "T",
                "artist": "A",
                "version": "V",
                "star_rating": 5.0,
                "drain_time": 120,
                "max_combo": 300,
            }
            for index in (1, 2, 3)
        },
        attributes={},
        source="api",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")
    breakdown = {item["mod"]: item["count"] for item in result["mods_breakdown"]}

    assert breakdown["DT(NC)"] == 3
    assert "NC" not in breakdown


def test_top_plays_and_analytics_use_top_200():
    from app.ingest import Bundle

    def score(index: int) -> dict:
        return {
            "id": index, "beatmap_id": index, "mods": [{"acronym": "HD"}],
            "pp": 100.0 - index * 0.1, "accuracy": 99.0, "max_combo": 900,
            "n300": 900, "n100": 0, "n50": 0, "nmiss": 0, "rank": "S",
            "ended_at": "2026-01-01", "is_lazer": False,
        }

    def beatmap(index: int) -> dict:
        return {
            "id": index, "beatmapset_id": index, "title": f"Map {index}",
            "artist": "A", "version": "V", "star_rating": 6.0, "bpm": 180.0,
            "ar": 9.0, "od": 9.0, "cs": 4.0, "hp": 5.0, "drain_time": 120,
            "total_length": 130, "max_combo": 1000, "count_circles": 900,
            "count_sliders": 100, "count_spinners": 0,
        }

    attrs = {
        "star_rating": 6.2, "aim": 3.0, "speed": 3.0, "reading": 1.0,
        "flashlight": None, "slider_factor": 0.97, "speed_note_count": 500.0,
        "max_combo": 1000, "ar": 9.0, "od": 9.0,
    }
    count = 205
    bundle = Bundle(
        user={
            "id": 1, "username": "tester", "pp": None, "global_rank": None,
            "country_rank": None, "accuracy": 99.0, "play_count": 1000,
            "play_time": 1000, "level": 10.0, "rank_history": [],
            "country_code": "CN", "avatar_url": None,
        },
        scores=[score(i) for i in range(1, count + 1)],
        beatmaps={i: beatmap(i) for i in range(1, count + 1)},
        attributes={(i, "HD"): attrs for i in range(1, count + 1)},
        source="test",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")

    assert len(result["top_plays"]) == 200
    assert result["top_plays"][0]["position"] == 1
    assert result["top_plays"][-1]["position"] == 200
    # All Top analytics now use 200 rows; legacy top100 keys stay available.
    assert result["tag_total"] == 200
    assert len(result["distributions"]["sr_top100"]) == 100
    assert len(result["distributions"]["sr_top200"]) == 200
    assert len(result["distributions"]["pp_top200"]) == 200


def test_top_plays_carry_platform_and_support_stable_negative_ids():
    from app.ingest import Bundle

    def score(score_id: int, beatmap_id: int, pp: float, platform: str) -> dict:
        return {
            "id": score_id, "beatmap_id": beatmap_id, "mods": [], "pp": pp,
            "accuracy": 99.0, "max_combo": 900, "n300": 900, "n100": 0,
            "n50": 0, "nmiss": 0, "rank": "S", "ended_at": "2026-01-01",
            "is_lazer": platform == "lazer", "platform": platform,
        }

    def beatmap(index: int) -> dict:
        return {
            "id": index, "beatmapset_id": index, "title": f"Map {index}",
            "artist": "A", "version": "V", "star_rating": 6.0, "bpm": 180.0,
            "ar": 9.0, "od": 9.0, "cs": 4.0, "hp": 5.0, "drain_time": 120,
            "total_length": 130, "max_combo": 1000, "count_circles": 900,
            "count_sliders": 100, "count_spinners": 0,
        }

    attrs = {
        "star_rating": 6.2, "aim": 3.0, "speed": 3.0, "reading": 1.0,
        "flashlight": None, "slider_factor": 0.97, "speed_note_count": 500.0,
        "max_combo": 1000, "ar": 9.0, "od": 9.0,
    }
    bundle = Bundle(
        user={
            "id": 1, "username": "tester", "pp": None, "global_rank": None,
            "country_rank": None, "accuracy": 99.0, "play_count": 2,
            "play_time": 1000, "level": 10.0, "rank_history": [],
            "country_code": "CN", "avatar_url": None,
        },
        scores=[score(1, 1, 150.0, "stable"), score(2, 2, 120.0, "lazer")],
        beatmaps={1: beatmap(1), 2: beatmap(2)},
        attributes={(1, "NM"): attrs, (2, "NM"): attrs},
        source="local-lazer",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")
    platforms = [row["platform"] for row in result["top_plays"]]
    assert platforms == ["stable", "lazer"]


def test_local_accuracy_uses_official_weighted_mean():
    """Local 准确率 = 0.95^i weighted mean over de-duped best scores (same as official)."""
    from app.ingest import Bundle

    def score(score_id: int, beatmap_id: int, pp: float, acc: float) -> dict:
        return {
            "id": score_id, "beatmap_id": beatmap_id, "mods": [], "pp": pp,
            "accuracy": acc, "max_combo": 900, "n300": 900, "n100": 0,
            "n50": 0, "nmiss": 0, "rank": "S", "ended_at": "2026-01-01",
            "is_lazer": True, "platform": "lazer",
        }

    def beatmap(index: int) -> dict:
        return {
            "id": index, "beatmapset_id": index, "title": f"Map {index}",
            "artist": "A", "version": "V", "star_rating": 6.0, "bpm": 180.0,
            "ar": 9.0, "od": 9.0, "cs": 4.0, "hp": 5.0, "drain_time": 120,
            "total_length": 130, "max_combo": 1000, "count_circles": 900,
            "count_sliders": 100, "count_spinners": 0,
        }

    attrs = {
        "star_rating": 6.2, "aim": 3.0, "speed": 3.0, "reading": 1.0,
        "flashlight": None, "slider_factor": 0.97, "speed_note_count": 500.0,
        "max_combo": 1000, "ar": 9.0, "od": 9.0,
    }
    bundle = Bundle(
        user={
            "id": 1, "username": "tester", "pp": None, "global_rank": None,
            "country_rank": None, "accuracy": 0.0, "play_count": 2,
            "play_time": 1000, "level": 10.0, "rank_history": [],
            "country_code": "CN", "avatar_url": None,
        },
        scores=[score(1, 1, 120.0, 100.0), score(2, 2, 100.0, 50.0)],
        beatmaps={1: beatmap(1), 2: beatmap(2)},
        attributes={(1, "NM"): attrs, (2, "NM"): attrs},
        source="local-lazer",
    )
    result = analyze(bundle, engine_version="test", algorithm_epoch="2026-07")
    expected = (100.0 + 50.0 * 0.95) / (1 + 0.95)
    assert result["career"]["accuracy"] == pytest.approx(expected, abs=0.01)
    assert result["career"]["accuracy_scope"] == "official-weighted"
    assert result["user"]["accuracy"] == pytest.approx(expected, abs=0.01)

def test_tag_statistics_counts_untagged_maps_in_denominator():
    from app.analysis.pipeline import tag_statistics

    total, tagged, frequencies = tag_statistics(
        [
            {"beatmap_id": 1, "related_tags": ["tag1"]},
            {"beatmap_id": 2, "related_tags": ["tag1", "tag2", "tag1"]},
            {"beatmap_id": 3, "related_tags": []},
        ]
    )
    assert total == 3
    assert tagged == 2
    lookup = {item["tag"]: item for item in frequencies}
    assert lookup["tag1"]["count"] == 2
    assert lookup["tag1"]["share"] == round(2 / 3, 3)
    assert lookup["tag2"]["count"] == 1
    assert lookup["tag2"]["share"] == round(1 / 3, 3)


def test_mod_statistics_ignore_classic_mod():
    from app.analysis.mod_filter import split_mods, without_classic
    from app.analysis.pipeline import mod_combination_name

    assert mod_combination_name({"mod_list": ["HD", "CL"]}) == "HD"
    assert mod_combination_name({"mod_list": ["CL"]}) == "NM"
    assert mod_combination_name({"mod_list": ["HD", "DT", "CL"]}) == "HDDT"
    assert without_classic(["HD", "CL", "NC", "NM"]) == ["HD", "NC"]
    assert split_mods("HDCL") == ["HD", "CL"]

def test_services_refresh_tag_fields_from_current_cache(monkeypatch):
    from app import services
    from app.osu import related_tags

    cache = {"10": ["tag1", "tag2"], "11": ["tag1"]}
    monkeypatch.setattr(related_tags, "load_cache", lambda: cache)
    payload = {
        "top_plays": [
            {"beatmap_id": 1, "beatmapset_id": 10},
            {"beatmap_id": 2, "beatmapset_id": 11},
            {"beatmap_id": 3, "beatmapset_id": 12},
        ],
        "meta": {"demo": False},
    }
    services._refresh_tag_fields(payload)
    lookup = {item["tag"]: item for item in payload["tag_frequencies"]}
    assert payload["tag_base"] == 3
    assert payload["tag_sample"] == 2
    assert lookup["tag1"]["share"] == round(2 / 3, 3)
    assert lookup["tag2"]["share"] == round(1 / 3, 3)

