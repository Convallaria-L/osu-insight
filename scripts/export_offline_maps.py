"""Export every local lazer .osu from the Realm file store.

This makes map resolution fully offline: after this script, import_lazer.py
finds maps in data/offline_maps/<beatmap_id>.osu before stable Songs or HTTP.

Usage:
    python scripts/export_offline_maps.py
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess

# Keep child console programs (bridge, CLI helpers) from flashing a
# console window when the windowed Qt app spawns them on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DLL = ROOT / "tools" / "osu-pp-bridge" / "bin" / "Debug" / "net10.0" / "osu-pp-bridge.dll"
DEFAULT_OUT = ROOT / "data" / "offline_maps"


def find_dotnet() -> str:
    dotnet = shutil.which("dotnet")
    if dotnet:
        return dotnet
    local = Path.home() / "AppData" / "Local" / "Microsoft" / "dotnet" / "dotnet.exe"
    if local.exists():
        return str(local)
    raise RuntimeError("dotnet not found")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--realm", type=Path, default=None)
    parser.add_argument("--files", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--no-copy", action="store_true", help="open the Realm path directly")
    args = parser.parse_args()

    lazer_dir = Path(os.environ.get("APPDATA", "")) / "osu"
    realm = args.realm or lazer_dir / "client.realm"
    files = args.files or lazer_dir
    out = args.out

    if not realm.exists():
        print(f"ERROR: realm not found: {realm}", file=sys.stderr)
        return 2
    if not DLL.exists():
        print(f"ERROR: bridge not built: {DLL}", file=sys.stderr)
        return 2

    if args.no_copy:
        realm_path = realm
    else:
        realm_path = Path(tempfile.gettempdir()) / "osu-client-copy.realm"
        shutil.copy2(realm, realm_path)
        print(f"realm copy: {realm_path}")

    out.mkdir(parents=True, exist_ok=True)
    print(f"files:      {files}")
    print(f"output:     {out}")

    result = subprocess.run(
        [find_dotnet(), str(DLL), "--export-maps", str(realm_path), str(files), str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        print(f"ERROR: bridge failed ({result.returncode})", file=sys.stderr)
        print(result.stderr, file=sys.stderr)
        print(result.stdout, file=sys.stderr)
        return 2

    start = result.stdout.find("{")
    payload = json.loads(result.stdout[start:]) if start >= 0 else {}
    print(
        f"exported: {payload.get('exported', '?')} maps, "
        f"missing: {payload.get('missing', '?')}"
    )
    print(f"saved to: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
