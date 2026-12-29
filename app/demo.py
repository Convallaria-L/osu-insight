from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import ASSET_ROOT
from app.ingest import Bundle

DEMO_PATH = ASSET_ROOT / "demo" / "bundle.json"
DEMO_USER_ID = 9_990_001
DEMO_ENGINE = "demo-ppy.osu.Game@2026.1204.0"


def load_demo_bundle(path: Path | None = None) -> Bundle:
    source = path or DEMO_PATH
    raw: dict[str, Any] = json.loads(source.read_text(encoding="utf-8"))
    beatmaps = {int(key): value for key, value in raw["beatmaps"].items()}
    attributes = {
        (int(item["beatmap_id"]), str(item["mods_sig"])): item
        for item in raw["attributes"]
    }
    if raw["user"].get("rank_history") and raw["user"].get("global_rank"):
        raw["user"]["rank_history"][-1] = raw["user"]["global_rank"]
    return Bundle(
        user=raw["user"],
        scores=raw["scores"],
        beatmaps=beatmaps,
        attributes=attributes,
        source="demo",
        warnings=[],
    )
