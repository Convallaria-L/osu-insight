"""The profile overview. The full score table and model stay available below."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.analysis.skills3 import AXES3
from desktop import theme, widgets
from desktop.artwork import ArtCache, Banner, Portrait, artwork, crop
from desktop.i18n import t as tr
from desktop.widgets import fmt_int, fmt_pp, label

AXIS_LABELS = {"aim": "瞄准", "speed": "速度", "reading": "读图"}


def colors() -> dict[str, str]:
    return {"aim": theme.ACCENT, "speed": theme.PURPLE, "reading": theme.AQUA}


def action(caption, callback, role="quiet"):
    button = QPushButton(tr(caption))
    button.setProperty("role", role)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(callback)
    return button


def tabs(options, current, callback):
    frame = QFrame()
    frame.setObjectName("profileTabs")
    row = QHBoxLayout(frame)
    row.setContentsMargins(3, 3, 3, 3)
    row.setSpacing(1)
    group = QButtonGroup(frame)
    buttons = {}
    for key, caption in options:
        btn = action(caption, lambda checked=False, k=key: callback(k), "smallTab")
        btn.setCheckable(True)
        btn.setChecked(current == key)
        group.addButton(btn)
        row.addWidget(btn)
        buttons[key] = btn
    return frame, buttons


def hero(data: dict, kind: str, cache: ArtCache, refresh) -> QWidget:
    user, career, meta = (data.get(k) or {} for k in ("user", "career", "meta"))
    local = kind == "local"
    area = Banner(cache, str(user.get("cover_url") or "") if kind == "api" else "")
    layout = QHBoxLayout(area)
    layout.setContentsMargins(27, 16, 22, 16)
    layout.setSpacing(23)
    layout.addWidget(Portrait(cache, user, kind))
    info = QVBoxLayout()
    info.setSpacing(9)
    heading = QHBoxLayout()
    heading.setSpacing(12)
    username = label()
    username.setProperty("role", "playerName")
    username.setTextFormat(Qt.TextFormat.PlainText)
    name = str(user.get("username") or "—")
    username.setText(name)
    username.setMaximumWidth(380)
    username.setToolTip(name)
    username.setStyleSheet("color: #ffffff; font-size: 29px; font-weight: 800")
    heading.addWidget(username)
    status = tr("演示数据") if kind == "demo" else (tr("本地重算") if local else "osu! API")
    if refresh is None:
        status = tr("上次结果 · 更新中" if meta.get("cached") else "实时预览")
        if meta.get("raw_local"):
            status = tr("lazer 原始记录 · 重算中")
    badge = label(status)
    badge.setStyleSheet(
        "color: #eeeaff; background: rgba(228,221,255,0.14);"
        "border-radius: 6px; padding: 3px 8px; font-size: 12px"
    )
    heading.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
    if refresh is not None and kind != "demo":
        button = action("刷新", refresh)
        button.setToolTip(tr("重新计算各项数据"))
        button.setStyleSheet(
            "QPushButton {color: #f7e4fa; border: none; padding: 4px 6px;}"
            "QPushButton:hover {background: #39314e;}"
        )
        heading.addWidget(button)
        try:
            stamp = datetime.fromisoformat(str(meta.get("generated_at"))).astimezone()
            badge.setToolTip(stamp.strftime("%Y-%m-%d %H:%M"))
        except (ValueError, OSError, OverflowError):
            pass
    elif kind == "demo":
        badge.setToolTip(tr("真实谱面 · 合成成绩"))
    heading.addStretch()
    info.addLayout(heading)
    numbers = QHBoxLayout()
    numbers.setSpacing(24)
    total = (
        (career.get("pp_total_estimate") or career.get("pp_recomputed") or user.get("pp"))
        if local
        else user.get("pp")
    )
    pp = label(f"{fmt_pp(total)} <span style='font-size:18px'>pp</span>")
    pp.setStyleSheet("color: #ff91bc; font-size: 36px; font-weight: 800;")
    numbers.addWidget(pp)
    separator = QFrame()
    separator.setFixedSize(1, 36)
    separator.setStyleSheet("background: rgba(255,255,255,.25)")
    numbers.addWidget(separator)
    stats = []
    if not local and career.get("global_rank"):
        stats.append((tr("全球排名"), "#" + fmt_int(career["global_rank"])))
        if career.get("country_rank"):
            country = str(user.get("country_code") or "")
            stats.append(
                (
                    tr("地区排名") + (" · " + country if country else ""),
                    "#" + fmt_int(career["country_rank"]),
                )
            )
    else:
        stats.append((tr("游玩次数"), fmt_int(career.get("play_count"))))
        stats.append((tr("最高单曲 pp"), fmt_pp(career.get("top_play_pp"))))
    if career.get("accuracy") is not None:
        stats.append((tr("准确率"), f"{float(career['accuracy']):.2f}%"))
    for title, value in stats:
        column = QVBoxLayout()
        column.setSpacing(1)
        hint = label(title)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        hint.setStyleSheet("color:#d5d3e9; font-size:12px")
        stat = label(value)
        stat.setStyleSheet("color:#fff; font-size:22px; font-weight:700")
        column.addWidget(hint)
        column.addWidget(stat)
        numbers.addLayout(column)
    numbers.addStretch()
    info.addLayout(numbers)
    layout.addLayout(info, 1)
    return area


def _rank_points(data):
    history = data.get("rank_history") or []
    dates = data.get("rank_history_dates") or []
    if len(dates) != len(history):
        try:
            end = datetime.fromisoformat(data["meta"]["generated_at"]).date()
        except (KeyError, ValueError, TypeError):
            end = date.today()
        dates = [
            (end - timedelta(days=len(history) - i - 1)).isoformat() for i in range(len(history))
        ]
    return [(str(d), float(v)) for d, v in zip(dates, history) if v and float(v) > 0]


class TrendPreview(QFrame):
    def __init__(self, data, local, prefs):
        super().__init__()
        self.setObjectName("card")
        self.prefs = prefs
        self.points = _rank_points(data) if not local else []
        self.kind = "rank"
        if len(self.points) < 2:
            self.points = [
                (row["month"], row["pp"])
                for row in data.get("monthly_pp") or []
                if row.get("month") and row.get("pp") is not None
            ]
            self.kind = "monthly"
        if len(self.points) < 2:
            self.kind = "plays"
            self.points = [
                ("#" + str(i + 1), row["pp"])
                for i, row in enumerate(data.get("top_plays") or [])
                if row.get("pp") is not None
            ]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 11, 20, 12)
        layout.setSpacing(7)
        header = QHBoxLayout()
        title = {"rank": "全球排名走势", "monthly": "月度 Top200 pp", "plays": "最佳成绩 pp 分布"}[
            self.kind
        ]
        header.addWidget(label(title, role="cardTitle"))
        self.delta = label()
        header.addWidget(self.delta)
        header.addStretch()
        self.ranges = {}
        if self.kind != "plays":
            options = (
                [(30, "30 天"), (90, "90 天")]
                if self.kind == "rank"
                else [(6, "6 个月"), (12, "12 个月")]
            )
            options = [(n, text) for n, text in options if n < len(self.points) - 1]
            if options:
                initial = prefs.get("window", options[-1][0])
                toggles, self.ranges = tabs([*options, (0, "全部")], initial, self.select)
                header.addWidget(toggles)
        layout.addLayout(header)
        self.chart = widgets.LineChart()
        self.chart.setFixedHeight(135)
        self.chart.setAccessibleName(tr(title))
        layout.addWidget(self.chart)
        self.select(self.prefs.get("window", 0) if not self.ranges else initial)

    def select(self, span):
        points = self.points[-span - 1 :] if span else self.points
        self.prefs["window"] = span
        rank = self.kind == "rank"
        self.chart.set_series(
            points,
            invert_y=rank,
            color="pink" if rank else "blue",
            unit=tr(" 名") if rank else " pp",
            integer=rank,
            area=True,
        )
        self.delta.setVisible(len(points) > 1 and self.kind != "plays")
        if len(points) <= 1 or self.kind == "plays":
            return
        diff = (points[-1][1] - points[0][1]) * (-1 if rank else 1)
        arrow = "↑ " if diff > 0 else ("↓ " if diff < 0 else "")
        text = arrow + fmt_pp(abs(diff)) + (tr(" 名") if rank else " pp")
        tone = theme.GREEN if diff > 0 else (theme.RED if diff < 0 else theme.MUTED)
        self.delta.setText(text)
        self.delta.setToolTip(f"{points[0][0]}  →  {points[-1][0]}")
        self.delta.setStyleSheet(
            f"color:{tone}; background:{theme.rgba(tone, 0.11)}; "
            "font-size:12px; font-weight:600; border-radius:6px; padding:3px 8px;"
        )


class SkillRing(QWidget):
    def __init__(self, skills):
        super().__init__()
        self.setFixedSize(130, 130)
        self.shares = skills.get("shares") or {}
        self.leading = max(AXES3, key=lambda k: self.shares.get(k, 0))
        self.setAccessibleName(tr("技能构成"))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(10, 10, 110, 110)
        start = 112
        for axis, color in colors().items():
            angle = self.shares.get(axis, 0) * 360
            p.setPen(QPen(QColor(color), 16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(rect, round(start * 16), -round(max(0, angle - min(2, angle / 4)) * 16))
            start -= angle
        p.setPen(QPen(QColor(colors()[self.leading]), 2.1))
        p.drawEllipse(QPointF(65, 54), 10, 10)
        p.drawEllipse(QPointF(65, 54), 4, 4)
        for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            p.drawLine(QPointF(65 + 7 * x, 54 + 7 * y), QPointF(65 + 14 * x, 54 + 14 * y))
        p.setPen(QColor(theme.TEXT))
        p.setFont(_font(14 if self.leading == "reading" else 17, True))
        p.drawText(QRectF(11, 70, 108, 24), Qt.AlignmentFlag.AlignCenter, self.leading.upper())
        p.end()


class SkillSummary(QFrame):
    def __init__(self, skills, details):
        super().__init__()
        self.setObjectName("card")
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 11, 18, 12)
        box.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(5)
        top.addWidget(label("技能构成", role="cardTitle"))
        top.addStretch()
        if skills:
            top.addWidget(action("技能详情  ›", details))
        box.addLayout(top)
        if not skills:
            box.addWidget(label("三维分量数据不可用（缺少 pp 分量）。", role="muted", wrap=True))
            return
        details_row = QHBoxLayout()
        details_row.setSpacing(12)
        details_row.addStretch(1)
        details_row.addWidget(SkillRing(skills))
        details_row.addStretch(1)
        legend = QVBoxLayout()
        legend.setSpacing(7)
        legend.addStretch()
        for axis, color in colors().items():
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QFrame()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background:{color};border-radius:5px")
            row.addWidget(dot)
            row.addWidget(label(AXIS_LABELS[axis], role="legend"))
            row.addStretch()
            value = (skills.get("shares") or {}).get(axis, 0)
            row.addWidget(label(f"{value * 100:.2f}%", role="skillPct"))
            legend.addLayout(row)
        legend.addStretch()
        details_row.addLayout(legend, 10)
        details_row.addStretch(1)
        box.addLayout(details_row, 1)


def _font(px, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return f


class Highlight(QPushButton):
    """One keyboard-operable row, with no focusable decoration."""

    def __init__(self, play, kind, cache, callback):
        super().__init__()
        self.play = play
        self.setFixedHeight(62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: callback(play["position"]))
        caption = f"{play.get('title')} · {play.get('artist')} [{play.get('version')}]"
        self.mods = str(play.get("mods") or "NM")
        self.setAccessibleName(caption + " · " + widgets.mod_text(self.mods) + " · " + fmt_pp(play.get("pp")) + " pp")
        self.setToolTip(caption + "\n" + tr("在 Top 200 中查看"))
        self.image = artwork(self._poster(), 168)
        self.url = ""
        mapset = str(play.get("beatmapset_id") or "")
        if kind == "api" and mapset.isdigit() and int(mapset) > 0:
            self.url = f"https://assets.ppy.sh/beatmaps/{int(mapset)}/covers/list.jpg"
            cache.loaded.connect(self.receive)
            img = cache.load(self.url)
            if not img.isNull():
                self.image = img

    def _mod_rect(self):
        return QRectF(self.width() - 320, 0, 89, self.height())

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self._mod_rect().contains(event.pos()):
            QToolTip.showText(event.globalPos(), widgets.mod_hit(self.mods, self._mod_rect(), event.pos()), self)
            return True
        return super().event(event)

    def _poster(self):
        fixed = {"FREEDOM DiVE": "wave", "quaver": "q", "Humiliation Supreme": "flame"}
        return fixed.get(
            self.play.get("title"),
            ("wave", "q", "flame")[int(self.play.get("beatmap_id") or 0) % 3],
        )

    def receive(self, url, pix):
        if url == self.url:
            self.image = pix
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        w, h = self.width(), self.height()
        if self.underMouse() or self.hasFocus():
            p.setBrush(QColor(theme.HOVER_BG))
            p.setPen(QPen(QColor(theme.ACCENT), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0.5, 1, w - 1, h - 2), 9, 9)
        art = QRectF(6, 10, 68, 42)
        path = QPainterPath()
        path.addRoundedRect(art, 7, 7)
        p.save()
        p.setClipPath(path)
        crop(p, art, self.image)
        p.restore()
        info = self.play
        align = Qt.AlignmentFlag

        def text(x, y, width, height, value, size, color, bold=False, right=False):
            f = _font(size, bold)
            p.setFont(f)
            p.setPen(QColor(color))
            s = QFontMetrics(f).elidedText(str(value), Qt.TextElideMode.ElideRight, max(0, width))
            p.drawText(
                QRectF(x, y, width, height),
                align.AlignVCenter | (align.AlignRight if right else align.AlignLeft),
                s,
            )

        title_width = w - 538
        text(90, 9, title_width, 22, info.get("title") or "—", 16, theme.TEXT, True)
        detail = f"{info.get('artist') or ''}  ·  {info.get('version') or ''}"
        text(90, 31, title_width, 21, detail, 13, theme.MUTED)
        sr = info.get("sr")
        text(w - 420, 0, 74, h, f"★ {sr:.2f}" if sr else "—", 13, theme.YELLOW, True)
        widgets.draw_mods(p, self.mods, self._mod_rect())
        acc = info.get("acc")
        text(
            w - 242, 0, 82, h, f"{acc:.2f}%" if acc is not None else "—", 15, theme.TEXT, True, True
        )
        text(w - 154, 0, 96, h, fmt_pp(info.get("pp")), 21, theme.ACCENT, True, True)
        text(w - 54, 2, 24, h, "pp", 13, theme.ACCENT, True)
        text(w - 18, -1, 18, h, "›", 22, theme.MUTED)
        p.end()


def highlights(plays, kind, cache, callback, all_scores):
    frame = QFrame()
    frame.setObjectName("card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(20, 9, 20, 9)
    box.setSpacing(0)
    header = QHBoxLayout()
    header.setSpacing(12)
    header.addWidget(label("代表成绩", role="cardTitle"))
    header.addWidget(label("每张谱面取最高 pp", role="muted"))
    header.addStretch()
    header.addWidget(action(tr("全部 {n} 条  ›", n=len(plays)), all_scores))
    box.addLayout(header)
    seen = set()
    for play in sorted(plays, key=lambda p: p.get("pp") or 0, reverse=True):
        key = play.get("beatmap_id") or (play.get("title"), play.get("artist"), play.get("version"))
        if key in seen:
            continue
        if seen:
            rule = QFrame()
            rule.setFixedHeight(1)
            rule.setStyleSheet(f"background:{theme.LINE}")
            box.addWidget(rule)
        box.addWidget(Highlight(play, kind, cache, callback))
        seen.add(key)
        if len(seen) == 3:
            break
    return frame
