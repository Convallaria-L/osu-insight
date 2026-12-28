# Qt / PySide6 notice

The desktop release bundles Qt for Python (PySide6) and Qt libraries, currently
**Qt / PySide6 6.12.1** (selected modules) with **shiboken6 6.12.1**.

Copyright (C) The Qt Company Ltd. and other Qt contributors.

PySide6 and shiboken6 are offered under the **LGPL-3.0-only**, **GPL-2.0-only**
or **GPL-3.0-only** options (or a commercial Qt license). This project uses the
LGPL-3.0 option. The Qt libraries are shipped as separate, replaceable DLLs in
`_internal/PySide6` and `_internal/shiboken6`.

License texts included in this release:

- `LGPL-3.0.txt`
- `GPL-2.0-only.txt`
- `GPL-3.0.txt`

## Qt third-party code attributions

Qt itself contains third-party components under their own licenses. The
release includes the official Qt 6.12 attribution list and an HTML snapshot:

- `QT-THIRD-PARTY.md` (readable list, 27 Qt modules / 279 components)
- `QT-THIRD-PARTY.html` (snapshot of
  <https://doc.qt.io/qt-6/licenses-used-in-qt.html>)

The bundled Qt modules are a subset of that complete upstream list. Review the
individual component license texts in the Qt source distribution when
redistributing; this list identifies the components and their licenses.

## Source and written offer

Qt 6.12.1 corresponding source is available from the official Qt archives:

- <https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/>
- PySide6 source: <https://code.qt.io/cgit/pyside/pyside-setup.git/>

**Written offer for the corresponding source code of the Qt/PySide6 components
used in this release:** contact **18657108780@163.com**. This offer is valid
for at least three years from the date of distribution, as required by the
LGPL.

## Distributor obligations

This file is a notice, not legal advice. Before publicly distributing a build,
the distributor should:

1. include the LGPLv3 / GPL texts (already provided here);
2. include Qt copyright notices and Qt's third-party attributions (provided in
   `QT-THIRD-PARTY.md` / `QT-THIRD-PARTY.html`, plus the Qt source archive);
3. keep the written source offer above available for the required period;
4. keep the Qt libraries in a replaceable form (the onedir layout does).
