from __future__ import annotations

import ast
import re
from pathlib import Path

from app import config

# Non-UI literals that legitimately contain CJK.
IGNORED = {"一", "鿿"}


def _cjk_literals() -> set[str]:
    root = Path(__file__).resolve().parents[1]
    literals: set[str] = set()
    for name in ("widgets.py", "mod_dialog.py", "setup_dialog.py", "main_window.py", "app.py",
                 "profile.py", "comparison.py", "artwork.py", "live.py", "terms.py"):
        tree = ast.parse((root / "desktop" / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if any("\u4e00" <= c <= "\u9fff" for c in text) and len(text) < 500:
                    literals.add(text)
    return literals


def test_every_ui_literal_has_an_english_translation():
    from desktop.i18n import EN, EN_PATTERNS

    missing = []
    for text in sorted(_cjk_literals()):
        if text in IGNORED or text in EN:
            continue
        probe = re.sub(r"\{[^}]+\}", "1", text)
        if any(re.match(pattern, probe) for pattern, _ in EN_PATTERNS):
            continue
        missing.append(text)
    assert not missing, missing


def test_english_values_contain_no_cjk():
    from desktop.i18n import EN

    bad = {key: value for key, value in EN.items() if any("\u4e00" <= c <= "\u9fff" for c in value)}
    assert not bad, bad


def test_translation_switching_and_dynamic_messages():
    from desktop import i18n

    try:
        i18n.set_language("zh_CN")
        assert i18n.t("准确率") == "准确率"
        i18n.set_language("zh_TW")
        assert i18n.t("准确率") == "準確率"
        assert i18n.t("设置") == "設定"
        assert "本機" in i18n.t("本地成绩")
        i18n.set_language("en")
        message = "表现分估算（加权和 + bonus）与官方 pp 相差 +2.3%，可能是 best 列表不完整，或成绩口径（lazer/legacy）不同。"
        english = i18n.t_dynamic(message)
        assert "Estimated PP total" in english and "2.3%" in english
        assert i18n.t("准确率") == "Accuracy"
        assert i18n.t("计分成绩 {n} 条", n="1,318") == "1,318 scored plays"
        assert i18n.t_dynamic("按官网口径排除了 1911 条不可计 pp 的成绩。").startswith("1911 score(s)")
        assert i18n.t_dynamic("官方引擎：ppy.osu.Game 2026.1204.0。") == "Official engine: ppy.osu.Game 2026.1204.0."
        assert i18n.t_dynamic("某个未知消息") == "某个未知消息"
    finally:
        i18n.set_language("zh_CN")


def test_theme_tables_and_qss():
    from desktop import theme

    try:
        theme.set_theme("dark")
        assert theme.BG == "#0b0c10"
        assert "#0b0c10" in theme.qss()
        theme.set_theme("light")
        assert theme.BG == "#f3f5fa"
        assert "#f3f5fa" in theme.qss()
        assert theme.rgba("#ff66aa", 0.5) == "rgba(255, 102, 170, 0.5)"
        assert theme.rgba("rgba(1, 2, 3, 0.5)", 0.2) == "rgba(1, 2, 3, 0.5)"
    finally:
        theme.set_theme("dark")


def test_theme_and_language_persist_in_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    settings = config.Settings()
    config.save_settings(settings, theme="light", language="en")
    assert settings.theme == "light" and settings.language == "en"
    reloaded = config.Settings()
    config.apply_saved_settings(reloaded)
    assert reloaded.theme == "light" and reloaded.language == "en"


def test_shared_terms_cover_offline_tags_mod_icons_and_language_fallbacks():
    import json

    from app.main import interface_catalog
    from desktop import i18n
    from desktop.terms import tag_text

    root = Path(__file__).resolve().parents[1]
    icon_dir = root / "web" / "icons" / "mods"
    glossary = interface_catalog()
    icons = {p.stem for p in icon_dir.glob("*.png")}
    assert icons == set(glossary["mods"]) - {"10K", "NM"}
    assert {"HD", "HR", "NC", "DT", "SV2"} <= icons
    assert all((icon_dir / f"{s}.png").read_bytes().startswith(b"\x89PNG") for s in icons)
    tags = json.loads((root / "data" / "related_tags.json").read_text(encoding="utf8"))
    assert {t.strip().casefold() for entries in tags.values() for t in entries} <= glossary["tags"].keys()
    assert all(len(entry) == 3 and all(entry) for entry in glossary["tags"].values())
    assert all(not re.search(r"[\u3400-\u9fff]", english) for english in glossary["en"].values())
    assert tag_text("custom/未收录") == ("custom/未收录", "custom/未收录")
    assert i18n.resolve_language("zh-HK") == i18n.resolve_language("zh-Hant") == "zh_TW"
    assert i18n.resolve_language("zh-Hans") == "zh_CN"
    assert i18n.resolve_language("fr-FR") == "en"
