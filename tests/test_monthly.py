from __future__ import annotations

import pytest

from app.analysis.mod_filter import bonus_pp
from app.analysis.monthly import monthly_top_pp, weighted_top_pp


def row(pp: float, ended_at: str, beatmap_id: int) -> dict:
    return {"pp": pp, "ended_at": ended_at, "beatmap_id": beatmap_id}


def test_weighted_top_pp_uses_095_decay():
    assert weighted_top_pp([100.0]) == pytest.approx(100.0)
    assert weighted_top_pp([100.0, 100.0]) == pytest.approx(100.0 + 95.0)


def test_monthly_series_is_cumulative_and_includes_bonus():
    rows = [
        row(100.0, "2026-01-15T00:00:00+00:00", 1),
        row(50.0, "2026-02-10T00:00:00+00:00", 2),
        row(80.0, "2026-03-05T00:00:00+00:00", 3),
    ]
    series = monthly_top_pp(rows)

    assert [item["month"] for item in series] == ["2026-01", "2026-02", "2026-03"]
    weighted = [
        100.0,
        100.0 + 50.0 * 0.95,
        100.0 + 80.0 * 0.95 + 50.0 * 0.9025,
    ]
    for item, expected_weighted, maps in zip(series, weighted, (1, 2, 3)):
        assert item["weighted_pp"] == pytest.approx(expected_weighted, abs=0.01)
        assert item["bonus_pp"] == pytest.approx(bonus_pp(maps), abs=0.01)
        assert item["pp"] == pytest.approx(expected_weighted + bonus_pp(maps), abs=0.02)
        assert item["pp"] > item["weighted_pp"]  # bonus is included
    assert [item["scores"] for item in series] == [1, 2, 3]


def test_monthly_keeps_best_score_per_beatmap():
    rows = [
        row(40.0, "2026-01-01T00:00:00+00:00", 7),
        row(90.0, "2026-01-20T00:00:00+00:00", 7),
    ]
    series = monthly_top_pp(rows)
    assert series[-1]["weighted_pp"] == pytest.approx(90.0)
    assert series[-1]["pp"] == pytest.approx(90.0 + bonus_pp(1), abs=0.01)
    assert series[-1]["scores"] == 1
    assert series[-1]["bonus_pp"] == pytest.approx(bonus_pp(1), abs=0.01)


def test_monthly_fills_gap_months():
    rows = [
        row(10.0, "2026-01-01T00:00:00+00:00", 1),
        row(20.0, "2026-04-01T00:00:00+00:00", 2),
    ]
    series = monthly_top_pp(rows)
    assert [item["month"] for item in series] == [
        "2026-01",
        "2026-02",
        "2026-03",
        "2026-04",
    ]
    assert series[1]["pp"] == pytest.approx(10.0 + bonus_pp(1), abs=0.01)
    assert series[3]["pp"] == pytest.approx(
        20.0 + 10.0 * 0.95 + bonus_pp(2), abs=0.02
    )


def test_monthly_accepts_z_suffix_and_skips_bad_dates():
    rows = [
        row(10.0, "2026-01-01T00:00:00Z", 1),
        {"pp": 20.0, "ended_at": "not-a-date", "beatmap_id": 2},
        {"pp": None, "ended_at": "2026-01-03T00:00:00Z", "beatmap_id": 3},
    ]
    series = monthly_top_pp(rows)
    assert len(series) == 1
    assert series[0]["pp"] == pytest.approx(10.0 + bonus_pp(1), abs=0.01)


def test_monthly_limits_to_top_200():
    rows = [row(100.0 - index * 0.1, "2026-01-01T00:00:00Z", index) for index in range(260)]
    series = monthly_top_pp(rows)
    expected = weighted_top_pp([item["pp"] for item in rows], 200)
    assert series[0]["weighted_pp"] == pytest.approx(expected, abs=0.05)
    # bonus N is the de-duplicated map count (up to 1000), not the Top200 limit
    assert series[0]["bonus_pp"] == pytest.approx(bonus_pp(260), abs=0.01)
    assert series[0]["pp"] == pytest.approx(expected + bonus_pp(260), abs=0.06)
