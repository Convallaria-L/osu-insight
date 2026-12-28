from __future__ import annotations

import pytest

from app.analysis.skills3 import compute_skills3


def row(
    score_id: int,
    pp: float,
    aim: float,
    speed: float,
    reading: float,
    *,
    accuracy_pp: float | None = None,
) -> dict:
    return {
        "score_id": score_id,
        "pp": pp,
        "pp_aim": aim,
        "pp_speed": speed,
        "pp_reading": reading,
        "pp_accuracy": accuracy_pp,
    }


def test_skills3_uses_pp_component_shares():
    result = compute_skills3([row(1, 100.0, 60.0, 30.0, 10.0)])
    assert result is not None
    assert result["pp"] == {"aim": 60.0, "speed": 30.0, "reading": 10.0}
    assert result["total_pp"] == pytest.approx(100.0)
    assert result["shares"] == pytest.approx(
        {"aim": 0.6, "speed": 0.3, "reading": 0.1}, abs=0.001
    )
    assert result["dominant"] == "aim"
    assert result["sample"] == 1


def test_skills3_requires_all_three_components():
    assert compute_skills3([row(1, 100.0, 60.0, 30.0, 10.0), {
        "score_id": 2,
        "pp": 50.0,
        "pp_aim": 20.0,
    }]) is not None
    assert compute_skills3([{"score_id": 3, "pp": 50.0, "pp_aim": 20.0}]) is None


def test_skills3_uses_only_top_200():
    rows = [row(i, 300.0 - i, 1.0, 1.0, 1.0) for i in range(250)]
    result = compute_skills3(rows)
    assert result is not None
    assert result["sample"] == 200


def test_skills3_weights_by_rank():
    result = compute_skills3([
        row(1, 100.0, 100.0, 0.0, 0.0),
        row(2, 50.0, 0.0, 100.0, 0.0),
    ])
    assert result is not None
    assert result["pp"]["aim"] == pytest.approx(100.0)
    assert result["pp"]["speed"] == pytest.approx(95.0)
    assert result["shares"]["aim"] == pytest.approx(100 / 195, abs=0.001)
    assert result["shares"]["speed"] == pytest.approx(95 / 195, abs=0.001)
    assert result["weighting"] == "0.95^i"


def test_skills3_keeps_accuracy_pp_separate():
    # Total 108 = aim 60 + speed 30 + reading 10 + accuracy 8.
    result = compute_skills3([row(1, 108.0, 60.0, 30.0, 10.0, accuracy_pp=8.0)])
    assert result is not None
    assert result["pp"] == {"aim": 60.0, "speed": 30.0, "reading": 10.0}
    assert result["total_pp"] == pytest.approx(100.0)  # pure axes only
    assert result["accuracy_pp"] == pytest.approx(8.0)
    assert result["accuracy_source"] == "official"
    assert result["weighted_total_pp"] == pytest.approx(108.0)
    assert result["bonus_pp"] is None
    assert "normalized" not in result


def test_skills3_derives_accuracy_when_missing():
    result = compute_skills3([row(1, 108.0, 60.0, 30.0, 10.0, accuracy_pp=None)])
    assert result is not None
    assert result["accuracy_pp"] == pytest.approx(8.0)
    assert result["accuracy_source"] == "derived"
    assert result["total_pp"] == pytest.approx(100.0)
