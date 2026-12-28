"""Native desktop main window for osu-insight (Qt Widgets)."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from functools import partial
from html import escape
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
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
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.analysis.mod_filter import split_mods, without_classic
from app.config import ROOT, save_settings
from desktop import theme, widgets
from desktop.i18n import LANGUAGES, current_language, language_name, set_language, t_dynamic
from desktop.i18n import t as tr
from desktop.mod_dialog import ModFilterDialog
from desktop.navigation import AnalysisTask, player_name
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
    def __init__(self, api) -> None:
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
        self._jobs: dict[str, AnalysisTask] = {}
        self._active_task: AnalysisTask | None = None
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(600)
        self._poll_timer.timeout.connect(self._poll_job)
        self._retry_action = None
        self._error_source = ""
        self._error_details = ""
        self._error_settings = False
        self._cache_action = None
        self._home_hint = ""
        self._home_action = None
        self._sort_key = "pp"
        self._sort_dir = -1
        self._table_query = ""
        self._expanded_columns: bool | None = None
        self._sections: dict[str, QWidget] = {}
        self._sections_ready = False
        self._dashboard_dirty = False
        self._saved_scroll = (0, 0, 0)
        # API avatar download / cache (local players keep the initials avatar).
        self._network = QNetworkAccessManager(self)
        self._avatar_label: QLabel | None = None
        self._avatar_url = ""
        self._avatar_pending: set[str] = set()
        self._avatar_failed: set[str] = set()

        self.setWindowTitle("osu-insight")
        screen = self.screen().availableGeometry()
        self.setMinimumSize(900, 570)
        self.resize(min(1340, screen.width() - 40), min(960, screen.height() - 60))
        self._build_ui()
        self._refresh_local_players()
        self._update_meta()
        self._show_home()
        for sequence, callback in (
            ("Ctrl+K", self._show_home), ("Escape", self._back), ("Ctrl+F", self._find_map),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(callback)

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
        self.settings_button = QPushButton("设置")
        self.settings_button.setProperty("role", "topbarButton")
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.clicked.connect(self._open_setup)
        bar.addWidget(self.settings_button)
        self.close_button = QPushButton(tr("返回主页"))
        self.close_button.setProperty("role", "topbarButton")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(tr("返回主页") + "  ·  Ctrl+K")
        self.close_button.clicked.connect(self._show_home)
        bar.addWidget(self.close_button)
        outer.addWidget(topbar)

        self.nav = QFrame()
        self.nav.setObjectName("sectionBar")
        nav_row = QHBoxLayout(self.nav)
        nav_row.setContentsMargins(36, 6, 36, 6)
        nav_row.setSpacing(6)
        self.nav_buttons = {}
        for key, text in (
            ("overview", "概览"), ("filter", "筛选结果"), ("skills", "三维技能"), ("mods", "Mods / Tags"),
            ("trend", "趋势"), ("dist", "分布"), ("top", "Top 200"),
        ):
            button = QPushButton(tr(text))
            button.setProperty("role", "nav")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setCheckable(True)
            button.clicked.connect(lambda _, target=key: self._jump(target))
            self.nav_buttons[key] = button
            nav_row.addWidget(button)
        nav_row.addStretch(1)
        self.filter_button = QPushButton(tr("筛选成绩"))
        self.filter_button.setProperty("role", "primarySmall")
        self.filter_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.filter_button.clicked.connect(self._open_mod_filter)
        nav_row.addWidget(self.filter_button)
        self._sections_ready = False
        self.nav.hide()
        outer.addWidget(self.nav)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self.home_page = self._build_home_page()
        self.loading_page = self._build_loading_page()
        self.error_page = self._build_error_page()
        self.dashboard_page = self._build_dashboard_page()
        for page in (self.home_page, self.loading_page, self.error_page, self.dashboard_page):
            self.stack.addWidget(page)

        self.stack.currentChanged.connect(self._page_changed)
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
            if self.data is not None:
                if self.stack.currentWidget() is self.dashboard_page:
                    self._render_dashboard(self.data, keep_scroll=True)
                else:
                    self._dashboard_dirty = True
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

    def _build_language_menu(self) -> QMenu:
        menu = QMenu(self.language_button)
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
        page = self.stack.currentIndex()
        home_text = self.user_input.text()
        self._remember_scroll()
        self._avatar_label = None
        self._dashboard_dirty = self.data is not None
        self._build_ui()
        self.user_input.setText(home_text)
        self._update_meta()
        self._set_home_hint(self._home_hint, self._home_action)
        if page == self.stack.indexOf(self.loading_page) and self._active_task:
            self._show_progress(self._active_task)
        elif page == self.stack.indexOf(self.error_page):
            self._show_error(
                self._error_source, details=self._error_details, retry=self._retry_action,
                settings=self._error_settings, cache=self._cache_action,
            )
        elif page == self.stack.indexOf(self.dashboard_page):
            self._resume_dashboard()
        else:
            self._show_home()

    @staticmethod
    def _button(caption: str, action, role: str = "") -> QPushButton:
        button = QPushButton(tr(caption))
        if role:
            button.setProperty("role", role)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(action)
        return button

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(24, 16, 24, 16)
        panel = QWidget()
        panel.setMaximumWidth(760)
        row.addWidget(panel, 1)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addStretch(1)
        self.home_title = QLabel(self._home_title_html())
        self.home_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.home_title)
        subtitle = label("查看 Top 200、pp 构成和技能分布", role="heroSub")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        layout.addSpacing(14)

        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        self.user_input = QLineEdit()
        self.user_input.setObjectName("homeInput")
        self.user_input.setPlaceholderText(tr("用户名、玩家 ID 或 osu! 主页链接"))
        self.user_input.setAccessibleName(tr("搜索玩家"))
        self.user_input.setClearButtonEnabled(True)
        self.user_input.returnPressed.connect(self._search)
        self.user_input.textEdited.connect(lambda: self._set_home_hint(""))
        search_row.addWidget(self.user_input, 1)
        self.search_button = self._button("搜索", self._search, "bigPrimary")
        search_row.addWidget(self.search_button)
        layout.addLayout(search_row)

        status = QHBoxLayout()
        self.home_status = label("", role="muted", wrap=True)
        self.home_status.setTextFormat(Qt.TextFormat.PlainText)
        self.setup_link = self._button("绑定 API", self._open_setup, "inline")
        status.addWidget(self.home_status, 1)
        status.addWidget(self.setup_link)
        layout.addLayout(status)
        layout.addSpacing(12)
        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(12)
        self.local_button = self._button("分析本地成绩", self._analyze_local, "localBig")
        self.local_button.setToolTip(tr("读取 lazer，合并同名玩家的 stable 成绩"))
        self.demo_button = self._button(
            "查看演示", lambda: self._analyze_api("demo_player"), "localBig"
        )
        self.demo_button.setToolTip(tr("用合成成绩体验分析，无需配置 API"))
        shortcuts.addWidget(self.local_button, 1)
        shortcuts.addWidget(self.demo_button, 1)
        layout.addLayout(shortcuts)
        self.activity = QScrollArea()
        self.activity.setFrameShape(QFrame.Shape.NoFrame)
        self.activity.setWidgetResizable(True)
        self.activity.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        activity_list = QWidget()
        self.activity_layout = QVBoxLayout(activity_list)
        self.activity_layout.setContentsMargins(0, 0, 0, 0)
        self.activity_layout.setSpacing(4)
        self.activity.setWidget(activity_list)
        self.activity_buttons = {}
        layout.addWidget(self.activity)
        layout.addStretch(1)
        return page

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        card, body = widgets.card()
        card.setFixedWidth(600)
        header = QHBoxLayout()
        self.loading_title = label("", role="cardTitle", wrap=True)
        self.loading_title.setTextFormat(Qt.TextFormat.PlainText)
        self.elapsed_label = label("", role="muted")
        header.addWidget(self.loading_title, 1)
        header.addWidget(self.elapsed_label)
        body.addLayout(header)
        self.loading_msg = label("准备中", role="muted", wrap=True)
        self.loading_msg.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.loading_msg)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        body.addWidget(self.progress)
        body.addSpacing(10)
        actions = QHBoxLayout()
        actions.addWidget(label("返回主页后任务会继续，可随时查看进度。", role="muted", wrap=True), 1)
        actions.addWidget(self._button("后台运行", self._show_home))
        body.addLayout(actions)
        layout.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
        return page

    def _build_error_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        card, body = widgets.card("未能完成分析")
        card.setFixedWidth(660)
        self.error_label = label("", wrap=True, selectable=True)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.error_label)
        self.details_toggle = self._button("错误详情", self._toggle_error_details, "inline")
        self.details_toggle.setCheckable(True)
        body.addWidget(self.details_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.error_detail_box = QPlainTextEdit()
        self.error_detail_box.setReadOnly(True)
        self.error_detail_box.setAccessibleName(tr("错误详情"))
        self.error_detail_box.setMaximumHeight(160)
        body.addWidget(self.error_detail_box)
        row = QHBoxLayout()
        self.retry_button = self._button("重试", self._retry, "primary")
        self.error_settings = self._button("查看设置", self._open_setup)
        self.cache_button = self._button("查看上次结果", lambda: self._cache_action())
        self.previous_button = self._button("返回结果", self._resume_dashboard)
        for button in (self.retry_button, self.error_settings, self.cache_button, self.previous_button):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self._button("返回主页", self._show_home))
        body.addLayout(row)
        layout.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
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
        scroll.verticalScrollBar().valueChanged.connect(self._sync_nav)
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

    def _page_changed(self) -> None:
        self.close_button.setVisible(self.stack.currentWidget() is not self.home_page)
        self.nav.setVisible(self.stack.currentWidget() is self.dashboard_page)

    def _back(self) -> None:
        if self.stack.currentWidget() is self.home_page:
            self._set_home_hint("")
            self.user_input.setFocus()
        elif self.stack.currentWidget() is self.dashboard_page and self.map_search.hasFocus():
            if self.map_search.text():
                self.map_search.clear()
            else:
                self.top_table.setFocus()
        elif self.stack.currentWidget() is self.error_page and self.data is not None:
            self._resume_dashboard()
        else:
            self._show_home()

    def _show_home(self) -> None:
        self._remember_scroll()
        self._active_task = None
        if self.stack.currentWidget() is not self.home_page:
            self._set_home_hint("")
        self.stack.setCurrentWidget(self.home_page)
        self._page_changed()
        self._update_activity()
        self.user_input.setFocus()
        self.user_input.selectAll()

    def _resume_dashboard(self) -> None:
        if self.data is None:
            return
        self._active_task = None
        if self._dashboard_dirty:
            self._render_dashboard_guarded(self.data, keep_scroll=True)
        else:
            self.stack.setCurrentWidget(self.dashboard_page)
            self._restore_scroll()

    def _set_home_hint(self, message: str, action=None) -> None:
        self._home_hint = message
        self._home_action = action
        configured = self.api.api_configured
        default = (
            "已绑定 osu! API，可直接搜索玩家。" if configured
            else "在线搜索需要绑定 osu! API。本地分析和演示可直接使用。"
        )
        self.home_status.setText(tr(message or default))
        self.home_status.setProperty("role", "setupError" if message else "muted")
        self.home_status.style().unpolish(self.home_status)
        self.home_status.style().polish(self.home_status)
        self.setup_link.setVisible(not configured)
        self.setup_link.setText(tr("绑定并继续") if action else tr("绑定 API"))

    def _update_activity(self) -> None:
        # Keep existing buttons while polling so keyboard focus survives each tick.
        entries = {}
        for key, task in reversed(self._jobs.items()):
            if task.finished:
                state = tr("查看结果") if task.job["status"] == "done" else tr("查看错误")
            else:
                state = tr("查看进度") + "  " + task.elapsed
            subject = task.subject or tr("本地成绩")
            entries[key] = (f"{subject}   ·   {state}", lambda _, k=key: self._open_task(self._jobs[k]))
        if self.data is not None:
            caption = tr("继续查看 {user}", user=self.current_user)
            entries["previous"] = (caption, self._resume_dashboard)
        if list(entries) != list(self.activity_buttons):
            self._clear_layout(self.activity_layout)
            self.activity_buttons = {}
            for key, (_, action) in entries.items():
                button = self._button("", action, "activity")
                button.setFixedHeight(36)
                self.activity_layout.addWidget(button)
                self.activity_buttons[key] = button
        for key, (caption, _) in entries.items():
            self.activity_buttons[key].setText(caption.replace("&", "&&"))
        self.activity.setFixedHeight(40 * min(3, len(entries)))
        self.activity.setVisible(bool(entries))

    def _show_progress(self, task: AnalysisTask) -> None:
        self._remember_scroll()
        self.stack.setCurrentWidget(self.loading_page)
        title = tr(task.title)
        if task.subject:
            title += "  " + task.subject
        self.loading_title.setText(title)
        self.loading_msg.setText(t_dynamic(task.job.get("message") or "排队中"))
        pct = int(max(0, min(100, float(task.job.get("progress") or 0) * 100)))
        # Local imports only report stages. Avoid a percentage stuck at 20%.
        busy = task.key == "local" or pct == 0
        self.progress.setRange(0, 0 if busy else 100)
        if not busy:
            self.progress.setValue(pct)
        self.elapsed_label.setText(task.elapsed if busy else f"{pct}%   ·   {task.elapsed}")

    def _toggle_error_details(self, visible: bool) -> None:
        self.error_detail_box.setVisible(visible)
        self.details_toggle.setText(tr("收起") if visible else tr("错误详情"))

    def _show_error(self, message: str, *, retry=None, settings=False, cache=None, details="") -> None:
        self._remember_scroll()
        self._active_task = None
        self._error_source = str(message)
        self._error_details = details
        self._retry_action = retry
        self._error_settings = settings
        self._cache_action = cache
        if not details and (len(message) > 220 or "\n" in message):
            details = message
            message = "请展开错误详情，检查数据后重试。"
        self.error_label.setText(t_dynamic(message))
        self.error_detail_box.setPlainText(details)
        self.details_toggle.setVisible(bool(details))
        self.details_toggle.setChecked(False)
        self._toggle_error_details(False)
        self.retry_button.setVisible(retry is not None)
        self.error_settings.setVisible(bool(settings))
        self.cache_button.setVisible(cache is not None)
        self.previous_button.setVisible(self.data is not None and cache is None)
        self.stack.setCurrentWidget(self.error_page)
        if retry:
            self.retry_button.setFocus()

    def _retry(self) -> None:
        if self._retry_action:
            self._retry_action()

    def _update_meta(self) -> None:
        meta = self.api.meta()
        self.demo_button.setVisible(meta.get("demo_available", True))
        self._set_home_hint(self._home_hint, self._home_action)

    def _refresh_local_players(self) -> None:
        try:
            self.local_players = self.api.local_players() or []
        except Exception:  # noqa: BLE001
            self.local_players = []
        ids = {str(item.get("id")) for item in self.local_players}
        if str(self.local_player) not in ids:
            self.local_player = self.local_players[0].get("id") if self.local_players else None

    def _open_setup(self) -> None:
        resume = self._home_action if self.stack.currentWidget() is self.home_page else None
        local_task = self._jobs.get("local")
        dialog = SetupDialog(
            self, self.api,
            local_first=self.stack.currentWidget() is self.error_page and self._error_settings == "local",
            local_busy=bool(local_task and (not local_task.finished or local_task.job["status"] == "disconnected")),
        )
        dialog.exec()
        dialog.deleteLater()
        if self.api.api_configured:
            self._set_home_hint("")
        self._update_meta()
        if self.stack.currentWidget() is self.home_page:
            self.user_input.setFocus()
            if resume and self.api.api_configured:
                resume()

    # ------------------------------------------------------------------ jobs
    def _start_job(self, task: AnalysisTask) -> None:
        self._jobs[task.key] = task
        self._open_task(task)
        self._poll_timer.start()
        self._poll_job()

    def _open_task(self, task: AnalysisTask) -> None:
        if not task.finished:
            self._active_task = task
            self._show_progress(task)
            return
        self._active_task = None
        if task.job["status"] == "disconnected":
            self._show_error(
                "暂时无法读取进度。重试会重新连接已有任务。",
                retry=partial(self._resume_poll, task),
            )
            return
        self._jobs.pop(task.key, None)
        if task.job["status"] == "done":
            try:
                self._render_dashboard_guarded(task.load(task.job))
                return
            except Exception as exc:
                retry = task.retry if task.key == "local" else partial(self._open_task, task)
                self._show_error(str(exc), retry=retry, settings="local" if task.key == "local" else False)
        else:
            error = task.job.get("error") or "任务失败"
            hint = task.job.get("message") if task.key == "local" else None
            if hint == "失败":
                hint = None
            self._show_error(
                hint or error, details=error if hint else "", retry=task.retry,
                settings="local" if task.key == "local" else task.key != "demo", cache=task.cache,
            )

    def _resume_poll(self, task: AnalysisTask) -> None:
        task.job = {}
        task.poll_failures = 0
        self._start_job(task)

    def _poll_job(self) -> None:
        for task in list(self._jobs.values()):
            if task.finished:
                continue
            try:
                job = self.api.job(task.job_id)
                task.job = dict(job) if job else {"status": "failed", "error": "任务不存在"}
                task.poll_failures = 0
            except Exception:  # noqa: BLE001 - resume polling without a second submission
                task.poll_failures += 1
                task.job["message"] = "暂时无法读取进度，正在重连…"
                if task.poll_failures >= 3:
                    task.job["status"] = "disconnected"
            if self._active_task is task:
                self._open_task(task)
        if not any(not task.finished for task in self._jobs.values()):
            self._poll_timer.stop()
        if self.stack.currentWidget() is self.home_page:
            self._update_activity()

    # ------------------------------------------------------------------ actions
    def _search(self) -> None:
        username = player_name(self.user_input.text())
        if not username:
            self._set_home_hint("请输入用户名、数字 ID 或 osu! 玩家主页链接。")
            self.user_input.setFocus()
            self.user_input.selectAll()
            return
        self._analyze_api(username)

    def _analyze_api(self, username: str) -> None:
        self._set_home_hint("")
        is_demo = username.lower() in {"demo", "demo_player"}
        key = "demo" if is_demo else "api:" + username.casefold()
        if key in self._jobs:
            self._open_task(self._jobs[key])
            return
        retry = partial(self._analyze_api, username)
        if not is_demo and not self.api.api_configured:
            self._show_home()
            self._set_home_hint("搜索这位玩家需要先绑定 osu! API。", retry)
            self.setup_link.setFocus()
            return

        try:
            started = self.api.start_analysis(username, demo=is_demo, refresh=True)
        except Exception as exc:
            self._show_error(str(exc), retry=retry, settings=not is_demo)
            return

        def load(job: dict) -> dict:
            # The resolved ID also handles renamed players / profile aliases.
            return self.api.player_payload("demo_player" if is_demo else str(job.get("user_id") or username))

        self._start_job(AnalysisTask(
            started["job_id"], key, "正在分析玩家…", username, load, retry,
        ))

    def _analyze_local(self) -> None:
        self._set_home_hint("")
        self._refresh_local_players()
        self._load_local(self.local_mode, self.local_player)

    def _load_local(self, mode: str, player_id, *, force: bool = False) -> None:
        if "local" in self._jobs:
            self._open_task(self._jobs["local"])
            return
        retry = partial(self._load_local, mode, player_id, force=force)
        player = str(player_id) if player_id is not None else None
        try:
            plan = self.api.local_plan(mode, player)
            if not force and plan["fresh"]:
                self._read_local(mode, player)
                return
            cache = partial(self._read_local, mode, player) if plan["cached"] else None
            if plan["problem"]:
                message = (
                    "未找到 client.realm。请在设置里选择 lazer 数据目录，或先登录 osu!lazer 并游玩。"
                    if plan["problem"] == "missing_realm" else
                    "未找到官方 pp 引擎。请使用完整桌面包，或先构建 osu-pp-bridge。"
                )
                self._show_error(
                    message, retry=retry, settings="local",
                    cache=cache,
                )
                return
            if plan.get("rescan"):
                player = None
            started = self.api.start_local_import(int(player) if player else None)
        except Exception as exc:
            self._show_error(str(exc), retry=retry, settings="local")
            return

        def load(job: dict) -> dict:
            self._refresh_local_players()
            if not self.local_players:
                raise ValueError(tr("没有找到本地 lazer 玩家：请确认已登录过 osu!lazer。"))
            return self.api.local_payload(mode, player or str(self.local_player))

        title = "正在重算本地成绩…" if player else "正在扫描本地成绩（lazer + stable）…"
        subject = next(
            (p.get("username", "") for p in self.local_players if str(p.get("id")) == player), ""
        )
        self._start_job(AnalysisTask(started["job_id"], "local", title, subject, load, retry, cache=cache))

    def _refresh_current(self) -> None:
        if self.current_kind == "local":
            self._load_local(self.local_mode, self.local_player, force=True)
        elif self.current_user:
            self._analyze_api(self.current_user)

    def _read_local(self, mode: str, player) -> None:
        try:
            payload = self.api.local_payload(mode, str(player) if player is not None else None)
        except Exception as exc:
            if self.current_kind == "local" and self.data is not None and not self._dashboard_dirty:
                self.player_combo.setCurrentIndex(self.player_combo.findData(self.local_player))
                self.mode_group.buttons()[int(self.local_mode == "all")].setChecked(True)
            self._show_error(
                str(exc), retry=partial(self._load_local, mode, player, force=True), settings="local",
            )
            return
        self._render_dashboard_guarded(payload)

    def _switch_local_mode(self, mode: str) -> None:
        if mode != self.local_mode:
            self._read_local(mode, self.local_player)

    def _switch_local_player(self, index: int) -> None:
        if 0 <= index < self.player_combo.count():
            player_id = self.player_combo.itemData(index)
            if player_id is None:
                self.player_combo.setCurrentIndex(self.player_combo.findData(self.local_player))
                self._load_local(self.local_mode, None, force=True)
            elif str(player_id) != str(self.local_player):
                self._read_local(self.local_mode, player_id)

    # ------------------------------------------------------------------ dashboard
    def _remember_scroll(self) -> None:
        if self.stack.currentWidget() is self.dashboard_page and self._sections_ready:
            self._saved_scroll = (
                self.dash_scroll.verticalScrollBar().value(),
                self.top_table.verticalScrollBar().value(),
                self.top_table.horizontalScrollBar().value(),
            )

    def _restore_scroll(self) -> None:
        top, row, column = self._saved_scroll

        def restore() -> None:
            self.top_table.verticalScrollBar().setValue(row)
            self.top_table.horizontalScrollBar().setValue(column)
            self.dash_scroll.verticalScrollBar().setValue(top)
            self._sync_nav()

        QTimer.singleShot(0, self.top_table, restore)

    def _add_section(self, name: str, card: QWidget) -> None:
        self._sections[name] = card
        self.dash_layout.addWidget(card)

    def _sync_nav(self) -> None:
        if not self._sections_ready:
            return
        scroll = self.dash_scroll.verticalScrollBar()
        current = "overview"
        for key, card in self._sections.items():
            if card.y() <= scroll.value() + 24:
                current = key
        if current == "overview" and self.filter_card and self.filter_card.y() <= scroll.value() + 24:
            current = "filter"
        if scroll.value() and scroll.value() == scroll.maximum():
            current = "top"
        for key, button in self.nav_buttons.items():
            button.setChecked(key == current)

    def _jump(self, key: str) -> None:
        if key == "filter":
            self._show_filter_result()
            self._sync_nav()
            return
        if key not in self._sections:
            return
        target = 0 if key == "overview" else self._sections[key].y() - 12
        self.dash_scroll.verticalScrollBar().setValue(target)
        self._sync_nav()

    def _find_map(self) -> None:
        if self.stack.currentWidget() is self.dashboard_page:
            self._jump("top")
            self.map_search.setFocus()
            self.map_search.selectAll()

    def _render_dashboard(self, payload: dict, *, keep_scroll: bool = False) -> None:
        if keep_scroll:
            self._remember_scroll()
        else:
            self._saved_scroll = (0, 0, 0)
        # A filter belongs to a single analysis snapshot. Theme/language changes
        # keep that object, every new result (including recompute) invalidates it.
        if payload is not self.data:
            self._reset_filter()
            self._table_query = ""
            self._sort_key, self._sort_dir = "pp", -1
        self._sections_ready = False
        self._sections.clear()
        self._dashboard_dirty = False
        self.data = payload
        meta = payload.get("meta") or {}
        self.current_kind = "local" if meta.get("local") else ("demo" if meta.get("demo") else "api")
        self.current_user = (payload.get("user") or {}).get("username") or ""
        if self.current_kind == "local":
            self.local_mode = "all" if meta.get("mode") == "all" else "official"
            player_id = (meta.get("player") or {}).get("id")
            if player_id is not None:
                self.local_player = player_id
        self.filter_card = None
        self._clear_layout(self.dash_layout)

        # 1) banners
        if self.current_kind == "local":
            self.dash_layout.addWidget(self._build_local_banner(payload))

        # 2) player card
        self._add_section("overview", self._build_player_card(payload))

        # 3) metrics
        self.dash_layout.addWidget(self._build_metrics(payload))

        # 4) filter result (hidden unless applied)
        if self.filter_result:
            self.filter_card = self._build_filter_card(self.filter_result)
            self.dash_layout.addWidget(self.filter_card)

        # 5) skills
        self._add_section("skills", self._build_skills_card(payload))

        # 6) mods + tags
        self._add_section("mods", self._build_mods_card(payload))
        if payload.get("tag_frequencies"):
            self.dash_layout.addWidget(self._build_tags_card(payload))

        # 7) charts
        if self.current_kind == "local" and payload.get("monthly_pp"):
            self._add_section("trend", self._build_monthly_card(payload))
        # Local scores have no osu! profile rank history: no rank-trend card.
        if self.current_kind != "local" and len(payload.get("rank_history") or []) >= 2:
            self._add_section("trend", self._build_trend_card(payload))
        self.nav_buttons["trend"].setVisible("trend" in self._sections)
        self._add_section("dist", self._build_dist_card(payload))

        # 8) top table
        self._add_section("top", self._build_top_table_card(payload))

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

        self.stack.setCurrentWidget(self.dashboard_page)
        widgets.localize_buttons(self.dash_scroll)
        self.dash_layout.addStretch(1)
        self._sections_ready = True
        self._update_filter_button()
        self._restore_scroll()

    def _build_local_banner(self, payload: dict) -> QWidget:
        meta = payload.get("meta") or {}
        career = payload.get("career") or {}
        frame = QFrame()
        frame.setObjectName("localBanner")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(label("本地成绩", role="localTitle"))
        self.player_combo = QComboBox(frame)
        self.player_combo.setObjectName("localSelect")
        for player in self.local_players:
            stable = player.get("stable_scores") or 0
            text = f"{player.get('username')} ({fmt_int(player.get('total_scores'))}"
            if stable:
                text += f" · stable {fmt_int(stable)}"
            text += ")"
            self.player_combo.addItem(text, player.get("id"))
        self.player_combo.addItem(tr("重新扫描所有玩家…"), None)
        self.player_combo.setAccessibleName(tr("本地玩家"))
        selected = -1
        for index in range(self.player_combo.count()):
            if str(self.player_combo.itemData(index)) == str(self.local_player):
                selected = index
                break
        if selected >= 0:
            self.player_combo.setCurrentIndex(selected)
        self.player_combo.setVisible(bool(self.local_players))
        self.player_combo.setMaximumWidth(240)
        self.player_combo.activated.connect(self._switch_local_player)
        layout.addWidget(self.player_combo)

        stable_info = meta.get("stable") or {}
        stable_n = int(stable_info.get("scores") or 0)
        lazer_n = int(meta.get("lazer_scores") or max(0, int(meta.get("total_local_scores") or 0) - stable_n))
        total_scores = int(meta.get("total_local_scores") or lazer_n + stable_n)
        scored_count = int(career.get("scored_count") or meta.get("score_count") or meta.get("pp_eligible") or 0)
        not_counted = max(0, total_scores - scored_count)
        text = tr(
            "lazer {lazer} + stable {stable} · 计分 {scored} · {not_counted} 不计",
            lazer=fmt_int(lazer_n),
            stable=fmt_int(stable_n),
            scored=fmt_int(scored_count),
            not_counted=fmt_int(not_counted),
        )
        self.banner_text = label(text, role="bannerText", wrap=True)
        layout.addWidget(self.banner_text, 1)

        mode_frame = QFrame()
        mode_frame.setObjectName("segmented")
        mode_row = QHBoxLayout(mode_frame)
        mode_row.setContentsMargins(2, 2, 2, 2)
        mode_row.setSpacing(2)
        self.mode_group = QButtonGroup(mode_frame)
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
        refresh = QPushButton(tr("刷新"))
        refresh.setProperty("role", "topbarButton")
        refresh.setToolTip(tr("重新计算各项数据"))
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(self._refresh_current)
        if self.current_kind != "demo":
            name_row.addWidget(refresh)
        name_row.addStretch(1)
        name_col.addLayout(name_row)
        meta = payload.get("meta") or {}
        if self.current_kind == "demo":
            sub = tr("真实谱面 · 合成成绩")
        else:
            source = tr("本地成绩") if is_local else "osu! API"
            generated = meta.get("generated_at")
            try:
                timestamp = datetime.fromisoformat(str(generated)).astimezone().strftime("%Y-%m-%d %H:%M")
            except (ValueError, OSError, OverflowError):
                timestamp = ""
            sub = f"{source}  ·  {timestamp}" if timestamp else source
        name_col.addWidget(label(sub, role="playerSub"))
        layout.addLayout(name_col)
        layout.addStretch(1)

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
        if self.current_kind == "demo":
            recon_text, recon_kind = tr("演示"), "warn"
        elif is_local:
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
                f"{(payload.get('user') or {}).get('country_code') or tr('国家')} #{fmt_int(career.get('country_rank'))}"
                if career.get("country_rank")
                else "",
            ),
            (
                "准确率",
                f"{float(accuracy):.2f}%" if accuracy is not None else "—",
                "每图最佳加权平均" if is_local else "玩家资料页",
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
            (
                "重算 pp", fmt_pp(career.get("pp_total_estimate")),
                f"{fmt_pp(career.get('pp_recomputed'))} + {fmt_pp(career.get('bonus_pp'))} bonus",
            ),
            (
                "最高 SR",
                f"{career.get('max_sr')}★" if career.get("max_sr") else "—",
                tr("有效成绩 {n} 条", n=fmt_int(career.get("score_count"))),
            ),
        ]
        if career.get("global_rank") is None:
            items.pop(0)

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
            note = tr(
                "按 {n} 条最佳成绩加权，偏向 {dominant}。ACC PP 和 BONUS 单列。",
                n=skills3.get("sample", "—"),
                dominant=str(skills3.get("dominant", "")).upper(),
            )
        else:
            note = tr("三维分量数据不可用（缺少 pp 分量）。")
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
            ("Aim pp", 70, "pp_aim"),
            ("Speed pp", 80, "pp_speed"),
            ("Reading pp", 91, "pp_reading"),
            ("Acc pp", 68, "pp_accuracy"),
            ("IF FC 总 pp", 88, "pp_fc"),
            ("Combo", 100, "combo"),
            ("Miss", 56, "miss"),
            ("日期", 90, "date"),
        ]

    @staticmethod
    def _sort_value(play: dict, key: str):
        if key == "date":
            return play.get("ended_at") or None
        value = play.get(key)
        if key == "pp" and value is None:
            value = play.get("engine_pp")
        return float(value) if value is not None else None

    def _sorted_top_plays(self) -> list[dict]:
        plays = (self.data or {}).get("top_plays") or []
        ranked = []
        missing = []
        for rank, play in enumerate(plays, 1):
            score = play if play.get("position") else {**play, "position": rank}
            value = self._sort_value(play, self._sort_key)
            if value is None:
                missing.append(score)
            else:
                ranked.append((value, score))
        ranked.sort(key=lambda pair: pair[0], reverse=self._sort_dir < 0)
        return [score for _, score in ranked] + missing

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
            self._sort_dir = 1 if key == "miss" else -1
        self._refresh_top_table()

    def _fill_top_table(self, table: QTableWidget) -> None:
        plays = self._sorted_top_plays()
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
            title, artist, version = escape(title), escape(artist), escape(version)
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

            search = " ".join((
                str(play.get("title") or ""), str(play.get("artist") or ""),
                str(play.get("version") or ""), str(map_id), mods, platform,
            )).casefold()
            table.setItem(row_index, 0, widgets.RankItem(play["position"], search))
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
        table = widgets.ScoreTable()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels([tr(name) for name, _, _ in columns])
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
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
        table.setFixedHeight(height)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        return table

    def _filter_maps(self, text: str) -> None:
        self._table_query = text
        terms = text.casefold().split()
        count = 0
        for row, searchable in enumerate(self._map_index):
            matched = all(term in searchable for term in terms)
            self.top_table.setRowHidden(row, not matched)
            count += int(matched)
        self.map_count.setText(f"{count} / {len(self._map_index)}")
        self.map_empty.setVisible(count == 0)
        self.top_table.verticalScrollBar().setValue(0)

    def _refresh_top_table(self) -> None:
        table = self.top_table
        labels = []
        table.setUpdatesEnabled(False)
        try:
            for name, _, key in self._top_columns():
                title = tr(name)
                if key and key == self._sort_key:
                    title += " ▼" if self._sort_dir < 0 else " ▲"
                labels.append(title)
            table.setHorizontalHeaderLabels(labels)
            if not table.rowCount():
                self._fill_top_table(table)
            else:
                order = {play["position"]: i for i, play in enumerate(self._sorted_top_plays())}
                for i in range(table.rowCount()):
                    rank = table.item(i, 0)
                    rank.order = order[rank.position]
                # Qt moves the map links and their delegates along with the score.
                table.sortItems(0, Qt.SortOrder.AscendingOrder)
            self._map_index = [table.item(i, 0).search for i in range(table.rowCount())]
            self._filter_maps(self._table_query)
            self._apply_columns()
        finally:
            table.setUpdatesEnabled(True)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._sections_ready and not self._dashboard_dirty:
            self._apply_columns()

    def _full_columns(self) -> bool:
        return self.width() >= 1420 if self._expanded_columns is None else self._expanded_columns

    def _toggle_columns(self) -> None:
        self._expanded_columns = not self._full_columns()
        self._apply_columns()

    def _apply_columns(self) -> None:
        expanded = self._full_columns()
        optional = set(range(7, 12))
        if self.width() < 1010:
            optional.add(12)
        for index, (_, _, key) in enumerate(self._top_columns()):
            # Never hide the column that explains the current order.
            hidden = not expanded and index in optional and key != self._sort_key
            if self.top_table.isColumnHidden(index) != hidden:
                self.top_table.setColumnHidden(index, hidden)
        self.top_table.fit_title()
        self.columns_button.setText(tr("精简列") if expanded else tr("全部列"))

    def _build_top_table_card(self, payload: dict) -> QWidget:
        search = QWidget()
        row = QHBoxLayout(search)
        row.setContentsMargins(0, 0, 0, 0)
        self.map_count = label("", role="muted")
        self.map_search = QLineEdit()
        self.map_search.setMinimumWidth(310)
        self.map_search.setPlaceholderText(tr("搜索谱面、曲师、难度或 Mods") + "  ·  Ctrl+F")
        self.map_search.setAccessibleName(tr("搜索谱面、曲师、难度或 Mods"))
        self.map_search.setClearButtonEnabled(True)
        self.map_search.setText(self._table_query)
        self.map_search.textChanged.connect(self._filter_maps)
        row.addWidget(self.map_count)
        row.addWidget(self.map_search)
        self.columns_button = self._button("全部列", self._toggle_columns, "topbarButton")
        self.columns_button.setToolTip(tr("显示或隐藏各项 pp 和 IF FC"))
        row.addWidget(self.columns_button)
        frame, body = widgets.card("Top 200 成绩", right=search)
        self.map_empty = label("没有匹配的成绩，请尝试其他关键词。", role="warn")
        body.addWidget(self.map_empty)
        self.top_table = table = self._make_table(self._top_columns(), height=510)
        table.horizontalHeader().setSectionsClickable(True)
        table.horizontalHeader().sectionClicked.connect(self._on_top_header_click)
        pill_delegate = widgets.PillDelegate(table)
        table.setItemDelegateForColumn(2, pill_delegate)
        table.setItemDelegateForColumn(4, pill_delegate)
        table.setItemDelegateForColumn(3, widgets.StarRatingDelegate(table))
        self._refresh_top_table()
        body.addWidget(table)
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
        if len(include) + len(exclude) > 4:
            rules = widgets.pill(tr("{n} 项条件", n=len(include) + len(exclude)))
            rules.setToolTip("  ".join([f"✓ {m}" for m in include] + [f"× {m}" for m in exclude]))
            right_layout.addWidget(rules)
            if platform != "all":
                right_layout.addWidget(widgets.pill(platform, platform))
        elif include or exclude or platform != "all":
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
        frame, body = widgets.card("筛选结果", right=right)

        breakdown = f"{fmt_pp(pp.get('weighted'))} + {fmt_pp(pp.get('bonus'))} bonus"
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

        if self.current_kind == "demo":
            scope = tr("演示成绩")
        elif result.get("scope") == "all-scored":
            scope = tr("本地计分成绩")
        elif result.get("scope") == "extended":
            scope = tr("官方最佳成绩")
        else:
            scope = tr("已缓存的最佳成绩")
        note = tr("基于{scope}，每张谱面只取最高 pp。筛选仅影响本表。", scope=scope)
        body.addWidget(label(note, role="tiny", wrap=True))

        if result.get("top_plays"):
            body.addWidget(self._make_filter_table(result))
        else:
            body.addWidget(label("没有符合条件的成绩。请调整模组或平台。", role="warn"))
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
        rows = result.get("top_plays") or []
        table = self._make_table(columns, height=min(410, 54 + 46 * len(rows)), header_bg=theme.TABLE_HEAD)
        delegate = widgets.PillDelegate(table)
        table.setItemDelegateForColumn(2, delegate)
        table.setItemDelegateForColumn(4, delegate)
        table.setRowCount(len(rows))
        for row_index, play in enumerate(rows):
            table.setRowHeight(row_index, 46)
            map_id = int(play.get("beatmap_id") or 0)
            title = escape(str(play.get("title") or "—"))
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
                badge = QTableWidgetItem(text)
                badge.setData(ROLE, kind)
                badge.setFlags(Qt.ItemFlag.ItemIsEnabled)
                table.setItem(row_index, column, badge)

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
        if self.current_kind == "local":
            player = str(self.local_player) if self.local_player is not None else None
            query = partial(self.api.local_mod_filter, self.local_mode, player)
        else:
            query = partial(self.api.player_mod_filter, self.current_user)
        dialog = ModFilterDialog(
            self, self.data, self.mod_include, self.mod_exclude,
            platform=(self.filter_result or {}).get("platform", "all"), query=query,
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted or dialog.filter_result is None:
            return
        self.mod_include, self.mod_exclude = dialog.include, dialog.exclude
        self.filter_result = dialog.filter_result
        self._remove_filter_card()
        self.filter_card = self._build_filter_card(self.filter_result)
        widgets.localize_buttons(self.filter_card)
        self.dash_layout.insertWidget(self.dash_layout.indexOf(self._sections["skills"]), self.filter_card)
        self._update_filter_button()
        QTimer.singleShot(0, self.filter_card, self._show_filter_result)

    def _show_filter_result(self) -> None:
        if self.filter_card is not None:
            self.dash_scroll.verticalScrollBar().setValue(self.filter_card.y() - 12)

    def _update_filter_button(self) -> None:
        text = tr("编辑筛选") if self.filter_result else tr("筛选成绩")
        self.filter_button.setText(text)
        self.nav_buttons["filter"].setVisible(self.filter_result is not None)

    def _remove_filter_card(self) -> None:
        if self.filter_card is not None:
            self.dash_layout.removeWidget(self.filter_card)
            self.filter_card.hide()
            self.filter_card.deleteLater()
            self.filter_card = None

    def _reset_filter(self) -> None:
        self.filter_result = None
        self.mod_include = []
        self.mod_exclude = []

    def _clear_filter(self) -> None:
        self._reset_filter()
        self._remove_filter_card()
        self._update_filter_button()
        self._jump("overview")
