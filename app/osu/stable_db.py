"""Read osu!stable local databases (``scores.db`` + ``osu!.db``).

Only the bits needed for the local "merge lazer + stable" analysis are parsed:
the per-beatmap score list from ``scores.db`` and the MD5 -> beatmap metadata
map from ``osu!.db``.  Formats follow the legacy database file structure:
all integers are little-endian, strings are ``0x00`` (absent) or ``0x0b`` +
ULEB128 length + UTF-8 bytes, and timestamps are .NET ticks (100 ns since
0001-01-01).
"""

from __future__ import annotations

import io
import os
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.config import settings

# beatmap ranked-status byte in osu!.db -> osu!web status name.
STATUS_NAMES = {
    0: "Unknown",
    1: "Unsubmitted",
    2: "Pending",
    3: "Unranked",
    4: "Ranked",
    5: "Approved",
    6: "Qualified",
    7: "Loved",
}

MOD_NC = 512
MOD_DT = 64
MOD_PF = 16384
MOD_SD = 32


def default_stable_dir() -> Path:
    directory = os.environ.get("OSU_STABLE_DIR") or settings.stable_directory
    if directory:
        return Path(directory)
    return Path(os.environ.get("LOCALAPPDATA", "")) / "osu!"


# --- binary primitives ------------------------------------------------------

def _byte(b: io.BytesIO) -> int:
    return b.read(1)[0]


def _short(b: io.BytesIO) -> int:
    return int.from_bytes(b.read(2), "little")


def _int(b: io.BytesIO) -> int:
    return int.from_bytes(b.read(4), "little")


def _long(b: io.BytesIO) -> int:
    return int.from_bytes(b.read(8), "little")


def _bool(b: io.BytesIO) -> bool:
    return bool(struct.unpack("?", b.read(1))[0])


def _single(b: io.BytesIO) -> float:
    return struct.unpack("<f", b.read(4))[0]


def _double(b: io.BytesIO) -> float:
    return struct.unpack("<d", b.read(8))[0]


def _leb128(b: io.BytesIO) -> int:
    result = 0
    shift = 0
    while True:
        byte = _byte(b)
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result
        shift += 7


def _string(b: io.BytesIO) -> str | None:
    present = b.read(1)
    if present == b"\x00":
        return None
    size = _leb128(b)
    return b.read(size).decode("utf-8", errors="replace")


def _ticks_to_datetime(ticks: int) -> datetime:
    # .NET ticks: 100 ns since 0001-01-01T00:00:00Z.
    return datetime(1, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ticks / 10.0)


# --- scores.db --------------------------------------------------------------

def read_scores_db(path: Path) -> list[dict[str, Any]]:
    """Return every score entry stored in a stable ``scores.db``."""
    data = path.read_bytes()
    b = io.BytesIO(data)
    version = _int(b)
    beatmap_count = _int(b)
    scores: list[dict[str, Any]] = []

    for _ in range(beatmap_count):
        _header_md5 = _string(b)
        score_count = _int(b)
        for _ in range(score_count):
            entry = {
                "mode": _byte(b),
                "version": _int(b),
                "map_hash": _string(b),
                "username": _string(b),
                "replay_hash": _string(b),
                "count300": _short(b),
                "count100": _short(b),
                "count50": _short(b),
                "countgeki": _short(b),
                "countkatu": _short(b),
                "countmiss": _short(b),
                "score": _int(b),
                "maxcombo": _short(b),
                "perfect": _bool(b),
                "mods": _int(b),
            }
            _string(b)  # unused string field (kept by the client)
            entry["timestamp"] = _ticks_to_datetime(_long(b))
            entry["replay_length"] = _int(b)
            entry["online_id"] = _long(b)
            mods = entry["mods"]
            if mods & 8388608:  # Target Practice stores an extra double
                entry["target_practice_acc"] = _double(b)
            entry["scores_db_version"] = version
            scores.append(entry)
    return scores


# --- osu!.db ----------------------------------------------------------------

