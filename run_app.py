"""Desktop launcher for osu-insight.

Usage (development):
    python run_app.py
    python run_app.py --web --port 8010 --no-browser
    python run_app.py --cli import-lazer --list-players

Frozen EXE (PyInstaller):
    osu-insight.exe                 -> sync resources and open the Qt desktop
    osu-insight.exe --web           -> start the loopback server and open a browser
    osu-insight.exe --cli import-all --player 123   -> internal local import
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_DIR = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent


def _home_dir() -> Path:
    override = os.environ.get("OSU_INSIGHT_HOME")
    if override:
        return Path(override)
    if FROZEN:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "osu-insight"
    return Path(__file__).resolve().parent


HOME = _home_dir().resolve()
os.environ["OSU_INSIGHT_HOME"] = str(HOME)
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")


def _log(message: str) -> None:
    print(message, flush=True)
    try:
        logs = HOME / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "launcher.log").open("a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def _ensure_stdio() -> None:
    """Windowed builds have no console: send stdout/stderr to logs/app.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        logs = HOME / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        handle = (logs / "app.log").open("a", encoding="utf-8", buffering=1)
    except OSError:
        return
    if sys.stdout is None:
        sys.stdout = handle
    if sys.stderr is None:
        sys.stderr = handle


def _configure_logging() -> None:
    """Frozen windowed builds: log to HOME/logs/app.log (and stderr if present)."""
    if not FROZEN:
        return
    import logging

    logs = HOME / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.FileHandler(logs / "app.log", encoding="utf-8")
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _copy_tree(source: Path, target: Path, *, overwrite: bool) -> None:
    if not source.exists():
        return
    target.mkdir(parents=True, exist_ok=True)
    for item in source.rglob("*"):
        if item.is_dir():
            (target / item.relative_to(source)).mkdir(parents=True, exist_ok=True)
            continue
        destination = target / item.relative_to(source)
        if destination.exists() and not overwrite:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, destination)


def _copy_file(source: Path, target: Path, *, overwrite: bool) -> None:
    if not source.exists():
        return
    if target.exists():
        if not overwrite:
            return
        # New builds of the ~193 MB bridge EXE can have exactly the same byte
        # size, so compare size AND modification time (copy2 preserves mtime).
        # This still replaces same-size new engines but skips the expensive
        # 193 MB copy on every normal launch.
        try:
            src, dst = source.stat(), target.stat()
            if src.st_size == dst.st_size and int(src.st_mtime) == int(dst.st_mtime):
                return
        except OSError:
            pass
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _merge_tag_cache(source: Path, target: Path) -> None:
    """Merge the shipped related_tags seed into the runtime cache.

    Existing installs keep their own fetched entries; missing keys are filled
    from the build's seed (and empty old entries are upgraded), so new tag
    coverage reaches existing installations without re-analysis.
    """
    if not source.exists():
        return
    try:
        seed = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    existing: dict = {}
    if target.exists():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}
    changed = False
    for key, value in seed.items():
        if key not in existing or (not existing.get(key) and value):
            existing[key] = value
            changed = True
    if changed or not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)


def prepare_home() -> None:
    """Create the writable home and sync bundled resources into it (frozen only)."""
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "data").mkdir(parents=True, exist_ok=True)
    (HOME / "logs").mkdir(parents=True, exist_ok=True)
    if not FROZEN:
        return

    # App resources that must track the EXE version.
    _copy_tree(RESOURCE_DIR / "web", HOME / "web", overwrite=True)
    _copy_tree(RESOURCE_DIR / "demo", HOME / "demo", overwrite=True)
    _copy_file(RESOURCE_DIR / "docs" / "schema.sql", HOME / "docs" / "schema.sql", overwrite=True)
    _copy_file(RESOURCE_DIR / "docs" / "osu-insight.ico", HOME / "docs" / "osu-insight.ico", overwrite=True)

    # Official pp engine (self-contained EXE; no .NET runtime needed).
    _copy_file(
        RESOURCE_DIR / "tools" / "osu-pp-bridge" / "osu-pp-bridge.exe",
        HOME / "tools" / "osu-pp-bridge" / "osu-pp-bridge.exe",
        overwrite=True,
    )

    # Public builds do not redistribute .osu beatmap files; only the small
    # related_tags metadata seed is shipped. Beatmaps are resolved from the
    # local lazer/stable installation or downloaded on demand.
    _merge_tag_cache(
        RESOURCE_DIR / "data" / "related_tags.json",
        HOME / "data" / "related_tags.json",
    )


