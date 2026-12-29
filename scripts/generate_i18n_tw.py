r"""Generate the Simplified→Traditional character map for the Qt UI.

Development-only helper (requires ``pip install zhconv``); the generated
``desktop/i18n_tw.py`` is plain data and needs no package at runtime.

Usage:
    .\.venv\Scripts\python.exe scripts\generate_i18n_tw.py
"""

from __future__ import annotations

from pathlib import Path

import zhconv

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "app", ROOT / "scripts", ROOT / "desktop"]
OUT = ROOT / "desktop" / "i18n_tw.py"


def main() -> int:
    chars: set[str] = set()
    for folder in SOURCES:
        for path in folder.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            chars.update(ch for ch in text if "\u4e00" <= ch <= "\u9fff")

    for path in (ROOT / "web").iterdir():
        if path.suffix in (".js", ".html", ".json"):
            chars.update(ch for ch in path.read_text(encoding="utf-8") if "\u4e00" <= ch <= "\u9fff")

    mapping: dict[str, str] = {}
    for ch in sorted(chars):
        converted = zhconv.convert(ch, "zh-tw")
        if converted and converted != ch:
            mapping[ch] = converted

    lines = [
        '"""Generated file — do not edit by hand.',
        "",
        "Character map used for Simplified→Traditional (Taiwan) conversion of backend",
        "messages. Regenerate with scripts/generate_i18n_tw.py (dev-only zhconv).",
        '"""',
        "",
        "TW_CHAR_MAP: dict[str, str] = {",
    ]
    for source, target in mapping.items():
        lines.append(f"    {source!r}: {target!r},")
    lines += ["}", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(mapping)} characters from {len(chars)} CJK chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
