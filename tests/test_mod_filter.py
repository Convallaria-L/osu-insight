from __future__ import annotations

import pytest

from app.analysis.mod_filter import (
    available_mods,
    available_platforms,
    bucket_mods,
    compute,
    normalise_filter,
    split_mods,
)


def play(
    score_id: int,
    pp: float,
    mods: str,
    beatmap_id: int = 0,
    *,
    platform: str = "lazer",
    ended_at: str = "2026-01-01T00:00:00Z",
) -> dict:
    return {
        "score_id": score_id,
        "beatmap_id": beatmap_id or score_id,
        "pp": pp,
        "mods": mods,
        "platform": platform,
        "acc": 98.0,
        "combo": 100,
        "max_combo": 100,
        "miss": 0,
        "ended_at": ended_at,
        "title": "T",
        "artist": "A",
        "version": "V",
        "sr": 6.0,
    }


def ids(result: dict) -> list[int]:
    return [row["score_id"] for row in result["top_plays"]]


def test_split_mods_parses_concatenated_display_strings():
    assert split_mods("HDDTALDA") == ["HD", "DT", "AL", "DA"]
    assert split_mods("HRCL") == ["HR", "CL"]
    assert split_mods("NM") == []
    assert split_mods("") == []


def test_bucket_mods_merges_nc_into_dt_but_keeps_cl():
    assert bucket_mods(["NC", "HD"]) == {"DT", "HD"}
    assert bucket_mods(["DT"]) == {"DT"}
    assert bucket_mods(["HR", "CL"]) == {"HR", "CL"}


def test_normalise_filter_accepts_dt_bucket_label():
    assert normalise_filter(["DT(NC)", "HR"]) == {"DT", "HR"}
    assert normalise_filter(["CL"]) == {"CL"}


def test_no_conditions_keeps_every_score_including_nm():
    plays = [play(1, 100.0, "HR"), play(2, 80.0, "NM"), play(3, 60.0, "DT")]
    result = compute(plays)
    assert result["top_plays"][0]["rank"] == "S"
    assert result["counts"]["matched"] == 3
    assert result["include"] == [] and result["exclude"] == []
    assert result["platform"] == "all"


def test_include_requires_every_selected_mod():
    plays = [
        play(1, 100.0, "HR", 1),
        play(2, 120.0, "HDHR", 2),
        play(3, 90.0, "HD", 3),
        play(4, 200.0, "NM", 4),
    ]
    result = compute(plays, ["HD"], [])
    assert ids(result) == [2, 3]


def test_include_and_exclude_are_combined():
    """The user's example: ✓HR + ✗DT -> HRHD / HRFL allowed, HRNC / HD / NM excluded."""
    plays = [
        play(1, 100.0, "HR", 1),
        play(2, 110.0, "HRHD", 2),
        play(3, 120.0, "HRFL", 3),
        play(4, 130.0, "HRNC", 4),
        play(5, 140.0, "HD", 5),
        play(6, 150.0, "NM", 6),
    ]
    result = compute(plays, ["HR"], ["DT(NC)"])
    assert result["include"] == ["HR"]
    assert result["exclude"] == ["DT(NC)"]
    assert ids(result) == [3, 2, 1]  # HRFL, HRHD, HR sorted by pp


def test_exclude_only_drops_matching_mods():
    plays = [play(1, 100.0, "HR"), play(2, 90.0, "DT"), play(3, 80.0, "NC"), play(4, 70.0, "NM")]
    result = compute(plays, [], ["DT(NC)"])
    assert ids(result) == [1, 4]


def test_cl_is_a_regular_mod_option():
    plays = [
        play(1, 100.0, "HRCL", 1),
        play(2, 90.0, "HR", 2),
        play(3, 80.0, "CL", 3),
        play(4, 70.0, "NM", 4),
    ]
    # CL is not implicitly removed: requiring HR also accepts HRCL when CL is blank.
    assert ids(compute(plays, ["HR"], [])) == [1, 2]
    # Excluding CL drops HRCL and CL-only scores.
    assert ids(compute(plays, [], ["CL"])) == [2, 4]
    # Requiring CL keeps only scores that contain CL.
    assert ids(compute(plays, ["CL"], [])) == [1, 3]
    # Requiring HR and excluding CL leaves only HR without CL.
    assert ids(compute(plays, ["HR"], ["CL"])) == [2]


