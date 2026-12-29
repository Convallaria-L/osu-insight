from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from app.config import ASSET_ROOT


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self._preview_lock = Lock()
        self._previews: dict[str, dict] = {}
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 5000")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def init(self) -> None:
        sql = (ASSET_ROOT / "docs" / "schema.sql").read_text(encoding="utf-8")
        with self.connect() as con:
            con.executescript(sql)

    # -- users -------------------------------------------------------------
    def upsert_user(self, user: dict[str, Any]) -> None:
        now = utcnow()
        with self.connect() as con:
            con.execute(
                """
                INSERT INTO users (
                    id, username, country_code, avatar_url, cover_url, pp,
                    global_rank, country_rank, accuracy, play_count, play_time,
                    level, is_restricted, is_active, raw_json, fetched_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    username=excluded.username,
                    country_code=excluded.country_code,
                    avatar_url=excluded.avatar_url,
                    cover_url=excluded.cover_url,
                    pp=excluded.pp,
                    global_rank=excluded.global_rank,
                    country_rank=excluded.country_rank,
                    accuracy=excluded.accuracy,
                    play_count=excluded.play_count,
                    play_time=excluded.play_time,
                    level=excluded.level,
                    is_restricted=excluded.is_restricted,
                    is_active=excluded.is_active,
                    raw_json=excluded.raw_json,
                    fetched_at=excluded.fetched_at,
                    updated_at=excluded.updated_at
                """,
                (
                    user["id"],
                    user["username"],
                    user.get("country_code"),
                    user.get("avatar_url"),
                    user.get("cover_url"),
                    user.get("pp"),
                    user.get("global_rank"),
                    user.get("country_rank"),
                    user.get("accuracy"),
                    user.get("play_count"),
                    user.get("play_time"),
                    user.get("level"),
                    int(bool(user.get("is_restricted"))),
                    1,
                    _dumps(user),
                    now,
                    now,
                ),
            )

    def add_snapshot(self, user: dict[str, Any], captured_at: str | None = None) -> None:
        with self.connect() as con:
            con.execute(
                """
                INSERT OR IGNORE INTO user_snapshots
                    (user_id, captured_at, pp, global_rank, country_rank, accuracy, play_count, play_time)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                (
                    user["id"],
                    captured_at or utcnow(),
                    user.get("pp"),
                    user.get("global_rank"),
                    user.get("country_rank"),
                    user.get("accuracy"),
                    user.get("play_count"),
                    user.get("play_time"),
                ),
            )

    def find_user(self, username: str) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute(
                "SELECT * FROM users WHERE lower(username) = lower(?)", (username.lstrip("@"),)
            ).fetchone()
        return dict(row) if row else None

    def find_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    # -- beatmaps ----------------------------------------------------------
    def upsert_beatmap(self, beatmap: dict[str, Any]) -> None:
        self.upsert_beatmaps([beatmap])

    def upsert_beatmaps(self, beatmaps: Iterable[dict[str, Any]]) -> None:
        with self.connect() as con:
            con.executemany(
                """
                INSERT INTO beatmaps (
                    id, beatmapset_id, mode, status, artist, title, creator, version,
                    star_rating, bpm, ar, od, cs, hp, drain_time, total_length,
                    max_combo, count_circles, count_sliders, count_spinners,
                    ranked_date, tags, raw_json, fetched_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    beatmapset_id=excluded.beatmapset_id,
                    mode=excluded.mode,
                    status=excluded.status,
                    artist=excluded.artist,
                    title=excluded.title,
                    creator=excluded.creator,
                    version=excluded.version,
                    star_rating=excluded.star_rating,
                    bpm=excluded.bpm,
                    ar=excluded.ar,
                    od=excluded.od,
                    cs=excluded.cs,
                    hp=excluded.hp,
                    drain_time=excluded.drain_time,
                    total_length=excluded.total_length,
                    max_combo=excluded.max_combo,
                    count_circles=excluded.count_circles,
                    count_sliders=excluded.count_sliders,
                    count_spinners=excluded.count_spinners,
                    ranked_date=excluded.ranked_date,
                    tags=excluded.tags,
                    raw_json=excluded.raw_json,
                    fetched_at=excluded.fetched_at
                """,
                (
                    (
                        beatmap["id"],
                        beatmap.get("beatmapset_id"),
                        beatmap.get("mode") or "osu",
                        beatmap.get("status"),
                        beatmap.get("artist"),
                        beatmap.get("title"),
                        beatmap.get("creator"),
                        beatmap.get("version"),
                        beatmap.get("star_rating"),
                        beatmap.get("bpm"),
                        beatmap.get("ar"),
                        beatmap.get("od"),
                        beatmap.get("cs"),
                        beatmap.get("hp"),
                        beatmap.get("drain_time"),
                        beatmap.get("total_length"),
                        beatmap.get("max_combo"),
                        beatmap.get("count_circles"),
                        beatmap.get("count_sliders"),
                        beatmap.get("count_spinners"),
                        beatmap.get("ranked_date"),
                        beatmap.get("tags"),
                        _dumps(beatmap),
                        utcnow(),
                    )
                    for beatmap in beatmaps
                    if beatmap.get("id")
                ),
            )

    def get_difficulty(
        self, beatmap_id: int, ruleset: str, mods_sig: str
    ) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute(
                """
                SELECT * FROM beatmap_difficulty
                WHERE beatmap_id=? AND ruleset=? AND mods_sig=?
                """,
                (beatmap_id, ruleset, mods_sig),
            ).fetchone()
        return dict(row) if row else None

    def save_difficulty(
        self,
        beatmap_id: int,
        ruleset: str,
        mods_sig: str,
        attrs: dict[str, Any],
        *,
        source: str,
        engine_version: str,
    ) -> None:
        with self.connect() as con:
            con.execute(
                """
                INSERT INTO beatmap_difficulty (
                    beatmap_id, ruleset, mods_sig, star_rating, aim, speed, reading,
                    flashlight, speed_note_count, slider_factor,
                    aim_top_weighted_slider_factor, speed_top_weighted_slider_factor,
                    max_combo, ar, od, source, engine_version, computed_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(beatmap_id, ruleset, mods_sig) DO UPDATE SET
                    star_rating=excluded.star_rating,
                    aim=excluded.aim,
                    speed=excluded.speed,
                    reading=excluded.reading,
                    flashlight=excluded.flashlight,
                    speed_note_count=excluded.speed_note_count,
                    slider_factor=excluded.slider_factor,
                    aim_top_weighted_slider_factor=excluded.aim_top_weighted_slider_factor,
                    speed_top_weighted_slider_factor=excluded.speed_top_weighted_slider_factor,
                    max_combo=excluded.max_combo,
                    ar=excluded.ar,
                    od=excluded.od,
                    source=excluded.source,
                    engine_version=excluded.engine_version,
                    computed_at=excluded.computed_at
                """,
                (
                    beatmap_id,
                    ruleset,
                    mods_sig,
                    attrs.get("star_rating"),
                    attrs.get("aim"),
                    attrs.get("speed"),
                    attrs.get("reading"),
                    attrs.get("flashlight"),
                    attrs.get("speed_note_count"),
                    attrs.get("slider_factor"),
                    attrs.get("aim_slider_factor"),
                    attrs.get("speed_slider_factor"),
                    attrs.get("max_combo"),
                    attrs.get("ar"),
                    attrs.get("od"),
                    source,
                    engine_version,
                    utcnow(),
                ),
            )

    # -- scores ------------------------------------------------------------
    def upsert_score(self, score: dict[str, Any]) -> None:
        self.upsert_scores([score])

    def upsert_scores(self, scores: Iterable[dict[str, Any]]) -> None:
        with self.connect() as con:
            con.executemany(
                """
                INSERT INTO scores (
                    id, user_id, beatmap_id, ruleset, mods_sig, mods_json, pp,
                    accuracy, max_combo, n300, n100, n50, nmiss, nkatu, ngeki,
                    rank, total_score, is_perfect_combo, is_lazer, ended_at, weight,
                    raw_json, fetched_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    pp=excluded.pp,
                    accuracy=excluded.accuracy,
                    max_combo=excluded.max_combo,
                    n300=excluded.n300,
                    n100=excluded.n100,
                    n50=excluded.n50,
                    nmiss=excluded.nmiss,
                    rank=excluded.rank,
                    total_score=excluded.total_score,
                    is_perfect_combo=excluded.is_perfect_combo,
                    is_lazer=excluded.is_lazer,
                    weight=excluded.weight,
                    raw_json=excluded.raw_json,
                    fetched_at=excluded.fetched_at
                """,
                (
                    (
                        score["id"],
                        score.get("user_id"),
                        score.get("beatmap_id"),
                        score.get("ruleset") or "osu",
                        score.get("mods_sig"),
                        _dumps(score.get("mods") or []),
                        score.get("pp"),
                        score.get("accuracy"),
                        score.get("max_combo"),
                        score.get("n300"),
                        score.get("n100"),
                        score.get("n50"),
                        score.get("nmiss"),
                        score.get("nkatu"),
                        score.get("ngeki"),
                        score.get("rank"),
                        score.get("total_score"),
                        int(bool(score.get("is_perfect_combo"))),
                        int(bool(score.get("is_lazer"))),
                        score.get("ended_at"),
                        score.get("weight"),
                        _dumps(score),
                        utcnow(),
                    )
                    for score in scores
                    if score.get("id")
                ),
            )

    # -- analyses ----------------------------------------------------------
    def save_analysis(
        self, user_id: int, kind: str, engine_version: str, payload: dict[str, Any]
    ) -> None:
        with self.connect() as con:
            con.execute(
                """
                INSERT INTO analyses (user_id, kind, engine_version, payload_json, created_at)
                VALUES (?,?,?,?,?)
                """,
                (user_id, kind, engine_version, _dumps(payload), utcnow()),
            )

    def latest_analysis(self, user_id: int, kind: str = "profile") -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute(
                """
                SELECT payload_json, created_at FROM analyses
                WHERE user_id=? AND kind=?
                ORDER BY id DESC LIMIT 1
                """,
                (user_id, kind),
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row["payload_json"])
        payload.setdefault("meta", {})["stored_at"] = row["created_at"]
        return payload

    def latest_analysis_by_username(self, username: str) -> dict[str, Any] | None:
        user = self.find_user(username)
        if not user:
            return None
        return self.latest_analysis(int(user["id"]))

    def save_skill_reference(self, user_id: int, payload: dict) -> None:
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO skill_references VALUES (?, ?, ?)",
                (user_id, _dumps(payload), utcnow()),
            )

    def skill_snapshots(self) -> Iterator[dict]:
        """Only select fields needed for comparison, not hundreds of scores per user."""
        with self.connect() as con:
            rows = con.execute(
                """
                SELECT json_object('user', json_extract(payload_json, '$.user'),
                                   'career', json_extract(payload_json, '$.career'),
                                   'meta', json_extract(payload_json, '$.meta'),
                                   'skills3', json_extract(payload_json, '$.skills3')) AS summary
                FROM analyses
                WHERE id IN (SELECT max(id) FROM analyses WHERE kind='profile' GROUP BY user_id)
                AND json_valid(payload_json)
                UNION ALL
                SELECT payload_json FROM skill_references WHERE json_valid(payload_json)
                """
            )
            for row in rows:
                yield json.loads(row["summary"])

    # -- jobs --------------------------------------------------------------
    def create_job(self, job_id: str, kind: str, user_id: int | None = None) -> None:
        with self.connect() as con:
            con.execute(
                """
                INSERT INTO jobs (id, kind, user_id, status, progress, created_at)
                VALUES (?,?,?,?,?,?)
                """,
                (job_id, kind, user_id, "queued", 0.0, utcnow()),
            )

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        progress: float | None = None,
        message: str | None = None,
        error: str | None = None,
        user_id: int | None = None,
    ) -> None:
        sets: list[str] = []
        values: list[Any] = []
        if status is not None:
            sets.append("status=?")
            values.append(status)
            if status == "running":
                sets.append("started_at=?")
                values.append(utcnow())
            if status in ("done", "failed", "cancelled"):
                sets.append("finished_at=?")
                values.append(utcnow())
        if progress is not None:
            sets.append("progress=?")
            values.append(float(progress))
        if message is not None:
            sets.append("message=?")
            values.append(message)
        if error is not None:
            sets.append("error=?")
            values.append(error)
        if user_id is not None:
            sets.append("user_id=?")
            values.append(user_id)
        if not sets:
            return
        values.append(job_id)
        with self.connect() as con:
            con.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", values)

        if status in ("done", "failed", "cancelled"):
            self.clear_preview(job_id)

    def publish_preview(self, job_id: str, snapshot: dict) -> None:
        """A running job may replace its read-only UI snapshot, never a saved profile."""
        with self._preview_lock:
            rev = self._previews.get(job_id, {}).get("revision", 0) + 1
            self._previews[job_id] = {**snapshot, "revision": rev}

    def clear_preview(self, job_id: str) -> None:
        with self._preview_lock:
            self._previews.pop(job_id, None)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return None
        job = dict(row)
        with self._preview_lock:
            if job["status"] == "running" and job_id in self._previews:
                job["preview"] = self._previews[job_id]
        return job

    def mark_stale_jobs(self) -> None:
        with self.connect() as con:
            con.execute(
                """
                UPDATE jobs SET status='failed', error='server restarted',
                    finished_at=?
                WHERE status IN ('queued', 'running')
                """,
                (utcnow(),),
            )
