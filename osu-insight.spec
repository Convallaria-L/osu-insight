# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the osu-insight desktop build (onedir, Windows).

Build:
    .venv/Scripts/python.exe -m PyInstaller osu-insight.spec --noconfirm

The build bundles:
    * Python app + FastAPI/uvicorn/httpx
    * web/ static frontend, demo bundle, docs/schema.sql
    * self-contained osu-pp-bridge.exe (no .NET runtime required)
    * seed metadata: data/related_tags.json

Beatmap .osu files are NOT redistributed. They are resolved from the user's
local lazer/stable installation or downloaded on demand from osu.ppy.sh into
%LOCALAPPDATA%/osu-insight/data/lazer_maps by app.osu.map_cache.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH)
bridge = root / "tools" / "osu-pp-bridge" / "publish" / "osu-pp-bridge.exe"

datas = [
    (str(root / "web"), "web"),
    (str(root / "demo"), "demo"),
    (str(root / "docs" / "schema.sql"), "docs"),
    (str(root / "docs" / "osu-insight.ico"), "docs"),
]
related = root / "data" / "related_tags.json"
if related.exists():
    datas.append((str(related), "data"))
if bridge.exists():
    datas.append((str(bridge), "tools/osu-pp-bridge"))

hiddenimports = [
    "scripts.import_lazer",
    "scripts.import_all_players",
    "app.local_api",
    "app.services",
]
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("desktop")

import certifi  # noqa: E402

datas.append((str(Path(certifi.where()).parent), "certifi"))

a = Analysis(
    [str(root / "run_app.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "rosu_pp_py",
        "matplotlib",
        "numpy",
        "pandas",
        "tkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtQuick",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="osu-insight",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root / "docs" / "osu-insight.ico") if (root / "docs" / "osu-insight.ico").exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="osu-insight",
)
