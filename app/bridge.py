"""Locate and invoke the official C# pp engine (osu-pp-bridge).

Preference order:
    1. self-contained ``osu-pp-bridge.exe`` (shipped in the desktop build or
       published under tools/osu-pp-bridge/publish) - no .NET runtime needed;
    2. framework-dependent debug DLL via ``dotnet`` (development fallback).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from app.config import ASSET_ROOT

BRIDGE_DIR = ASSET_ROOT / "tools" / "osu-pp-bridge"
DLL = BRIDGE_DIR / "bin" / "Debug" / "net10.0" / "osu-pp-bridge.dll"
_EXE_CANDIDATES = (
    BRIDGE_DIR / "osu-pp-bridge.exe",
    BRIDGE_DIR / "publish" / "osu-pp-bridge.exe",
)
BRIDGE_EXE = _EXE_CANDIDATES[0]


def find_dotnet() -> str:
    dotnet = shutil.which("dotnet")
    if dotnet:
        return dotnet
    local = Path.home() / "AppData" / "Local" / "Microsoft" / "dotnet" / "dotnet.exe"
    if local.exists():
        return str(local)
    raise RuntimeError("dotnet not found")


def bridge_exe() -> Path | None:
    for candidate in _EXE_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def bridge_available() -> bool:
    if bridge_exe() is not None:
        return True
    if DLL.exists():
        try:
            find_dotnet()
        except RuntimeError:
            return False
        return True
    return False


def bridge_command(args: list[str]) -> list[str]:
    exe = bridge_exe()
    if exe is not None:
        return [str(exe), *args]
    if DLL.exists():
        return [find_dotnet(), str(DLL), *args]
    raise RuntimeError(
        "官方 pp 引擎不可用（找不到 osu-pp-bridge.exe / osu-pp-bridge.dll）。"
    )
