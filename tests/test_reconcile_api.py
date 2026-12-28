from __future__ import annotations

from scripts.reconcile_api import is_legacy, score_stats


def test_count_statistics_are_mapped():
    stats = score_stats(
        {
            "statistics": {
                "count_300": 100,
                "count_100": 2,
                "count_50": 1,
                "count_miss": 3,
            }
        }
    )
    assert stats == {"great": 100, "ok": 2, "meh": 1, "miss": 3}


def test_full_lazer_statistics_are_preserved():
    stats = score_stats(
        {
            "statistics": {
                "great": 10,
                "ok": 0,
                "meh": 0,
                "miss": 0,
                "ignore_hit": 3,
                "large_tick_hit": 5,
                "slider_tail_hit": 7,
            }
        }
    )
    assert stats["great"] == 10
    assert stats["ignore_hit"] == 3
    assert stats["large_tick_hit"] == 5
    assert stats["slider_tail_hit"] == 7


def test_legacy_score_detection():
    assert is_legacy({"legacy_score_id": 123}) is True
    assert is_legacy({"legacy_total_score": 999999}) is True
    assert is_legacy({"legacy_score_id": None, "legacy_total_score": 0}) is False
