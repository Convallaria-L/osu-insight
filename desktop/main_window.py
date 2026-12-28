"""Native desktop main window for osu-insight (Qt Widgets)."""

from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QRadialGradient
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import setup as setup_state
from app.analysis.mod_filter import split_mods, without_classic
from app.config import ROOT, save_settings
from app.services import LOCAL_PLAYERS_DIR
from desktop import i18n, theme, widgets
from desktop.i18n import LANGUAGES, current_language, language_name, set_language
from desktop.i18n import t as tr, t_dynamic
from desktop.mod_dialog import ModFilterDialog, PlatformDialog
from desktop.setup_dialog import SetupDialog
from desktop.widgets import fmt_date, fmt_int, fmt_pp, label

ROLE = Qt.ItemDataRole.UserRole


def _css_color(value: str) -> QColor:
    """Parse '#rrggbb' or 'rgba(r, g, b, a)' into QColor."""
    text = str(value).strip()
    if text.startswith("rgba("):
        try:
            parts = [part.strip() for part in text[5:-1].split(",")]
            return QColor(int(parts[0]), int(parts[1]), int(parts[2]), int(round(float(parts[3]) * 255)))
        except (ValueError, IndexError):
            return QColor(0, 0, 0, 0)
    return QColor(text)


class _GlowBackground(QWidget):
    """Page background with the subtle pink/blue/green glows of the HTML UI."""

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(theme.BG))
        width, height = max(1, self.width()), max(1, self.height())

        def glow(cx: float, cy: float, radius: float, value: str) -> None:
            color = _css_color(value)
            if color.alpha() == 0:
                return
            clear = QColor(color)
            clear.setAlpha(0)
            gradient = QRadialGradient(QPointF(cx, cy), max(1.0, radius))
            gradient.setColorAt(0.0, color)
            gradient.setColorAt(0.62, clear)
            gradient.setColorAt(1.0, clear)
            painter.fillRect(self.rect(), gradient)

        glow(width * 0.12, -height * 0.08, width * 0.58, theme.GLOW_PINK)
        glow(width * 0.92, height * 0.04, width * 0.50, theme.GLOW_BLUE)
        glow(width * 0.50, height * 1.10, width * 0.55, theme.GLOW_GREEN)
        painter.end()


