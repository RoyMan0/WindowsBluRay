"""The native window mpv renders into (PLAN.md section 8.3).

``VideoSurface`` is created once, on first playback, using its ``winId()``,
and is never reparented afterwards, because that changes the window handle.
Mouse events go to this Qt widget, because mpv disables input on its embedded
window: outside a disc menu a single click toggles playback — delayed by the
double-click interval so a double-click does not also pause — and a
double-click goes fullscreen, while a menu being active forwards clicks and
throttled moves (UPDATE3 C3) to the disc menu instead.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QApplication, QWidget

from windowsbluray.ui.overlay import no_focus


class VideoSurface(QWidget):
    """The black native window mpv renders into (section 8.3).

    ``WA_NativeWindow`` and ``WA_DontCreateNativeAncestors`` give the surface
    its own window handle. Mouse events go to this Qt widget, because mpv
    disables input on its embedded window, so the surface forwards them to the
    disc menu while one is active.
    """

    clicked = Signal()  # a single click, delayed so a double-click does not pause
    double_clicked = Signal()
    pointer_moved = Signal(QPoint)  # widget pixels, on every move whose position changed
    pointer_clicked = Signal(QPoint)  # widget pixels, only while a menu is active

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        no_focus(self)
        # Moves must arrive even without a button held down, or the hidden
        # controls could never come back (section 8.3).
        self.setMouseTracking(True)
        self._menu_mode = False
        self._last_move: QPoint | None = None
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(
            QApplication.doubleClickInterval() if QApplication.instance() else 400
        )
        self._click_timer.timeout.connect(self.clicked.emit)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)

    def set_menu_mode(self, active: bool) -> None:
        """While a disc menu is active, clicks and moves are forwarded instead."""
        self._menu_mode = active
        if not active:
            self._click_timer.stop()

    @property
    def menu_mode(self) -> bool:
        return self._menu_mode

    def set_cursor_hidden(self, hidden: bool) -> None:
        self.setCursor(Qt.CursorShape.BlankCursor if hidden else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Only a genuine single press arms the click timer. A double-click
        # arrives as a MouseButtonDblClick press, which must not restart it.
        if (
            event.button() == Qt.MouseButton.LeftButton
            and event.type() == QEvent.Type.MouseButtonPress
        ):
            if self._menu_mode:
                self.pointer_clicked.emit(event.position().toPoint())
            else:
                self._click_timer.start()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._menu_mode:
            self._click_timer.stop()
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        # Every move shows the controls; the video page forwards the position
        # to the disc menu only while one is active. A move whose position has
        # not changed is ignored, because showing a window can create false
        # moves.
        pos = event.position().toPoint()
        if pos != self._last_move:
            self._last_move = pos
            self.pointer_moved.emit(pos)
        super().mouseMoveEvent(event)
