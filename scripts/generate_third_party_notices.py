r"""Generate the bundled third-party notices for the Windows release.

This script reads the Python environment and the .NET NuGet cache used to build
the self-contained official pp bridge.  It copies package license files into
``licenses/`` and writes two inventory files:

    licenses/PYTHON-PACKAGES.md
    licenses/NUGET-PACKAGES.md

It is development-only (needs the build environment); runtime users don't need
it.  Re-run it after upgrading Python packages or ppy.osu.Game.

Usage:
    .\.venv\Scripts\python.exe scripts\generate_third_party_notices.py
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSES = ROOT / "licenses"
PY_LICENSES = LICENSES / "python"
NUGET_LICENSES = LICENSES / "nuget"

# Distributions actually present in the current PyInstaller build.  This list
# includes PyInstaller's bootloader and a few packages that PyInstaller pulled
# in even though they are not needed at runtime; keeping their notices is safer
# than omitting them.
BUNDLED_PYTHON = [
    "PySide6",
    "PySide6_Addons",
    "PySide6_Essentials",
    "PySide6_Pdf",
    "shiboken6",
    "PyYAML",
    "Pygments",
    "annotated-doc",
    "annotated-types",
    "anyio",
    "certifi",
    "click",
    "fastapi",
    "h11",
    "httpcore",
    "httptools",
    "httpx",
    "idna",
    "opentelemetry-api",
    "packaging",
    "pydantic",
    "pydantic-settings",
    "pydantic_core",
    "pytest",
    "python-dotenv",
    "setuptools",
    "starlette",
    "typing-inspection",
    "typing_extensions",
    "uvicorn",
    "watchfiles",
    "websockets",
]

LICENSE_FILE_RE = re.compile(r"^(licen[cs]e|copying|notice|authors)", re.I)

# Standard SPDX texts are already present in licenses/.  Map package-specific
# cases whose nuspec has no SPDX expression (or uses a license file) to a text
# in licenses/.
STANDARD_TEXTS = {
    "MIT": "MIT.txt",
    "Apache-2.0": "Apache-2.0.txt",
    "BSD-2-Clause": "BSD-2-Clause.txt",
    "LGPL-3.0-or-later": "LGPL-3.0.txt",
    "LGPL-2.1-only": "LGPL-2.1-only.txt",
}

CUSTOM_NUGET_LICENSES: dict[str, tuple[str, str]] = {
    "HidSharpCore": ("Apache-2.0", "HidSharp-LICENSE.txt"),
    "Remotion.Linq": ("Apache-2.0", "Apache-2.0.txt"),
    "ppy.SDL2-CS": ("zlib (SDL2#)", "SDL2-CS-LICENSE.txt"),
    "ppy.Veldrid": ("MIT", "Veldrid-LICENSE.txt"),
    "ppy.Veldrid.MetalBindings": ("MIT", "Veldrid-LICENSE.txt"),
    "ppy.Veldrid.OpenGLBindings": ("MIT", "Veldrid-LICENSE.txt"),
    "ppy.Veldrid.SPIRV": ("MIT", "Veldrid-SPIRV-LICENSE.txt"),
    "ppy.Vk": ("MIT", "ppy-Vk-LICENSE.txt"),
    "ppy.managed-midi": ("MIT", "managed-midi-LICENSE.txt"),
    "ppy.osu.Game.Resources": ("CC-BY-NC-4.0 (non-commercial)", "CC-BY-NC-4.0.txt"),
    "ppy.osuTK.NS20": ("MIT (OpenTK)", "OpenTK-LICENSE.txt"),
    "Microsoft.NETCore.Platforms": ("Microsoft .NET Library License", ""),
    "NETStandard.Library": ("Microsoft .NET Library License", ""),
}


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.+-]+", "_", text)


def _md(text: object) -> str:
    return html.unescape(str(text or "")).replace("|", "\\|").replace("\n", " ").strip()


def _license_files(dist) -> list[Path]:
    found: list[Path] = []
    for rel in dist.files or []:
        if not LICENSE_FILE_RE.match(Path(str(rel)).name):
            continue
        path = Path(dist.locate_file(rel))
        if path.is_file():
            found.append(path)
    return found


def generate_python() -> None:
    import importlib.metadata as md

    PY_LICENSES.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in BUNDLED_PYTHON:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            rows.append(f"| {_md(name)} | — | not installed | — |")
            continue
        files = _license_files(dist)
        dest_dir = PY_LICENSES / f"{_safe(name)}-{_safe(dist.version)}"
        copied = []
        if files:
            dest_dir.mkdir(parents=True, exist_ok=True)
            used: set[str] = set()
            for source in files:
                leaf = _safe(source.name)
                candidate = leaf
                counter = 2
                while candidate in used:
                    candidate = f"{Path(leaf).stem}-{counter}{Path(leaf).suffix}"
                    counter += 1
                used.add(candidate)
                shutil.copy2(source, dest_dir / candidate)
                copied.append(f"python/{_safe(name)}-{_safe(dist.version)}/{candidate}")
        meta = dist.metadata
        license_value = (
            meta.get("License-Expression")
            or meta.get("License")
            or "; ".join(c for c in (meta.get_all("Classifier") or []) if "License" in c)
            or "see package metadata"
        )
        file_cell = "<br>".join(f"`{item}`" for item in copied) if copied else "—"
        rows.append(
            f"| {_md(name)} | {_md(dist.version)} | {_md(license_value)} | {file_cell} |"
        )

    lines = [
        "# Bundled Python distributions",
        "",
        "These distributions are present in the Windows PyInstaller build (or its",
        "bootloader). Their license files are copied verbatim under `licenses/python/`.",
        "Standard license texts also live in `licenses/`.",
        "",
        "| Distribution | Version | License metadata | Included license files |",
        "|---|---|---|---|",
        *rows,
        "",
        "## Python runtime",
        "",
        "The embedded Python runtime is distributed under the PSF License",
        "(see `licenses/PSF-2.0.txt`).",
        "",
        "## PyInstaller bootloader",
        "",
        "PyInstaller's bootloader is GPLv2-or-later with the PyInstaller exception;",
        "see `licenses/PyInstaller-COPYING.txt`. The exception permits building and",
        "distributing bundled applications under other licenses.",
        "",
        "## Qt for Python",
        "",
        "PySide6/shiboken6 are available under LGPL-3.0-only, GPL-2.0-only or",
        "GPL-3.0-only. See `licenses/QT-NOTICE.md` and the Qt license texts in",
        "`licenses/`.",
        "",
    ]
    (LICENSES / "PYTHON-PACKAGES.md").write_text("\n".join(lines), encoding="utf-8")


def generate_nuget() -> None:
    assets_path = ROOT / "tools" / "osu-pp-bridge" / "obj" / "project.assets.json"
    if not assets_path.exists():
        raise SystemExit(
            f"missing {assets_path}; build/publish the bridge first so NuGet assets exist"
        )
    assets = json.loads(assets_path.read_text(encoding="utf-8"))
    nuget_root = Path(
        os.environ.get("NUGET_PACKAGES")
        or (Path(os.environ.get("USERPROFILE", "")) / ".nuget" / "packages")
    )
    NUGET_LICENSES.mkdir(parents=True, exist_ok=True)

    rows = []
    for key in sorted(assets.get("libraries", {})):
        if key.startswith("runtime."):
            continue  # .NET runtime is covered separately
        name, version = key.split("/", 1)
        base = nuget_root / name.lower() / version
        nuspecs = list(base.glob("*.nuspec")) if base.exists() else []
        if not nuspecs:
            rows.append(
                f"| {_md(name)} | {_md(version)} | — | — | — | missing nuspec | — |"
            )
            continue
        raw = nuspecs[0].read_text(encoding="utf-8", errors="ignore")

        def tag(label: str) -> str:
            match = re.search(rf"<{label}>(.*?)</{label}>", raw, re.S)
            return _md(match.group(1)) if match else ""

        authors = tag("authors")
        copyright_text = tag("copyright")
        project_url = tag("projectUrl")
        license_url = tag("licenseUrl")
        expr_match = re.search(r'<license type="expression">([^<]+)</license>', raw)
        file_match = re.search(r'<license type="file">([^<]+)</license>', raw)
        expression = expr_match.group(1).strip() if expr_match else ""
        license_file = file_match.group(1).strip() if file_match else ""

        html_license = ""
        file_cell = "—"
        if expression:
            text_name = STANDARD_TEXTS.get(expression, "")
            html_license = f"{expression}" + (f" ([text]({text_name}))" if text_name else "")
        elif license_file:
            source = base / license_file
            dest = NUGET_LICENSES / f"{_safe(name)}-{_safe(version)}-{_safe(source.name)}"
            if source.is_file():
                shutil.copy2(source, dest)
                file_cell = f"`nuget/{dest.name}`"
            html_license = f"license file `{license_file}`"
        elif name in CUSTOM_NUGET_LICENSES:
            label, filename = CUSTOM_NUGET_LICENSES[name]
            html_license = label
            if filename:
                source = LICENSES / filename
                if source.is_file():
                    file_cell = f"`{filename}`"
            # Microsoft's old packages carry the license inside the package.
            if name in {"Microsoft.NETCore.Platforms", "NETStandard.Library"}:
                source = base / "dotnet_library_license.txt"
                if source.is_file():
                    dest = NUGET_LICENSES / f"{_safe(name)}-{_safe(version)}-dotnet_library_license.txt"
                    shutil.copy2(source, dest)
                    file_cell = f"`nuget/{dest.name}`"
        else:
            html_license = "not declared in NuGet metadata"
            if license_url:
                html_license += f" (license URL: {_md(license_url)})"

        rows.append(
            "| "
            + " | ".join(
                [
                    _md(name),
                    _md(version),
                    authors or "—",
                    copyright_text or "—",
                    html_license or "—",
                    file_cell,
                    _md(project_url) or "—",
                ]
            )
            + " |"
        )

    lines = [
        "# Bundled NuGet packages (inside osu-pp-bridge.exe)",
        "",
        "The self-contained `osu-pp-bridge.exe` embeds the packages resolved for",
        "`tools/osu-pp-bridge/osu-pp-bridge.csproj` (ppy.osu.Game 2026.1204.0 and",
        "its transitive dependencies). The table is generated from the NuGet cache",
        "and `project.assets.json`; package license files are copied under",
        "`licenses/nuget/` and standard texts are in `licenses/`.",
        "",
        "| Package | Version | Authors | Copyright | License | License file | Project |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        "## Runtime and notices that are not NuGet packages",
        "",
        "- The self-contained .NET runtime is licensed under the MIT License; see",
        "  `licenses/dotnet-runtime-LICENSE.txt`.",
        "- Packages whose NuGet metadata has no SPDX expression are called out above;",
        "  their declared license URL / project URL should be reviewed before a",
        "  commercial release.",
        "",
        "## Paths whose license metadata deserves special attention",
        "",
        "- `ppy.osu.Game.Resources`: Creative Commons Attribution-NonCommercial 4.0",
        "  (see `licenses/CC-BY-NC-4.0.txt`). **This is a non-commercial asset",
        "  dependency of the official pp bridge.**",
        "- `SixLabors.ImageSharp`, `Fody`, `MongoDB.Bson`, `SQLite`, `SharpFNT`,",
        "  `StbiSharp`, `ppy.ManagedBass.*`: license files are copied individually",
        "  under `licenses/nuget/`; don't replace them with a generic SPDX text.",
        "- `OpenTabletDriver*` (LGPL-3.0-or-later) and `TagLibSharp`",
        "  (LGPL-2.1-only): LGPL texts are in `licenses/`.",
        "",
    ]
    (LICENSES / "NUGET-PACKAGES.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    LICENSES.mkdir(parents=True, exist_ok=True)
    generate_python()
    generate_nuget()
    print("wrote", LICENSES / "PYTHON-PACKAGES.md")
    print("wrote", LICENSES / "NUGET-PACKAGES.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