class _ClickableFrame(QWidget):
    """Plain clickable widget (used for the brand, which needs rich-text parts)."""

    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, api, *, auto_setup: bool = True) -> None:
        super().__init__()
        self.api = api
        self.data: dict | None = None
        self.current_kind = "api"
        self.current_user = ""
        self.local_players: list[dict] = []
        self.local_mode = "official"
        self.local_player: str | int | None = None
        self.mod_include: list[str] = []
        self.mod_exclude: list[str] = []
        self.filter_result: dict | None = None
        self.filter_card: QFrame | None = None
        self._job_id: str | None = None
        self._poll_timer: QTimer | None = None
        self._after_job = None
        self._retry_action = None
        self._sort_key = "pp"
        self._sort_dir = -1
        self._top_holder: QVBoxLayout | None = None
        self._setup_dialog: SetupDialog | None = None
        self._first_setup_pending = False
        self._loading_title_raw = ""
        self._loading_msg_raw = ""
        self._error_source = ""
        self._previous_prefs: dict[str, str] = {}
        # API avatar download / cache (local players keep the initials avatar).
        self._network = QNetworkAccessManager(self)
        self._avatar_label: QLabel | None = None
        self._avatar_url = ""
        self._avatar_pending: set[str] = set()
        self._avatar_failed: set[str] = set()

        self.setWindowTitle("osu-insight")
        self.resize(1340, 960)
        self.setMinimumSize(1120, 760)
        self._build_ui()
        self._refresh_local_players()
        self._update_meta()
        self._show_home()
        if auto_setup:
            QTimer.singleShot(150, self._maybe_first_run_setup)

    # ------------------------------------------------------------------ UI shell
    def _build_ui(self) -> None:
        root = _GlowBackground()
        root.setObjectName("glowRoot")
        self.background = root
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # topbar
        topbar = QWidget()
        topbar.setObjectName("topbar")
        self.topbar = topbar
        topbar.setStyleSheet(
            f"QWidget#topbar {{ background: {theme.TOPBAR_BG}; border-bottom: 1px solid {theme.LINE}; }}"
        )
        bar = QHBoxLayout(topbar)
        bar.setContentsMargins(36, 12, 36, 12)
        bar.setSpacing(12)
        self.brand_button = _ClickableFrame()
        self.brand_button.setObjectName("brandWidget")
        self.brand_button.setCursor(Qt.CursorShape.PointingHandCursor)
        brand_layout = QHBoxLayout(self.brand_button)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(8)
        brand_text = label(
            f"osu!<span style='color:{theme.PINK};'>insight</span>", role="brand"
        )
        brand_text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand_layout.addWidget(brand_text)
        beta = QLabel("beta")
        beta.setProperty("role", "brandBadge")
        beta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand_layout.addWidget(beta)
        self.brand_button.clicked.connect(self._show_home)
        bar.addWidget(self.brand_button)

        self.theme_button = QPushButton(self._theme_button_text())
        self.theme_button.setProperty("role", "topbarButton")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.setToolTip(
            tr("切换到浅色模式") if theme.current_theme() == "dark" else tr("切换到深色模式")
        )
        self.theme_button.clicked.connect(self._toggle_theme)
        bar.addWidget(self.theme_button)

        self.language_button = QPushButton(f"{language_name()} ▼")
        self.language_button.setProperty("role", "topbarButton")
        self.language_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.language_button.setToolTip(tr("界面语言"))
        self.language_button.setMenu(self._build_language_menu())
        bar.addWidget(self.language_button)
        bar.addStretch(1)
        self.meta_label = label("加载中…", role="muted")
        bar.addWidget(self.meta_label)
        self.settings_button = QPushButton("设置")
        self.settings_button.setProperty("role", "topbarButton")
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.clicked.connect(self._open_setup)
        bar.addWidget(self.settings_button)
        self.close_button = QPushButton("✕")
        self.close_button.setProperty("role", "closeBig")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip("返回主页")
        self.close_button.clicked.connect(self._show_home)
        self.close_button.setVisible(False)
        bar.addWidget(self.close_button)
        outer.addWidget(topbar)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self.home_page = self._build_home_page()
        self.loading_page = self._build_loading_page()
        self.error_page = self._build_error_page()
        self.dashboard_page = self._build_dashboard_page()
        for page in (self.home_page, self.loading_page, self.error_page, self.dashboard_page):
            self.stack.addWidget(page)

        footer = QHBoxLayout()
        footer.setContentsMargins(36, 6, 36, 10)
        footer.addWidget(label("osu! insight · local first", role="footnote"))
        footer.addStretch(1)
        footer.addWidget(label("数据来自 osu! API v2 · 估算值均标注可信度", role="footnote"))
        outer.addLayout(footer)
        widgets.localize_buttons(self)

    # ------------------------------------------------------------- preferences
    def _theme_button_text(self) -> str:
        return tr("浅色") if theme.current_theme() == "dark" else tr("深色")

    def _toggle_theme(self) -> None:
        new_theme = "light" if theme.current_theme() == "dark" else "dark"
        theme.set_theme(new_theme)
        try:
            save_settings(self.api.settings, theme=new_theme)
        except Exception:  # noqa: BLE001 - preference save must not break the UI
            pass
        app = QApplication.instance()
        self.setUpdatesEnabled(False)
        try:
            if app is not None:
                app.setStyleSheet(theme.qss())
            self._apply_theme_in_place()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _home_title_html(self) -> str:
        return (
            f"<span style='color:{theme.TEXT};font-size:54px;font-weight:800;'>{tr('查询玩家的')}</span>"
            f"<span style='color:{theme.PINK};font-size:54px;font-weight:800;'>{tr('成绩与实力')}</span>"
        )

    def _apply_theme_in_place(self) -> None:
        """Retheme without recreating the shell (faster, no window flicker)."""
        self.setUpdatesEnabled(False)
        try:
            self.topbar.setStyleSheet(
                f"QWidget#topbar {{ background: {theme.TOPBAR_BG}; border-bottom: 1px solid {theme.LINE}; }}"
            )
            self.background.update()
            self.theme_button.setText(self._theme_button_text())
            self.theme_button.setToolTip(
                tr("切换到浅色模式") if theme.current_theme() == "dark" else tr("切换到深色模式")
            )
            if getattr(self, "home_title", None) is not None:
                self.home_title.setText(self._home_title_html())
            if self.stack.currentWidget() is self.dashboard_page and self.data is not None:
                self._render_dashboard(self.data, keep_scroll=True)
            else:
                self.update()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _render_dashboard_guarded(self, payload: dict, *, keep_scroll: bool = False) -> None:
        """Render the dashboard without intermediate repaints/flicker."""
        self.setUpdatesEnabled(False)
        try:
            self._render_dashboard(payload, keep_scroll=keep_scroll)
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _cached_local_payload(self) -> dict | None:
        """Return cached local data when the lazer Realm / stable db is unchanged."""
        if not self.local_players:
            return None
        player_id = self.local_player or self.local_players[0].get("id")
        if player_id is None:
            return None
        payload_path = LOCAL_PLAYERS_DIR / str(player_id) / "official.json"
        if not payload_path.exists():
            return None
        try:
            payload_mtime = payload_path.stat().st_mtime
            paths = setup_state.local_paths()
            sources = [
                Path(paths["lazer"]["path"]),
                Path(paths["stable"]["path"]) / "scores.db",
            ]
            if any(
                source.exists() and source.stat().st_mtime > payload_mtime + 2.0
                for source in sources
            ):
                return None
            payload = self.api.local_payload("official", str(player_id))
        except Exception:  # noqa: BLE001 - fall back to a full import
            return None
        if not payload or not payload.get("top_plays"):
            return None
        self.local_player = player_id
        return payload

    def _build_language_menu(self) -> QMenu:
        menu = QMenu(self)
        current = current_language()
        for code, name in LANGUAGES:
            action = menu.addAction(("● " if code == current else "　 ") + name)
            action.triggered.connect(lambda _checked=False, c=code: self._set_language(c))
        return menu

    def _set_language(self, code: str) -> None:
        if code == current_language():
            return
        set_language(code)
        try:
            save_settings(self.api.settings, language=code)
        except Exception:  # noqa: BLE001
            pass
        self.setUpdatesEnabled(False)
        try:
            self._rebuild_for_preferences()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _rebuild_for_preferences(self) -> None:
        """Rebuild the whole window in the new theme/language, keeping state."""
        was_loading = self.stack.currentWidget() is self.loading_page
        was_error = self.stack.currentWidget() is self.error_page
        was_dashboard = self.stack.currentWidget() is self.dashboard_page
        home_text = self.user_input.text()
        scroll_value = self.dash_scroll.verticalScrollBar().value()
        loading_progress = self.progress.value()
        self._build_ui()
        self._refresh_local_players()
        self._update_meta()
        # Do NOT call _show_home() here: it stops the job poller.  A theme or
        # language switch during an analysis/import must keep polling.
        if was_loading:
            self._show_loading(self._loading_title_raw, self._loading_msg_raw, loading_progress / 100)
            self.progress.setValue(loading_progress)
        elif was_error:
            self._show_error(self._error_source)
        elif was_dashboard and self.data is not None:
            self._render_dashboard(self.data)
            QTimer.singleShot(
                0, lambda: self.dash_scroll.verticalScrollBar().setValue(scroll_value)
            )
        else:
            self._show_home()
            if home_text:
                self.user_input.setText(home_text)

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(1)
        kicker = label(
            f"<span style='letter-spacing:2.5px;'>{tr('OSU! INSIGHT · 玩家成绩查询与分析')}</span>",
            role="heroKicker",
        )
        kicker.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(kicker)
        title = QLabel(self._home_title_html())
        self.home_title = title
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)
        subtitle = label(
            "输入 osu! 用户名，拉取官方 best 200，用官方 ppy.osu.Game 引擎重算 pp，"
            "拆解三维技能、Mods、Tags 与分布。",
            role="heroSub",
            wrap=True,
        )
        subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        # Keep the label full-width (no max-width): a narrower label in a VBox
        # starts at the left edge, which made the small text above the search
        # box look off-centre (and clipped when aligned with AlignHCenter).
        layout.addWidget(subtitle)
        layout.addSpacing(6)

        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        search_row.addStretch(1)
        self.user_input = QLineEdit()
        self.user_input.setObjectName("homeInput")
        self.user_input.setPlaceholderText(tr("输入 osu! 用户名，例如 @mrekk"))
        self.user_input.setMinimumWidth(520)
        self.user_input.setMaximumWidth(660)
        self.user_input.returnPressed.connect(self._search)
        search_row.addWidget(self.user_input, 4)
        self.search_button = QPushButton("搜索")
        self.search_button.setProperty("role", "bigPrimary")
        self.search_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_button.clicked.connect(self._search)
        search_row.addWidget(self.search_button)
        search_row.addStretch(1)
        layout.addLayout(search_row)
        layout.addSpacing(4)

        local_row = QVBoxLayout()
        local_row.setSpacing(6)
        self.local_button = QPushButton("分析本地成绩")
        self.local_button.setProperty("role", "localBig")
        self.local_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.local_button.setFixedWidth(200)
        self.local_button.clicked.connect(self._analyze_local)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(self.local_button)
        wrap.addStretch(1)
        local_row.addLayout(wrap)
        note = label(
            "读取本机 lazer（client.realm）与 stable（scores.db）的本地成绩，合并后按官方规则重算 pp，显示 Top 200 与平台来源。",
            role="muted",
            wrap=True,
        )
        note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        local_row.addWidget(note)
        layout.addLayout(local_row)
        layout.addSpacing(8)
        hero_note = label("本地运行 · 只读公开数据 · 与 osu! / ppy Pty Ltd 无隶属关系", role="muted")
        hero_note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(hero_note)
        layout.addStretch(1)
        return page

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(1)
        card = QFrame()
        card.setObjectName("card")
        card.setMaximumWidth(640)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(22, 20, 22, 20)
        inner.setSpacing(10)
        self.loading_title = label("正在分析…", role="cardTitle")
        self.loading_msg = label("准备中", role="muted", wrap=True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        inner.addWidget(self.loading_title)
        inner.addWidget(self.loading_msg)
        inner.addWidget(self.progress)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(card)
        wrap.addStretch(1)
        layout.addLayout(wrap)
        layout.addStretch(1)
        return page

    def _build_error_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(1)
        card = QFrame()
        card.setObjectName("card")
        card.setMaximumWidth(640)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(22, 20, 22, 20)
        inner.setSpacing(10)
        inner.addWidget(label("出错了", role="cardTitle"))
        self.error_label = label("", wrap=True, selectable=True)
        inner.addWidget(self.error_label)
        row = QHBoxLayout()
        self.retry_button = QPushButton("重试")
        self.retry_button.setProperty("role", "primary")
        self.retry_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_button.clicked.connect(self._retry)
        row.addWidget(self.retry_button)
        row.addStretch(1)
        inner.addLayout(row)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(card)
        wrap.addStretch(1)
        layout.addLayout(wrap)
        layout.addStretch(1)
        return page

    def _build_dashboard_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        content = QWidget()
        content.setObjectName("pageRoot")
        self.dash_layout = QVBoxLayout(content)
        self.dash_layout.setContentsMargins(40, 18, 40, 24)
        self.dash_layout.setSpacing(14)
        scroll.setWidget(content)
        self.dash_scroll = scroll
        return scroll

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                MainWindow._clear_layout(item.layout())

    def _show_home(self) -> None:
        self._stop_poll()
        self.close_button.setVisible(False)
        self.stack.setCurrentWidget(self.home_page)
        self.user_input.setFocus()

    def _show_loading(self, title: str, message: str = "准备中", progress: float = 0.0) -> None:
        self._loading_title_raw = title
        self._loading_msg_raw = message
        self.loading_title.setText(t_dynamic(title))
        self.loading_msg.setText(t_dynamic(message))
        self.progress.setValue(int(max(0, min(100, progress * 100))))
        self.close_button.setVisible(False)
        self.stack.setCurrentWidget(self.loading_page)

    def _show_error(self, message: str) -> None:
        self._stop_poll()
        self._error_source = str(message)
        self.close_button.setVisible(False)
        self.error_label.setText(t_dynamic(message))
        self.stack.setCurrentWidget(self.error_page)

    def _retry(self) -> None:
        action = self._retry_action
        if action is not None:
            action()

    def _update_meta(self) -> None:
        meta = self.api.meta()
        self._meta = meta
        api_state = tr("API 已配置") if meta.get("api_configured") else tr("API 未配置")
        self.meta_label.setText(
            tr(
                "算法 {epoch} · 限流 {rate}/min · {state}",
                epoch=meta.get("algorithm_epoch", "—"),
                rate=meta.get("rate_limit_per_minute", "—"),
                state=api_state,
            )
        )

    def _refresh_local_players(self) -> None:
        try:
            self.local_players = self.api.local_players() or []
        except Exception:  # noqa: BLE001
            self.local_players = []
        if self.local_players and self.local_player is None:
            self.local_player = self.local_players[0].get("id")

    def _open_setup(self) -> None:
        dialog = SetupDialog(self, self.api, on_changed=self._on_setup_changed)
        self._setup_dialog = dialog
        dialog.finished.connect(lambda _: self._on_setup_changed())
        dialog.exec()

    def _on_setup_changed(self) -> None:
        self._update_meta()
        self._refresh_local_players()

    def _maybe_first_run_setup(self) -> None:
        try:
            status = self.api.setup_status()
        except Exception:  # noqa: BLE001
            return
        if not status.get("api_configured") and not status.get("onboarded"):
            self._first_setup_pending = True
            self._open_setup()

    # ------------------------------------------------------------------ job poll
    def _start_job(self, job_id: str, title: str, on_done, retry) -> None:
        self._stop_poll()
        self._job_id = job_id
        self._after_job = on_done
        self._retry_action = retry
        self._show_loading(title, "排队中", 0.0)
        timer = QTimer(self)
        timer.setInterval(450)
        timer.timeout.connect(self._poll_job)
        self._poll_timer = timer
        timer.start()
        self._poll_job()

    def _stop_poll(self) -> None:
        if self._poll_timer is not None:
            self._poll_timer.stop()
            self._poll_timer.deleteLater()
            self._poll_timer = None
        self._job_id = None

    def _poll_job(self) -> None:
        if not self._job_id:
            return
        try:
            job = self.api.job(self._job_id)
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        if not job:
            self._show_error("任务不存在")
            return
        status = job.get("status")
        self.progress.setValue(int(max(0, min(100, float(job.get("progress") or 0) * 100))))
        if job.get("message"):
            self._loading_msg_raw = str(job["message"])
            self.loading_msg.setText(t_dynamic(job["message"]))
        if status == "done":
            self._stop_poll()
            callback = self._after_job
            self._after_job = None
            if callback is not None:
                try:
                    callback()
                except Exception as exc:  # noqa: BLE001
                    self._show_error(str(exc))
        elif status == "failed":
            self._stop_poll()
            self._show_error(str(job.get("error") or "任务失败"))

    # ------------------------------------------------------------------ actions
    def _search(self) -> None:
        username = self.user_input.text().strip().lstrip("@").strip()
        if not username:
            self._show_error("请输入 osu! 用户名")
            return
        self._analyze_api(username)

    def _analyze_api(self, username: str) -> None:
        is_demo = username.lower() in {"demo", "demo_player"}
        if not is_demo and not self.api.api_configured:
            self._show_error("未配置 osu! API 凭据：点右上角「设置」绑定 API，或先分析本地成绩。")
            return

        def retry() -> None:
            self._analyze_api(username)

        try:
            started = self.api.start_analysis(username, demo=is_demo, refresh=True)
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return

        def done() -> None:
            payload = self.api.player_payload(username)
            self._render_dashboard(payload)

        self._start_job(started["job_id"], "正在分析玩家…", done, retry)

    def _analyze_local(self) -> None:
        self._refresh_local_players()
        self.local_mode = "official"

        # Repeated visits load the cached official/all JSON instantly.  Only a
        # new lazer Realm / stable scores.db (or the ↻ refresh button) triggers
        # the slow import.
        cached = self._cached_local_payload()
        if cached is not None:
            self._render_dashboard_guarded(cached)
            return

        def retry() -> None:
            self._analyze_local()

        try:
            if self.local_players:
                player_id = self.local_player or self.local_players[0].get("id")
                started = self.api.start_local_import(int(player_id))
                title = "正在合并本地成绩…"
            else:
                started = self.api.start_local_import(None)
                title = "正在扫描本地成绩（lazer + stable）…"
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return

        def done() -> None:
            self._refresh_local_players()
            if not self.local_players:
                self._show_error("没有找到本地 lazer 玩家：请确认已登录过 osu!lazer。")
                return
            player_id = self.local_player or self.local_players[0].get("id")
            self.local_player = player_id
            payload = self.api.local_payload(self.local_mode, str(player_id))
            self._render_dashboard(payload)

        self._start_job(started["job_id"], title, done, retry)

    def _refresh_current(self) -> None:
        if self.current_kind == "local":
            self._recompute_local()
        elif self.current_user:
            self._analyze_api(self.current_user)

    def _recompute_local(self) -> None:
        player_id = self.local_player
        if player_id is None:
            self._analyze_local()
            return
        mode = self.local_mode

        def retry() -> None:
            self._recompute_local()

        try:
            started = self.api.start_local_import(int(player_id))
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return

        def done() -> None:
            payload = self.api.local_payload(mode, str(player_id))
            self._render_dashboard(payload)

        self._start_job(started["job_id"], "正在重算本地成绩…", done, retry)

    def _switch_local_mode(self, mode: str) -> None:
        if mode == self.local_mode:
            return
        self.local_mode = mode
        if self.local_player is None:
            return
        try:
            payload = self.api.local_payload(mode, str(self.local_player))
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        self._render_dashboard_guarded(payload)

    def _switch_local_player(self, index: int) -> None:
        if index < 0 or index >= len(self.local_players):
            return
        player_id = self.local_players[index].get("id")
        self.local_player = player_id
        try:
            payload = self.api.local_payload(self.local_mode, str(player_id))
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        self._render_dashboard_guarded(payload)

    def _refresh_filtered_data(self, *, keep_scroll: bool = False) -> None:
        if self.current_kind == "local":
            payload = self.api.local_payload(self.local_mode, str(self.local_player))
        else:
            payload = self.api.player_payload(self.current_user)
        self._render_dashboard_guarded(payload, keep_scroll=keep_scroll)

    # ------------------------------------------------------------------ dashboard
    def _render_dashboard(self, payload: dict, *, keep_scroll: bool = False) -> None:
        scroll_value = self.dash_scroll.verticalScrollBar().value()
        self.data = payload
        meta = payload.get("meta") or {}
        self.current_kind = "local" if meta.get("local") else ("demo" if meta.get("demo") else "api")
        self.current_user = (payload.get("user") or {}).get("username") or ""
        if self.current_kind == "local":
            self.local_mode = "all" if meta.get("mode") == "all" else "official"
            player_id = (meta.get("player") or {}).get("id")
            if player_id is not None:
                self.local_player = player_id
        self._top_holder = None
        self.filter_card = None
        self._clear_layout(self.dash_layout)

        # 1) banners
        if meta.get("demo"):
            banner = QFrame()
            banner.setObjectName("demoBanner")
            layout = QHBoxLayout(banner)
            layout.setContentsMargins(14, 8, 14, 8)
            layout.addWidget(
                label(
                    "当前为演示数据：真实 .osu 谱面 + 合成成绩 + rosu-pp，不代表任何真实玩家。",
                    role="warn",
                    wrap=True,
                )
            )
            self.dash_layout.addWidget(banner)
        if self.current_kind == "local":
            self.dash_layout.addWidget(self._build_local_banner(payload))

        # 2) player card
        self.dash_layout.addWidget(self._build_player_card(payload))

        # 3) metrics
        self.dash_layout.addWidget(self._build_metrics(payload))

        # 4) filter result (hidden unless applied)
        if self.filter_result:
            self.filter_card = self._build_filter_card(self.filter_result)
            self.dash_layout.addWidget(self.filter_card)

        # 5) skills
        self.dash_layout.addWidget(self._build_skills_card(payload))

        # 6) mods + tags
        self.dash_layout.addWidget(self._build_mods_card(payload))
        if payload.get("tag_frequencies"):
            self.dash_layout.addWidget(self._build_tags_card(payload))

        # 7) charts
        if self.current_kind == "local" and payload.get("monthly_pp"):
            self.dash_layout.addWidget(self._build_monthly_card(payload))
        # Local scores have no osu! profile rank history: no rank-trend card.
        if self.current_kind != "local":
            self.dash_layout.addWidget(self._build_trend_card(payload))
        self.dash_layout.addWidget(self._build_dist_card(payload))

        # 8) top table
        self.dash_layout.addWidget(self._build_top_table_card(payload))

        # 9) reconcile panel (API only, when mismatch > 0.1)
        if self.current_kind == "api":
            card = self._build_reconcile_card(payload)
            if card is not None:
                self.dash_layout.addWidget(card)

        # 10) warnings + footnote
        warnings = payload.get("warnings") or []
        if warnings:
            self.dash_layout.addWidget(self._build_warnings_card(warnings))
        self.dash_layout.addWidget(self._build_footnote(payload))

        self.close_button.setVisible(True)
        self.stack.setCurrentWidget(self.dashboard_page)
        widgets.localize_buttons(self)
        self.dash_layout.addStretch(1)
        QTimer.singleShot(
            0,
            lambda: self.dash_scroll.verticalScrollBar().setValue(
                scroll_value if keep_scroll else 0
            ),
        )

    def _build_local_banner(self, payload: dict) -> QWidget:
        meta = payload.get("meta") or {}
        career = payload.get("career") or {}
        frame = QFrame()
        frame.setObjectName("localBanner")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(label("本地成绩", role="localTitle"))
        self.player_combo = QComboBox()
        self.player_combo.setObjectName("localSelect")
        for player in self.local_players:
            stable = player.get("stable_scores") or 0
            text = f"{player.get('username')} ({fmt_int(player.get('total_scores'))}"
            if stable:
                text += f" · stable {fmt_int(stable)}"
            text += ")"
            self.player_combo.addItem(text, player.get("id"))
        # select current
        selected = -1
        for index in range(self.player_combo.count()):
            if str(self.player_combo.itemData(index)) == str(self.local_player):
                selected = index
                break
        if selected >= 0:
            self.player_combo.setCurrentIndex(selected)
        self.player_combo.setVisible(len(self.local_players) > 1)
        self.player_combo.currentIndexChanged.connect(self._switch_local_player)
        layout.addWidget(self.player_combo)

        stable_info = meta.get("stable") or {}
        stable_n = int(stable_info.get("scores") or 0)
        lazer_n = int(meta.get("lazer_scores") or max(0, int(meta.get("total_local_scores") or 0) - stable_n))
        total_scores = int(meta.get("total_local_scores") or lazer_n + stable_n)
        scored_count = int(career.get("scored_count") or meta.get("score_count") or meta.get("pp_eligible") or 0)
        not_counted = max(0, total_scores - scored_count)
        mode_label = tr("包含全部成绩") if self.local_mode == "all" else tr("仅官方计分")
        text = tr(
            "lazer {lazer} + stable {stable} · 计分 {scored} · {not_counted} 不计 · {mode} · {engine}",
            lazer=fmt_int(lazer_n),
            stable=fmt_int(stable_n),
            scored=fmt_int(scored_count),
            not_counted=fmt_int(not_counted),
            mode=mode_label,
            engine=meta.get("engine_version", ""),
        )
        self.banner_text = label(text, role="bannerText", wrap=True)
        layout.addWidget(self.banner_text, 1)

        mode_frame = QFrame()
        mode_frame.setObjectName("segmented")
        mode_row = QHBoxLayout(mode_frame)
        mode_row.setContentsMargins(2, 2, 2, 2)
        mode_row.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for mode, caption in (("official", "仅官方计分"), ("all", "包含全部成绩")):
            button = QPushButton(caption)
            button.setProperty("role", "segment")
            button.setCheckable(True)
            button.setChecked(mode == self.local_mode)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, m=mode: self._switch_local_mode(m))
            self.mode_group.addButton(button)
            mode_row.addWidget(button)
        layout.addWidget(mode_frame)
        return frame

    def _build_player_card(self, payload: dict) -> QWidget:
        user = payload.get("user") or {}
        career = payload.get("career") or {}
        meta = payload.get("meta") or {}
        is_local = self.current_kind == "local"
        frame = QFrame()
        frame.setObjectName("playerCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(16)

        avatar = QLabel(str(user.get("username") or "?")[:2].upper())
        avatar.setFixedSize(58, 58)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ff66aa, stop:1 #ff4f96);"
            "border-radius: 16px; color:#170a10; font-size:21px; font-weight:800;"
        )
        avatar_url = str(user.get("avatar_url") or "") if not is_local else ""
        self._avatar_label = avatar
        self._avatar_url = avatar_url
        if avatar_url and not self._apply_cached_avatar(avatar, avatar_url):
            self._request_avatar(avatar_url)
        layout.addWidget(avatar)

        name_col = QVBoxLayout()
        name_col.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(label(str(user.get("username") or "—"), role="playerName"))
        refresh = QPushButton("↻")
        refresh.setProperty("role", "icon")
        refresh.setToolTip("重新计算各项数据")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(self._refresh_current)
        name_row.addWidget(refresh)
        name_row.addStretch(1)
        name_col.addLayout(name_row)
        if is_local:
            rank_text = tr("本地成绩")
        else:
            rank_text = (
                tr("全球 #{rank}", rank=fmt_int(user.get("global_rank")))
                if user.get("global_rank")
                else ""
            )
        country = f" · {user.get('country_code')}" if user.get("country_code") and not is_local else ""
        sub = f"{rank_text}{country} · {fmt_int(user.get('play_count'))} plays"
        name_col.addWidget(label(sub, role="playerSub"))
        layout.addLayout(name_col)
        layout.addStretch(1)

        filter_button = QPushButton("筛选模组")
        filter_button.setProperty("role", "primarySmall")
        filter_button.setCursor(Qt.CursorShape.PointingHandCursor)
        filter_button.clicked.connect(self._open_mod_filter)
        layout.addWidget(filter_button)

        pp_col = QVBoxLayout()
        pp_col.setSpacing(0)
        headline = (
            career.get("pp_total_estimate") or career.get("pp_recomputed") or user.get("pp")
            if is_local
            else user.get("pp")
        )
        pp_value = label(fmt_pp(headline), role="ppValue")
        pp_value.setAlignment(Qt.AlignmentFlag.AlignRight)
        pp_col.addWidget(pp_value)
        pp_label = label("performance points", role="ppLabel")
        pp_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        pp_col.addWidget(pp_label)
        layout.addLayout(pp_col)

        delta = career.get("pp_delta_pct")
        if is_local:
            recon_text, recon_kind = tr("本地重算"), "default"
        elif delta is None:
            recon_text, recon_kind = tr("无法对账"), "warn"
        elif abs(float(delta)) < 1.0:
            recon_text, recon_kind = tr("官方 pp 已对齐"), "ok"
        else:
            recon_text, recon_kind = tr("对账偏差 Δ{delta}%", delta=f"{float(delta):.2f}"), "warn"
        layout.addWidget(widgets.pill(recon_text, recon_kind, rounded=True))
        return frame

    # ------------------------------------------------------------------ avatars
    @staticmethod
    def _avatar_cache_path(url: str) -> Path:
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]
        return ROOT / "data" / "avatars" / f"{digest}.img"

    @staticmethod
    def _rounded_avatar(source: QPixmap) -> QPixmap:
        size, radius = 58, 16
        scaled = source.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        left = max(0, (scaled.width() - size) // 2)
        top = max(0, (scaled.height() - size) // 2)
        cropped = scaled.copy(left, top, size, size)
        result = QPixmap(size, size)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, cropped)
        painter.end()
        return result

    def _set_avatar_pixmap(self, label: QLabel, pixmap: QPixmap) -> None:
        label.setText("")
        label.setPixmap(self._rounded_avatar(pixmap))
        label.setStyleSheet("background: transparent; border-radius: 16px;")

    def _apply_cached_avatar(self, label: QLabel, url: str) -> bool:
        path = self._avatar_cache_path(url)
        if not path.exists():
            return False
        try:
            data = path.read_bytes()
        except OSError:
            return False
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return False
        self._set_avatar_pixmap(label, pixmap)
        return True

    def _request_avatar(self, url: str) -> None:
        if not url or url in self._avatar_pending or url in self._avatar_failed:
            return
        self._avatar_pending.add(url)
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"osu-insight/0.2")
        if hasattr(request, "setTransferTimeout"):
            request.setTransferTimeout(15000)
        reply = self._network.get(request)
        reply.finished.connect(lambda u=url, r=reply: self._on_avatar_reply(u, r))

    def _on_avatar_reply(self, url: str, reply: QNetworkReply) -> None:
        self._avatar_pending.discard(url)
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self._avatar_failed.add(url)
                return
            data = bytes(reply.readAll())
            pixmap = QPixmap()
            if not pixmap.loadFromData(data):
                self._avatar_failed.add(url)
                return
            try:
                path = self._avatar_cache_path(url)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError:
                pass
            if url == self._avatar_url and self._avatar_label is not None:
                try:
                    self._set_avatar_pixmap(self._avatar_label, pixmap)
                except RuntimeError:
                    # The dashboard may have been rebuilt while the avatar was
                    # downloading; the new card will use the cached file.
                    pass
        finally:
            reply.deleteLater()

    def _build_metrics(self, payload: dict) -> QWidget:
        career = payload.get("career") or {}
        is_local = self.current_kind == "local"
        accuracy = career.get("accuracy")
        items: list[tuple[str, str, str]] = [
            (
                "全球排名",
                f"#{fmt_int(career.get('global_rank'))}" if career.get("global_rank") else "—",
                tr("国家 #{rank}", rank=fmt_int(career.get("country_rank")))
                if career.get("country_rank")
                else "",
            ),
            (
                "准确率",
                f"{float(accuracy):.2f}%" if accuracy is not None else "—",
                "每图最佳成绩按 0.95^i 加权平均（与官方总准确率同口径）"
                if is_local
                else "资料页 hit_accuracy（官方口径）",
            ),
            (
                "游玩次数",
                fmt_int(career.get("play_count_total", career.get("play_count"))),
                tr(
                    "计分成绩 {n} 条",
                    n=fmt_int(career.get("scored_count", career.get("score_count"))),
                ),
            ),
            (
                "最高单曲 pp",
                fmt_pp(career.get("top_play_pp")),
                tr("Top20 平均 {sr}★", sr=career.get("avg_top_sr", "—")),
            ),
            ("表现分", fmt_pp(career.get("pp_total_estimate")), ""),
            (
                "最高 SR",
                f"{career.get('max_sr')}★" if career.get("max_sr") else "—",
                tr("有效成绩 {n} 条", n=fmt_int(career.get("score_count"))),
            ),
        ]
        if career.get("global_rank") is None:
            items.pop(0)

        bonus_source = career.get("bonus_source")
        if bonus_source == "derived":
            bonus_note = tr(
                "bonus {bonus}（N≈{n}，按官方总分反推）",
                bonus=fmt_pp(career.get("bonus_pp")),
                n=fmt_int(career.get("bonus_n")),
            )
        else:
            bonus_note = tr(
                "bonus {bonus}（N={n}）",
                bonus=fmt_pp(career.get("bonus_pp")),
                n=fmt_int(career.get("bonus_n")),
            )
        breakdown = (
            f"{fmt_pp(career.get('pp_recomputed'))} + {bonus_note} = {fmt_pp(career.get('pp_total_estimate'))}"
        )
        pp_index = 3 if career.get("global_rank") is None else 4
        items[pp_index] = ("表现分", fmt_pp(career.get("pp_total_estimate")), breakdown)

        wrap = QWidget()
        grid = QGridLayout(wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        for index, (title, value, sub) in enumerate(items):
            grid.addWidget(widgets.metric_card(title, value, sub), 0, index)
            grid.setColumnStretch(index, 1)
        return wrap

    def _prepare_skills3(self, payload: dict, skills3: dict) -> dict:
        """Normalise legacy cached payloads; the radar keeps pure 3-axis pp."""
        career = payload.get("career") or {}
        result = dict(skills3)
        if result.get("normalized") and isinstance(result.get("raw_pp"), dict):
            # Payload cached by the previous build stored normalised axis pp.
            result["pp"] = dict(result["raw_pp"])
            result["total_pp"] = round(
                sum(float(value or 0.0) for value in result["pp"].values()), 2
            )
            result.pop("normalized", None)
        if result.get("accuracy_pp") is None:
            sample = int(result.get("sample") or 0)
            top_plays = payload.get("top_plays") or []
            weighted_total = sum(
                float(play.get("pp") or 0.0) * (0.95**index)
                for index, play in enumerate(top_plays[:sample])
            )
            axis_sum = sum(
                float(value or 0.0) for value in (result.get("pp") or {}).values()
            )
            result["accuracy_pp"] = round(max(0.0, weighted_total - axis_sum), 2)
            result.setdefault("accuracy_source", "derived")
        if result.get("bonus_pp") is None:
            result["bonus_pp"] = career.get("bonus_pp") or 0.0
        return result

    def _build_skills_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("三维技能模型")
        skills3 = payload.get("skills3")
        if skills3:
            skills3 = self._prepare_skills3(payload, skills3)
        row = QHBoxLayout()
        row.setSpacing(20)
        radar = widgets.RadarChart()
        radar.set_data(skills3)
        row.addWidget(radar)

        side = QVBoxLayout()
        side.setSpacing(10)
        if skills3:
            shares = skills3.get("shares") or {}
            pp = skills3.get("pp") or {}
            for axis in ("aim", "speed", "reading"):
                share = float(shares.get(axis) or 0)
                axis_row = QFrame()
                axis_row.setObjectName("skillRow")
                axis_layout = QHBoxLayout(axis_row)
                axis_layout.setContentsMargins(12, 7, 12, 7)
                axis_layout.addWidget(label(axis.upper(), role="skillAxis"))
                axis_layout.addWidget(label(f"· {fmt_pp(pp.get(axis))} pp", role="muted"))
                axis_layout.addStretch(1)
                percent = label(f"{share * 100:.0f}%", role="skillPct")
                axis_layout.addWidget(percent)
                side.addWidget(axis_row)
            for extra_label, extra_key in (("ACC PP", "accuracy_pp"), ("BONUS", "bonus_pp")):
                extra_row = QFrame()
                extra_row.setObjectName("skillRow")
                extra_layout = QHBoxLayout(extra_row)
                extra_layout.setContentsMargins(12, 7, 12, 7)
                extra_layout.addWidget(label(extra_label, role="skillAxis"))
                extra_layout.addWidget(
                    label(f"· {fmt_pp(skills3.get(extra_key))} pp", role="muted")
                )
                extra_layout.addStretch(1)
                side.addWidget(extra_row)
            deltas = []
            for axis in ("aim", "speed", "reading"):
                value = round((float(shares.get(axis) or 0) - 1 / 3) * 100)
                deltas.append(f"{axis.upper()} {value:+d}")
            note = tr(
                "Top200 {n} 条 · 0.95^i 加权 · 相对中心 {deltas}（百分点） · 偏向 {dominant}",
                n=skills3.get("sample", "—"),
                deltas=" / ".join(deltas),
                dominant=str(skills3.get("dominant", "")).upper(),
            )
            note += tr(" · AIM / SPEED / READING 为纯三轴分量；ACC PP 与 BONUS 单列，不计入三元图")
            note += tr(" · 官方总 pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12 + bonus，单项相加不等于总 pp")
        else:
            side.addWidget(label("三维分量数据不可用（缺少 pp 分量）。", role="muted", wrap=True))
            note = (
                "按 Top 200 每图最佳成绩的官方 pp 分量（Aim / Speed / Reading），以 0.95^i 加权后归一化；"
                "中心点偏移表示倾向，不是百分位。三元图仅含 AIM / SPEED / READING 三项；"
                "ACC PP 与 BONUS 单列显示。"
            )
        side.addWidget(label(note, role="tiny", wrap=True))
        side.addStretch(1)
        row.addLayout(side, 1)
        body.addLayout(row)
        return frame

    def _build_mods_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("Mods 分布")
        row = QHBoxLayout()
        row.setSpacing(26)
        # Older cached payloads can still contain CL combinations; merge them
        # here too (HDCL -> HD, CL -> NM) so the stats are immediately correct.
        combined: dict[str, dict] = {}
        for item in payload.get("mods") or []:
            name = "".join(without_classic(split_mods(str(item.get("mods") or "NM")))) or "NM"
            entry = combined.setdefault(name, {"mods": name, "count": 0, "share": 0.0})
            entry["count"] += int(item.get("count") or 0)
            entry["share"] += float(item.get("share") or 0)
        combo_rows = [
            (entry["mods"], round(float(entry["share"]), 3))
            for entry in sorted(
                combined.values(), key=lambda row: (-row["share"], -row["count"], row["mods"])
            )[:8]
        ]
        single_rows = [
            (item.get("mod", "?"), item.get("share", 0))
            for item in payload.get("mods_breakdown") or []
            if str(item.get("mod") or "").upper() not in {"CL", "NM"}
        ]
        for title, rows, note in (
            (
                "组合统计",
                combo_rows,
                "按有效 Top 200 成绩计数；CL 已忽略并合并（例如 HDCL → HD、仅 CL 归入 NM）。",
            ),
            (
                "单模组拆分",
                single_rows,
                "把每个成绩的 mods 拆开统计，例如 ALDA 记为 AL + DA；同一成绩可计入多个模组；CL 不统计。",
            ),
        ):
            panel = QVBoxLayout()
            panel.setSpacing(4)
            panel.addWidget(label(title, role="panelLabel"))
            bars = widgets.BarList()
            bars.set_rows(rows)
            panel.addWidget(bars)
            panel.addWidget(label(note, role="tiny", wrap=True))
            row.addLayout(panel, 1)
        body.addLayout(row)
        return frame

    def _build_tags_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("Top 200 tags")
        total = int(payload.get("tag_total") or 0)
        tagged = int(payload.get("tag_sample") or 0)
        base = int(payload.get("tag_base") or total or 0)
        rows = []
        for item in payload.get("tag_frequencies") or []:
            count = item.get("count")
            if count is not None and base:
                share = round(float(count) / base, 3)
            else:
                share = float(item.get("share") or 0)
            rows.append((item.get("tag", "?"), share))
        bars = widgets.BarList()
        bars.set_rows(rows)
        body.addWidget(bars)
        body.addWidget(
            label(
                tr(
                    "Top200 {total} 张图 · 含 related_tags {tagged} 张；占比 = 含该 tag 的图数 / Top200 总图数（空 tags 计入分母）。",
                    total=fmt_int(total),
                    tagged=fmt_int(tagged),
                ),
                role="tiny",
                wrap=True,
            )
        )
        return frame

    def _build_monthly_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("月度 Top200 pp")
        chart = widgets.LineChart()
        points = []
        for item in payload.get("monthly_pp") or []:
            month = str(item.get("month") or "")
            points.append((month[2:].replace("-", "/") if len(month) >= 7 else month, float(item.get("pp") or 0)))
        chart.set_series(points, color="blue", area=True)
        body.addWidget(chart)
        body.addWidget(
            label(
                "每月取截至当月全部成绩，按谱面去重后取 Top200，用 0.95^i 加权求和，"
                "并加上 bonus pp（416.6667 × (1 − 0.995^N)，N = 当月去重谱面数，最多 1000）。",
                role="tiny",
                wrap=True,
            )
        )
        return frame

    def _build_trend_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("排名走势")
        history = [int(v) for v in (payload.get("rank_history") or []) if v]
        dates = [str(v) for v in (payload.get("rank_history_dates") or [])]
        if len(dates) != len(history):
            end = date.today()
            generated = (payload.get("meta") or {}).get("generated_at")
            if generated:
                try:
                    end = datetime.fromisoformat(str(generated).replace("Z", "+00:00")).date()
                except ValueError:
                    pass
            dates = [
                (end - timedelta(days=len(history) - 1 - index)).isoformat()
                for index in range(len(history))
            ]
        points = sorted(zip(dates, history), key=lambda item: item[0])
        chart = widgets.LineChart()
        if len(points) >= 2:
            chart.set_series(
                [(day, float(value)) for day, value in points],
                invert_y=True,
                unit=tr(" 名"),
                integer=True,
            )
        body.addWidget(chart)
        body.addWidget(
            label(
                "来自 osu! 资料的 rank_history，按日期从旧到新排列；越低越好。",
                role="tiny",
                wrap=True,
            )
        )
        return frame

    def _build_dist_card(self, payload: dict) -> QWidget:
        distributions = payload.get("distributions") or {}
        frame, body = widgets.card("星数分布")
        is_local = self.current_kind == "local"

        def panel(title: str, values: list, unit: str, digits: int) -> QFrame:
            panel_frame = QFrame()
            panel_frame.setObjectName("distPanel")
            panel_layout = QVBoxLayout(panel_frame)
            panel_layout.setContentsMargins(10, 8, 10, 4)
            panel_layout.setSpacing(2)
            panel_layout.addWidget(label(title, role="panelLabel"))
            chart = widgets.HistogramChart()
            chart.set_values(values or [], unit=unit, digits=digits)
            panel_layout.addWidget(chart)
            return panel_frame

        def two_panels(all_values, top_values, unit, digits):
            grid = QHBoxLayout()
            grid.setSpacing(14)
            grid.addWidget(panel("全部成绩", all_values, unit, digits), 1)
            grid.addWidget(panel("Top 200 成绩", top_values, unit, digits), 1)
            return grid

        if is_local:
            body.addLayout(
                two_panels(
                    distributions.get("sr") or [],
                    distributions.get("sr_top200") or [],
                    "★",
                    2,
                )
            )
        else:
            body.addWidget(
                panel(
                    "Top 200 成绩",
                    distributions.get("sr_top200") or distributions.get("sr") or [],
                    "★",
                    2,
                )
            )
        body.addWidget(
            label(
                "每条成绩按其 mods 下的 SR 计入；纵轴为占比；橙色虚线（旁标数值）为中位数，粉色圆点为峰值（标注横纵坐标）。",
                role="tiny",
                wrap=True,
            )
        )
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background:{theme.LINE};border:none;")
        body.addWidget(divider)
        body.addWidget(label("PP 分布", role="cardTitle"))
        if is_local:
            body.addLayout(
                two_panels(
                    distributions.get("pp") or [],
                    distributions.get("pp_top200") or [],
                    "pp",
                    1,
                )
            )
        else:
            body.addWidget(
                panel(
                    "Top 200 成绩",
                    distributions.get("pp_top200") or distributions.get("pp") or [],
                    "pp",
                    1,
                )
            )
        body.addWidget(
            label(
                "每条成绩的总 pp；纵轴为占比；橙色虚线（旁标数值）为中位数，粉色圆点为峰值（标注横纵坐标）。",
                role="tiny",
                wrap=True,
            )
        )
        return frame

    # ------------------------------------------------------------------ tables
    def _top_columns(self) -> list[tuple[str, int, str | None]]:
        return [
            ("#", 40, None),
            ("谱面", 220, None),
            ("平台", 52, None),
            ("SR", 72, "sr"),
            ("Mods", 100, None),
            ("Acc", 64, "acc"),
            ("总 pp", 64, "pp"),
            ("Aim pp", 62, None),
            ("Speed pp", 68, None),
            ("Reading pp", 74, None),
            ("Acc pp", 62, None),
            ("IF FC 总 pp", 82, None),
            ("Combo", 96, None),
            ("Miss", 42, "miss"),
            ("日期", 84, "date"),
        ]

    @staticmethod
    def _sort_value(play: dict, key: str):
        if key == "sr":
            return float(play.get("sr") or 0)
        if key == "acc":
            return float(play.get("acc") or 0)
        if key == "miss":
            return int(play.get("miss") or 0)
        if key == "date":
            return str(play.get("ended_at") or "")
        return float(play.get("pp") or 0)

    def _sorted_top_plays(self) -> list[dict]:
        plays = list((self.data or {}).get("top_plays") or [])
        if self._sort_key in {"sr", "acc", "miss", "date"}:
            plays.sort(
                key=lambda play: self._sort_value(play, self._sort_key),
                reverse=self._sort_dir < 0,
            )
        return plays

    def _on_top_header_click(self, column: int) -> None:
        columns = self._top_columns()
        if column >= len(columns):
            return
        key = columns[column][2]
        if not key:
            return
        if key == self._sort_key:
            self._sort_dir *= -1
        else:
            self._sort_key = key
            self._sort_dir = -1 if key in {"sr", "acc", "pp"} else 1
        self._refresh_top_table()

    def _fill_top_table(self, table: QTableWidget) -> None:
        plays = self._sorted_top_plays()
        columns = self._top_columns()
        table.setRowCount(len(plays))
        for row_index, play in enumerate(plays):
            # Room for wrapped map title + artist/version lines.
            table.setRowHeight(row_index, 80)
            map_id = int(play.get("beatmap_id") or 0)
            title = str(play.get("title") or "—")
            artist = str(play.get("artist") or "")
            version = str(play.get("version") or "")
            cell = QWidget()
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(6, 4, 6, 4)
            cell_layout.setSpacing(0)
            title_html = (
                f"<a href='https://osu.ppy.sh/b/{map_id}' style='color:{theme.TEXT};text-decoration:none;font-weight:700;'>{title}</a>"
                if map_id > 0
                else f"<span style='color:{theme.TEXT};font-weight:700;'>{title}</span>"
            )
            title_label = QLabel(
                title_html
                + f"<br><span style='color:{theme.MUTED};font-size:11.5px;'>{artist} · [{version}]</span>"
            )
            title_label.setWordWrap(True)
            title_label.setTextFormat(Qt.TextFormat.RichText)
            if map_id > 0:
                title_label.setOpenExternalLinks(True)
            title_label.setToolTip(f"{title}\n{artist} · [{version}]")
            title_label.setStyleSheet("background: transparent;")
            cell_layout.addWidget(title_label)
            table.setCellWidget(row_index, 1, cell)

            mods = str(play.get("mods") or "NM")
            platform = str(play.get("platform") or ("lazer" if play.get("is_lazer") else "stable"))
            mod_kind = "nm" if mods == "NM" else "dt" if ("DT" in mods or "NC" in mods) else "default"
            for column, kind, text in (
                (2, "lazer" if platform == "lazer" else "stable", platform),
                (4, mod_kind, mods),
            ):
                pill_item = QTableWidgetItem(text)
                pill_item.setData(ROLE, kind)
                pill_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                pill_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                table.setItem(row_index, column, pill_item)

            def item(
                text: str,
                *,
                align=Qt.AlignmentFlag.AlignRight,
                color: str | None = None,
                bold: bool = False,
            ):
                cell_item = QTableWidgetItem(text)
                cell_item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
                if color:
                    cell_item.setForeground(QColor(color))
                if bold:
                    font = cell_item.font()
                    font.setBold(True)
                    cell_item.setFont(font)
                cell_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                return cell_item

            table.setItem(row_index, 0, item(str(row_index + 1), align=Qt.AlignmentFlag.AlignCenter))
            sr = play.get("sr")
            sr_item = QTableWidgetItem(f"{float(sr):.2f}★" if sr is not None else "—")
            sr_item.setData(ROLE, float(sr) if sr is not None else None)
            sr_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            table.setItem(row_index, 3, sr_item)
            acc = play.get("acc")
            acc_color = theme.GREEN if (acc or 0) >= 99 else theme.YELLOW if (acc or 0) >= 97 else None
            table.setItem(
                row_index,
                5,
                item(f"{float(acc):.2f}%" if acc is not None else "—", color=acc_color),
            )
            pp = play.get("pp")
            table.setItem(
                row_index,
                6,
                item(
                    fmt_pp(pp if pp is not None else play.get("engine_pp")),
                    color=theme.PINK_SOFT,
                    bold=True,
                ),
            )
            for column, key in ((7, "pp_aim"), (8, "pp_speed"), (9, "pp_reading")):
                value = play.get(key)
                table.setItem(
                    row_index,
                    column,
                    item(f"{round(float(value)):,}" if value is not None else "—"),
                )
            for column, key, color in (
                (10, "pp_accuracy", None),
                (11, "pp_fc", theme.PINK_SOFT),
            ):
                value = play.get(key)
                table.setItem(
                    row_index,
                    column,
                    item(
                        f"{round(float(value)):,}" if value is not None else "—",
                        color=color,
                    ),
                )
            combo = play.get("combo")
            max_combo = play.get("max_combo")
            combo_text = f"{fmt_int(combo)}/{fmt_int(max_combo)}" if combo and max_combo else "—"
            table.setItem(row_index, 12, item(combo_text))
            miss = int(play.get("miss") or 0)
            table.setItem(
                row_index,
                13,
                item(str(miss), color=theme.RED if miss else None, bold=bool(miss)),
            )
            table.setItem(row_index, 14, item(fmt_date(play.get("ended_at"))))

    def _make_table(
        self,
        columns: list[tuple[str, int, str | None]],
        *,
        height: int,
        header_bg: str | None = None,
    ) -> QTableWidget:
        table = QTableWidget()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels([tr(name) for name, _, _ in columns])
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setWordWrap(False)
        table.setAlternatingRowColors(False)
        table.setStyleSheet("QTableWidget { background: transparent; }")
        table.viewport().setStyleSheet("background: transparent;")
        if header_bg:
            table.horizontalHeader().setStyleSheet(
                f"QHeaderView {{ background: {header_bg}; }} "
                f"QHeaderView::section {{ background: {header_bg}; }}"
            )
        table.horizontalHeader().setHighlightSections(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for index, (_, width, _) in enumerate(columns):
            table.setColumnWidth(index, width)
        if len(columns) > 2:
            table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setFixedHeight(height)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        return table

    def _refresh_top_table(self) -> None:
        if self._top_holder is None:
            return
        table = self._make_top_table()
        self._clear_layout(self._top_holder)
        self._top_holder.addWidget(table)

    def _make_top_table(self) -> QTableWidget:
        columns = self._top_columns()
        labels = []
        for name, _, key in columns:
            label_text = tr(name)
            if key and key == self._sort_key:
                label_text += " ▼" if self._sort_dir < 0 else " ▲"
            labels.append(label_text)
        table = self._make_table(columns, height=560)
        table.setHorizontalHeaderLabels(labels)
        table.horizontalHeader().sectionClicked.connect(self._on_top_header_click)
        pill_delegate = widgets.PillDelegate(table)
        table.setItemDelegateForColumn(2, pill_delegate)
        table.setItemDelegateForColumn(4, pill_delegate)
        table.setItemDelegateForColumn(3, widgets.StarRatingDelegate(table))
        self._fill_top_table(table)
        return table

    def _build_top_table_card(self, payload: dict) -> QWidget:
        frame, body = widgets.card("Top 200 成绩")
        holder = QVBoxLayout()
        self._top_holder = holder
        table = self._make_top_table()
        holder.addWidget(table)
        body.addLayout(holder)
        body.addWidget(
            label(
                "总 pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12（官方公式，所以四项相加不等于总 pp）；"
                "IF FC = 保持当前 accuracy、miss=0、满连击重算。",
                role="tiny",
                wrap=True,
            )
        )
        return frame

    def _build_filter_card(self, result: dict) -> QWidget:
        pp = result.get("pp") or {}
        counts = result.get("counts") or {}
        include = result.get("include") or []
        exclude = result.get("exclude") or []
        platform = result.get("platform") or "all"

        right = QWidget()
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        if include or exclude or platform != "all":
            for mod in include:
                right_layout.addWidget(widgets.chip(mod, include=True))
            for mod in exclude:
                right_layout.addWidget(widgets.chip(mod, include=False, prefix="不含"))
            if platform != "all":
                kind = "stable" if platform == "stable" else "lazer"
                right_layout.addWidget(widgets.pill(platform, kind))
        else:
            right_layout.addWidget(widgets.pill("全部成绩", "ok"))
        clear_button = QPushButton("清除")
        clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_button.clicked.connect(self._clear_filter)
        right_layout.addWidget(clear_button)
        frame, body = widgets.card("模组筛选结果", right=right)

        bonus_note = (
            tr("bonus {bonus}（按官方总分反推）", bonus=fmt_pp(pp.get("bonus")))
            if pp.get("bonus_source") == "derived"
            else tr(
                "bonus {bonus}（N={n}）",
                bonus=fmt_pp(pp.get("bonus")),
                n=fmt_int(counts.get("unique_maps")),
            )
        )
        breakdown = f"{fmt_pp(pp.get('weighted'))} + {bonus_note} = {fmt_pp(pp.get('total'))}"
        metrics = QWidget()
        grid = QGridLayout(metrics)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        for index, (title, value, sub) in enumerate(
            (
                ("筛选后表现分", fmt_pp(pp.get("total")), breakdown),
                (
                    "加权和（每图最佳）",
                    fmt_pp(pp.get("weighted")),
                    tr("{n} 条计入", n=counts.get("used", 0)),
                ),
                (
                    "匹配成绩",
                    fmt_int(counts.get("matched")),
                    tr("共 {n} 条", n=fmt_int(counts.get("scores"))),
                ),
                ("唯一谱面", fmt_int(counts.get("unique_maps")), "去重后"),
            )
        ):
            grid.addWidget(widgets.metric_card(title, value, sub), 0, index)
            grid.setColumnStretch(index, 1)
        body.addWidget(metrics)

        plat_label = {"all": tr("全部平台"), "stable": tr("仅 stable"), "lazer": tr("仅 lazer")}.get(
            platform, platform
        )
        scope = result.get("scope")
        if scope == "top100-only":
            scope_note = tr("（旧缓存只有 Top100；点刷新可采集 best 200）")
        elif scope == "extended":
            scope_note = tr(
                "（已采集官方 best 200，共 {n} 条；不含最近游玩）",
                n=fmt_int(counts.get("scores")),
            )
        else:
            scope_note = ""
        rules = []
        if include:
            rules.append(tr("包含 {mods}", mods=" + ".join(include)))
        if exclude:
            rules.append(tr("不包含 {mods}", mods=" + ".join(exclude)))
        target = tr("同时满足「{rules}」", rules="、".join(rules)) if rules else tr("全部计分")
        note = tr(
            "仅统计{target}的成绩，平台：{platform}{scope}；每图最佳成绩参与 0.95^i 加权，bonus 按命中唯一谱面数计算（416.6667 × (1 − 0.995^N)）。",
            target=target,
            platform=plat_label,
            scope=scope_note,
        )
        body.addWidget(label(note, role="tiny", wrap=True))

        table = self._make_filter_table(result)
        body.addWidget(table)
        return frame

    def _make_filter_table(self, result: dict) -> QTableWidget:
        columns = [
            ("#", 44, None),
            ("谱面", 300, None),
            ("平台", 72, None),
            ("SR", 62, None),
            ("Mods", 112, None),
            ("Acc", 74, None),
            ("pp", 80, None),
            ("权重", 60, None),
            ("日期", 94, None),
        ]
        table = self._make_table(columns, height=360, header_bg=theme.TABLE_HEAD)
        rows = result.get("top_plays") or []
        table.setRowCount(len(rows))
        for row_index, play in enumerate(rows):
            table.setRowHeight(row_index, 46)
            map_id = int(play.get("beatmap_id") or 0)
            title = str(play.get("title") or "—")
            cell = QWidget()
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(6, 4, 6, 4)
            cell_layout.setSpacing(0)
            if map_id > 0:
                title_label = QLabel(
                    f"<a href='https://osu.ppy.sh/b/{map_id}' style='color:{theme.TEXT};text-decoration:none;font-weight:700;'>{title}</a>"
                )
                title_label.setOpenExternalLinks(True)
            else:
                title_label = label(title, role="cardTitle")
            cell_layout.addWidget(title_label)
            cell_layout.addWidget(
                label(f"{play.get('artist') or ''} · [{play.get('version') or ''}]", role="muted")
            )
            table.setCellWidget(row_index, 1, cell)

            platform = str(play.get("platform") or "lazer")
            mods = str(play.get("mods") or "NM")
            mod_kind = "nm" if mods == "NM" else "dt" if ("DT" in mods or "NC" in mods) else "default"
            for column, kind, text in (
                (2, "lazer" if platform == "lazer" else "stable", platform),
                (4, mod_kind, mods),
            ):
                holder = QWidget()
                holder_layout = QHBoxLayout(holder)
                holder_layout.setContentsMargins(4, 0, 4, 0)
                holder_layout.addWidget(widgets.pill(text, kind))
                holder_layout.addStretch(1)
                table.setCellWidget(row_index, column, holder)

            def item(text: str, *, align=Qt.AlignmentFlag.AlignRight, color: str | None = None):
                cell_item = QTableWidgetItem(text)
                cell_item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
                if color:
                    cell_item.setForeground(QColor(color))
                cell_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                return cell_item

            table.setItem(row_index, 0, item(str(play.get("position") or row_index + 1), align=Qt.AlignmentFlag.AlignCenter))
            sr = play.get("sr")
            table.setItem(row_index, 3, item(f"{float(sr):.2f}★" if sr is not None else "—"))
            acc = play.get("acc")
            acc_color = theme.GREEN if (acc or 0) >= 99 else theme.YELLOW if (acc or 0) >= 97 else None
            table.setItem(
                row_index, 5, item(f"{float(acc):.2f}%" if acc is not None else "—", color=acc_color)
            )
            table.setItem(row_index, 6, item(fmt_pp(play.get("pp")), color=theme.PINK_SOFT))
            table.setItem(row_index, 7, item(f"{round(float(play.get('weight') or 0) * 100)}%"))
            table.setItem(row_index, 8, item(fmt_date(play.get("ended_at"))))
        return table

    def _build_reconcile_card(self, payload: dict) -> QWidget | None:
        username = (payload.get("user") or {}).get("username")
        if not username:
            return None
        report = self.api.reconcile(str(username))
        if not report:
            return None
        summary = report.get("summary") or {}
        maximum = summary.get("max_abs_delta")
        if not maximum or float(maximum) <= 0.1:
            return None
        matched = summary.get("matched", 0)
        count = summary.get("count", matched)
        within = summary.get("within_0_1", 0)
        median = summary.get("median_abs_delta")
        frame, body = widgets.card("API 对账")
        row = QWidget()
        grid = QGridLayout(row)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        for index, (title, value, sub) in enumerate(
            (
                ("对账成绩", f"{matched}/{count}", "API 成绩"),
                ("≤ 0.1 pp", fmt_int(within), "matched"),
                ("中位 |Δ|", f"{float(median):.2f}" if median is not None else "—", "pp"),
                ("最大 |Δ|", f"{float(maximum):.2f}" if maximum is not None else "—", "pp"),
            )
        ):
            grid.addWidget(widgets.metric_card(title, value, sub), 0, index)
            grid.setColumnStretch(index, 1)
        body.addWidget(row)
        body.addWidget(
            label(
                tr(
                    "{user} · {count} 条 API 成绩 · {generated} · 引擎 pp 已叠加到 Top Plays",
                    user=report.get("user", {}).get("username", ""),
                    count=count,
                    generated=report.get("generated_at", ""),
                ),
                role="tiny",
                wrap=True,
            )
        )
        return frame

    def _build_warnings_card(self, warnings: list[str]) -> QWidget:
        frame, body = widgets.card("数据说明 / 警告")
        frame.setObjectName("card")
        frame.setStyleSheet(
            f"QFrame#card {{ border-color: {theme.rgba(theme.YELLOW, 0.35)}; }}"
        )
        for text in warnings:
            body.addWidget(label("• " + t_dynamic(text), role="warn", wrap=True))
        return frame

    def _build_footnote(self, payload: dict) -> QWidget:
        meta = payload.get("meta") or {}
        text = tr(
            "生成于 {generated} · 算法 epoch {epoch} · 引擎 {engine} · 有效成绩 {scores} 条 · 属性覆盖 {coverage}%",
            generated=meta.get("generated_at", "—"),
            epoch=meta.get("algorithm_epoch", "—"),
            engine=meta.get("engine_version", "—"),
            scores=meta.get("score_count", "—"),
            coverage=round(float(meta.get("attribute_coverage") or 0) * 100),
        )
        return label(text, role="footnote", wrap=True)

    # ------------------------------------------------------------------ mod filter
    def _open_mod_filter(self) -> None:
        if not self.data:
            return
        dialog = ModFilterDialog(self, self.data, self.mod_include, self.mod_exclude)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.mod_include = dialog.include
        self.mod_exclude = dialog.exclude
        counts = self._platform_counts()
        platform_dialog = PlatformDialog(self, counts)
        if platform_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        platform = platform_dialog.platform or "all"
        try:
            if self.current_kind == "local":
                result = self.api.local_mod_filter(
                    self.local_mode,
                    str(self.local_player),
                    ",".join(self.mod_include),
                    ",".join(self.mod_exclude),
                    platform,
                )
            else:
                result = self.api.player_mod_filter(
                    self.current_user,
                    ",".join(self.mod_include),
                    ",".join(self.mod_exclude),
                    platform,
                )
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        self.filter_result = result
        self._render_dashboard(self.data, keep_scroll=True)

    def _platform_counts(self) -> dict[str, int]:
        data = self.data or {}
        pool = data.get("pool_platforms")
        if isinstance(pool, dict):
            stable = int(pool.get("stable") or 0)
            lazer = int(pool.get("lazer") or 0)
            return {"stable": stable, "lazer": lazer, "all": stable + lazer}
        stable = lazer = 0
        for play in data.get("top_plays") or []:
            platform = play.get("platform") or ("lazer" if play.get("is_lazer") else "stable")
            if platform == "stable":
                stable += 1
            else:
                lazer += 1
        return {"stable": stable, "lazer": lazer, "all": stable + lazer}

    def _clear_filter(self) -> None:
        self.filter_result = None
        self.mod_include = []
        self.mod_exclude = []
        if self.filter_card is not None:
            self.filter_card.setParent(None)
            self.filter_card.deleteLater()
            self.filter_card = None
