"""Top-level overlay windows that float above the video (PLAN.md section 8.3).

Qt widgets cannot be drawn transparently over the mpv window, so the controls
bar, the top bar, the stats panel and the messages are each an
:class:`OverlayWindow`: a top-level widget owned by the main window, with the
flags ``Tool | FramelessWindowHint | WindowDoesNotAcceptFocus``, plus
``WA_TranslucentBackground`` and ``WA_ShowWithoutActivating``.
``WindowStaysOnTopHint`` is deliberately not used: it would cover other apps.
An owned tool window still stays above its owner, so the overlays float over
the video without covering anything else.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QEnterEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from windowsbluray.ui import theme


def no_focus(widget: QWidget) -> QWidget:
    """Make a control ignore focus.

    All overlay controls use ``NoFocus``, so keys always reach the main window
    and ``keymap.resolve`` stays the single place that decides what a key means
    (PLAN.md section 8.6).
    """
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return widget


class OverlayWindow(QWidget):
    """A top-level overlay window that never takes focus (section 8.3).

    ``pointer_changed`` reports whether the mouse pointer is inside the window.
    The video page keeps its controls visible while the pointer is over them.
    """

    pointer_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setProperty("role", "overlay")
        self._pointer_inside = False

    @property
    def pointer_inside(self) -> bool:
        """True while the mouse pointer is over this window."""
        return self._pointer_inside

    def place(self, rect: QRect) -> None:
        """Move and resize the overlay to a global-geometry rectangle."""
        self.setGeometry(rect)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the panel background from the theme tokens.

        Section 8.3 requires the translucent background attribute, but a
        translucent window's stylesheet background is not painted on every
        platform — the offscreen platform skips it, which would leave the
        controls floating over the video with no panel. So the panel is drawn
        here from the very tokens the stylesheet uses: the plain SURFACE
        rectangle of ``role="overlay"``, or the bordered ``role="panel"``
        one. On platforms that do paint the stylesheet background the result
        is the same colour twice.
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = float(self.width())
        height = float(self.height())
        if self.property("role") == "panel":
            painter.setPen(QPen(QColor(theme.LINE), 1))
            painter.setBrush(QColor(theme.SURFACE))
            painter.drawRoundedRect(
                QRectF(0.5, 0.5, width - 1, height - 1), theme.RADIUS, theme.RADIUS
            )
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.SURFACE))
            painter.drawRoundedRect(QRectF(0, 0, width, height), theme.RADIUS, theme.RADIUS)
        painter.end()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._pointer_inside = True
        self.pointer_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._pointer_inside = False
        self.pointer_changed.emit(False)
        super().leaveEvent(event)


class MessageOverlay(OverlayWindow):
    """A centred message panel for errors, notices and buffering.

    Errors carry a "Copy details" button, as section 6.6 requires; notices and
    the buffering message only need to be read, so they have just a Close
    button (or no button at all while buffering).
    """

    closed = Signal()

    WIDTH = 480

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            theme.SPACING * 3, theme.SPACING * 3, theme.SPACING * 3, theme.SPACING * 2
        )
        layout.setSpacing(theme.SPACING)
        self._title = QLabel()
        self._title.setProperty("role", "section")
        self._title.setWordWrap(True)
        layout.addWidget(self._title)
        self._detail = QLabel()
        self._detail.setProperty("role", "secondary")
        self._detail.setWordWrap(True)
        layout.addWidget(self._detail)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._copy_button = QPushButton("Copy details")
        no_focus(self._copy_button)
        self._copy_button.clicked.connect(self._copy_details)
        buttons.addWidget(self._copy_button)
        self._close_button = QPushButton("Close")
        no_focus(self._close_button)
        self._close_button.clicked.connect(self.closed.emit)
        buttons.addWidget(self._close_button)
        layout.addLayout(buttons)
        self._copy_text = ""
        self._copy_enabled = False

    def set_message(
        self,
        title: str,
        detail: str,
        copy_text: str | None = None,
        button_text: str = "Close",
    ) -> None:
        """Show ``title`` and ``detail``; ``copy_text`` adds the copy button.
        ``button_text`` renames the close button — the opening message uses
        "Back" and returns to the home page (UPDATE2 B1)."""
        self._title.setText(title)
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))
        self._copy_text = copy_text or ""
        self._copy_enabled = copy_text is not None
        self._copy_button.setVisible(self._copy_enabled)
        self._close_button.setText(button_text)
        self.adjustSize()

    @property
    def title(self) -> str:
        return self._title.text()

    @property
    def detail(self) -> str:
        return self._detail.text()

    def has_copy_button(self) -> bool:
        """True when the message was set with copyable details (an error)."""
        return self._copy_enabled

    def _copy_details(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._copy_text)


TOAST_MS = 2000  # the toast shows for two seconds (UPDATE2 A4)


class Toast(OverlayWindow):
    """A short confirmation at the top centre of the video (UPDATE2 A4).

    Pressing A or S used to switch the track without any message, so a track
    could change by accident. The toast shows what a key or a popup just
    changed — an audio track, a subtitle track — for two seconds. It takes
    no focus like every overlay, and mouse clicks pass straight through it to
    the video underneath, so a click still toggles pause while it is up.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # The attribute only covers widgets of one window; the toast is a
        # window of its own, so Windows itself must let the clicks through.
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            theme.SPACING * 2, theme.SPACING, theme.SPACING * 2, theme.SPACING
        )
        self._label = QLabel()
        layout.addWidget(self._label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(TOAST_MS)
        self._timer.timeout.connect(self.hide)

    @property
    def text(self) -> str:
        """The toast's message; a deliberate test-surface accessor."""
        return self._label.text()

    def show_message(self, text: str, duration_ms: int = TOAST_MS) -> None:
        """Show ``text`` for ``duration_ms`` and then hide again. The video
        page places the toast; this only shows and sizes it."""
        self._label.setText(text)
        self.adjustSize()
        self.show()
        self._timer.setInterval(duration_ms)
        self._timer.start()
