from __future__ import annotations

from pathlib import Path

ICON_DIR = Path(__file__).resolve().parents[1] / "web" / "icons" / "mods"

EXPECTED = [
    "HD", "HR", "DT", "NC", "FL", "EZ", "NF", "HT", "SD", "PF", "SO", "AP", "AT",
    "FI", "MR", "RD", "TP", "RX", "CL", "DA", "AL", "BR", "AC", "AD", "AS", "BL",
    "BM", "BU", "CN", "CO", "DC", "DF", "DP", "FR", "GR", "MG", "MU", "NR", "NS",
    "RP", "SR", "ST", "SW", "SY", "TC", "TD", "TR", "WD", "WG", "WU", "4K", "7K",
]


def test_mod_icons_cover_all_supported_mods():
    missing = [mod for mod in EXPECTED if not (ICON_DIR / f"{mod}.png").is_file()]
    assert not missing


def test_mod_icons_are_png_and_non_empty():
    files = sorted(ICON_DIR.glob("*.png"))
    assert len(files) >= 55
    for path in files:
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", path.name
        assert len(data) > 200, path.name
