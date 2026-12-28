from __future__ import annotations

import json

from scripts.import_lazer import eligibility


def score(mods: list[dict] | None = None, *, status: str = "Ranked", online_id: int = 100) -> dict:
    return {
        "beatmap_status": status,
        "online_id": online_id,
        "mods_json": json.dumps(mods or []),
    }


def test_ranked_standard_score_is_eligible():
    eligible, reason = eligibility(score([{"acronym": "HR"}]))
    assert eligible is True
    assert reason == ""


def test_da_is_not_eligible():
    eligible, reason = eligibility(score([{"acronym": "DA"}]))
    assert eligible is False
    assert "DA" in reason


def test_custom_rate_is_not_eligible():
    eligible, reason = eligibility(
        score([{"acronym": "DT", "settings": {"speed_change": 1.1}}])
    )
    assert eligible is False
    assert "custom rate" in reason


def test_default_rate_is_eligible():
    eligible, _ = eligibility(
        score([{"acronym": "DT", "settings": {"speed_change": 1.5}}])
    )
    assert eligible is True


def test_unranked_map_is_not_eligible():
    eligible, reason = eligibility(score([], status="Loved"))
    assert eligible is False
    assert "Loved" in reason


def test_no_online_score_is_not_eligible():
    eligible, reason = eligibility(score([], online_id=-1))
    assert eligible is False
    assert "online" in reason


def test_alternate_is_eligible():
    eligible, reason = eligibility(score([{"acronym": "AL"}]))
    assert eligible is True
    assert reason == ""


def test_replay_mods_are_not_eligible():
    for acronym in ("RX", "BR", "WU"):
        eligible, reason = eligibility(score([{"acronym": acronym}]))
        assert eligible is False
        assert acronym in reason


def test_build_bundle_keeps_per_score_pp_components():
    """Attempts on the same map+mods must keep their own pp_accuracy/pp_fc.

    The bundle attributes map is keyed by (beatmap_id, mods_sig); score-dependent
    bridge outputs used to leak between attempts (e.g. an IF FC value from a
    different attempt), which made the Top 200 columns disagree with their rows.
    """
    from scripts.import_lazer import build_bundle

    def record(score_id, pp, fc, acc_pp, miss):
        return {
            "id": score_id,
            "beatmap_id": 123,
            "mods": [{"acronym": "HR"}],
            "mods_sig": "HR",
            "pp": pp,
            "accuracy": 95.0,
            "max_combo": 100,
            "n300": 100 - miss,
            "n100": 0,
            "n50": 0,
            "nmiss": miss,
            "rank": "S",
            "total_score": 1000,
            "ended_at": "2026-01-01",
            "pp_eligible": True,
            "exclude_reason": "",
            "platform": "lazer",
            "is_lazer": True,
            "beatmap": {"id": 123, "title": "t", "artist": "a", "version": "v"},
            "attributes": {
                "pp_aim": 50.0,
                "pp_speed": 10.0,
                "pp_reading": 5.0,
                "pp_accuracy": acc_pp,
                "pp_fc": fc,
            },
        }

    bundle = build_bundle(
        {"id": 1, "username": "tester"},
        [record(1, 80.0, 120.0, 2.0, 4), record(2, 70.0, 90.0, 8.0, 0)],
        warnings=[],
    )
    by_id = {score["id"]: score for score in bundle.scores}
    assert by_id[1]["pp_fc"] == 120.0
    assert by_id[2]["pp_fc"] == 90.0
    assert by_id[1]["pp_accuracy"] == 2.0
    assert by_id[2]["pp_accuracy"] == 8.0
    # the shared attribute map still covers difficulty data (last attempt)
    assert bundle.attributes[(123, "HR")]["pp_fc"] == 90.0
