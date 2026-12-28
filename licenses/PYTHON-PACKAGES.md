# Bundled Python distributions

These distributions are present in the Windows PyInstaller build (or its
bootloader). Their license files are copied verbatim under `licenses/python/`.
Standard license texts also live in `licenses/`.

| Distribution | Version | License metadata | Included license files |
|---|---|---|---|
| PySide6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | `python/PySide6-6.12.1/LicenseRef-Qt-Commercial.txt` |
| PySide6_Addons | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | `python/PySide6_Addons-6.12.1/LicenseRef-Qt-Commercial.txt` |
| PySide6_Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | `python/PySide6_Essentials-6.12.1/LicenseRef-Qt-Commercial.txt` |
| PySide6_Pdf | 6.12.1.140 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | `python/PySide6_Pdf-6.12.1.140/LicenseRef-Qt-Commercial.txt` |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | `python/shiboken6-6.12.1/LicenseRef-Qt-Commercial.txt` |
| PyYAML | 6.0.3 | MIT | `python/PyYAML-6.0.3/LICENSE` |
| Pygments | 2.21.0 | BSD-2-Clause | `python/Pygments-2.21.0/AUTHORS`<br>`python/Pygments-2.21.0/LICENSE` |
| annotated-doc | 0.0.6 | MIT | `python/annotated-doc-0.0.6/LICENSE` |
| annotated-types | 0.8.0 | MIT | `python/annotated-types-0.8.0/LICENSE` |
| anyio | 4.16.0 | MIT | `python/anyio-4.16.0/LICENSE` |
| certifi | 2026.10.23 | MPL-2.0 | `python/certifi-2026.10.23/LICENSE` |
| click | 8.5.1 | BSD-3-Clause | `python/click-8.5.1/LICENSE.txt` |
| fastapi | 0.162.6 | MIT | `python/fastapi-0.162.6/LICENSE` |
| h11 | 0.16.0 | MIT | `python/h11-0.16.0/LICENSE.txt` |
| httpcore | 1.0.9 | BSD-3-Clause | `python/httpcore-1.0.9/LICENSE.md` |
| httptools | 0.9.0 | MIT | `python/httptools-0.9.0/LICENSE`<br>`python/httptools-0.9.0/LICENSE-MIT`<br>`python/httptools-0.9.0/LICENSE-2` |
| httpx | 0.28.1 | BSD-3-Clause | `python/httpx-0.28.1/LICENSE.md` |
| idna | 3.20 | BSD-3-Clause | `python/idna-3.20/LICENSE.md` |
| opentelemetry-api | 1.45.2 | Apache-2.0 | `python/opentelemetry-api-1.45.2/LICENSE` |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | `python/packaging-26.3/LICENSE`<br>`python/packaging-26.3/LICENSE.APACHE`<br>`python/packaging-26.3/LICENSE.BSD` |
| pydantic | 2.14.3 | MIT | `python/pydantic-2.14.3/LICENSE` |
| pydantic-settings | 2.16.3 | MIT | `python/pydantic-settings-2.16.3/LICENSE` |
| pydantic_core | 2.50.4 | MIT | `python/pydantic_core-2.50.4/LICENSE` |
| pytest | 9.2.0 | MIT | `python/pytest-9.2.0/LICENSE` |
| python-dotenv | 1.2.4 | BSD-3-Clause | `python/python-dotenv-1.2.4/LICENSE` |
| setuptools | 84.2.1 | MIT | `python/setuptools-84.2.1/LICENSE`<br>`python/setuptools-84.2.1/LICENSE-2`<br>`python/setuptools-84.2.1/LICENSE-3`<br>`python/setuptools-84.2.1/LICENSE-4`<br>`python/setuptools-84.2.1/LICENSE-5`<br>`python/setuptools-84.2.1/LICENSE-6`<br>`python/setuptools-84.2.1/LICENSE-7`<br>`python/setuptools-84.2.1/LICENSE-8`<br>`python/setuptools-84.2.1/LICENSE-9`<br>`python/setuptools-84.2.1/LICENSE.APACHE`<br>`python/setuptools-84.2.1/LICENSE.BSD`<br>`python/setuptools-84.2.1/LICENSE-10`<br>`python/setuptools-84.2.1/LICENSE-11`<br>`python/setuptools-84.2.1/LICENSE.txt`<br>`python/setuptools-84.2.1/LICENSE-12`<br>`python/setuptools-84.2.1/NOTICE`<br>`python/setuptools-84.2.1/NOTICE-2` |
| starlette | 1.10.0 | BSD-3-Clause | `python/starlette-1.10.0/LICENSE.md` |
| typing-inspection | 0.4.5 | MIT | `python/typing-inspection-0.4.5/LICENSE` |
| typing_extensions | 4.16.0 | PSF-2.0 | `python/typing_extensions-4.16.0/LICENSE` |
| uvicorn | 0.54.0 | BSD-3-Clause | `python/uvicorn-0.54.0/LICENSE.md` |
| watchfiles | 1.3.0 | MIT | `python/watchfiles-1.3.0/LICENSE` |
| websockets | 17.4 | BSD-3-Clause | `python/websockets-17.4/LICENSE` |

## Python runtime

The embedded Python runtime is distributed under the PSF License
(see `licenses/PSF-2.0.txt`).

## PyInstaller bootloader

PyInstaller's bootloader is GPLv2-or-later with the PyInstaller exception;
see `licenses/PyInstaller-COPYING.txt`. The exception permits building and
distributing bundled applications under other licenses.

## Qt for Python

PySide6/shiboken6 are available under LGPL-3.0-only, GPL-2.0-only or
GPL-3.0-only. See `licenses/QT-NOTICE.md` and the Qt license texts in
`licenses/`.
