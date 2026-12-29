"""Interactive results displayed while an analysis is still running."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from desktop import profile, theme, widgets
from desktop.i18n import t as tr
from desktop.terms import mod_text
from desktop.widgets import label


def enter(widget: QWidget):
    """One short entrance, with no gating of keyboard or pointer interaction."""
    hints = QApplication.styleHints()
    if (
        hasattr(hints, "accessibility")
        and hints.accessibility().motionPreference().name == "ReducedMotion"
    ):
        return
    if widget.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration) <= 0:
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    fade = QPropertyAnimation(effect, b"opacity", effect)
    fade.setEasingCurve(QEasingCurve.Type.OutCubic)
    fade.setDuration(260)
    fade.setStartValue(0.15)
    fade.setEndValue(1.0)
    fade.finished.connect(effect.deleteLater)
    fade.start()


class SkillMix(QWidget):
    """The same three axes and colours as the final skill ring."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(7)
        self.shares = {}
        self.hide()

    def set_shares(self, shares):
        if shares != self.shares:
            self.shares = shares
            self.setVisible(bool(shares))
            self.update()

    def paintEvent(self, event):
        if not self.shares:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 3.5, 3.5)
        p.setClipPath(clip)
        x = 0
        for axis, color in profile.colors().items():
            width = self.width() * self.shares.get(axis, 0)
            p.fillRect(QRectF(x, 0, width, self.height()), QColor(color))
            x += width
        p.end()


