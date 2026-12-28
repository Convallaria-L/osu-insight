"""First-run setup guide: bind osu! API + show local path / engine status."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from desktop import theme, widgets
from desktop.i18n import t as tr, t_dynamic


class SetupDialog(QDialog):
    def __init__(self, parent, api, on_changed: Callable[[], None] | None = None) -> None:
        super().__init__(parent)
        self.api = api
        self.on_changed = on_changed
        self._busy = False
        self.setWindowTitle(tr("首次使用引导"))
        self.setModal(True)
        self.setMinimumWidth(720)
        self.setStyleSheet(f"QDialog {{ background: {theme.BG}; }}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 20)
        outer.setSpacing(10)
        outer.addWidget(widgets.label("首次使用引导", role="cardTitle"))
        outer.addWidget(
            widgets.label(
                "osu-insight 可以只分析本地成绩；要搜索任意玩家（API 模式），需要绑定 osu! API 应用。"
                "API 绑定信息只保存在本机。",
                role="muted",
                wrap=True,
            )
        )

        self.status_box = QVBoxLayout()
        self.status_box.setSpacing(6)
        outer.addLayout(self.status_box)

        outer.addWidget(self._divider())
        outer.addWidget(widgets.label("① 绑定 osu! API（可选，推荐）", role="cardTitle"))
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
        outer.addWidget(steps)

        form = QHBoxLayout()
        form.setSpacing(10)
        id_box = QVBoxLayout()
        id_label = widgets.label("Client ID", role="muted")
        self.client_id = QLineEdit()
        self.client_id.setPlaceholderText(tr("例如 12345"))
        id_box.addWidget(id_label)
        id_box.addWidget(self.client_id)
        secret_box = QVBoxLayout()
        secret_label = widgets.label("Client Secret", role="muted")
        self.client_secret = QLineEdit()
        self.client_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret.setPlaceholderText(tr("粘贴 Client Secret"))
        secret_box.addWidget(secret_label)
        secret_box.addWidget(self.client_secret)
        form.addLayout(id_box, 1)
        form.addLayout(secret_box, 1)
        outer.addLayout(form)

        self.message = widgets.label("", role="muted", wrap=True)
        outer.addWidget(self.message)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.save_button = QPushButton("保存并测试")
        self.save_button.setProperty("role", "primary")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.clicked.connect(self._save)
        self.skip_button = QPushButton("稍后设置")
        self.skip_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_button.clicked.connect(self._skip)
        actions.addWidget(self.save_button)
        actions.addWidget(self.skip_button)
        actions.addStretch(1)
        outer.addLayout(actions)

        outer.addWidget(self._divider())
        outer.addWidget(widgets.label("② 本地成绩（可选）", role="cardTitle"))
        self.local_box = QVBoxLayout()
        self.local_box.setSpacing(6)
        outer.addLayout(self.local_box)
        outer.addWidget(
            widgets.label(
                "首次分析本地成绩时会读取上面的 lazer Realm / stable scores.db；缺失的谱面会自动下载并缓存（需要联网）。"
                "使用 stable 成绩时请先打开过 osu!stable 并登录。",
                role="muted",
                wrap=True,
            )
        )
        self.footer = widgets.label("", role="muted", wrap=True)
        outer.addWidget(self.footer)

        self._task = widgets.BackgroundTask(self)
        self._task.done.connect(self._on_bound)
        self._task.failed.connect(self._on_failed)
        self.refresh_status()
        widgets.localize_buttons(self)
        self.client_id.setFocus()

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{theme.LINE};border:none;")
        return line

    def refresh_status(self) -> None:
        status = self.api.setup_status()
        rows = [
            (
                "osu! API",
                "已绑定 — 可以搜索任意玩家" if status["api_configured"] else "未绑定 — 只能分析本地成绩",
                status["api_configured"],
            ),
            (
                "lazer Realm",
                status["lazer"]["path"]
                if status["lazer"]["available"]
                else tr("未找到（{path}）", path=status["lazer"]["path"]),
                status["lazer"]["available"],
            ),
            (
                "stable scores.db",
                status["stable"]["path"]
                if status["stable"]["available"]
                else tr("未找到（{path}）", path=status["stable"]["path"])
                + (tr("，Songs 目录存在") if status["stable"].get("songs") else ""),
                status["stable"]["available"],
            ),
            ("官方 pp 引擎", "就绪" if status["engine_ready"] else "不可用", status["engine_ready"]),
        ]
        while self.status_box.count():
            item = self.status_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for title, text, ok in rows:
            row = QFrame()
            row.setObjectName("setupRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(10, 7, 10, 7)
            layout.setSpacing(10)
            title_label = widgets.label(title, role="muted")
            title_label.setMinimumWidth(118)
            text_label = widgets.label(text, wrap=True)
            layout.addWidget(title_label)
            layout.addWidget(text_label, 1)
            layout.addWidget(widgets.pill("OK" if ok else "未就绪", "ok" if ok else "warn"))
            self.status_box.addWidget(row)

        while self.local_box.count():
            item = self.local_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for title, path, ok in (
            ("lazer", status["lazer"]["path"], status["lazer"]["available"]),
            ("stable", status["stable"]["path"], status["stable"]["available"]),
        ):
            row = QFrame()
            row.setObjectName("setupRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(10, 6, 10, 6)
            layout.setSpacing(8)
            layout.addWidget(widgets.label(title, role="muted"))
            path_label = widgets.label(path, selectable=True)
            path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            path_label.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace; font-size: 11px;")
            layout.addWidget(path_label, 1)
            layout.addWidget(widgets.pill("已找到" if ok else "未找到", "ok" if ok else "warn"))
            self.local_box.addWidget(row)

        self.footer.setText(
            tr(
                "版本 {version} · 数据目录 {home}{desktop} · 配置文件 {settings}",
                version=status["version"],
                home=status["home"],
                desktop=tr(" · 桌面版") if status["frozen"] else "",
                settings=status["settings_file"],
            )
        )

    def _save(self) -> None:
        if self._busy:
            return
        client_id = self.client_id.text().strip()
        client_secret = self.client_secret.text().strip()
        if not client_id or not client_secret:
            self._show_message("请填写 Client ID 和 Client Secret", error=True)
            return
        self._busy = True
        self.save_button.setEnabled(False)
        self.save_button.setText(tr("验证中…"))
        self._show_message("正在向 osu! API 验证凭据…")
        self._task.run(lambda: self.api.bind_api(client_id, client_secret))

    def _show_message(self, text: str, *, error: bool = False, ok: bool = False) -> None:
        self.message.setText(t_dynamic(text))
        self.message.setProperty("role", "setupError" if error else "setupOk" if ok else "muted")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

    def _on_bound(self, result) -> None:
        self._busy = False
        self.save_button.setEnabled(True)
        self.save_button.setText(tr("保存并测试"))
        self._show_message("✓ API 绑定成功，现在可以搜索任意玩家了。", ok=True)
        self.refresh_status()
        if self.on_changed:
            self.on_changed()
        QTimer.singleShot(900, self.accept)

    def _on_failed(self, error: str) -> None:
        self._busy = False
        self.save_button.setEnabled(True)
        self.save_button.setText(tr("保存并测试"))
        self._show_message(tr("绑定失败：{error}", error=error), error=True)

    def _skip(self) -> None:
        try:
            self.api.mark_onboarded()
        except Exception as exc:  # noqa: BLE001 - still close the dialog
            self._show_message(tr("无法保存设置：{exc}", exc=exc), error=True)
            return
        if self.on_changed:
            self.on_changed()
        self.accept()
