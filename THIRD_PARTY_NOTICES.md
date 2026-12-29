# Third-party notices

osu-insight is an unofficial, non-commercial fan project. It is not affiliated
with, endorsed by, or sponsored by ppy Pty Ltd or the osu! team. "osu!" and
related marks and assets belong to their respective owners.

The project's own source code is licensed under the **MIT License**; see
[`LICENSE`](LICENSE). Third-party components remain under their own licenses.
This file is a notice and an index, not legal advice. Review the complete
license texts and the special notes below before publishing a release.

## Detailed inventories

| Component | Inventory / license location |
|---|---|
| Qt for Python / PySide6 | [`licenses/QT-NOTICE.md`](licenses/QT-NOTICE.md), [`licenses/QT-THIRD-PARTY.md`](licenses/QT-THIRD-PARTY.md), `QT-THIRD-PARTY.html`, `licenses/LGPL-3.0.txt`, `licenses/GPL-2.0-only.txt`, `licenses/GPL-3.0.txt` |
| Bundled Python distributions | [`licenses/PYTHON-PACKAGES.md`](licenses/PYTHON-PACKAGES.md), files under `licenses/python/` |
| Bundled NuGet packages in `osu-pp-bridge.exe` | [`licenses/NUGET-PACKAGES.md`](licenses/NUGET-PACKAGES.md), files under `licenses/nuget/` |
| .NET runtime | `licenses/dotnet-runtime-LICENSE.txt` (MIT) |
| Python runtime | `licenses/PSF-2.0.txt` (PSF License) |
| PyInstaller bootloader | `licenses/PyInstaller-COPYING.txt` (GPLv2-or-later with the PyInstaller exception) |
| osu! assets / metadata / demo | [`licenses/OSU-ASSETS.md`](licenses/OSU-ASSETS.md) |
| Standard texts | `licenses/MIT.txt`, `Apache-2.0.txt`, `BSD-2-Clause.txt`, `BSD-3-Clause.txt`, `LGPL-2.1-only.txt`, `LGPL-3.0.txt`, `GPL-2.0-only.txt`, `GPL-3.0.txt`, `MPL-2.0.txt`, `PSF-2.0.txt`, `CC-BY-NC-4.0.txt` |

## osu! / ppy.osu.Game (MIT)

The bundled official pp engine (`tools/osu-pp-bridge/osu-pp-bridge.exe`) is
built on `ppy.osu.Game`, `ppy.osu.Framework` and related packages:

```
Copyright (c) 2025 ppy Pty Ltd <contact@ppy.sh>.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Project: <https://github.com/ppy/osu>  
License: <https://github.com/ppy/osu/blob/master/LICENCE>

### Non-commercial resource dependency

The bridge's dependency `ppy.osu.Game.Resources` is **Creative Commons
Attribution-NonCommercial 4.0** (`CC-BY-NC-4.0`); see
`licenses/CC-BY-NC-4.0.txt`. The official pp bridge therefore includes
non-commercial assets. Do not use this release commercially without reviewing
that dependency and obtaining any necessary permissions.

The self-contained engine also includes the .NET runtime and NuGet dependencies
(for example Newtonsoft.Json, Realm, SixLabors.ImageSharp and others) under
their respective licenses. The full resolved list and copied package license
files are in [`licenses/NUGET-PACKAGES.md`](licenses/NUGET-PACKAGES.md). The
bridge was built from `tools/osu-pp-bridge/osu-pp-bridge.csproj`; that project
file and the NuGet package notices should travel with any source release.

## Qt for Python / PySide6

PySide6/shiboken6 can be used under **LGPL-3.0-only**, **GPL-2.0-only** or
**GPL-3.0-only** (or a commercial Qt license). This release uses the LGPL-3.0
option. Qt libraries are shipped as separate, replaceable DLLs under
`_internal/PySide6` and `_internal/shiboken6`.

Read [`licenses/QT-NOTICE.md`](licenses/QT-NOTICE.md) for Qt copyright/source
information and the distributor obligations. The release includes Qt's
third-party attributions (`QT-THIRD-PARTY.md` / `QT-THIRD-PARTY.html`, 27 Qt
modules / 279 components) and a written source offer:

> Written offer for the corresponding source code of the Qt/PySide6 components
> used in this release: contact **18657108780@163.com**.

The offer is valid for at least three years from distribution; see the notice
for the official Qt/PySide6 source locations. The bundled Qt modules remain a
subset of Qt's full attribution list, so review the Qt source archive for the
individual component license texts before distributing.

## Python and packed runtime dependencies

The table in [`licenses/PYTHON-PACKAGES.md`](licenses/PYTHON-PACKAGES.md) lists
the distributions included in the current build (or PyInstaller bootloader).
Their license files are copied under `licenses/python/`. The release also
includes the Python runtime (PSF License) and the PyInstaller bootloader
(GPLv2-or-later with the PyInstaller exception; see
`licenses/PyInstaller-COPYING.txt`).

## Data and assets

- Lazer-style rank badges under `web/icons/grades/` are generated by osu-insight
  following ppy/osu's MIT-licensed `DrawableRank`; see [`licenses/OSU-ASSETS.md`](licenses/OSU-ASSETS.md).
- Mod icons under `web/icons/mods/` come from the osu! wiki and remain the
  property of ppy Pty Ltd / their respective owners. They are included for
  identification only; see [`licenses/OSU-ASSETS.md`](licenses/OSU-ASSETS.md).
- The optional demo bundle uses public beatmap metadata and synthetic scores.
- `data/related_tags.json` is a cache of public beatmap-page metadata; it can
  be regenerated with `scripts/fetch_related_tags.py`.
- Beatmap `.osu` files are **not** included in the release. At runtime they are
  resolved from the user's local osu! installation or downloaded on demand and
  cached locally.
- Player data is fetched through the user's own osu! API credentials and stored
  locally under `%LOCALAPPDATA%\osu-insight`. No API credentials, local score
  databases, or player analyses are included in the release archive.

osu! API and website usage must follow osu!'s terms and rate limits (at most
60 requests per minute, and no repeated requests for the same user/beatmap
within one minute). Do not deploy data derived from `data.ppy.sh` without
contacting `contact@ppy.sh`; this application does not bundle or query
`data.ppy.sh`.

## Maintaining this notice bundle

- Python inventory: `scripts/generate_third_party_notices.py`
- NuGet inventory: same script, from `tools/osu-pp-bridge/obj/project.assets.json`
  and the local NuGet cache.
- After upgrading dependencies, re-run the generator and review the special-case
  files under `licenses/` (especially `QT-NOTICE.md` and `OSU-ASSETS.md`).
