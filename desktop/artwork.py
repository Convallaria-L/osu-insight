"""Artwork shared with the browser. Remote images are optional and only used online."""

from __future__ import annotations

import hashlib
from functools import lru_cache

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from app.config import ASSET_ROOT, ROOT
from desktop import theme

ART = ASSET_ROOT / "web" / "art"
MAX_BYTES = 6 * 1024 * 1024


@lru_cache(maxsize=12)
def artwork(name: str, width: int) -> QPixmap:
    svg = QSvgRenderer(str(ART / f"{name}.svg"))
    size = svg.defaultSize()
    height = round(width * size.height() / max(size.width(), 1))
    pix = QPixmap(width, max(1, height))
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    svg.render(painter)
    painter.end()
    return pix


def crop(painter: QPainter, rect: QRectF, pix: QPixmap) -> None:
    scale = max(rect.width() / max(1, pix.width()), rect.height() / max(1, pix.height()))
    area = QRectF(0, 0, rect.width() / scale, rect.height() / scale)
    area.moveCenter(QPointF(pix.width() / 2, pix.height() / 2))
    painter.drawPixmap(rect, pix, area)


def _decode(data: bytes) -> QPixmap:
    if not 0 < len(data) <= MAX_BYTES:
        return QPixmap()
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    if bytes(reader.format()).lower() not in {b"jpeg", b"jpg", b"png", b"webp", b"gif"}:
        return QPixmap()
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 16_000_000:
        return QPixmap()
    if max(size.width(), size.height()) > 2048:
        size.scale(2048, 2048, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size)
    return QPixmap.fromImage(reader.read())


class ArtCache(QNetworkAccessManager):
    loaded = Signal(str, QPixmap)

    def __init__(self, parent):
        super().__init__(parent)
        self.pending: set[str] = set()
        self.failed: set[str] = set()

    @staticmethod
    def _file(url: str):
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]
        return ROOT / "data" / "avatars" / f"{digest}.img"

    def load(self, url: str) -> QPixmap:
        uri = QUrl(url)
        if (
            uri.scheme() != "https"
            or uri.host() not in {"a.ppy.sh", "assets.ppy.sh", "osu.ppy.sh", "b.ppy.sh"}
            or uri.userInfo()
            or uri.port(-1) not in (-1, 443)
        ):
            return QPixmap()
        if url in self.pending or url in self.failed:
            return QPixmap()
        path = self._file(url)
        try:
            if path.stat().st_size <= MAX_BYTES:
                pix = _decode(path.read_bytes())
                if not pix.isNull():
                    return pix
        except OSError:
            pass
        self.pending.add(url)
        req = QNetworkRequest(uri)
        req.setTransferTimeout(12000)
        req.setRawHeader(b"User-Agent", b"osu-insight/0.3")
        req.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy,
        )
        reply = self.get(req)
        reply.readyRead.connect(
            lambda: reply.abort() if reply.bytesAvailable() > MAX_BYTES else None
        )
        reply.finished.connect(lambda: self._complete(url, reply))
        return QPixmap()

    def _complete(self, url: str, reply: QNetworkReply) -> None:
        self.pending.discard(url)
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.failed.add(url)
            return
        data = bytes(reply.readAll())
        pix = _decode(data)
        if pix.isNull():
            self.failed.add(url)
            return
        try:
            path = self._file(url)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError:
            pass
        self.loaded.emit(url, pix)


class Banner(QWidget):
    """An opaque text area on the left keeps arbitrary user covers legible."""

    def __init__(self, cache: ArtCache, cover: str):
        super().__init__()
        self.cover = cover
        self.image = cache.load(cover) if cover else QPixmap()
        cache.loaded.connect(self.receive)
        self.setMinimumHeight(150)

    def receive(self, url, pix):
        if self.cover == url:
            self.image = pix
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        area = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(area, 15, 15)
        p.setClipPath(clip)
        p.fillRect(area, QColor("#191932"))
        default = self.image.isNull()
        width = min(area.width(), max(area.height() * 4.12, area.width() * 0.78))
        image = artwork("twilight", 2040) if default else self.image
        crop(p, QRectF(area.width() - width, 0, width, area.height()), image)
        shade = QLinearGradient(0, 0, area.width(), 0)
        shade.setColorAt(0.0, QColor("#191932"))
        shade.setColorAt(0.25, QColor("#191932"))
        edge = min(0.68, max(0.47, 570 / area.width()))
        shade.setColorAt(edge, QColor(25, 25, 50, 166 if default else 210))
        shade.setColorAt(min(0.96, edge + 0.18), QColor(25, 25, 50, 0 if default else 32))
        p.fillRect(area, shade)
        p.end()


class Portrait(QWidget):
    clicked = Signal()

    def __init__(self, cache: ArtCache, user: dict, kind: str):
        super().__init__()
        self.setFixedSize(94, 94)
        self.initials = str(user.get("username") or "?")[:2].upper()
        self.url = str(user.get("avatar_url") or "") if kind == "api" else ""
        self.pix = artwork("headphones", 240) if kind == "demo" else cache.load(self.url)
        cache.loaded.connect(self.receive)

    def receive(self, url, pix):
        if url == self.url:
            self.pix = pix
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        clip = QPainterPath()
        clip.addEllipse(area)
        p.setClipPath(clip)
        if self.pix.isNull():
            tone = QLinearGradient(0, 0, 86, 90)
            tone.setColorAt(0, QColor("#ffd7ac"))
            tone.setColorAt(0.55, QColor("#ff91be"))
            tone.setColorAt(1, QColor("#9577ff"))
            p.fillRect(area, tone)
            font = p.font()
            font.setPixelSize(28)
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor("#242037"))
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, self.initials)
        else:
            crop(p, area, self.pix)
        p.setClipping(False)
        p.setPen(QPen(QColor("#fff6fa"), 3))
        p.drawEllipse(area)
        p.end()


class HomeScene(QWidget):
    """A quiet dusk horizon behind the search form."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        height = min(h * 0.46, w / 4.12)
        p.setOpacity(0.85 if theme.current_theme() == "dark" else 0.53)
        target = QRectF(0, h - height, w, height)
        crop(p, target, artwork("twilight", 2040))
        p.setOpacity(1)
        gradient = QLinearGradient(0, h - height, 0, h)
        for pos, opacity in [(0, 255), (0.28, 248), (0.67, 58), (1, 95)]:
            tone = QColor(theme.FLOOR)
            tone.setAlpha(opacity)
            gradient.setColorAt(pos, tone)
        p.fillRect(target, gradient)
        p.end()
