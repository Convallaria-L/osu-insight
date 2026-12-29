from __future__ import annotations

import sqlite3
import time
import uuid

import pytest

from app import jobs, local_api
from app.config import settings
from app.db import Database


def test_local_job_keeps_user_id_null_even_without_users_row(tmp_path):
    """A fresh DB has no rows in `users`; local jobs must not reference one."""
    db = Database(str(tmp_path / "fresh.db"))
    db.init()
    job_id = jobs.create_local_job(db, 38970666)
    job = db.get_job(job_id)
    assert job["kind"] == "recompute_local"
    assert job["user_id"] is None

    # Sanity check: the FK is real, so a non-null unknown user id is rejected.
    with pytest.raises(sqlite3.IntegrityError):
        db.create_job(uuid.uuid4().hex, "recompute_local", user_id=38970666)


def test_local_api_import_job_on_fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "fresh.db"))
    calls = []

    def fake_import(db, job_id, player_id, mode):
        calls.append((job_id, player_id))
        db.update_job(job_id, status="done", progress=1.0, message="完成")

    monkeypatch.setattr(jobs, "run_local_import", fake_import)
    api = local_api.LocalApi()
    started = api.start_local_import(38970666)
    job = None
    for _ in range(100):
        job = api.job(started["job_id"])
        if job and job["status"] in {"done", "failed"}:
            break
        time.sleep(0.02)
    assert job is not None and job["status"] == "done", job
    assert job["user_id"] is None
    assert calls and calls[0][1] == 38970666


@pytest.mark.parametrize(("detail", "hint"), [
    ("WinError 32: cannot open file", "退出 osu!lazer"),
    ("client.realm returned 0 scores", "引擎版本"),
    ("[WinError 112]", "磁盘空间"),
    ("client.realm not found", "设置"),
    ("player 123 not found in client.realm", "对应玩家"),
    ("exit 1", "展开详情"),
])
def test_import_error_gives_specific_next_step(detail, hint):
    assert hint in jobs.local_import_hint(detail)