class LivePanel(QWidget):
    def __init__(self, cache):
        super().__init__()
        self.cache = cache
        self.task = None
        self.banner = None
        self.hero_key = None
        self.revision = -1
        self.index = []
        self.rows = []
        self.tag_rows = []
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        columns = QHBoxLayout()
        columns.setSpacing(12)
        self.box.addLayout(columns, 1)
        search = QWidget()
        bar = QHBoxLayout(search)
        bar.setContentsMargins(0, 0, 0, 0)
        self.matches = label("", role="muted")
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr("搜索谱面或 Mods"))
        self.search.setToolTip(tr("搜索谱面、曲师、难度或 Mods") + "  ·  Ctrl+F")
        self.search.setAccessibleName(self.search.toolTip())
        self.search.setMinimumWidth(195)
        self.search.textChanged.connect(self.filter)
        bar.addWidget(self.matches)
        bar.addWidget(self.search)
        scores, content = widgets.card("已载入的成绩", right=search)
        scores.layout().setContentsMargins(16, 10, 16, 10)
        scores.layout().setSpacing(6)
        columns.addWidget(scores, 5)
        self.pending = label("正在读取最佳成绩…", role="muted", wrap=True)
        content.addWidget(self.pending)
        self.table = table = QTableWidget(0, 5)
        table.setAccessibleName(tr("已载入的成绩"))
        table.setHorizontalHeaderLabels(["#", tr("谱面"), "Mods", tr("准确率"), "pp"])
        table.setShowGrid(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(49)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for i, size in enumerate((37, 200, 88, 80, 69)):
            table.setColumnWidth(i, size)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setItemDelegateForColumn(2, widgets.ModDelegate(table))
        table.verticalScrollBar().valueChanged.connect(self._scroll)
        content.addWidget(table, 1)
        aside = QVBoxLayout()
        aside.setSpacing(12)
        columns.addLayout(aside, 3)
        self.detail = label("", role="muted")
        self.skills_card, skills = widgets.card("技能构成", right=self.detail)
        self.skills_card.layout().setContentsMargins(17, 11, 17, 12)
        self.skills_card.layout().setSpacing(8)
        skills.setSpacing(5)
        aside.addWidget(self.skills_card)
        self.mix = SkillMix()
        skills.addWidget(self.mix)
        self.stats = []
        for key, title in profile.AXIS_LABELS.items():
            row = QHBoxLayout()
            name = label(title)
            name.setStyleSheet(f"color:{profile.colors()[key]};font-size:13px;font-weight:600")
            value = label("—", role="skillPct")
            row.addWidget(name)
            row.addStretch()
            row.addWidget(value)
            skills.addLayout(row)
            self.stats.append((key, value))
        self.tag_summary = label("", role="muted")
        self.tags_card, tagbox = widgets.card("谱面标签", right=self.tag_summary)
        self.tags_card.layout().setContentsMargins(17, 11, 17, 10)
        self.tags_card.layout().setSpacing(7)
        self.tags_hint = label("正在读取标签…", role="muted", wrap=True)
        self.tags = widgets.BarList()
        tagbox.addWidget(self.tags_hint)
        tagbox.addWidget(self.tags)
        tagbox.addStretch(1)
        aside.addWidget(self.tags_card, 1)
        self.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        height = self.height()
        self.search.setFixedWidth(245 if self.width() >= 1040 else 195)
        banner_height = 121 if height < 480 else 147
        if self.banner:
            self.banner.layout().setContentsMargins(24, 8, 19, 8)
            self.banner.setFixedHeight(banner_height)
        available = height - banner_height - self.skills_card.sizeHint().height() - 85
        count = min(8, max(1, available // self.tags.ROW))
        self.tags.set_rows(self.tag_rows[:count])

    def _scroll(self, value):
        if self.task is not None:
            self.task.live_scroll = value
            row = self.table.rowAt(1)
            self.task.live_anchor = (
                self.rows[row].get("beatmap_id") if value and 0 <= row < len(self.rows) else None
            )

    def filter(self, text):
        if self.task is not None:
            self.task.live_query = text
            self.table.verticalScrollBar().setValue(0)
        words = text.casefold().split()
        count = 0
        for i, name in enumerate(self.index):
            match = all(w in name for w in words)
            self.table.setRowHidden(i, not match)
            count += int(match)
        self.matches.setText(f"{count}/{len(self.rows)}" if words else str(len(self.rows) or ""))
        self.pending.setText(
            tr("没有匹配的成绩，请尝试其他关键词。" if self.rows else "正在读取最佳成绩…")
        )
        self.pending.setVisible(count == 0)

    def _scores(self, plays):
        if self.rows == plays:
            return
        table = self.table
        scroll, anchor = self.task.live_scroll, self.task.live_anchor
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(plays))
            self.index = []
            for i, p in enumerate(plays):
                title = str(p.get("title") or "—")
                diff = " · ".join(filter(None, (p.get("artist"), p.get("version"))))
                mods = str(p.get("mods") or "NM")
                self.index.append(
                    " ".join(
                        [
                            title,
                            diff,
                            str(p.get("beatmap_id")),
                            mods,
                            str(p.get("platform") or ""),
                            mod_text(mods),
                        ]
                    ).casefold()
                )
                if i < len(self.rows) and self.rows[i] == p:
                    continue
                acc = p.get("acc")
                pp = p.get("pp")
                pp_tip = "\n".join(
                    f"{tr(name)}   {p['pp_' + key]:,.2f} pp"
                    for key, name in profile.AXIS_LABELS.items()
                    if p.get("pp_" + key) is not None
                )
                for col, text in enumerate(
                    (
                        str(p.get("position") or i + 1) if pp is not None else "—",
                        title + ("\n" + diff if diff else ""),
                        mods,
                        f"{acc:.2f}%" if acc is not None else "—",
                        f"{pp:,.2f}" if pp is not None else "—",
                    )
                ):
                    item = QTableWidgetItem(text)
                    item.setToolTip(mod_text(mods) if col == 2 else pp_tip if col == 4 else text)
                    if col == 2:
                        item.setData(Qt.ItemDataRole.AccessibleTextRole, mod_text(mods))
                    if col == 4:
                        item.setForeground(QColor(theme.PINK_SOFT))
                    if col != 1:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(i, col, item)
            self.rows = plays
            self.filter(self.search.text())
            found = next(
                (
                    i
                    for i, p in enumerate(plays)
                    if anchor and p.get("beatmap_id") == anchor and not table.isRowHidden(i)
                ),
                None,
            )
            if found is not None:
                table.scrollToItem(table.item(found, 0), QAbstractItemView.ScrollHint.PositionAtTop)
            else:
                table.verticalScrollBar().setValue(scroll)
            self._scroll(table.verticalScrollBar().value())
        finally:
            table.setUpdatesEnabled(True)

    def refresh(self, task):
        data = task.job.get("preview") or {}
        first = task is not self.task
        if first:
            self.task = None
            self.setProperty("loaded", False)
            self.revision = -1
            self.search.blockSignals(True)
            self.search.setText(task.live_query)
            self.search.blockSignals(False)
            self.rows = []
            self.table.setRowCount(0)
            self.index = []
            self.task = task
        if not data.get("user"):
            self.hide()
            return
        if data["revision"] == self.revision:
            self.show()
            return
        self.revision = data["revision"]
        user = data["user"]
        info = (user, data.get("cached"), data.get("raw_local"))
        if info != self.hero_key:
            self.hero_key = info
            if self.banner:
                self.box.removeWidget(self.banner)
                self.banner.hide()
                self.banner.deleteLater()
            self.banner = profile.hero(
                {
                    "user": user,
                    "career": user,
                    "meta": {"cached": data.get("cached"), "raw_local": data.get("raw_local")},
                },
                "local" if task.key == "local" else "api",
                self.cache,
                None,
            )
            self.banner.setFixedHeight(147)
            self.box.insertWidget(0, self.banner)
        plays = data.get("top_plays") or []
        self._scores(plays)
        if not plays:
            self.filter(self.search.text())
        values = data.get("skills3") or {}
        shares = values.get("shares") or {}
        self.detail.setText(f"{values.get('sample', 0)} / {len(plays)}" if plays else "—")
        self.detail.setToolTip(tr("已计算技能分量的成绩数 / 本次已载入的成绩数"))
        self.mix.set_shares(shares)
        for axis, value in self.stats:
            value.setText(f"{shares[axis]:.2%}" if axis in shares else "—")
        tags = data.get("tag_frequencies") or []
        self.tags_hint.setVisible(not tags)
        self.tags_hint.setText(
            tr(
                "正在读取标签…"
                if data.get("tags_done", 0) < data.get("tags_total", 1)
                else "无数据"
            )
        )
        self.tag_summary.setText(
            f"{data['tags_done']} / {data['tags_total']}" if data.get("tags_total") else ""
        )
        self.tag_summary.setToolTip(tr("已读取标签的谱面集 / 全部谱面集"))
        self.tags.setVisible(bool(tags))
        self.tag_rows = [(tag["tag"], tag["share"]) for tag in tags]
        self._fit()
        self.show()
        if first or not self.property("loaded"):
            self.setProperty("loaded", True)
            enter(self)
