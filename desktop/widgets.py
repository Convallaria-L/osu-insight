"""Reusable widgets and paint-based charts for the native desktop UI."""

from __future__ import annotations

import math
from html import escape
from typing import Any, Callable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QIcon,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.config import ASSET_ROOT
from desktop import theme
from desktop.i18n import t as tr
from desktop.terms import STAR_COLORS, mod_parts, mod_text, tag_text
from desktop.tooltip import hide_tip, show_tip

ICON_DIR = ASSET_ROOT / "web" / "icons" / "mods"
GRADE_DIR = ASSET_ROOT / "web" / "icons" / "grades"
_ICON_CACHE: dict[str, QPixmap] = {}


def grade_key(value: Any) -> str:
    """Normalise osu! API/stable/lazer grade values to official icon keys."""
    raw = str(value or "").strip().upper()
    return {
        "SS": "X",
        "X": "X",
        "XH": "XH",
        "S": "S",
        "SH": "SH",
        "A": "A",
        "B": "B",
        "C": "C",
        "D": "D",
        "E": "E",
        "F": "F",
    }.get(raw, raw)


def grade_icon(value: Any) -> QIcon | None:
    """Return the lazer score-rank badge icon when the rank has an asset."""
    key = grade_key(value)
    path = GRADE_DIR / f"lazer-{key}.png"
    return QIcon(str(path)) if key and path.exists() else None


def grade_item(value: Any) -> QTableWidgetItem:
    """A table cell showing the osu!lazer score-rank badge."""
    item = QTableWidgetItem()
    key = grade_key(value)
    shown = {"X": "SS", "XH": "SS", "SH": "S"}.get(key, key) or "—"
    icon = grade_icon(value)
    if icon is not None:
        item.setIcon(icon)
        item.setData(Qt.ItemDataRole.AccessibleTextRole, shown)
    else:
        item.setText(shown)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
    return item


