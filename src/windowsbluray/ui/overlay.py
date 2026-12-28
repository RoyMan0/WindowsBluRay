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

from PySide6.QtCore import QRect, Qt, Signal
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

    def enterEvent(self, event) -> None:
        self._pointer_inside = True
        self.pointer_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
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

    def set_message(self, title: str, detail: str, copy_text: str | None = None) -> None:
        """Show ``title`` and ``detail``; ``copy_text`` adds the copy button."""
        self._title.setText(title)
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))
        self._copy_text = copy_text or ""
        self._copy_enabled = copy_text is not None
        self._copy_button.setVisible(self._copy_enabled)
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
