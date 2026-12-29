"""Render osu!lazer-style score rank badges.

osu!lazer draws these badges procedurally (DrawableRank), so it does not ship
separate image files.  This script reproduces the small leaderboard badge:
pill background, light/dark triangle pattern, rank letters and the lazer rank
palette.  Outputs are committed under web/icons/grades/ for both UIs.
"""
from __future__ import annotations

import os
import random
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "icons" / "grades"

RANKS = {
    "X":  {"label": "SS", "base": "#de31ae", "letters": ("#ffe7a8", "#ffb800")},
    "XH": {"label": "SS", "base": "#de31ae", "letters": ("#ffffff", "#afdff0")},
    "S":  {"label": "S",  "base": "#02b5c3", "letters": ("#ffe7a8", "#ffb800")},
    "SH": {"label": "S",  "base": "#02b5c3", "letters": ("#ffffff", "#afdff0")},
    "A":  {"label": "A",  "base": "#88da20", "letters": "#275227"},
    "B":  {"label": "B",  "base": "#e3b130", "letters": "#553a2b"},
    "C":  {"label": "C",  "base": "#ff8e5d", "letters": "#473625"},
    "D":  {"label": "D",  "base": "#ff5a5a", "letters": "#512525"},
    # E is not a lazer rank; keep a failed-rank fallback for imported data.
    "E":  {"label": "E",  "base": "#3f3f3f", "letters": "#cc3333"},
    "F":  {"label": "F",  "base": "#3f3f3f", "letters": "#cc3333"},
}


def triangle(cx, cy, side, up=True):
    height = side * 0.8660254
    if up:
        return (
            (cx, cy - 2 * height / 3),
            (cx - side / 2, cy + height / 3),
            (cx + side / 2, cy + height / 3),
        )
    return (
        (cx, cy + 2 * height / 3),
        (cx - side / 2, cy - height / 3),
        (cx + side / 2, cy - height / 3),
    )


def draw_badge(key: str, config: dict, scale: int = 3) -> QImage:
    width, height = 64 * scale, 32 * scale
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pill = QPainterPath()
    pill.addRoundedRect(QRectF(0, 0, width, height), height / 2, height / 2)
    base = QColor(config["base"])
    painter.fillPath(pill, base)

    painter.save()
    painter.setClipPath(pill)
    rng = random.Random(sum(ord(char) for char in key) + 17)
    for _ in range(11):
        cx = rng.uniform(-0.1, 1.1) * width
        cy = rng.uniform(-0.1, 1.1) * height
        side = rng.uniform(0.42, 0.95) * height
        points = triangle(cx, cy, side, bool(rng.getrandbits(1)))
        path = QPainterPath()
        path.moveTo(QPointF(*points[0]))
        path.lineTo(QPointF(*points[1]))
        path.lineTo(QPointF(*points[2]))
        path.closeSubpath()
        fill = QColor(base)
        fill = fill.lighter(112) if rng.getrandbits(1) else fill.darker(112)
        fill.setAlpha(150)
        painter.fillPath(path, fill)
    painter.restore()

    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(int(height * 0.72))
    painter.setFont(font)
    glyphs = QPainterPath()
    glyphs.addText(0, 0, font, config["label"])
    bounds = glyphs.boundingRect()
    glyphs.translate(
        (width - bounds.width()) / 2 - bounds.x(),
        (height - bounds.height()) / 2 - bounds.y() + height * 0.015,
    )
    shadow = QPainterPath(glyphs)
    shadow.translate(0, height * 0.035)
    painter.fillPath(shadow, QColor(0, 0, 0, 70))
    letters = config["letters"]
    if isinstance(letters, tuple):
        gradient = QLinearGradient(0, max(0, bounds.top()), 0, min(height, bounds.bottom()))
        gradient.setColorAt(0, QColor(letters[0]))
        gradient.setColorAt(1, QColor(letters[1]))
        painter.fillPath(glyphs, gradient)
    else:
        painter.fillPath(glyphs, QColor(letters))
    painter.end()
    return image


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for key, config in RANKS.items():
        if not draw_badge(key, config).save(str(OUTPUT / f"lazer-{key}.png")):
            raise OSError(f"Could not save lazer-{key}.png")


if __name__ == "__main__":
    app = QGuiApplication([])
    for candidate in (
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeuib.ttf",
    ):
        if candidate.exists():
            QFontDatabase.addApplicationFont(str(candidate))
    main()
