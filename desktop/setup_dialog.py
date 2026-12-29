"""On-demand API connection and local score diagnostics."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.config import save_settings
from desktop import i18n, theme, widgets
from desktop.i18n import t as tr
from desktop.i18n import t_dynamic


class SetupDialog(QDialog):
    def __init__(self, parent, api, *, local_first=False, local_busy=False) -> None:
        super().__init__(parent)
        self.api = api
        self.local_busy = local_busy
        self._busy = False
        self.setModal(True)
        self.setMinimumSize(580, 370)
        self.resize(740, min(575, self.screen().availableGeometry().height() - 60))

        self.container = QVBoxLayout(self)
        self.container.setContentsMargins(0, 0, 0, 0)
        self._create_content(local_first)

    def _create_content(self, local_first):
        api = self.api
        self.setWindowTitle(tr("设置"))
        panel = QWidget(self)
        self.container.addWidget(panel)
        shell = QVBoxLayout(panel)
        shell.setContentsMargins(18, 16, 18, 16)
        shell.setSpacing(10)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget()
        outer = QVBoxLayout(content)
        outer.setContentsMargins(2, 0, 10, 2)
        outer.setSpacing(10)
        scroll.setWidget(content)
        shell.addWidget(scroll, 1)
        language_row = QHBoxLayout()
        language_title = widgets.label("界面语言", role="cardTitle")
        language_row.addWidget(language_title)
        language_row.addStretch()
        self.language = widgets.MenuPicker()
        self.language.setMinimumWidth(200)
        self.language.setAccessibleName(tr("界面语言"))
        language_title.setBuddy(self.language)
        for code, name in i18n.LANGUAGES:
            if code == "system":
                name = tr("跟随系统") + " · " + i18n.language_name(i18n.resolve_language(code))
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(
            getattr(api.settings, "language", "zh_CN"))))
        self.language.currentIndexChanged.connect(self._language_changed)
        language_row.addWidget(self.language)
        outer.addLayout(language_row)
        outer.addWidget(self._divider())
        top = QHBoxLayout()
        top.addWidget(widgets.label("在线玩家搜索", role="cardTitle"))
        top.addStretch(1)
        top.addWidget(
            widgets.pill(
                "已绑定" if api.api_configured else "未绑定", "ok" if api.api_configured else "warn"
            )
        )
        self.api_toggle = QPushButton()
        self.api_toggle.setAutoDefault(False)
        self.api_toggle.setProperty("role", "inline")
        self.api_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.api_toggle.clicked.connect(lambda: self._show_credentials(self.api_form.isHidden()))
        top.addWidget(self.api_toggle)
        outer.addLayout(top)
        self.api_form = QWidget()
        details = QVBoxLayout(self.api_form)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(10)
        outer.addWidget(self.api_form)
        details.addWidget(
            widgets.label(
                "凭据仅保存在本机。分析本地成绩和查看演示无需绑定 API。",
                role="muted",
                wrap=True,
            )
        )
        steps = widgets.label(
            tr(
                "1. 登录 osu! 官网，打开 <a href='https://osu.ppy.sh/home/account/edit#new-oauth-application' "
                "style='color:{pink}'>账号设置 → OAuth 应用 → New OAuth Application</a>。<br>"
                "2. 名称任意（如 osu-insight），回调地址可填 "
                "<code style='color:{text}'>http://127.0.0.1:8000/callback</code>，不需要额外权限。<br>"
                "3. 创建后复制 <b>Client ID</b> 与 <b>Client Secret</b> 填入下面，点「保存并测试」。",
                pink=theme.PINK_SOFT,
                text=theme.TEXT,
            ),
            role="muted",
            wrap=True,
        )
        steps.setTextFormat(Qt.TextFormat.RichText)
        steps.setOpenExternalLinks(True)
        steps.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        details.addWidget(steps)

        form = QHBoxLayout()
        form.setSpacing(10)
        id_box = QVBoxLayout()
        id_label = widgets.label("Client ID", role="muted")
        self.client_id = QLineEdit()
        id_label.setBuddy(self.client_id)
        self.client_id.setPlaceholderText(tr("例如 12345"))
        id_box.addWidget(id_label)
        id_box.addWidget(self.client_id)
        secret_box = QVBoxLayout()
        secret_label = widgets.label("Client Secret", role="muted")
        self.client_secret = QLineEdit()
        secret_label.setBuddy(self.client_secret)
        self.client_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret.setPlaceholderText(tr("粘贴 Client Secret"))
        secret_box.addWidget(secret_label)
        secret_box.addWidget(self.client_secret)
        form.addLayout(id_box, 1)
        form.addLayout(secret_box, 1)
        details.addLayout(form)

        outer.addSpacing(6)
        outer.addWidget(self._divider())
        local_header = QHBoxLayout()
        local_header.addWidget(widgets.label("本地成绩", role="cardTitle"))
        local_header.addStretch(1)
        self.check = check = QPushButton(tr("重新检测"))
        check.setAutoDefault(False)
        check.setProperty("role", "inline")
        check.setCursor(Qt.CursorShape.PointingHandCursor)
        check.clicked.connect(self.refresh_status)
        local_header.addWidget(check)
        outer.addLayout(local_header)
        self.status_box = QVBoxLayout()
        self.status_box.setSpacing(6)
        outer.addLayout(self.status_box)
        outer.addWidget(
            widgets.label(
                "从 lazer 识别玩家，合并同名的 stable 成绩。缺失的谱面需要联网下载。",
                role="muted",
                wrap=True,
            )
        )
        self.footer = widgets.label("", role="muted", wrap=True, selectable=True)
        outer.addWidget(self.footer)
        outer.addStretch(1)

        shell.addWidget(self._divider())
        self.message = widgets.label("", role="muted", wrap=True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.hide()
        shell.addWidget(self.message)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.skip_button = QPushButton(tr("关闭"))
        self.skip_button.setAutoDefault(False)
        self.skip_button.clicked.connect(self.reject)
        self.save_button = QPushButton(tr("保存并测试"))
        self.save_button.setDefault(True)
        self.save_button.setProperty("role", "primary")
        self.save_button.clicked.connect(self._save)
        for button in (self.skip_button, self.save_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(button)
        shell.addLayout(actions)

        self._task = widgets.BackgroundTask(panel)
        self._task.done.connect(self._on_bound)
        self._task.failed.connect(self._on_failed)
        self.refresh_status()
        widgets.localize_buttons(self)
        self._show_credentials(not local_first and not api.api_configured)

    def _language_changed(self, index: int) -> None:
        if self._busy or index < 0:
            return
        code = self.language.itemData(index)
        try:
            save_settings(self.api.settings, language=code)
        except OSError as exc:
            self._show_message(str(exc), error=True)
            self.language.blockSignals(True)
            self.language.setCurrentIndex(self.language.findData(self.api.settings.language))
            self.language.blockSignals(False)
            return
        i18n.set_language(code)
        expanded = not self.api_form.isHidden()
        draft = (self.client_id.text(), self.client_secret.text())
        self.client_secret.clear()
        old = self.container.takeAt(0).widget()
        old.hide()
        old.deleteLater()
        self._create_content(not expanded)
        self._show_credentials(expanded)
        self.client_id.setText(draft[0])
        self.client_secret.setText(draft[1])
        self.language.setFocus()

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{theme.LINE};border:none;")
        return line

    def _show_credentials(self, visible: bool) -> None:
        self.api_form.setVisible(visible)
        self.save_button.setVisible(visible)
        self.save_button.setDefault(visible)
        self.skip_button.setDefault(not visible)
        change = "更换凭据" if self.api.api_configured else "绑定 API"
        self.api_toggle.setText(tr("收起") if visible else tr(change))
        self.message.hide()
        if not visible:
            self.client_secret.clear()
        (self.client_id if visible else self.check).setFocus()

    def _choose_directory(self, kind: str, current: str, *, reset=False) -> None:
        directory = ""
        if not reset:
            path = Path(current)
            if kind == "lazer":
                path = path.parent
            directory = QFileDialog.getExistingDirectory(
                self, tr("选择 {kind} 目录", kind=kind), str(path if path.is_dir() else path.parent)
            )
            if not directory:
                return
        try:
            self.api.set_local_directory(kind, directory)
        except (OSError, ValueError) as exc:
            self._show_message(str(exc), error=True)
            return
        self.refresh_status()
        self._show_message("已保存目录，下次分析时会重新识别本地玩家。", ok=True)

    def refresh_status(self) -> None:
        status = self.api.setup_status()
        rows = [
            ("lazer", "lazer", status["lazer"]["path"], status["lazer"]["available"]),
            ("stable", "stable", status["stable"]["path"], status["stable"]["available"]),
            ("", "官方 pp 引擎", "", status["engine_ready"]),
        ]
        while self.status_box.count():
            item = self.status_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for kind, title, text, ok in rows:
            row = QFrame()
            row.setObjectName("setupRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(10, 7, 10, 7)
            layout.setSpacing(10)
            title_label = widgets.label(title, role="muted")
            title_label.setMinimumWidth(84)
            text_label = widgets.label(text, wrap=True, selectable=True)
            text_label.setTextFormat(Qt.TextFormat.PlainText)
            text_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text_label.setToolTip(text)
            layout.addWidget(title_label)
            layout.addWidget(text_label, 1)
            layout.addWidget(widgets.pill("就绪" if ok else "未就绪", "ok" if ok else "warn"))
            if kind:
                info = status[kind]
                if info.get("managed"):
                    layout.addWidget(widgets.label("由环境变量指定", role="muted"))
                else:
                    for reset in [True, False] if info.get("custom") else [False]:
                        button = QPushButton(tr("恢复默认") if reset else tr("选择目录"))
                        button.setAccessibleName(title + " " + button.text())
                        button.setProperty("role", "inline")
                        button.setAutoDefault(False)
                        button.setCursor(Qt.CursorShape.PointingHandCursor)
                        button.setEnabled(not self.local_busy)
                        if self.local_busy:
                            button.setToolTip(tr("请在本地分析结束后更改目录。"))
                        button.clicked.connect(
                            lambda _, k=kind, p=text, r=reset: self._choose_directory(k, p, reset=r)
                        )
                        layout.addWidget(button)
            self.status_box.addWidget(row)

        self.footer.setText(
            tr(
                "版本 {version} · 算法 {epoch} · 限流 {rate}/min\n配置文件 {settings}",
                version=status["version"],
                epoch=status.get("algorithm_epoch", "—"),
                rate=status.get("rate_limit_per_minute", "—"),
                settings=status["settings_file"],
            )
        )

    def reject(self) -> None:
        if not self._busy:
            self.client_secret.clear()
            super().reject()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for index in range(self.status_box.count()):
            self.status_box.itemAt(index).widget().setEnabled(not busy)
        self.save_button.setText(tr("验证中…") if busy else tr("保存并测试"))
        for item in (
            self.api_toggle,
            self.language,
            self.client_id,
            self.client_secret,
            self.skip_button,
            self.save_button,
            self.check,
        ):
            item.setEnabled(not busy)

    def _save(self) -> None:
        if self._busy:
            return
        client_id = self.client_id.text().strip()
        client_secret = self.client_secret.text().strip()
        if not client_id or not client_secret:
            self._show_message("请填写 Client ID 和 Client Secret", error=True)
            (self.client_id if not client_id else self.client_secret).setFocus()
            return
        if not client_id.isascii() or not client_id.isdecimal():
            self._show_message("Client ID 只能包含数字。", error=True)
            self.client_id.setFocus()
            self.client_id.selectAll()
            return
        self._set_busy(True)
        self._show_message("正在向 osu! API 验证凭据…")
        self._task.run(lambda: self.api.bind_api(client_id, client_secret))

    def _show_message(self, text: str, *, error: bool = False, ok: bool = False) -> None:
        self.message.setText(t_dynamic(text))
        self.message.show()
        self.message.setProperty("role", "setupError" if error else "setupOk" if ok else "muted")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

    def _on_bound(self, result) -> None:
        self.client_secret.clear()
        self._show_message("✓ API 绑定成功，现在可以搜索任意玩家了。", ok=True)
        QTimer.singleShot(450, self, self.accept)

    def _on_failed(self, error: str) -> None:
        self._set_busy(False)
        self._show_message(tr("绑定失败：{error}", error=error), error=True)
        self.client_secret.setFocus()
        self.client_secret.selectAll()