def read_osu_db(path: Path) -> dict[str, dict[str, Any]]:
    """Parse ``osu!.db`` into ``{beatmap_md5: {beatmap_id, status, ...}}``."""
    b = io.BytesIO(path.read_bytes())
    version = _int(b)
    _folder_count = _int(b)
    _account_unlocked = _bool(b)
    _date_unlocked = _ticks_to_datetime(_long(b))
    _player_name = _string(b)
    beatmap_count = _int(b)
    maps: dict[str, dict[str, Any]] = {}

    for _ in range(beatmap_count):
        if version < 20191106:
            _file_size = _int(b)
        artist = _string(b)
        _artist_unicode = _string(b)
        title = _string(b)
        _title_unicode = _string(b)
        creator = _string(b)
        difficulty = _string(b)
        _audio_filename = _string(b)
        file_md5 = _string(b) or ""
        filename = _string(b) or ""
        status_code = _byte(b)
        count_normal = _short(b)
        count_slider = _short(b)
        count_spinner = _short(b)
        _last_mod_time = _ticks_to_datetime(_long(b))
        if version < 20140609:
            ar = float(_byte(b))
            cs = float(_byte(b))
            hp = float(_byte(b))
            od = float(_byte(b))
        else:
            ar = _single(b)
            cs = _single(b)
            hp = _single(b)
            od = _single(b)
        _slider_velocity = _double(b)
        if version >= 20140609:
            for _mode in range(4):
                pairs = _int(b)
                for _pair in range(pairs):
                    # Int-Float (20250107+, 0x08 + int + 0x0c + float) or
                    # Int-Double (older, 0x08 + int + 0x0d + double) pair.
                    _byte(b)
                    _int(b)
                    _byte(b)
                    if version >= 20250107:
                        _single(b)
                    else:
                        _double(b)
        drain_time = _int(b)
        total_length = _int(b)
        _preview_start = _int(b)
        timing_points = _int(b)
        for _tp in range(timing_points):
            _double(b)
            _double(b)
            _bool(b)
        beatmap_id = _int(b)
        beatmapset_id = _int(b)
        _thread_id = _int(b)
        for _grade in range(4):
            _byte(b)
        _local_offset = _short(b)
        _stack_leniency = _single(b)
        mode = _byte(b)
        source = _string(b)
        tags = _string(b)
        _online_offset = _short(b)
        _title_font = _string(b)
        _unplayed = _bool(b)
        _last_played = _long(b)
        _is_osz2 = _bool(b)
        folder_name = _string(b) or ""
        _last_updated = _long(b)
        _ignore_sound = _bool(b)
        _ignore_skin = _bool(b)
        _disable_storyboard = _bool(b)
        _disable_video = _bool(b)
        _visual_override = _bool(b)
        if version < 20140609:
            _short(b)
        _last_mod_time_2 = _int(b)
        _scroll_speed = _byte(b)

        if not file_md5:
            continue
        maps[file_md5] = {
            "beatmap_id": beatmap_id,
            "beatmapset_id": beatmapset_id,
            "status_code": status_code,
            "status": STATUS_NAMES.get(status_code, f"Unknown({status_code})"),
            "artist": artist or "",
            "title": title or "",
            "version": difficulty or "",
            "creator": creator or "",
            "filename": filename,
            "folder": folder_name,
            "mode": mode,
            "ar": ar,
            "cs": cs,
            "hp": hp,
            "od": od,
            "drain_time": drain_time,
            "total_length": total_length,
            "count_circles": count_normal,
            "count_sliders": count_slider,
            "count_spinners": count_spinner,
            "source": source or "",
            "tags": tags or "",
        }
    return maps


# --- helpers ----------------------------------------------------------------

def clean_mods_mask(mods: int) -> int:
    """Drop the redundant DT/SD bits stable stores next to NC/PF."""
    mods = int(mods or 0)
    if mods & MOD_NC:
        mods &= ~MOD_DT
    if mods & MOD_PF:
        mods &= ~MOD_SD
    return mods


def mods_acronyms(mods: int) -> list[str]:
    from app.osu.mods import canonical

    return list(canonical(clean_mods_mask(mods)).display)


def score_accuracy(count300: int, count100: int, count50: int, countmiss: int) -> float:
    total = count300 + count100 + count50 + countmiss
    if total <= 0:
        return 0.0
    return (count300 * 300 + count100 * 100 + count50 * 50) / (total * 300.0) * 100.0


def rank_letter(accuracy: float, countmiss: int, perfect: bool) -> str:
    if accuracy >= 100.0 and countmiss == 0:
        return "SS"
    if accuracy >= 95.0 or (accuracy >= 90.0 and countmiss == 0):
        return "S"
    if accuracy >= 90.0:
        return "A"
    if accuracy >= 80.0:
        return "B"
    if accuracy >= 70.0:
        return "C"
    return "D"


def stable_beatmap_path(stable_dir: Path, meta: dict[str, Any]) -> Path | None:
    folder = str(meta.get("folder") or "").strip()
    filename = str(meta.get("filename") or "").strip()
    if folder and filename:
        candidate = stable_dir / "Songs" / folder / filename
        if candidate.exists():
            return candidate
    # Fall back to searching the folder for the file name.
    if folder and filename:
        songs_folder = stable_dir / "Songs" / folder
        if songs_folder.is_dir():
            for path in songs_folder.glob("*.osu"):
                if path.name.lower() == filename.lower():
                    return path
    return None


def load_stable(stable_dir: Path | None = None) -> dict[str, Any]:
    """Read both stable databases; never raises for missing/empty files."""
    stable_dir = stable_dir or default_stable_dir()
    result: dict[str, Any] = {
        "dir": str(stable_dir),
        "available": False,
        "scores_db": str(stable_dir / "scores.db"),
        "osu_db": str(stable_dir / "osu!.db"),
        "scores": [],
        "maps": {},
        "error": None,
    }
    scores_path = stable_dir / "scores.db"
    osu_db_path = stable_dir / "osu!.db"
    try:
        if scores_path.exists():
            result["scores"] = read_scores_db(scores_path)
            result["available"] = True
        if osu_db_path.exists():
            result["maps"] = read_osu_db(osu_db_path)
    except Exception as exc:  # pragma: no cover - defensive for odd installs
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result
