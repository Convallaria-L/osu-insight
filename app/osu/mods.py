"""osu! mods normalization.

The API hands mods back as ``[{"acronym": "HD", "settings": {...}}, ...]`` while
legacy code uses bitflags and humans type ``HDHR``.  Everything downstream uses
the canonical :class:`Mods` object so that cache keys, pp calculations and UI
labels agree.

Rules:
  * ``NC`` is calculated as ``DT``; ``PF`` as ``SD`` (but display keeps the
    original acronym).
  * custom rate mods get a ``@rate`` suffix in the cache signature.
  * unknown mods (e.g. lazer-only ``CL``) are kept for display and sent to the
    attributes endpoint in list form.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

MOD_BITS: dict[str, int] = {
    "NF": 1,
    "EZ": 2,
    "TD": 4,
    "HD": 8,
    "HR": 16,
    "SD": 32,
    "DT": 64,
    "RX": 128,
    "HT": 256,
    "NC": 512,
    "FL": 1024,
    "AT": 2048,
    "SO": 4096,
    "AP": 8192,
    "PF": 16384,
    "4K": 32768,
    "5K": 65536,
    "6K": 131072,
    "7K": 262144,
    "8K": 524288,
    "FI": 1048576,
    "RN": 2097152,
    "CN": 4194304,
    "TP": 8388608,
    "9K": 16777216,
    "CO": 33554432,
    "1K": 67108864,
    "3K": 134217728,
    "2K": 268435456,
    "V2": 536870912,
    "MR": 1073741824,
}

ALIASES = {"NC": "DT", "PF": "SD"}
DEFAULT_RATES = {"DT": 1.5, "HT": 0.75}
KNOWN = set(MOD_BITS) | set(ALIASES) | {"CL", "NM", "SV2", "10K"}

# Human-facing order: HD first, then HR/EZ, then rate mods, then the rest.
DISPLAY_ORDER = {
    "HD": 0,
    "HR": 1,
    "EZ": 2,
    "DT": 3,
    "NC": 3,
    "HT": 4,
    "FL": 5,
    "SO": 6,
    "NF": 7,
    "SD": 8,
    "PF": 8,
    "V2": 9,
    "CL": 10,
}


def _split_acronyms(text: str) -> list[str]:
    text = text.upper().strip()
    for sep in (" ", ",", "+", "|", "/"):
        text = text.replace(sep, " ")
    if " " in text:
        return [p for p in text.split() if p]

    out: list[str] = []
    i = 0
    while i < len(text):
        for size in (3, 2):
            cand = text[i : i + size]
            if cand in KNOWN:
                out.append(cand)
                i += size
                break
        else:
            out.append(text[i : i + 2])
            i += 2
    return out


def _coerce(raw: Any) -> list[tuple[str, dict[str, Any]]]:
    if raw is None or raw == "" or raw == 0:
        return []
    if isinstance(raw, int):
        out: list[tuple[str, dict[str, Any]]] = []
        for acr, bit in MOD_BITS.items():
            if raw & bit:
                out.append((acr, {}))
        return out
    if isinstance(raw, str):
        return [(acr, {}) for acr in _split_acronyms(raw)]
    if isinstance(raw, dict):
        raw = [raw]
    if isinstance(raw, Iterable):
        out = []
        for item in raw:
            if isinstance(item, str):
                out.append((item, {}))
            elif isinstance(item, dict):
                acr = str(item.get("acronym") or "").upper()
                settings = item.get("settings") or {}
                if acr:
                    out.append((acr, dict(settings)))
        return out
    return []


@dataclass(frozen=True)
class Mods:
    acronyms: tuple[str, ...]
    display: tuple[str, ...]
    sig: str
    bitmask: int
    payload: tuple[dict[str, Any], ...]
    use_list: bool

    @property
    def display_str(self) -> str:
        return "".join(self.display) if self.display else "NM"

    def __contains__(self, acronym: str) -> bool:
        return acronym in self.acronyms

    @property
    def has_hd(self) -> bool:
        return "HD" in self.acronyms

    @property
    def has_dt(self) -> bool:
        return "DT" in self.acronyms

    @property
    def has_hr(self) -> bool:
        return "HR" in self.acronyms

    @property
    def has_fl(self) -> bool:
        return "FL" in self.acronyms

    @property
    def rate(self) -> float:
        for item in self.payload:
            acr = item.get("acronym")
            if acr in DEFAULT_RATES:
                settings = item.get("settings") or {}
                if "speed_change" in settings:
                    try:
                        return float(settings["speed_change"])
                    except (TypeError, ValueError):
                        pass
                return DEFAULT_RATES[acr]
        return 1.0

    def to_api(self) -> int | list[dict[str, Any]]:
        if not self.use_list:
            return self.bitmask
        return [dict(item) for item in self.payload]


def canonical(raw: Any) -> Mods:
    pairs = _coerce(raw)

    calc: dict[str, dict[str, Any]] = {}
    display: set[str] = set()
    for acr, settings in pairs:
        acr = acr.strip().upper()
        if not acr or acr == "NM":
            continue
        display.add(acr)
        target = ALIASES.get(acr, acr)
        merged = dict(calc.get(target, {}))
        merged.update(settings)
        calc[target] = merged

    if not calc:
        return Mods((), (), "NM", 0, (), False)

    tokens: list[tuple[str, str]] = []
    payload: list[dict[str, Any]] = []
    bitmask = 0
    use_list = False

    for acr, settings in calc.items():
        rate_token = ""
        clean_settings = {k: v for k, v in settings.items() if v not in (None, "")}
        if acr in DEFAULT_RATES and "speed_change" in clean_settings:
            try:
                rate = float(clean_settings["speed_change"])
            except (TypeError, ValueError):
                rate = DEFAULT_RATES[acr]
            if abs(rate - DEFAULT_RATES[acr]) > 1e-6:
                rate_token = f"@{rate:g}"
        tokens.append((acr, acr + rate_token))

        item: dict[str, Any] = {"acronym": acr}
        if clean_settings:
            item["settings"] = clean_settings
            use_list = True
        payload.append(item)

        bit = MOD_BITS.get(acr)
        if bit is None:
            use_list = True
        else:
            bitmask |= bit

    tokens.sort(key=lambda pair: pair[0])
    acronyms = tuple(t[0] for t in tokens)
    sig = "+".join(t[1] for t in tokens)
    display_sorted = tuple(
        sorted(display, key=lambda acr: (DISPLAY_ORDER.get(acr, 99), acr))
    )
    return Mods(acronyms, display_sorted, sig, bitmask, tuple(payload), use_list)


def from_sig(sig: str) -> Mods:
    """Rebuild Mods from a cached signature such as ``HD+HR`` or ``DT@1.35``."""
    if not sig or sig == "NM":
        return canonical(None)
    pairs: list[dict[str, Any]] = []
    for token in sig.split("+"):
        if "@" in token:
            acr, rate = token.split("@", 1)
            pairs.append({"acronym": acr, "settings": {"speed_change": float(rate)}})
        else:
            pairs.append({"acronym": token})
    return canonical(pairs)


def is_hd(raw: Any) -> bool:
    return canonical(raw).has_hd
