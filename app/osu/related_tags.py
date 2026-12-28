from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import ROOT

CACHE = ROOT / "data" / "related_tags.json"


def load_cache() -> dict[str, list[str]]:
    if not CACHE.exists():
        return {}
    try:
        raw = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {
        str(key): [str(tag) for tag in value]
        for key, value in raw.items()
        if isinstance(value, list)
    }


def extract_tags(raw: Any) -> list[str]:
    """Extract related tag names from a beatmapset object/response.

    Accepts the API shape ``{"related_tags": [{"name": "..."}]}`` as well as
    a plain list; preserves order and removes duplicates.
    """
    items = raw.get("related_tags") if isinstance(raw, dict) else raw
    result: list[str] = []
    seen: set[str] = set()
    for item in items or []:
        name = item.get("name") if isinstance(item, dict) else item
        name = str(name).strip() if name is not None else ""
        if name and name not in seen:
            seen.add(name)
            result.append(name)
    return result


def save_cache(cache: dict[str, list[str]]) -> None:
    """Persist the tag cache atomically (used by API/local auto-fetch)."""
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    temp = CACHE.with_name(CACHE.name + ".tmp")
    temp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(CACHE)


def tags_for(beatmapset_id: int | None) -> list[str]:
    if not beatmapset_id:
        return []
    return load_cache().get(str(beatmapset_id), [])
