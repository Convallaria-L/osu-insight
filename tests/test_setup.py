from __future__ import annotations

import json

from app import config
from app import setup as setup_state


def test_save_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    settings = config.Settings()
    config.save_settings(
        settings,
        osu_client_id="12345",
        osu_client_secret="s3cret",
        onboarded=True,
    )
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved == {
        "osu_client_id": "12345",
        "osu_client_secret": "s3cret",
        "onboarded": True,
    }
    assert settings.api_configured is True

    reloaded = config.Settings()
    config.apply_saved_settings(reloaded)
    assert reloaded.osu_client_id == "12345"
    assert reloaded.osu_client_secret == "s3cret"
    assert reloaded.onboarded is True
    assert reloaded.api_configured is True


def test_setup_status_reports_api_and_paths():
    status = setup_state.status(False)
    assert status["api_configured"] is False
    assert status["version"]
    assert status["lazer"]["path"].endswith("client.realm")
    assert "available" in status["lazer"]
    assert "available" in status["stable"]
    assert status["stable"]["path"]
    assert isinstance(status["engine_ready"], bool)
    assert status["settings_file"].endswith("settings.json")
