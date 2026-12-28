"""Mod filter dialog (✓ include / × exclude per mod) and platform chooser."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from desktop import widgets
from desktop.i18n import t as tr


def mod_options(payload: dict) -> list[dict]:
    """Mod buckets present in the active pool: [{id, count}]."""
    available = payload.get("available_mods")
    if isinstance(available, list) and available:
        return [{"id": str(item.get("id")), "count": int(item.get("count") or 0)} for item in available]

    breakdown = payload.get("mods_breakdown") or []
    if breakdown:
        return [
            {"id": str(item.get("mod")), "count": int(item.get("count") or 0)}
            for item in breakdown
            if str(item.get("mod") or "").upper() not in {"NM"}
        ]

    counts: dict[str, int] = {}
    for play in payload.get("top_plays") or []:
        text = str(play.get("mods") or "").upper()
        if not text or text == "NM":
            continue
        buckets = set()
        for index in range(0, len(text), 2):
            part = text[index : index + 2]
            if len(part) == 2 and part.isalpha():
                buckets.add("DT(NC)" if part in {"DT", "NC"} else part)
        for bucket in buckets:
            counts[bucket] = counts.get(bucket, 0) + 1
    return [{"id": name, "count": count} for name, count in sorted(counts.items(), key=lambda kv: -kv[1])]


class PlatformDialog(QDialog):
    """Choose all / stable / lazer after confirming the mod selection."""

    def __init__(self, parent, counts: dict[str, int]) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("选择成绩平台"))
        self.setModal(True)
        self.setFixedWidth(520)
        self.platform: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(widgets.label("选择成绩平台", role="cardTitle"))
        layout.addWidget(
            widgets.label("只统计所选平台的成绩（stable / lazer 按成绩来源区分）。", role="muted", wrap=True)
        )
        row = QHBoxLayout()
        row.setSpacing(10)
        config = [
            ("stable", "仅 stable（{n}）", counts.get("stable", 0), "platform"),
            ("lazer", "仅 lazer（{n}）", counts.get("lazer", 0), "platform"),
            ("all", "全部（{n}）", counts.get("all", 0), "platformPrimary"),
        ]
        for key, template, number, role in config:
            button = QPushButton(tr(template, n=widgets.fmt_int(number)))
            button.setProperty("role", role)
            button.setEnabled(number > 0)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self._choose(k))
            row.addWidget(button, 1)
        layout.addLayout(row)

    def _choose(self, platform: str) -> None:
        self.platform = platform
        self.accept()


class ModFilterDialog(QDialog):
    """Per-mod ✓/× selection; returns include/exclude lists (bucket ids)."""

    def __init__(
        self,
        parent,
        payload: dict,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("筛选模组"))
        self.setModal(True)
        self.setMinimumWidth(820)
        self.options = mod_options(payload)
        self._picks: dict[str, dict[str, QPushButton]] = {}
        self._rows: dict[str, QFrame] = {}
        self.include: list[str] = list(include or [])
        self.exclude: list[str] = list(exclude or [])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(10)
        outer.addWidget(widgets.label("筛选模组", role="cardTitle"))
        outer.addWidget(
            widgets.label(
                "每个模组有两个框：✓ 只统计包含该模组、× 只统计不包含该模组；两个都不选表示可以包含也可以不包含。"
                "例如 ✓HR + ×DT：统计所有含 HR、不含 DT/NC 的成绩（HRHD、HRFL 等都算）。"
                "全部不选 = 全部成绩。DT 与 NC 合并在 DT(NC)；CL 是单独的模组。",
                role="muted",
                wrap=True,
            )
        )

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMaximumHeight(430)
        container = QWidget()
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        for index, option in enumerate(self.options):
            row = self._build_row(option)
            grid.addWidget(row, index // 2, index % 2)
            if index >= len(self.options) - 2:
                grid.setRowStretch(index // 2 + 1, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

        hint = widgets.label(
            tr(
                "共 {n} 个模组可选：✓ 表示只统计包含、× 表示只统计不包含，两个都不选表示都可以；全部不选 = 全部成绩。",
                n=len(self.options),
            ),
            role="muted",
            wrap=True,
        )
        outer.addWidget(hint)

        actions = QHBoxLayout()
        actions.addStretch(1)
        clear_button = QPushButton("清空")
        clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_button.clicked.connect(self._clear)
        apply_button = QPushButton("筛选")
        apply_button.setProperty("role", "primary")
        apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_button.clicked.connect(self._apply)
        actions.addWidget(clear_button)
        actions.addWidget(apply_button)
        outer.addLayout(actions)

        # restore previous selection
        for mod_id in self.include:
            self._set_pick(mod_id, "in")
        for mod_id in self.exclude:
            self._set_pick(mod_id, "out")
        widgets.localize_buttons(self)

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
        for buttons in self._picks.values():
            buttons["in"].setChecked(False)
            buttons["out"].setChecked(False)
        for mod_id in self._picks:
            self._refresh_row(mod_id)

    def _apply(self) -> None:
        include: list[str] = []
        exclude: list[str] = []
        for mod_id, buttons in self._picks.items():
            if buttons["in"].isChecked():
                include.append(mod_id)
            elif buttons["out"].isChecked():
                exclude.append(mod_id)
        self.include = include
        self.exclude = exclude
        self.accept()
