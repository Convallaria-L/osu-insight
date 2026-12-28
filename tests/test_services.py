from __future__ import annotations

import pytest

from app import services
from app.config import settings
from app.db import Database
from app.local_api import LocalApi
from app.services import ServiceError


def test_meta_payload_shape():
    db = Database(settings.database_path)
    db.init()
    meta = services.meta(db, False)
    assert meta["name"] == "osu-insight"
    assert meta["version"]
    assert meta["api_configured"] is False
    assert isinstance(meta["engine_ready"], bool)
    assert "local_players" in meta and "home" in meta


def test_player_payload_missing_raises_not_found():
    db = Database(settings.database_path)
    db.init()
    with pytest.raises(ServiceError) as info:
        services.player_payload(db, "__no_such_player__")
    assert info.value.status == 404


def test_local_payload_rejects_bad_arguments():
    with pytest.raises(ServiceError):
        services.local_payload("something", None)
    with pytest.raises(ServiceError):
        services.local_payload("official", "not-a-number")


@pytest.mark.skipif(not services.LOCAL_INDEX.exists(), reason="no local import data")
def test_local_payload_and_mod_filter_modes():
    players = services.local_players()
    assert players, "local index exists but is empty"
    player_id = str(players[0]["id"])
    official = services.local_payload("official", player_id)
    all_mode = services.local_payload("all", player_id)
    assert official["meta"]["mode"] == "official"
    assert all_mode["career"]["scored_count"] >= official["career"]["scored_count"]
    assert all_mode["career"]["scored_count"] + 0 >= 0

    result = services.local_mod_filter("all", player_id, "HR", "DT(NC)", "all")
    assert result["source"] == "local"
    assert result["include"] == ["HR"]
    assert result["exclude"] == ["DT(NC)"]
    assert result["counts"]["matched"] <= result["counts"]["scores"]
    assert all(item["platform"] in {"lazer", "stable"} for item in result["top_plays"])


def test_local_api_works_without_http():
    api = LocalApi()
    assert api.meta()["name"] == "osu-insight"
    status = api.setup_status()
    assert "api_configured" in status and "engine_ready" in status
    with pytest.raises(ServiceError):
        api.local_payload("official", "not-a-number")
    with pytest.raises(ServiceError):
        api.bind_api("", "")