class MenuPicker(QComboBox):
    """The application stylesheet suppresses Windows' default combo arrow."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.MUTED), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x, y = self.width() - 15, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        p.end()


class RankItem(QTableWidgetItem):
    """Keep the original score rank visible while Qt moves whole rows."""

    def __init__(self, position: int, search: str) -> None:
        super().__init__(str(position))
        self.position = self.order = position
        self.search = search
        self.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFlags(Qt.ItemFlag.ItemIsEnabled)

    def __lt__(self, other) -> bool:
        return self.order < other.order


class ScoreTitle(QLabel):
    """Keep both the beatmap and its difficulty readable as the table resizes."""

    def __init__(self, play: dict):
        super().__init__()
        self.map_id = int(play.get("beatmap_id") or 0)
        self.title = str(play.get("title") or "—")
        artist, version = play.get("artist"), play.get("version")
        self.artist, self.version = artist or "", version or ""
        self.detail = " · ".join(filter(None, (self.artist, f"[{version}]" if version else "")))
        extra = [str(play["rank"])] if play.get("rank") else []
        if play.get("length"):
            minutes, seconds = divmod(int(play["length"]), 60)
            extra.append(f"{minutes}:{seconds:02}")
        lines = [s for s in (self.title, self.detail, " · ".join(extra)) if s]
        self.setAccessibleName("\n".join(lines))
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setOpenExternalLinks(self.map_id > 0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setStyleSheet("background: transparent;")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() == event.oldSize().width():
            return
        width = max(1, self.contentsRect().width() - 2)
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(13)
        title = escape(QFontMetrics(font).elidedText(self.title, Qt.TextElideMode.ElideRight, width))
        style = f"color:{theme.TEXT};text-decoration:none;font-size:13px;font-weight:700;"
        if self.map_id > 0:
            link = f"<a href='https://osu.ppy.sh/b/{self.map_id}' style='{style}'>{title}</a>"
        else:
            link = f"<span style='{style}'>{title}</span>"
        font.setBold(False)
        font.setPixelSize(12)
        metrics = QFontMetrics(font)
        detail = self.detail
        if metrics.horizontalAdvance(detail) > width:
            if self.artist and self.version:
                budget = max(1, width - metrics.horizontalAdvance(" · []") - 3)
                share = max(budget * 2 // 5, budget - metrics.horizontalAdvance(self.version))
                artist = metrics.elidedText(self.artist, Qt.TextElideMode.ElideRight, share)
                room = max(1, budget - metrics.horizontalAdvance(artist))
                diff = metrics.elidedText(self.version, Qt.TextElideMode.ElideMiddle, room)
                detail = f"{artist} · [{diff}]"
            else:
                detail = metrics.elidedText(detail, Qt.TextElideMode.ElideMiddle, width)
        if detail:
            link += f"<br><span style='color:{theme.MUTED};font-size:12px;'>{escape(detail)}</span>"
        self.setText(link)


class ScoreTable(QTableWidget):
    """Stretch the title when possible, but keep it readable on small screens."""

    MIN_TITLE_WIDTH = 185
    viewportWidthChanged = Signal()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.viewportWidthChanged.emit()
        self.fit_title()

    def fit_title(self) -> None:
        if self.columnCount() > 1:
            fixed = self.horizontalHeader().length() - self.columnWidth(1)
            self.setColumnWidth(1, max(self.MIN_TITLE_WIDTH, self.viewport().width() - fixed))

    def tooltip_at(self, global_pos) -> str:
        """Resolve item/mod tooltips at a global cursor position."""
        index = self.indexAt(self.viewport().mapFromGlobal(global_pos))
        if not index.isValid():
            return ""
        delegate = self.itemDelegateForColumn(index.column())
        if isinstance(delegate, ModDelegate):
            rect = QRectF(self.visualRect(index)).adjusted(4, 0, -3, -1)
            return mod_hit(
                str(index.data() or "NM"),
                rect,
                self.viewport().mapFromGlobal(global_pos),
            )
        value = index.data(Qt.ItemDataRole.ToolTipRole)
        return str(value) if value else ""


def fmt_int(value: Any) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "—"


def fmt_pp(value: Any) -> str:
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def score_pp_tip(play: dict) -> str:
    """Show precise score values even when the component columns are collapsed."""
    total = play.get("pp")
    if total is None:
        total = play.get("engine_pp")
    lines = [f"{tr('总 pp')}   {total:,.2f}"] if total is not None else []
    for key, name in (
        ("pp_aim", "Aim pp"), ("pp_speed", "Speed pp"),
        ("pp_reading", "Reading pp"), ("pp_accuracy", "Acc pp"),
    ):
        value = play.get(key)
        if value is not None:
            lines.append(f"{tr(name)}   {value:,.2f}")
    fc = play.get("pp_fc")
    if fc is not None:
        delta = fc - total if total is not None else 0
        change = f"  ({delta:+,.2f})" if abs(delta) >= 0.005 else ""
        lines.append(f"{tr('IF FC 总 pp')}   {fc:,.2f}{change}")
    return "\n".join(lines)


def fmt_date(value: Any) -> str:
    return str(value)[:10] if value else "—"


def label(
    text: str = "",
    *,
    role: str | None = None,
    wrap: bool = False,
    selectable: bool = False,
) -> QLabel:
    widget = QLabel(tr(text) if isinstance(text, str) else text)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse if selectable else Qt.TextInteractionFlag.NoTextInteraction
    )
    widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    return widget


def card(title: str | None = None, *, right: QWidget | None = None) -> tuple[QFrame, QVBoxLayout]:
    """Card frame + its body layout.  Title/right go into a header row."""
    frame = QFrame()
    frame.setObjectName("card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(20, 18, 20, 18)
    outer.setSpacing(12)
    if title is not None:
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label(tr(title), role="cardTitle"))
        header.addStretch(1)
        if right is not None:
            header.addWidget(right)
        outer.addLayout(header)
    body = QVBoxLayout()
    body.setSpacing(8)
    outer.addLayout(body)
    return frame, body


def metric_card(title: str, value: str, sub: str = "") -> QFrame:
    frame = QFrame()
    frame.setObjectName("metric")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 13, 14, 13)
    layout.setSpacing(3)
    layout.addWidget(label(tr(title), role="metricTitle"))
    value_label = label(value, role="metricValue")
    layout.addWidget(value_label)
    if sub:
        # Calling show() on a parentless label briefly creates a top-level window.
        layout.addWidget(label(tr(sub), role="metricSub", wrap=True))
    layout.addStretch(1)
    return frame


def pill_style(kind: str) -> str:
    """Regular pill / chip style, mirroring web `.pill` (6px radius)."""
    p = theme.palette()
    specs = {
        "default": ("TEXT", 0.08, "PINK", 0.38),
        "dt": ("PINK_SOFT", 0.12, "PINK", 0.25),
        "off": ("RED", 0.10, "RED", 0.30),
        "ok": ("GREEN", 0.10, "GREEN", 0.30),
        "warn": ("YELLOW", 0.10, "YELLOW", 0.30),
        "lazer": ("BLUE", 0.10, "BLUE", 0.28),
        "stable": ("GREEN", 0.10, "GREEN", 0.28),
        "nm": ("MUTED", 0.10, "LINE", 1.0),
        "rank": ("YELLOW", 0.08, "YELLOW", 0.40),
    }
    fg, bg_alpha, border, border_alpha = specs.get(kind, specs["default"])
    border_color = p[border] if border_alpha >= 1.0 else theme.rgba(p[border], border_alpha)
    return (
        f"color:{p[fg]};background:{theme.rgba(p[border], bg_alpha)};"
        f"border:1px solid {border_color};"
    )


def recon_style(kind: str) -> str:
    """Rounded outline pill used for the pp reconciliation badge (web `.recon`)."""
    p = theme.palette()
    specs = {
        "default": ("MUTED", "LINE", 1.0),
        "ok": ("GREEN", "GREEN", 0.35),
        "warn": ("YELLOW", "YELLOW", 0.35),
        "off": ("RED", "RED", 0.35),
    }
    fg, border, border_alpha = specs.get(kind, specs["default"])
    border_color = p[border] if border_alpha >= 1.0 else theme.rgba(p[border], border_alpha)
    return f"color:{p[fg]};background:transparent;border:1px solid {border_color};"


def pill(text: str, kind: str = "default", *, rounded: bool = False) -> QLabel:
    widget = QLabel(tr(text) if isinstance(text, str) else text)
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    if rounded:
        widget.setStyleSheet(
            "QLabel { border-radius: 999px; padding: 6px 10px; font-size: 12px; font-weight: 400; "
            + recon_style(kind)
            + " }"
        )
    else:
        widget.setStyleSheet(
            "QLabel { border-radius: 6px; padding: 2px 6px; font-size: 11px; font-weight: 700; "
            + pill_style(kind)
            + " }"
        )
    return widget


def _mod_pixmap(key: str) -> QPixmap:
    # The only valid asset names are short alphanumeric acronyms.
    if not key.isascii() or not key.isalnum() or not 2 <= len(key) <= 3:
        return QPixmap()
    if key not in _ICON_CACHE:
        path = ICON_DIR / f"{key}.png"
        _ICON_CACHE[key] = QPixmap(str(path)) if path.is_file() else QPixmap()
    return _ICON_CACHE[key]


def mod_boxes(mods: str, rect: QRectF, height=19):
    parts = mod_parts(mods)
    gap = 3
    width = max(1.0, min(height * 10 / 7, (rect.width()-gap*(len(parts)-1)) / len(parts)))
    h = min(height, width * 0.7)
    for i, key in enumerate(parts):
        yield key, QRectF(rect.x() + i * (width + gap), rect.center().y() - h/2, width, h)


def draw_mods(p: QPainter, mods: str, rect: QRectF, height=19):
    p.save()
    p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for key, box in mod_boxes(mods, rect, height):
        image = _mod_pixmap(key)
        if not image.isNull():
            p.drawPixmap(box, image, QRectF(image.rect()))
        else:
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.setBrush(QColor(theme.FLOOR))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor(theme.MUTED))
            f = QFont("Segoe UI")
            f.setPixelSize(max(7, min(11, int(box.height() * .62))))
            f.setBold(True)
            p.setFont(f)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, key)
    p.restore()


def mod_hit(mods: str, box: QRectF, pos, height=19) -> str:
    for key, rect in mod_boxes(mods, box, height):
        if rect.contains(QPointF(pos)):
            return mod_text(key)
    return mod_text(mods)


class ModDelegate(QStyledItemDelegate):
    """Keep the searchable value in the model and paint icons only in visible cells."""

    def paint(self, painter, option, index):
        rect = QRectF(option.rect).adjusted(4, 0, -3, -1)
        draw_mods(painter, str(index.data() or "NM"), rect)
        painter.save()
        painter.setPen(QColor(theme.LINE))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()

    def tooltip_at(self, index, global_pos, view) -> str:
        rect = QRectF(view.visualRect(index)).adjusted(4, 0, -3, -1)
        return mod_hit(
            str(index.data() or "NM"),
            rect,
            view.viewport().mapFromGlobal(global_pos),
        )

    def helpEvent(self, event, view, option, index):  # noqa: N802
        if event.type() == QEvent.Type.ToolTip:
            rect = QRectF(option.rect).adjusted(4, 0, -3, -1)
            QToolTip.showText(event.globalPos(), mod_hit(str(index.data()), rect, event.pos()), view)
            return True
        return super().helpEvent(event, view, option, index)


class ModIcons(QWidget):
    def __init__(self, value, height):
        super().__init__()
        self.mods = value
        self.icon_size = height
        self.setAccessibleName(mod_text(value))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        n = len(mod_parts(value))
        self.setFixedSize(math.ceil(n * (height * 10 / 7 + 3)), height + 5)

    def paintEvent(self, event):
        p = QPainter(self)
        draw_mods(p, self.mods, QRectF(self.rect()), self.icon_size)
        p.end()

    def _show(self, pos):
        show_tip(
            mod_hit(self.mods, QRectF(self.rect()), pos, self.icon_size),
            owner=self,
        )

    def mouseMoveEvent(self, event):  # noqa: N802
        self._show(event.position().toPoint())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        # A click/long press is exactly the same as hover; no extra tooltip.
        self._show(event.position().toPoint())
        super().mousePressEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        hide_tip()
        super().leaveEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            self._show(event.pos())
            return True
        return super().event(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), mod_text(self.mods), self)


def chip(mod_id: str, *, include: bool, prefix: str = "含") -> QWidget:
    kind = "dt" if include else "off"
    text_color = theme.PINK_SOFT if include else theme.RED
    widget = QFrame()
    widget.setObjectName("chip")
    widget.setStyleSheet("QFrame#chip { border-radius: 6px; " + pill_style(kind) + " }")
    widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(6, 2, 4, 2)
    layout.setSpacing(4)
    text = QLabel(tr(prefix))
    text.setStyleSheet(f"background:transparent; border:none; font-size:11px; color:{text_color};")
    layout.addWidget(text)
    layout.addWidget(ModIcons(mod_id, 16))
    return widget


# ---------------------------------------------------------------------------
# Charts (QPainter based; no web / SVG)
# ---------------------------------------------------------------------------


class RadarChart(QWidget):
    """Three-axis (Aim / Speed / Reading) pp-share radar chart (web style)."""

    _VERTICES = {"aim": (0.0, -1.0), "speed": (-0.866, 0.5), "reading": (0.866, 0.5)}
    _NAMES = {"aim": "AIM", "speed": "SPEED", "reading": "READING"}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._shares: dict[str, float] | None = None
        self.setMinimumSize(300, 270)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_data(self, skills3: dict | None) -> None:
        self._shares = dict(skills3.get("shares") or {}) if skills3 else None
        if self._shares:
            self.setMinimumHeight(270)
        self.update()

    @staticmethod
    def _font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(pixel_size)
        font.setWeight(weight)
        return font

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        cx = width / 2
        # Fit the radar and its labels edge-to-edge vertically.  The aim label
        # needs 24px above the top vertex; the lower labels need about 15px
        # below the bottom vertices.  Keep a small 4px breathing margin.  The
        # width guard stops the side labels from being clipped.
        radius = min(
            max(10.0, (height - 47) / 1.8),
            max(10.0, (width / 2 - 74) / 1.03923),
        )
        cy = 28 + radius * 1.2

        def vertex(axis: str, scale: float = 1.0) -> QPointF:
            ux, uy = self._VERTICES[axis]
            return QPointF(cx + ux * radius * scale, cy + uy * radius * scale)

        def triangle(scale: float) -> QPainterPath:
            path = QPainterPath()
            path.moveTo(vertex("aim", scale))
            path.lineTo(vertex("speed", scale))
            path.lineTo(vertex("reading", scale))
            path.closeSubpath()
            return path

        # outer triangle: pink-tinted outline + subtle fill (web #4a2d40 / pink 0.055)
        fill = QColor(theme.PINK)
        fill.setAlphaF(0.055)
        painter.setPen(QPen(QColor(theme.RADAR_OUTLINE), 1.5))
        painter.setBrush(QColor(fill))
        painter.drawPath(triangle(1.0))

        # inner grid triangles at 25 / 50 / 75 %
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.RADAR_GRID), 1))
        for scale in (0.25, 0.5, 0.75):
            painter.drawPath(triangle(scale))

        share_values = self._shares or {}
        if share_values:
            deltas = {axis: share_values.get(axis, 0.0) - 1 / 3 for axis in ("aim", "speed", "reading")}
            ox = sum(deltas[axis] * self._VERTICES[axis][0] for axis in deltas)
            oy = sum(deltas[axis] * self._VERTICES[axis][1] for axis in deltas)
            point = QPointF(cx + ox * radius, cy + oy * radius)
            dash_pen = QPen(QColor(theme.BLUE))
            dash_pen.setStyle(Qt.PenStyle.DashLine)
            dash_pen.setWidthF(2.0)
            painter.setPen(dash_pen)
            painter.drawLine(QPointF(cx, cy), point)
            painter.setPen(QPen(QColor("#ffffff"), 1.5))
            painter.setBrush(QColor(theme.PINK))
            painter.drawEllipse(point, 7.0, 7.0)

            # The legend already gives exact shares. Keep the point unobscured.

        # center marker + label
        painter.setPen(QPen(QColor(theme.MUTED), 1.5))
        painter.setBrush(QColor(theme.INPUT_BG))
        if not share_values or abs(ox) + abs(oy) > .12:
            painter.drawEllipse(QPointF(cx, cy), 4.0, 4.0)
        painter.setPen(QColor(theme.MUTED))
        painter.setFont(self._font(9))
        painter.drawText(
            QRectF(cx - 30, cy + 12, 60, 16),
            Qt.AlignmentFlag.AlignHCenter,
            "CENTER",
        )

        # Use the same axis colors as the personal ring and peer histogram.
        axis_colors = {"aim":theme.ACCENT, "speed":theme.PURPLE, "reading":theme.AQUA}
        for axis in ("aim", "speed", "reading"):
            vx, vy = self._VERTICES[axis]
            lx, ly = cx + vx * radius * 1.20, cy + vy * radius * 1.20
            name = self._NAMES[axis]
            share = share_values.get(axis)
            percent = f"{share * 100:.0f}%" if share is not None else "—"
            painter.setFont(self._font(11, QFont.Weight.Bold))
            painter.setPen(QColor(theme.TEXT))
            if axis == "aim":
                rect = QRectF(lx - 40, ly - 24, 80, 18)
                painter.drawText(rect, Qt.AlignmentFlag.AlignHCenter, name)
                pct_rect = QRectF(lx - 40, ly - 7, 80, 16)
                pct_align = Qt.AlignmentFlag.AlignHCenter
            elif axis == "speed":
                painter.drawText(QRectF(lx - 64, ly - 18, 64, 18), Qt.AlignmentFlag.AlignRight, name)
                pct_rect = QRectF(lx - 64, ly - 1, 64, 16)
                pct_align = Qt.AlignmentFlag.AlignRight
            else:
                painter.drawText(QRectF(lx, ly - 18, 70, 18), Qt.AlignmentFlag.AlignLeft, name)
                pct_rect = QRectF(lx, ly - 1, 70, 16)
                pct_align = Qt.AlignmentFlag.AlignLeft
            painter.setFont(self._font(10))
            painter.setPen(QColor(axis_colors[axis]))
            painter.drawText(pct_rect, pct_align, percent)
        painter.end()


class BarList(QWidget):
    """Horizontal share bars (mods / tags), styled like web .bar-row."""

    ROW = 30

    def __init__(self, parent=None, *, mods=False) -> None:
        super().__init__(parent)
        self.mods = mods
        self.active = 0
        self._hover = -1
        self._rows: list[tuple[str, float]] = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

    def _label(self, index, pos=None):
        name, value = self._rows[index]
        if self.mods:
            text = (mod_hit(name, QRectF(0, index*self.ROW + 4, 96, self.ROW - 6), pos)
                    if pos else mod_text(name))
        else:
            text = tag_text(name)[1]
        return f"{text}\n{value:.1%}"

    def _reveal(self, pos=None, *, hover=False):
        if not self._rows:
            return
        point = pos or self.rect().topLeft() + QPoint(8, (self.active+1) * self.ROW)
        text = self._label(self.active, pos)
        if hover:
            show_tip(text, owner=self)
        else:
            QToolTip.showText(self.mapToGlobal(point), text, self)
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self._rows:
            self.active = min(max(0, event.pos().y() // self.ROW), len(self._rows) - 1)
            self._reveal(event.pos(), hover=True)
            return True
        return super().event(event)

    def enterEvent(self, event):  # noqa: N802
        if self._rows:
            point = self.mapFromGlobal(QCursor.pos())
            index = min(max(0, int(point.y()) // self.ROW), len(self._rows) - 1)
            self._hover = index
            self.active = index
            self._reveal(point, hover=True)
        super().enterEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._rows:
            index = min(max(0, int(event.position().y()) // self.ROW), len(self._rows) - 1)
            if index != self._hover or index != self.active:
                self._hover = index
                self.active = index
                self._reveal(event.position().toPoint(), hover=True)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        # A click/long press behaves exactly like hover; no extra effect.
        if self._rows:
            self.active = max(0, min(int(event.position().y()) // self.ROW, len(self._rows)-1))
            self._hover = self.active
            self._reveal(event.position().toPoint(), hover=True)
        super().mousePressEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover = -1
        hide_tip()
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._reveal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._rows:
            self.active = (self.active + (1 if event.key() == Qt.Key.Key_Down else -1)) % len(self._rows)
            self._reveal()
            return
        super().keyPressEvent(event)

    def set_rows(self, rows: list[tuple[str, float]]) -> None:
        self._rows = [(str(name), float(value or 0)) for name, value in rows]
        self.active = 0
        self.setAccessibleName(" · ".join(self._label(i) for i in range(len(rows))))
        self.setFixedHeight(max(28, len(self._rows) * self.ROW + 4))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        if not self._rows:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tr("无数据")
            )
            painter.end()
            return
        maximum = max((value for _, value in self._rows), default=0.001) or 0.001
        pad_x = 6
        label_w, value_w = (96 if self.mods else min(200, max(125, width // 4))), 42
        track_x = pad_x + label_w + 8
        track_w = max(40, width - track_x - value_w - pad_x - 4)
        bar_h = 8
        label_font = QFont("Segoe UI")
        label_font.setPixelSize(12)
        value_font = QFont("Segoe UI")
        value_font.setPixelSize(12)
        for index, (name, share) in enumerate(self._rows):
            y = index * self.ROW + 4
            if (self.hasFocus() and self.active == index) or self._hover == index:
                painter.setPen(QPen(QColor(theme.ACCENT), 1))
                painter.setBrush(QColor(theme.HOVER_BG))
                painter.drawRoundedRect(QRectF(0.5, y - 1, width-1, self.ROW - 4), 5, 5)
            painter.setPen(QColor(theme.TEXT))
            painter.setFont(label_font)
            box = QRectF(pad_x, y, label_w, self.ROW - 6)
            if self.mods:
                draw_mods(painter, name, box)
            else:
                text = QFontMetrics(label_font).elidedText(str(name), Qt.TextElideMode.ElideRight, label_w)
                painter.drawText(box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
            track_y = y + (self.ROW - 6 - bar_h) / 2
            painter.setPen(QPen(QColor(theme.TRACK_BORDER), 1))
            painter.setBrush(QColor(theme.TRACK))
            painter.drawRoundedRect(QRectF(track_x, track_y, track_w, bar_h), 4, 4)
            fraction = min(1.0, max(0.02, share / maximum))
            gradient = QLinearGradient(track_x, 0, track_x + track_w, 0)
            gradient.setColorAt(0.0, QColor(theme.PINK))
            gradient.setColorAt(1.0, QColor(theme.BLUE))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(gradient))
            painter.drawRoundedRect(
                QRectF(track_x, track_y, max(bar_h, track_w * fraction), bar_h), 4, 4
            )
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(value_font)
            painter.drawText(
                QRectF(width - value_w - pad_x, y, value_w, self.ROW - 6),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{round(share * 100)}%",
            )
        painter.end()


class LineChart(QWidget):
    """Line chart (monthly pp in blue with area / rank history in pink)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._points: list[tuple[str, float]] = []
        self._invert_y = False
        self._unit = ""
        self._color = "pink"
        self._area = False
        self._integer = False
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_series(
        self,
        points: list[tuple[str, float]],
        *,
        invert_y: bool = False,
        unit: str = "",
        color: str = "pink",
        area: bool = False,
        integer: bool = False,
    ) -> None:
        self._points = [(str(name), float(value)) for name, value in points if value is not None]
        self._invert_y = invert_y
        self._unit = unit
        self._color = "blue" if color == "blue" else "pink"
        self._area = area
        self._integer = integer
        self._hover = -1
        self.update()

    def _accent(self) -> QColor:
        return QColor(theme.BLUE if self._color == "blue" else theme.ACCENT)

    def _plot_rect(self) -> QRectF:
        biggest = max((abs(value) for _, value in self._points), default=0)
        left = 66 if biggest >= 100000 else 48
        return QRectF(left, 10, max(40, self.width() - left - 12), max(40, self.height() - 36))

    def _range(self) -> tuple[float, float, int]:
        values = [value for _, value in self._points]
        low, high = min(values), max(values)
        raw = max(1, (high-low) / 3)
        scale = 10 ** math.floor(math.log10(raw))
        interval = next(n * scale for n in (1, 2, 5, 10) if n * scale >= raw)
        first = math.floor(low / interval) * interval
        last = math.ceil(high / interval) * interval
        if first == last:
            first, last = max(0, first-interval), last+interval
        steps = int((last-first) / interval)
        return first, last, steps

    def _coords(self) -> list[QPointF]:
        points = self._points
        rect = self._plot_rect()
        if len(points) < 2:
            return []
        low, high, _ = self._range()
        span = high - low or 1.0
        coords = []
        for index, (_, value) in enumerate(points):
            x = rect.left() + (index / (len(points) - 1)) * rect.width()
            fraction = (value - low) / span
            y = (
                rect.top() + fraction * rect.height()
                if self._invert_y
                else rect.bottom() - fraction * rect.height()
            )
            coords.append(QPointF(x, y))
        return coords

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self._plot_rect()
        if len(self._points) < 2:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("无数据"))
            painter.end()
            return
        low, high, steps = self._range()
        tick_font = QFont("Segoe UI")
        tick_font.setPixelSize(11)
        for step in range(steps + 1):
            y = rect.top() + rect.height() * step / steps
            painter.setPen(QPen(QColor(theme.GRID), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            tick = low + (high - low) * (step / steps if self._invert_y else 1 - step / steps)
            if self._invert_y and tick < 1:
                continue
            painter.setPen(QColor(theme.TICK))
            painter.setFont(tick_font)
            painter.drawText(
                QRectF(0, y - 7, rect.left() - 6, 14),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ("#" if self._invert_y else "") + f"{tick:,.0f}",
            )

        coords = self._coords()
        accent = self._accent()
        if self._area:
            area = QPainterPath()
            area.moveTo(QPointF(coords[0].x(), rect.bottom()))
            for point in coords:
                area.lineTo(point)
            area.lineTo(QPointF(coords[-1].x(), rect.bottom()))
            area.closeSubpath()
            gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
            fill = QColor(accent)
            fill.setAlphaF(0.29)
            gradient.setColorAt(0, fill)
            fill.setAlphaF(0.01)
            gradient.setColorAt(1, fill)
            painter.fillPath(area, gradient)

        painter.setPen(QPen(accent, 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(coords)
        painter.setPen(Qt.PenStyle.NoPen)
        halo = QColor(accent)
        halo.setAlphaF(.23)
        endpoint = coords[self._hover] if 0 <= self._hover < len(coords) else coords[-1]
        painter.setBrush(halo)
        painter.drawEllipse(endpoint, 8, 8)
        painter.setBrush(accent)
        painter.setPen(QPen(QColor(theme.PANEL), 1.5))
        painter.drawEllipse(endpoint, 4.5, 4.5)
        if 0 <= self._hover < len(coords):
            point = coords[self._hover]
            painter.setPen(QPen(QColor(theme.PINK), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(point.x(), rect.top()), QPointF(point.x(), rect.bottom()))

        count = len(self._points)
        ticks = min(count - 1, max(1, min(5, int(rect.width() / 86))))
        painter.setFont(tick_font)
        painter.setPen(QColor(theme.TICK))

        def draw_x_label(x: float, text: str) -> None:
            # Full dates like 2026-12-26 are wider than the old 60px box and
            # would be clipped at the right edge; keep the label inside.
            label_width = 76
            left = max(0.0, min(x - label_width / 2, self.width() - label_width))
            painter.drawText(
                QRectF(left, rect.bottom() + 6, label_width, 14),
                Qt.AlignmentFlag.AlignHCenter,
                text,
            )

        for step in range(ticks + 1):
            index = round((count - 1) * step / ticks)
            text = self._points[index][0]
            draw_x_label(coords[index].x(), text[5:].replace("-", "/") if self._invert_y else text)
        painter.end()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        coords = self._coords()
        if coords:
            x = event.position().x()
            index = min(range(len(coords)), key=lambda i: abs(coords[i].x() - x))
            if index != self._hover:
                self._hover = index
                name, value = self._points[index]
                value_text = f"{value:,.0f}" if self._integer else f"{value:,.2f}"
                show_tip(
                    f"{name}: {value_text}{self._unit}",
                    owner=self,
                )
                self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover != -1:
            self._hover = -1
            self.update()
        hide_tip()
        super().leaveEvent(event)


class HistogramChart(QWidget):
    """Distribution curve (share per bin) matching the HTML chart styling."""

    BINS = 24

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._values: list[float] = []
        self._unit = ""
        self._digits = 1
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: list[float], *, unit: str = "", digits: int = 1) -> None:
        clean = []
        for value in values or []:
            try:
                clean.append(float(value))
            except (TypeError, ValueError):
                continue
        self._values = clean
        self._unit = unit
        self._digits = digits
        self._hover = -1
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(42, 26, max(40, self.width() - 60), max(40, self.height() - 58))

    def _stats(self):
        values = self._values
        if not values:
            return None
        low, high = min(values), max(values)
        if high - low < 1e-9:
            low -= 0.5
            high += 0.5
        step = (high - low) / self.BINS
        counts = [0] * self.BINS
        for value in values:
            index = int((value - low) / step)
            counts[min(self.BINS - 1, max(0, index))] += 1
        total = len(values)
        shares = [count / total for count in counts]
        ordered = sorted(values)
        middle = total // 2
        median = ordered[middle] if total % 2 else (ordered[middle - 1] + ordered[middle]) / 2
        peak = max(range(self.BINS), key=lambda i: counts[i])
        return low, high, step, counts, shares, median, peak

    @staticmethod
    def _halo_text(painter: QPainter, x: float, y: float, text: str, color: str) -> None:
        """Draw 11px bold text with a background-coloured halo (web paint-order)."""
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        left = x
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            painter.setPen(QColor(theme.BG))
            painter.drawText(QPointF(left + dx, y + dy), text)
        painter.setPen(QColor(color))
        painter.drawText(QPointF(left, y), text)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        stats = self._stats()
        rect = self._plot_rect()
        if not stats:
            painter.setPen(QColor(theme.MUTED))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("无数据"))
            painter.end()
            return
        low, high, step, counts, shares, median, peak = stats
        maximum = max(shares) or 0.001
        tick_font = QFont("Segoe UI")
        tick_font.setPixelSize(9)

        # y grid (4 lines) + percent ticks
        for step_index in range(4):
            y = rect.top() + rect.height() * step_index / 3
            painter.setPen(QPen(QColor(theme.GRID), 1))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor(theme.TICK))
            painter.setFont(tick_font)
            painter.drawText(
                QRectF(0, y - 7, rect.left() - 6, 14),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{round(maximum * (1 - step_index / 3) * 100)}%",
            )
        # x grid (6 ticks) + labels
        for tick_index in range(6):
            ratio = tick_index / 5
            x = rect.left() + ratio * rect.width()
            painter.setPen(QPen(QColor(theme.GRID_V), 1))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.setPen(QColor(theme.TICK))
            painter.setFont(tick_font)
            value = low + (high - low) * ratio
            painter.drawText(
                QRectF(x - 30, rect.bottom() + 6, 60, 14),
                Qt.AlignmentFlag.AlignHCenter,
                f"{value:.1f}{self._unit}",
            )
        painter.setPen(QPen(QColor(theme.AXIS), 1))
        painter.drawLine(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.bottom()))

        coordinates = []
        for index, share in enumerate(shares):
            x = rect.left() + (index + 0.5) / self.BINS * rect.width()
            fraction = share / maximum
            y = rect.bottom() - fraction * rect.height()
            coordinates.append(QPointF(x, y))

        # blue area + line (web #66ccff / rgba(102,204,255,0.13))
        path = QPainterPath()
        path.moveTo(QPointF(rect.left(), rect.bottom()))
        path.lineTo(coordinates[0].x(), coordinates[0].y())
        for point in coordinates[1:]:
            path.lineTo(point)
        path.lineTo(QPointF(rect.right(), rect.bottom()))
        path.closeSubpath()
        fill = QColor(theme.BLUE)
        fill.setAlphaF(0.13)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(path)
        painter.setPen(QPen(QColor(theme.BLUE), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        previous = None
        for point in coordinates:
            if previous is not None:
                painter.drawLine(previous, point)
            previous = point

        # median (orange dashed) + label beside the line (web "中位数 x.x★")
        if high > low:
            median_x = rect.left() + (median - low) / (high - low) * rect.width()
            painter.setPen(QPen(QColor(theme.MEDIAN), 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(median_x, rect.top()), QPointF(median_x, rect.bottom()))
            median_text = tr(
                "中位数 {value}{unit}", value=f"{median:.1f}", unit=self._unit
            )
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            metrics = QFontMetrics(painter.font())
            text_w = metrics.horizontalAdvance(median_text)
            if median_x > rect.center().x():
                text_x = median_x - 6 - text_w
            else:
                text_x = median_x + 6
            median_y = rect.bottom() - 6
            self._halo_text(
                painter, text_x, median_y, median_text, theme.MEDIAN
            )

        # peak dot + label (pink, with share %)
        peak_point = coordinates[peak]
        painter.setPen(QPen(QColor("#ffffff"), 1.2))
        painter.setBrush(QColor(theme.PINK))
        painter.drawEllipse(peak_point, 3.8, 3.8)
        peak_value = low + (peak + 0.5) * step
        peak_text = tr(
            "峰值 {value}{unit} · {share}%",
            value=f"{peak_value:.1f}",
            unit=self._unit,
            share=f"{shares[peak] * 100:.1f}",
        )
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        metrics = QFontMetrics(painter.font())
        text_w = metrics.horizontalAdvance(peak_text)
        peak_label_x = min(max(peak_point.x() - text_w / 2, rect.left() + 4), rect.right() - text_w - 4)
        peak_label_y = (
            peak_point.y() + 15 if peak_point.y() < rect.top() + 26 else peak_point.y() - 8
        )
        self._halo_text(painter, peak_label_x, peak_label_y, peak_text, theme.PINK)

        if 0 <= self._hover < self.BINS:
            x = coordinates[self._hover].x()
            painter.setPen(QPen(QColor(theme.PINK), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        painter.end()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        stats = self._stats()
        if stats:
            low, high, step, counts, shares, median, peak = stats
            rect = self._plot_rect()
            fraction = (event.position().x() - rect.left()) / rect.width()
            index = max(0, min(self.BINS - 1, int(fraction * self.BINS)))
            if index != self._hover:
                self._hover = index
                left_value = low + index * step
                right_value = low + (index + 1) * step
                show_tip(
                    tr(
                        "{a}–{b}{unit} · {share}%（{n} 条）",
                        a=f"{left_value:.{self._digits}f}",
                        b=f"{right_value:.{self._digits}f}",
                        unit=self._unit,
                        share=f"{shares[index] * 100:.1f}",
                        n=counts[index],
                    ),
                    owner=self,
                )
                self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover != -1:
            self._hover = -1
            self.update()
        hide_tip()
        super().leaveEvent(event)


class StarRatingDelegate(QStyledItemDelegate):
    """Paint an official osu! star-rating bubble (solid rounded background).

    Background stops are taken from osu.Game's ``ForStarDifficulty`` spectrum
    (the same colours used by osu-web difficulty badges); the text is black
    below 6.5★ and yellow (osu!'s Yellow #ffcc22) from 6.5★ upwards.
    """

    # Both views use the same difficulty / high-star text spectra.
    _STOPS = STAR_COLORS["background"]
    _TEXT_STOPS = STAR_COLORS["text"]

    @staticmethod
    def _rgb(hex_color: str) -> tuple[int, int, int]:
        value = hex_color.lstrip("#")
        return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)

    @classmethod
    def _sample(cls, stops: list[tuple[float, str]], rating: float) -> QColor:
        if rating <= stops[0][0]:
            return QColor(stops[0][1])
        if rating >= stops[-1][0]:
            return QColor(stops[-1][1])
        for index in range(len(stops) - 1):
            left, right = stops[index], stops[index + 1]
            if left[0] <= rating <= right[0]:
                span = right[0] - left[0] or 1.0
                ratio = (rating - left[0]) / span
                lr, lg, lb = cls._rgb(left[1])
                rr, rg, rb = cls._rgb(right[1])
                return QColor(
                    round(lr + (rr - lr) * ratio),
                    round(lg + (rg - lg) * ratio),
                    round(lb + (rb - lb) * ratio),
                )
        return QColor(stops[-1][1])

    @classmethod
    def background_for(cls, star: float) -> QColor:
        rating = float(star)
        if rating < 0.1:
            return QColor("#aaaaaa")
        if rating >= 9.0:
            return QColor("#000000")
        return cls._sample(cls._STOPS, rating)

    @classmethod
    def text_for(cls, star: float) -> QColor:
        # Official OsuColour.ForStarDifficultyText:
        #   < 6.5★: black at 75% opacity
        #   6.5–8.99★: Orange1 #ffd966
        #   >= 9★: STAR_DIFFICULTY_TEXT_SPECTRUM
        rating = float(star)
        if rating < 6.5:
            color = QColor("#000000")
            color.setAlphaF(0.75)
            return color
        if rating < 9.0:
            return QColor("#ffd966")
        return cls._sample(cls._TEXT_STOPS, rating)

    def paint(self, painter, option, index) -> None:  # noqa: N802
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        raw = index.data(Qt.ItemDataRole.UserRole)
        star = float(raw) if raw is not None else 0.0
        background = self.background_for(star) if raw is not None else QColor("#aaaaaa")
        foreground = self.text_for(star) if raw is not None else QColor("#000000")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        line = QColor(theme.LINE)
        line.setAlphaF(0.55)
        painter.setPen(QPen(line, 1))
        painter.drawLine(
            option.rect.left(),
            option.rect.bottom(),
            option.rect.right(),
            option.rect.bottom(),
        )
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(text) + 14
        height = 20
        bubble = QRectF(
            option.rect.left() + 4,
            option.rect.center().y() - height / 2,
            width,
            height,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(bubble, height / 2, height / 2)
        painter.setPen(foreground)
        painter.drawText(bubble, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        from PySide6.QtCore import QSize

        return QSize(74, 44)


class LinkLabel(QLabel):
    """A QLabel that behaves like a link (mouse and keyboard)."""

    clicked = Signal()

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class PillDelegate(QStyledItemDelegate):
    """Paint table cells as HTML-style pills without creating child widgets.

    The Top 200 table used to create 2 holder widgets + 2 pill labels per row
    (800+ widgets), which made every dashboard rebuild / theme repolish slow.
    The pill colours match widgets.pill_style().
    """

    _SPECS = {
        "default": ("TEXT", 0.08, "PINK", 0.38),
        "dt": ("PINK_SOFT", 0.12, "PINK", 0.25),
        "off": ("RED", 0.10, "RED", 0.30),
        "ok": ("GREEN", 0.10, "GREEN", 0.30),
        "warn": ("YELLOW", 0.10, "YELLOW", 0.30),
        "lazer": ("BLUE", 0.10, "BLUE", 0.28),
        "stable": ("GREEN", 0.10, "GREEN", 0.28),
        "nm": ("MUTED", 0.10, "LINE", 1.0),
        "rank": ("YELLOW", 0.08, "YELLOW", 0.40),
    }

    @classmethod
    def _colors(cls, kind: str):
        p = theme.palette()
        fg, bg_alpha, border, border_alpha = cls._SPECS.get(kind, cls._SPECS["default"])
        bg_color = QColor(p[border])
        bg_color.setAlphaF(bg_alpha)
        border_color = QColor(p[border])
        border_color.setAlphaF(border_alpha)
        return QColor(p[fg]), bg_color, border_color

    def paint(self, painter, option, index) -> None:  # noqa: N802
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        kind = str(index.data(Qt.ItemDataRole.UserRole) or "default")
        fg, bg_color, border_color = self._colors(kind)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # bottom separator, matching QTableWidget::item
        line = QColor(theme.LINE)
        line.setAlphaF(0.55)
        painter.setPen(QPen(line, 1))
        painter.drawLine(
            option.rect.left(),
            option.rect.bottom(),
            option.rect.right(),
            option.rect.bottom(),
        )
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(text) + 12
        height = 18
        pill = QRectF(
            option.rect.left() + 4,
            option.rect.center().y() - height / 2,
            width,
            height,
        )
        painter.setPen(QPen(border_color, 1))
        painter.setBrush(bg_color)
        painter.drawRoundedRect(pill, 6, 6)
        painter.setPen(fg)
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        from PySide6.QtCore import QSize

        return QSize(80, 44)


def localize_buttons(root) -> None:
    """Translate CJK button texts & tooltips under ``root`` (idempotent)."""
    from PySide6.QtWidgets import QAbstractButton

    def has_cjk(value: str) -> bool:
        return any("\u4e00" <= ch <= "\u9fff" for ch in value)

    for button in root.findChildren(QAbstractButton):
        text = button.text()
        if text and has_cjk(text):
            button.setText(tr(text))
        tip = button.toolTip()
        if tip and has_cjk(tip):
            try:
                from desktop.i18n import t_dynamic

                button.setToolTip(t_dynamic(tip))
            except Exception:
                pass


class BackgroundTask(QWidget):
    """Tiny QWidget signal holder for running a callable in a daemon thread."""

    done = Signal(object)
    failed = Signal(str)

    def run(self, func: Callable[[], Any]) -> None:
        import threading

        def worker() -> None:
            try:
                result = func()
            except Exception as exc:  # noqa: BLE001 - surfaced in the UI
                self.failed.emit(str(exc))
            else:
                self.done.emit(result)

        threading.Thread(target=worker, daemon=True).start()
