from __future__ import annotations

import struct
from datetime import datetime, timezone

import pytest

from app.osu.stable_db import (
    clean_mods_mask,
    mods_acronyms,
    rank_letter,
    read_scores_db,
    score_accuracy,
)
from scripts.import_lazer import stable_eligibility


def _string(text: str | None) -> bytes:
    if text is None:
        return b"\x00"
    raw = text.encode("utf-8")
    out = bytearray(b"\x0b")
    size = len(raw)
    while True:
        byte = size & 0x7F
        size >>= 7
        if size:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out) + raw


def _ticks(when: datetime) -> int:
    epoch = when - datetime(1, 1, 1, tzinfo=timezone.utc)
    return int(epoch.total_seconds() * 10_000_000)


def _score(
    md5: str,
    *,
    username: str = "Uzsoft",
    mods: int = 0,
    n300: int = 800,
    n100: int = 10,
    n50: int = 0,
    miss: int = 0,
    score: int = 1_000_000,
    combo: int = 900,
    when: datetime | None = None,
    online_id: int = 42,
    target: float | None = None,
) -> bytes:
    out = bytearray()
    out += b"\x00"  # mode 0 = osu!
    out += struct.pack("<i", 20260711)
    out += _string(md5) + _string(username) + _string("")
    out += struct.pack("<HHHHHH", n300, n100, n50, 0, 0, miss)
    out += struct.pack("<i", score) + struct.pack("<H", combo) + b"\x01"
    out += struct.pack("<i", mods)
    out += b"\x00"  # unused string
    out += struct.pack("<q", _ticks(when or datetime(2026, 12, 26, 8, 0, tzinfo=timezone.utc)))
    out += struct.pack("<i", 0) + struct.pack("<q", online_id)
    if target is not None:
        out += struct.pack("<d", target)
    return bytes(out)


def _scores_db(entries: dict[str, list[bytes]]) -> bytes:
    out = bytearray(struct.pack("<ii", 20260711, len(entries)))
    for md5, rows in entries.items():
        out += _string(md5) + struct.pack("<i", len(rows))
        out += b"".join(rows)
    return bytes(out)


def test_read_scores_db_parses_entries(tmp_path):
    md5_a = "a" * 32
    md5_b = "b" * 32
    path = tmp_path / "scores.db"
    path.write_bytes(
        _scores_db(
            {
                md5_a: [_score(md5_a, mods=8 | 16, n300=900, n100=5, miss=1, online_id=9001)],
                md5_b: [
                    _score(md5_b, mods=64 | 512, n300=700, online_id=9002),
                    _score(md5_b, username="someone_else", online_id=9003),
                ],
            }
        )
    )
    scores = read_scores_db(path)
    assert len(scores) == 3
    first = scores[0]
    assert first["map_hash"] == md5_a
    assert first["username"] == "Uzsoft"
    assert first["mods"] == 24
    assert first["count300"] == 900
    assert first["countmiss"] == 1
    assert first["online_id"] == 9001
    assert first["timestamp"].year == 2026
    assert scores[1]["online_id"] == 9002
    assert scores[2]["username"] == "someone_else"


def test_nc_and_pf_bits_are_cleaned_for_display():
    assert clean_mods_mask(64 | 512) == 512          # DT+NC -> NC only
    assert clean_mods_mask(32 | 16384) == 16384      # SD+PF -> PF only
    assert clean_mods_mask(8 | 16) == 24             # HDHR untouched
    assert mods_acronyms(64 | 512) == ["NC"]
    assert mods_acronyms(8 | 16) == ["HD", "HR"]


def test_stable_accuracy_and_rank():
    assert score_accuracy(900, 0, 0, 0) == pytest.approx(100.0)
    assert score_accuracy(800, 20, 0, 0) == pytest.approx(
        (800 * 300 + 20 * 100) / (820 * 300) * 100
    )
    assert rank_letter(100.0, 0, True) == "SS"
    assert rank_letter(96.0, 0, False) == "S"
    assert rank_letter(91.0, 2, False) == "A"
    assert rank_letter(85.0, 0, False) == "B"


def test_stable_eligibility():
    assert stable_eligibility("Ranked", 100, ["HD", "HR"]) == (True, "")
    assert stable_eligibility("Approved", 100, ["NC"]) == (True, "")
    # unsubmitted / loved maps never count
    assert stable_eligibility("Unsubmitted", 100, ["HR"])[0] is False
    assert stable_eligibility("Loved", 100, ["HR"])[0] is False
    # no online id (local-only / unsubmitted) never counts
    assert stable_eligibility("Ranked", 0, ["HR"]) == (False, "no online score")
    # relax / autoplay-style mods are not pp-eligible
    assert stable_eligibility("Ranked", 100, ["RX"])[0] is False
    assert stable_eligibility("Ranked", 100, ["AP"])[0] is False
    # stable's NC/PF display acronyms are accepted
    assert stable_eligibility("Ranked", 100, ["NC"])[0] is True
    assert stable_eligibility("Ranked", 100, ["PF"])[0] is True
