"""Instant, cursor-following tooltips for the native desktop UI.

Qt's native tooltip waits for the platform wake-up delay and anchors itself to
the widget/cursor.  This small manager replaces that behavior for hover text:
tooltips appear immediately, sit above-right of the pointer, and follow it
while the pointer stays over the owner widget.
"""

from __future__ import annotations

import re
from typing import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from shiboken6 import isValid

from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHeaderView,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from desktop import theme

Resolver = Callable[[], str]


class _TooltipFrame(QFrame):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("hoverTip")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.label = QLabel(self)
        self.label.setObjectName("hoverTipLabel")
        self.label.setTextFormat(Qt.TextFormat.AutoText)
        # Tooltip text is deliberately single-line/wrapped only by explicit
        # newlines supplied by the caller (mods/tag tooltips).
        self.label.setWordWrap(False)
        self._apply_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)

    def _apply_theme(self) -> None:
        self.label.setStyleSheet(
            f"background: transparent; border: none; color: {theme.TEXT};"
            " font-size: 12px; padding: 6px 11px;"
        )
        self.setStyleSheet(
            f"QFrame#hoverTip {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            " border-radius: 6px; }"
        )

    def set_text(self, text: str) -> None:
        self._apply_theme()
        self.label.setText(text)
        # Size to the exact unwrapped content.  Every tooltip therefore gets
        # its own box while the label padding (the gap to the border) stays the
        # same.
        hint = self.label.sizeHint()
        self.label.setFixedSize(hint)
        layout = self.layout()
        if layout is not None:
            layout.activate()
        self.adjustSize()


