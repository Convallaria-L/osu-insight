"""Qt application entry point (native desktop window, no browser)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def create_application(argv: list[str] | None = None):
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from app.config import ROOT, settings
    from desktop import i18n, theme

    theme.set_theme(getattr(settings, "theme", "dark"))
    i18n.set_language(getattr(settings, "language", "zh_CN"))

    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 9))
    app.setStyleSheet(theme.qss())
    icon_path = ROOT / "docs" / "osu-insight.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    return app


def _install_excepthook() -> None:
    import logging

    from desktop.i18n import t as tr

    log = logging.getLogger("osu_insight.desktop")

    def hook(exc_type, exc, tb) -> None:
        log.error("unhandled UI exception", exc_info=(exc_type, exc, tb))
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    tr("osu-insight 出错"),
                    f"{exc_type.__name__}: {exc}"
                    + tr("\n\n详情见数据目录下的 logs/app.log。"),
                )
        except Exception:  # noqa: BLE001 - never loop on an error dialog
            pass

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QMessageBox

    from desktop.i18n import t as tr

    app = create_application(argv)
    _install_excepthook()
    try:
        from app.local_api import LocalApi
        from desktop.main_window import MainWindow

        api = LocalApi()
        window = MainWindow(api)
        window.show()
        return app.exec()
    except Exception as exc:  # noqa: BLE001 - show something useful in windowed builds
        import logging
        import traceback

        logging.getLogger("osu_insight.desktop").error(
            "desktop startup failed\n%s", traceback.format_exc()
        )
        QMessageBox.critical(
            None,
            tr("osu-insight 启动失败"),
            f"{exc}" + tr("\n\n详情见 logs/app.log"),
        )
        return 1


def _pump(app, milliseconds: int = 350) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def selftest(out_dir: str) -> int:
    """Render a few screens to PNG without showing a real window.

    Used by build verification: ``python run_app.py --qt-selftest <dir>``.
    Forces the offscreen Qt platform and Windows fonts so it also works on
    headless build agents.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
    from functools import partial
    from tempfile import TemporaryDirectory
    from time import monotonic

    from app.local_api import LocalApi
    from desktop.main_window import MainWindow
    from desktop.mod_dialog import ModFilterDialog
    from desktop.setup_dialog import SetupDialog

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    app = create_application(["osu-insight-selftest"])

    def capture(widget, name: str) -> None:
        _pump(app, 120)
        if not widget.grab().save(str(out / f"{name}.png")):
            raise OSError(f"Could not save {name}.png")

    # Exercise the same background jobs as a clean install without touching
    # a real player's database or marking another running job as stale.
    with TemporaryDirectory(prefix="osu-insight-test-") as temp:
        api = LocalApi(database_path=str(Path(temp) / "test.db"))
        window = MainWindow(api)
        window.resize(1340, 960)
        window.show()
        try:
            capture(window, "home")
            settings = SetupDialog(window, api)
            settings.show()
            capture(settings, "setup")
            settings.reject()

            window.demo_button.click()
            deadline = monotonic() + 10
            while window.stack.currentWidget() is window.loading_page and monotonic() < deadline:
                _pump(app, 50)
            if window.stack.currentWidget() is not window.dashboard_page:
                raise RuntimeError(window.error_label.text() or "Demo timed out")
            capture(window, "demo")
            window._find_map()
            capture(window, "top")

            dialog = ModFilterDialog(
                window, window.data, query=partial(api.player_mod_filter, "demo_player")
            )
            dialog.show()
            dialog._set_pick("HD", "in")
            capture(dialog, "mod_dialog")
            dialog.apply_button.click()
            deadline = monotonic() + 5
            while dialog.isVisible() and dialog._busy and monotonic() < deadline:
                _pump(app, 30)
            if not dialog.filter_result:
                raise RuntimeError(dialog.message.text() or "Mod filtering timed out")

            players = api.local_players()
            if players:
                player_id = players[0].get("id")
                payload = api.local_payload("official", str(player_id))
                window._render_dashboard(payload)
                capture(window, "local")
        finally:
            window.close()
            _pump(app, 100)
    print(f"qt selftest screenshots: {out}")
    return 0