def test_include_dt_bucket_matches_dt_and_nc():
    plays = [play(1, 100.0, "NC"), play(2, 90.0, "DT"), play(3, 80.0, "HD")]
    result = compute(plays, ["DT(NC)"], [])
    assert ids(result) == [1, 2]


def test_platform_filter():
    plays = [
        play(1, 100.0, "HR", 1, platform="stable"),
        play(2, 90.0, "HR", 2, platform="lazer"),
        play(3, 80.0, "HD", 3, platform="stable"),
    ]
    assert ids(compute(plays, [], [], platform="stable")) == [1, 3]
    assert ids(compute(plays, [], [], platform="lazer")) == [2]
    assert ids(compute(plays, [], [], platform="all")) == [1, 2, 3]
    stable = compute(plays, ["HR"], [], platform="stable")
    assert ids(stable) == [1]
    assert stable["platform"] == "stable"


def test_platform_falls_back_to_is_lazer_flag():
    plays = [
        {"score_id": 1, "beatmap_id": 1, "pp": 100.0, "mods": "HR", "is_lazer": True},
        {"score_id": 2, "beatmap_id": 2, "pp": 90.0, "mods": "HR", "is_lazer": False},
    ]
    assert ids(compute(plays, [], [], platform="lazer")) == [1]
    assert ids(compute(plays, [], [], platform="stable")) == [2]


def test_weighted_sum_and_dedupe():
    plays = [
        play(1, 100.0, "HR", 1),
        play(2, 80.0, "HR", 1),  # same map, lower pp -> dropped
        play(3, 60.0, "HR", 2),
    ]
    result = compute(plays, ["HR"], [])
    assert result["counts"]["unique_maps"] == 2
    assert result["pp"]["weighted"] == pytest.approx(100.0 + 60.0 * 0.95, abs=0.01)


def test_bonus_uses_matched_map_count_and_caps_at_1000():
    plays = [play(index, 2000.0 - index, "HR") for index in range(1, 1201)]
    result = compute(plays, ["HR"], [])
    expected = 416.6667 * (1 - 0.995**1000)
    assert result["counts"]["unique_maps"] == 1200
    assert result["pp"]["bonus"] == pytest.approx(expected, abs=0.01)
    assert result["counts"]["used"] == 1000
    assert result["counts"]["displayed"] == 200


def test_unfiltered_api_result_uses_official_total():
    """No mod conditions + platform=all -> derive bonus from the official pp."""
    plays = [play(1, 100.0, "HR", 1), play(2, 50.0, "NM", 2)]
    weighted = 100.0 + 50.0 * 0.95
    result = compute(plays, [], [], official_pp=weighted + 300.0)
    assert result["pp"]["bonus_source"] == "derived"
    assert result["pp"]["total"] == pytest.approx(weighted + 300.0, abs=0.01)
    # A filtered result keeps the formula-based bonus.
    filtered = compute(plays, ["HR"], [], official_pp=weighted + 300.0)
    assert filtered["pp"]["bonus_source"] == "estimated"
    assert filtered["pp"]["bonus"] == pytest.approx(416.6667 * (1 - 0.995**1), abs=0.01)


def test_available_mods_lists_cl_and_dt_bucket():
    items = available_mods(
        [
            play(1, 100.0, "HDDT"),
            play(2, 90.0, "HD"),
            play(3, 80.0, "NC"),
            play(4, 70.0, "HRCL"),
            play(5, 60.0, "NM"),
        ]
    )
    by_id = {item["id"]: item["count"] for item in items}
    assert by_id == {"HD": 2, "DT(NC)": 2, "HR": 1, "CL": 1}
    assert "NM" not in by_id
    assert available_platforms([play(1, 100.0, "HR", platform="stable"), play(2, 50.0, "NM")]) == {
        "lazer": 1,
        "stable": 1,
    }


def test_no_matching_scores_returns_empty_result():
    result = compute([play(1, 100.0, "HR")], ["FL"], [])
    assert result["counts"]["matched"] == 0
    assert result["pp"]["weighted"] == 0.0
    assert result["pp"]["total"] == 0.0
    assert result["top_plays"] == []