def _run_cli(argv: list[str]) -> int:
    _, _, command, *rest = argv
    try:
        prepare_home()
        if command == "import-lazer":
            sys.argv = ["import_lazer.py", *rest]
            from scripts import import_lazer

            return int(import_lazer.main() or 0)
        if command == "import-all":
            sys.argv = ["import_all_players.py", *rest]
            from scripts import import_all_players

            return int(import_all_players.main() or 0)
        print(f"unknown --cli command: {command}", file=sys.stderr)
        return 2
    except SystemExit:
        raise
    except BaseException:
        detail = traceback.format_exc()
        try:
            log_dir = HOME / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "cli_error.log").write_text(
                f"command: {argv!r}\n{detail}\n", encoding="utf-8"
            )
        except OSError:
            pass
        try:
            print(detail, file=sys.stderr)
        except Exception:
            pass
        return 1


def _existing_instance(port: int) -> bool:
    """True when ``port`` already serves osu-insight with this same home."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/v1/meta", timeout=1.5
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return False
    if payload.get("name") != "osu-insight":
        return False
    home = payload.get("home")
    if home and Path(home).resolve() != HOME:
        return False
    return True


def _port_free(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    _ensure_stdio()
    _configure_logging()
    if len(sys.argv) >= 3 and sys.argv[1] == "--cli":
        return _run_cli(sys.argv)

    prepare_home()

    if "--qt-selftest" in sys.argv:
        index = sys.argv.index("--qt-selftest")
        target = sys.argv[index + 1] if len(sys.argv) > index + 1 else str(HOME / "selftest")
        from desktop.app import selftest

        return selftest(target)

    options = sys.argv[1:]

    # Default: native Qt window (no browser, no HTTP server, no port).
    if "--web" not in options:
        from app.config import APP_VERSION as version

        _log(f"osu-insight {version} 桌面版启动 | home={HOME}")
        try:
            from desktop.app import main as qt_main

            return qt_main([])
        except Exception as exc:  # noqa: BLE001 - last-resort message for windowed builds
            import traceback

            _log("桌面版启动失败:\n" + traceback.format_exc())
            try:
                from PySide6.QtWidgets import QApplication, QMessageBox

                app = QApplication.instance() or QApplication([])
                QMessageBox.critical(None, "osu-insight 启动失败", f"{exc}\n\n详情见 logs/app.log")
            except Exception:  # noqa: BLE001
                pass
            return 1

    # Optional web front-end: FastAPI + browser (kept for debugging / fallback).
    no_browser = "--no-browser" in options
    port_override: int | None = None
    if "--port" in options:
        try:
            port_override = int(options[options.index("--port") + 1])
        except (IndexError, ValueError):
            pass

    from app.config import APP_VERSION, settings

    base_port = port_override or settings.port
    port = base_port
    for candidate in range(base_port, base_port + 20):
        if _existing_instance(candidate):
            url = f"http://127.0.0.1:{candidate}/"
            _log(f"osu-insight 已在运行: {url}")
            if not no_browser:
                webbrowser.open(url)
            return 0
        if _port_free(candidate):
            port = candidate
            break
    else:
        _log("没有可用端口（8000-8019 均被占用）")
        return 1

    import uvicorn

    from app.main import app

    url = f"http://127.0.0.1:{port}/"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)

    def _open_browser() -> None:
        if no_browser:
            return
        for _ in range(240):
            if server.started:
                break
            time.sleep(0.25)
        _log(f"osu-insight {APP_VERSION} 已启动: {url}")
        _log("关闭此窗口即可退出程序。")
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - browser failure must not stop the server
            pass

    _log(f"osu-insight {APP_VERSION} | home={HOME} | port={port}")
    threading.Thread(target=_open_browser, daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    return 0


def _entry() -> int:
    """Top-level guard: PyInstaller windowed builds otherwise show a blocking
    'Failed to execute script' dialog for unhandled exceptions (bad for CLI
    sub-commands and build agents)."""
    try:
        return main()
    except SystemExit:
        raise
    except Exception:
        import traceback

        detail = traceback.format_exc()
        try:
            logs = HOME / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            with (logs / "app.log").open("a", encoding="utf-8") as handle:
                handle.write(detail)
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(_entry())
