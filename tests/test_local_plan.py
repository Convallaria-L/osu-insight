from __future__ import annotations

import os

import pytest

from app import config, services
from app import setup as setup_state
from app.services import ServiceError


def test_local_plan_separates_available_cache_from_import_requirements(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "local_directories_changed_at", 0)
    player = tmp_path / "42"
    player.mkdir()
    realm = tmp_path / "client.realm"
    scores = tmp_path / "scores.db"
    engine = False
    monkeypatch.setattr(services, "LOCAL_PLAYERS_DIR", tmp_path)
    monkeypatch.setattr(services, "bridge_available", lambda: engine)
    monkeypatch.setattr(
        services.setup_state,
        "local_paths",
        lambda: {
            "lazer": {"path": str(realm), "available": realm.exists()},
            "stable": {"path": str(tmp_path), "available": scores.exists()},
        },
    )
    plan = services.local_plan
    assert plan("official", "42") == {
        "cached": False,
        "fresh": False,
        "problem": "missing_realm",
        "rescan": False,
    }
    scores.touch()
    assert plan("official", "42")["problem"] == "missing_realm"
    realm.touch()
    assert plan("official", "42")["problem"] == "missing_engine"
    engine = True
    assert plan("official", "42")["problem"] is None
    cached = player / "official.json"
    cached.write_text("{}", encoding="utf-8")
    assert plan("official", "42")["fresh"]
    assert not plan("all", "42")["cached"]
    assert not plan("official", "43")["cached"]
    newer = cached.stat().st_mtime + 10
    os.utime(scores, (newer, newer))
    assert plan("official", "42")["cached"] and not plan("official", "42")["fresh"]
    scores.unlink()
    os.utime(realm, (newer, newer))
    assert not plan("official", "42")["fresh"]
    realm.unlink()
    assert plan("official", "42") == {
        "cached": True,
        "fresh": True,
        "problem": "missing_realm",
        "rescan": False,
    }


@pytest.mark.parametrize(("mode", "player"), [("bad", "1"), ("official", "../1")])
def test_plan_validates_before_reading_paths(mode, player):
    with pytest.raises(ServiceError):
        services.local_plan(mode, player)


def test_directory_change_requires_new_player_discovery(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    for kind in ("lazer", "stable"):
        monkeypatch.delenv(f"OSU_{kind.upper()}_DIR", raising=False)
        monkeypatch.setattr(config.settings, f"{kind}_directory", "")
    monkeypatch.setattr(config.settings, "local_directories_changed_at", 0)
    monkeypatch.setattr(services, "LOCAL_PLAYERS_DIR", tmp_path)
    monkeypatch.setattr(services, "LOCAL_INDEX", tmp_path / "local_players.json")
    monkeypatch.setattr(services, "bridge_available", lambda: True)
    db = tmp_path / "osu! 数据"
    db.mkdir()
    player = tmp_path / "7"
    player.mkdir()
    cache = player / "official.json"
    cache.write_text("{}", encoding="utf-8")
    services.LOCAL_INDEX.write_text('[{"id":7,"username":"Test"}]', encoding="utf-8")
    os.utime(services.LOCAL_INDEX, (100, 100))
    for kind, filename in (("lazer", "client.realm"), ("stable", "scores.db")):
        with pytest.raises(ValueError, match=filename):
            setup_state.set_local_directory(kind, str(db))
        assert not getattr(config.settings, f"{kind}_directory")
        file = db / filename
        file.touch()
        os.utime(file, (1, 1))
        setup_state.set_local_directory(kind, str(db))
        assert setup_state.local_paths()[kind]["available"]
    assert setup_state.lazer_realm_path() == db / "client.realm"
    assert setup_state.default_stable_dir() == db
    restored = config.Settings(_env_file=None)
    config.apply_saved_settings(restored)
    assert restored.stable_directory == restored.lazer_directory == str(db)
    plan = services.local_plan("official", "7")
    assert plan["rescan"] and plan["cached"] and not plan["fresh"]
    timestamp = restored.local_directories_changed_at + 1
    os.utime(services.LOCAL_INDEX, (timestamp, timestamp))
    assert services.local_plan("official", "7")["fresh"]
    setup_state.set_local_directory("stable", "")
    assert not setup_state.local_paths()["stable"]["custom"]
    monkeypatch.setenv("OSU_LAZER_DIR", str(tmp_path))
    assert setup_state.lazer_realm_path() == tmp_path / "client.realm"
    assert setup_state.local_paths()["lazer"]["managed"]
    with pytest.raises(ValueError):
        setup_state.set_local_directory("lazer", "")


def test_legacy_cache_is_safe_to_open_for_matching_player_only(tmp_path, monkeypatch):
    for name in (
        "LOCAL_INDEX",
        "LOCAL_PLAYER",
        "LOCAL_OFFICIAL",
        "LOCAL_PLAYERS_DIR",
        "LOCAL_ANALYSIS",
    ):
        monkeypatch.setattr(services, name, tmp_path / getattr(services, name).name)
    monkeypatch.setattr(config.settings, "local_directories_changed_at", 0)
    services.LOCAL_PLAYER.write_text('{"id": 1, "username":"A"}', encoding="utf-8")
    services.LOCAL_OFFICIAL.write_text('{"meta":{"local":true}}', encoding="utf-8")
    assert services.local_plan("official", "1")["cached"]
    assert services.local_payload("official", "1")["meta"]["local"]
    assert not services.local_plan("official", "2")["cached"]
    with pytest.raises(ServiceError):
        services.local_payload("official", "2")
    services.LOCAL_OFFICIAL.write_text("broken", encoding="utf-8")
    with pytest.raises(ServiceError, match="本地缓存"):
        services.local_payload("official", "1")
    services.LOCAL_INDEX.write_text("incomplete", encoding="utf-8")
    assert services.local_players() == []
    assert services.local_plan("official")["rescan"]
    assert services.meta(None, False)["demo_available"] is True