class TooltipManager(QObject):
    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._tip = _TooltipFrame()
        self._owner: QWidget | None = None
        self._resolver: Resolver | None = None
        self._manual = False
        self._text = ""
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        app.installEventFilter(self)

    # --------------------------------------------------------------- public API
    def show_text(
        self,
        text: str,
        *,
        owner: QWidget | None = None,
        manual: bool = False,
        resolver: Resolver | None = None,
    ) -> None:
        text = str(text or "")
        if not text:
            self.hide()
            return
        if owner is not None and not isValid(owner):
            self.hide()
            return
        if (
            self._tip.isVisible()
            and text == self._text
            and owner is self._owner
            and manual == self._manual
        ):
            self._place()
            return
        self._text = text
        self._owner = owner
        self._manual = manual
        self._resolver = resolver
        self._tip.set_text(text)
        self._place()
        self._tip.show()
        self._tip.raise_()
        self._timer.start()

    def hide(self) -> None:
        self._timer.stop()
        if self._tip.isVisible():
            self._tip.hide()
        self._owner = None
        self._resolver = None
        self._manual = False
        self._text = ""

    # --------------------------------------------------------------- placement
    def _place(self) -> None:
        cursor = QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area: QRect = screen.availableGeometry()
        width = self._tip.width()
        height = self._tip.height()
        x = cursor.x() + 14
        y = cursor.y() - height - 12
        if x + width > area.right() + 1:
            x = cursor.x() - width - 14
        if y < area.top():
            y = cursor.y() + 18
        x = max(area.left() + 4, min(x, area.right() - width - 4))
        y = max(area.top() + 4, min(y, area.bottom() - height - 4))
        self._tip.move(QPoint(x, y))

    def _safe_resolve(self, widget: QWidget) -> str:
        if not isValid(widget):
            return ""
        try:
            return self._resolve(widget)
        except RuntimeError:
            return ""

    def _tick(self) -> None:
        if not self._tip.isVisible():
            self._timer.stop()
            return
        if self._owner is not None:
            if not isValid(self._owner) or not self._owner.isVisible():
                self.hide()
                return
            pos = self._owner.mapFromGlobal(QCursor.pos())
            if not self._owner.rect().contains(pos):
                self.hide()
                return
        if self._resolver is not None:
            try:
                text = self._resolver()
            except Exception:  # noqa: BLE001 - hover must never break the UI
                text = ""
            if not text:
                self.hide()
                return
            if text != self._text:
                self._text = text
                self._tip.set_text(text)
        self._place()

    # ----------------------------------------------------------- text resolution
    @staticmethod
    def _plain(value) -> str:
        text = re.sub(r"<[^>]+>", "", str(value or ""))
        text = text.replace("&nbsp;", " ")
        return " ".join(text.split())

    @classmethod
    def _same_text(cls, tip, shown) -> bool:
        a, b = cls._plain(tip), cls._plain(shown)
        return bool(a) and bool(b) and a == b

    @staticmethod
    def _widget_text(widget: QWidget) -> str:
        fn = getattr(widget, "text", None)
        if not callable(fn):
            return ""
        try:
            value = fn()
        except Exception:  # noqa: BLE001
            return ""
        return value if isinstance(value, str) else ""

    @classmethod
    def _item_text(cls, index, value) -> str:
        if not value:
            return ""
        shown = index.data(Qt.ItemDataRole.DisplayRole)
        if shown and cls._same_text(value, shown):
            return ""
        return str(value)

    @classmethod
    def _widget_tooltip(cls, widget: QWidget, value) -> str:
        if not value:
            return ""
        if cls._same_text(value, cls._widget_text(widget)):
            return ""
        return str(value)

    @staticmethod
    def _view_for(widget: QWidget) -> QAbstractItemView | None:
        if isinstance(widget, QAbstractItemView):
            return widget
        parent = widget.parentWidget()
        if isinstance(parent, QAbstractItemView) and widget is parent.viewport():
            return parent
        return None

    def _resolve(self, widget: QWidget) -> str:
        if widget is self._tip or widget is self._tip.label:
            return ""
        # A widget can expose a per-position provider (e.g. hovering a mod
        # icon inside a table cell or a poster row).
        provider = getattr(widget, "tooltip_at", None)
        if callable(provider):
            try:
                value = provider(QCursor.pos())
            except Exception:  # noqa: BLE001
                value = ""
            if value:
                value = self._widget_tooltip(widget, value)
                if value:
                    return value

        view = self._view_for(widget)
        if view is not None:
            pos = view.viewport().mapFromGlobal(QCursor.pos())
            index = view.indexAt(pos)
            provider = getattr(view, "tooltip_at", None)
            if callable(provider):
                try:
                    value = provider(QCursor.pos())
                except Exception:  # noqa: BLE001
                    value = ""
                if value and index.isValid():
                    value = self._item_text(index, value)
                if value:
                    return str(value)
            if index.isValid():
                delegate = view.itemDelegateForColumn(index.column())
                provider = getattr(delegate, "tooltip_at", None)
                if callable(provider):
                    try:
                        value = provider(index, QCursor.pos(), view)
                    except Exception:  # noqa: BLE001
                        value = ""
                    value = self._item_text(index, value)
                    if value:
                        return value
                value = index.data(Qt.ItemDataRole.ToolTipRole)
                value = self._item_text(index, value)
                if value:
                    return value

        # A cell widget inside an item view can still describe the row it
        # occupies when it has no tooltip of its own.
        ancestor = widget.parentWidget()
        while ancestor is not None and not isinstance(ancestor, QAbstractItemView):
            ancestor = ancestor.parentWidget()
        if isinstance(ancestor, QAbstractItemView):
            pos = ancestor.viewport().mapFromGlobal(QCursor.pos())
            index = ancestor.indexAt(pos)
            provider = getattr(ancestor, "tooltip_at", None)
            if callable(provider):
                try:
                    value = provider(QCursor.pos())
                except Exception:  # noqa: BLE001
                    value = ""
                if value and index.isValid():
                    value = self._item_text(index, value)
                if value:
                    return str(value)
            if index.isValid():
                value = index.data(Qt.ItemDataRole.ToolTipRole)
                value = self._item_text(index, value)
                if value:
                    return value

        tip = widget.toolTip()
        return self._widget_tooltip(widget, tip)

    # --------------------------------------------------------------- event filter
    def _prepare_tracking(self, widget: QWidget) -> None:
        if callable(getattr(widget, "tooltip_at", None)):
            widget.setMouseTracking(True)
        if isinstance(widget, (QAbstractItemView, QHeaderView)):
            widget.setMouseTracking(True)
        parent = widget.parentWidget()
        if isinstance(parent, QAbstractItemView) and widget is parent.viewport():
            widget.setMouseTracking(True)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if not isinstance(watched, QWidget):
            return False
        if not isValid(watched):
            return False
        if watched is self._tip or watched is self._tip.label:
            return False
        kind = event.type()
        if kind == QEvent.Type.ToolTip:
            if self._manual and self._owner is watched:
                return True
            text = self._safe_resolve(watched)
            if text:
                self.show_text(
                    text,
                    owner=watched,
                    manual=False,
                    resolver=lambda target=watched: self._safe_resolve(target),
                )
            # Never let the native delayed tooltip appear on top of ours.
            return True

        if kind == QEvent.Type.Enter:
            self._prepare_tracking(watched)
            if self._manual and self._owner is watched:
                return False
            text = self._safe_resolve(watched)
            if text:
                self.show_text(
                    text,
                    owner=watched,
                    manual=False,
                    resolver=lambda target=watched: self._safe_resolve(target),
                )
            return False

        if kind == QEvent.Type.MouseMove:
            if self._manual and self._owner is watched:
                return False
            text = self._safe_resolve(watched)
            if text:
                self.show_text(
                    text,
                    owner=watched,
                    manual=False,
                    resolver=lambda target=watched: self._safe_resolve(target),
                )
            elif self._owner is watched and not self._manual:
                self.hide()
            return False

        if kind == QEvent.Type.Leave:
            if self._owner is watched:
                self.hide()
            return False

        if kind in (QEvent.Type.Hide, QEvent.Type.Close) and self._owner is watched:
            self.hide()
        return False


_manager: TooltipManager | None = None


def install_tooltips(app: QApplication | None = None) -> TooltipManager | None:
    global _manager
    app = app or QApplication.instance()
    if app is None:
        return None
    if _manager is not None and _manager._app is app:
        return _manager
    _manager = TooltipManager(app)
    return _manager


def show_tip(
    text: str,
    *,
    owner: QWidget | None = None,
    resolver: Resolver | None = None,
) -> None:
    """Show/replace a custom hover tooltip (used by paint-based widgets)."""
    global _manager
    if _manager is None:
        install_tooltips()
    if _manager is not None:
        _manager.show_text(str(text or ""), owner=owner, manual=True, resolver=resolver)


def hide_tip() -> None:
    if _manager is not None:
        _manager.hide()
