"""Localized labels for the official mod icons and mapping concepts."""

from __future__ import annotations

import json
from functools import lru_cache

from app.analysis.mod_filter import split_mods
from app.config import ASSET_ROOT
from desktop.i18n import current_language, t

_TERMS = json.loads((ASSET_ROOT / "web" / "terms.json").read_text(encoding="utf-8"))
STAR_COLORS = _TERMS["stars"]
_ALIASES = {"V2": "SV2", "RN": "RD"}


@lru_cache(maxsize=512)
def mod_parts(value: str) -> tuple[str, ...]:
    raw = value.upper().strip()
    if raw == "DT(NC)":
        return ("DT", "NC")
    return tuple(_ALIASES.get(p, p) for p in split_mods(raw)) or ("NM",)


def mod_text(value: str) -> str:
    names = []
    for key in mod_parts(value):
        parts = _TERMS["mods"].get(key)
        if not parts:
            names.append(key)
            continue
        en, zh = parts
        name = f"{en} ({key})"
        names.append(name if current_language() == "en" else f"{name} · {t(zh)}")
    return "\n".join(names)


def tag_text(value: str) -> tuple[str, str]:
    raw = value.strip()
    names = _TERMS["tags"].get(raw.casefold())
    if not names:
        return raw, raw
    zh, meaning, en = names
    if current_language() == "en":
        return raw, f"{raw}\n{en}"
    return t(zh), f"{t(zh)}  ·  {raw}\n{t(meaning)}"
