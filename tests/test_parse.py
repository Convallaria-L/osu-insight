from __future__ import annotations

import pytest

from app.osu.parse import parse_score


def test_parse_lazer_statistics_uses_great_ok_meh_miss():
    parsed = parse_score(
        {
            "id": 1,
            "type": "solo_score",
            "beatmap": {"id": 2, "mode": "osu"},
            "statistics": {"great": 221, "ok": 9, "meh": 1, "miss": 7},
            "accuracy": 0.876145,
            "max_combo": 217,
        }
    )
    assert parsed["is_lazer"] is True
    assert parsed["n300"] == 221
    assert parsed["n100"] == 9
    assert parsed["n50"] == 1
    assert parsed["nmiss"] == 7
    assert parsed["max_combo"] == 217
    assert parsed["accuracy"] == pytest.approx(87.6145)


def test_parse_api_accuracy_is_normalized_to_percent():
    parsed = parse_score(
        {
            "id": 5,
            "type": "solo_score",
            "beatmap": {"id": 6, "mode": "osu"},
            "statistics": {"great": 1, "ok": 0, "meh": 0, "miss": 0},
            "accuracy": 0.9876,
        }
    )
    assert parsed["accuracy"] == pytest.approx(98.76)


def test_parse_legacy_statistics_uses_count_fields():
    parsed = parse_score(
        {
            "id": 3,
            "type": "score",
            "beatmap": {"id": 4, "mode": "osu"},
            "statistics": {
                "count_300": 466,
                "count_100": 18,
                "count_50": 0,
                "count_miss": 1,
            },
            "accuracy": 0.9979,
            "max_combo": 907,
        }
    )
    assert parsed["is_lazer"] is False
    assert parsed["n300"] == 466
    assert parsed["n100"] == 18
    assert parsed["n50"] == 0
    assert parsed["nmiss"] == 1


def test_platform_detected_from_legacy_score_id_not_type():
    """Every API v2 score is type=solo_score; legacy_score_id tells the origin."""
    legacy = parse_score(
        {
            "id": 10,
            "type": "solo_score",
            "legacy_score_id": 4973600436,
            "beatmap": {"id": 1, "mode": "osu"},
            "mods": [{"acronym": "DT"}, {"acronym": "HD"}, {"acronym": "CL"}],
        }
    )
    assert legacy["is_lazer"] is False
    assert legacy["platform"] == "stable"

    lazer = parse_score(
        {
            "id": 11,
            "type": "solo_score",
            "legacy_score_id": None,
            "beatmap": {"id": 1, "mode": "osu"},
            "mods": [{"acronym": "NC"}, {"acronym": "HD"}, {"acronym": "AL"}],
        }
    )
    assert lazer["is_lazer"] is True
    assert lazer["platform"] == "lazer"

    # Lazer play with the Classic mod: legacy_score_id is null -> still lazer.
    lazer_classic = parse_score(
        {
            "id": 12,
            "type": "solo_score",
            "legacy_score_id": None,
            "beatmap": {"id": 1, "mode": "osu"},
            "mods": [{"acronym": "HD"}, {"acronym": "CL"}],
        }
    )
    assert lazer_classic["platform"] == "lazer"


def test_platform_falls_back_to_cl_when_legacy_id_absent():
    old_payload = parse_score(
        {
            "id": 13,
            "type": "solo_score",
            "beatmap": {"id": 1, "mode": "osu"},
            "mods": [{"acronym": "HR"}, {"acronym": "CL"}],
        }
    )
    assert old_payload["platform"] == "stable"
