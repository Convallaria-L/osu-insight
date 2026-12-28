"""Edit platform and mod rules together, then apply them as one change."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.analysis.mod_filter import available_mods, available_platforms
from desktop import widgets
from desktop.i18n import t as tr


def mod_options(payload: dict) -> list[dict]:
    """Mod buckets present in the active pool: [{id, count}]."""
    available = payload.get("available_mods")
    if isinstance(available, list) and available:
        return [
            {"id": str(item.get("id")), "count": int(item.get("count") or 0)} for item in available
        ]

    return available_mods(payload.get("score_index") or payload.get("top_plays") or [])


class ModFilterDialog(QDialog):
    """Per-mod ✓/× selection; returns include/exclude lists (bucket ids)."""

    def __init__(
        self,
        parent,
        payload: dict,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        platform: str = "all",
        query=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("筛选成绩"))
        self.setModal(True)
        self.setFixedWidth(720)
        self.query = query
        self.filter_result = None
        self.platform = platform
        self._busy = False
        self.options = mod_options(payload)
        self._picks: dict[str, dict[str, QPushButton]] = {}
        self._rows: dict[str, QFrame] = {}
        self.include: list[str] = list(include or [])
        self.exclude: list[str] = list(exclude or [])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(10)
        outer.addWidget(widgets.label("选择成绩平台", role="cardTitle"))
        pool = payload.get("pool_platforms") or available_platforms(
            payload.get("score_index") or payload.get("top_plays") or []
        )
        counts = {name: int(pool.get(name) or 0) for name in ("stable", "lazer")}
        counts["all"] = sum(counts.values())
        self.platform_buttons = {}
        self.platform_group = QButtonGroup(self)
        platforms = QHBoxLayout()
        for key, caption in (
            ("all", "全部（{n}）"),
            ("stable", "仅 stable（{n}）"),
            ("lazer", "仅 lazer（{n}）"),
        ):
            text = tr(caption, n=widgets.fmt_int(counts[key]))
            button = QPushButton(text.replace("（", " (").replace("）", ")"))
            button.setProperty("role", "platform")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setEnabled(key == "all" or counts[key] > 0)
            self.platform_group.addButton(button)
            self.platform_buttons[key] = button
            platforms.addWidget(button, 1)
        selected = platform if counts.get(platform) else "all"
        self.platform_buttons[selected].setChecked(True)
        outer.addLayout(platforms)
        outer.addSpacing(6)
        outer.addWidget(widgets.label("筛选模组", role="cardTitle"))
        outer.addWidget(
            widgets.label(
                "✓ 必须包含，× 必须排除。不选则不限。DT 与 NC 合并统计。",
                role="muted",
                wrap=True,
            )
        )

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setFixedHeight(min(270, max(58, 50 * ((len(self.options) + 1) // 2))))
        container = QWidget()
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        for index, option in enumerate(self.options):
            row = self._build_row(option)
            grid.addWidget(row, index // 2, index % 2)
        grid.setRowStretch((len(self.options) + 1) // 2, 1)
        if not self.options:
            grid.addWidget(widgets.label("当前没有可选模组，仍可按平台筛选。", role="muted"))
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self.message = widgets.label("", role="setupError", wrap=True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.hide()
        outer.addWidget(self.message)
        actions = QHBoxLayout()
        self.clear_button = QPushButton(tr("重置"))
        self.clear_button.clicked.connect(self._clear)
        self.clear_button.setAutoDefault(False)
        actions.addWidget(self.clear_button)
        actions.addStretch(1)
        cancel = QPushButton(tr("取消"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.apply_button = QPushButton(tr("应用筛选"))
        self.apply_button.setProperty("role", "primary")
        self.apply_button.setDefault(True)
        self.apply_button.clicked.connect(self._apply)
        actions.addWidget(self.apply_button)
        for button in (self.clear_button, cancel, self.apply_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        outer.addLayout(actions)

        for mod_id in self.include:
            self._set_pick(mod_id, "in")
        for mod_id in self.exclude:
            self._set_pick(mod_id, "out")

    def _build_row(self, option: dict) -> QFrame:
        mod_id = option["id"]
        frame = QFrame()
        frame.setObjectName("modRow")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 5, 8, 5)
        layout.setSpacing(6)

        name = widgets.label(mod_id, role="cardTitle")
        name.setStyleSheet("font-size:13px;font-weight:700;")
        layout.addWidget(name)
        layout.addWidget(widgets.mod_icon_row(mod_id, 17))
        layout.addStretch(1)
        layout.addWidget(widgets.label(widgets.fmt_int(option["count"]), role="muted"))

        in_button = QPushButton("✓")
        in_button.setProperty("role", "modPick")
        in_button.setProperty("kind", "in")
        in_button.setCheckable(True)
        in_button.setCursor(Qt.CursorShape.PointingHandCursor)
        in_button.setToolTip(tr("只统计包含 {mod} 的成绩", mod=mod_id))
        out_button = QPushButton("×")
        out_button.setProperty("role", "modPick")
        out_button.setProperty("kind", "out")
        out_button.setCheckable(True)
        out_button.setCursor(Qt.CursorShape.PointingHandCursor)
        out_button.setToolTip(tr("只统计不包含 {mod} 的成绩", mod=mod_id))
        for button in (in_button, out_button):
            button.setAccessibleName(button.toolTip())
            button.setAutoDefault(False)
        layout.addWidget(in_button)
        layout.addWidget(out_button)

        self._picks[mod_id] = {"in": in_button, "out": out_button}
        self._rows[mod_id] = frame

        def toggled(kind: str, checked: bool) -> None:
            if checked:
                other = "out" if kind == "in" else "in"
                self._picks[mod_id][other].setChecked(False)
            self._refresh_row(mod_id)

        in_button.toggled.connect(lambda checked, k="in", m=mod_id: toggled(k, checked))
        out_button.toggled.connect(lambda checked, k="out", m=mod_id: toggled(k, checked))
        return frame

    def _refresh_row(self, mod_id: str) -> None:
        picked = self._picks[mod_id]["in"].isChecked() or self._picks[mod_id]["out"].isChecked()
        row = self._rows[mod_id]
        row.setProperty("active", picked)
        row.style().unpolish(row)
        row.style().polish(row)

    def _set_pick(self, mod_id: str, kind: str) -> None:
        buttons = self._picks.get(mod_id)
        if not buttons:
            return
        buttons[kind].setChecked(True)
        self._refresh_row(mod_id)

    def _clear(self) -> None:
        self.platform_buttons["all"].setChecked(True)
        self.message.hide()
        for buttons in self._picks.values():
            buttons["in"].setChecked(False)
            buttons["out"].setChecked(False)
        for mod_id in self._picks:
            self._refresh_row(mod_id)

    def _apply(self) -> None:
        if self._busy:
            return
        self.include = [mod for mod, pick in self._picks.items() if pick["in"].isChecked()]
        self.exclude = [mod for mod, pick in self._picks.items() if pick["out"].isChecked()]
        self.platform = next(k for k, b in self.platform_buttons.items() if b.isChecked())
        if self.query is None:
            self.accept()
            return
        self.message.hide()
        self._set_busy(True)
        # Parent the worker outside the dialog. Cancel can safely discard the
        # draft while a full local score index is still being read.
        task = widgets.BackgroundTask(self.parentWidget())
        task.done.connect(self._on_result)
        task.failed.connect(self._on_error)
        task.done.connect(task.deleteLater)
        task.failed.connect(task.deleteLater)
        task.run(partial(self.query, ",".join(self.include), ",".join(self.exclude), self.platform))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for child in [*self._rows.values(), self.clear_button, self.apply_button]:
            child.setEnabled(not busy)
        for button in self.platform_buttons.values():
            if busy:
                button.setProperty("available", button.isEnabled())
            button.setEnabled(not busy and bool(button.property("available")))
        self.apply_button.setText(tr("筛选中…") if busy else tr("应用筛选"))

    def _on_result(self, result: dict) -> None:
        self.filter_result = result
        self.accept()

    def _on_error(self, error: str) -> None:
        self._set_busy(False)
        self.message.setText(tr("筛选失败，请重试。{error}", error=error))
        self.message.show()
