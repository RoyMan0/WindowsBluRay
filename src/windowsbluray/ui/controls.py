"""The playback controls: top bar, seek bar and bottom bar (PLAN.md section 8.5).

The top bar carries Back and the disc name. The bottom bar has two rows: the
seek bar with chapter ticks, hover tooltip, elapsed and total time, and the
transport buttons with volume on the left and the popup buttons on the right.
Every control uses ``NoFocus`` so keys always reach the main window.
"""

from __future__ import annotations

import time
from bisect import bisect_right

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSlider,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from windowsbluray import timefmt
from windowsbluray.ui import icons, theme
from windowsbluray.ui.overlay import OverlayWindow, no_focus

SEEK_THROTTLE = 0.15  # at most one seek per 150 ms while dragging
TOP_BAR_HEIGHT = 56
BOTTOM_BAR_HEIGHT = 96
VOLUME_PASSTOOLTIP = "Volume is controlled by your receiver while passthrough is on."


class SeekBar(QWidget):
    """A seek bar with chapter ticks (section 8.5, bottom bar row 1).

    Clicking jumps straight there. While dragging, at most one seek is sent
    per 150 ms and the final one is always sent. Hovering shows a tooltip
    with the time and the chapter under the pointer.
    """

    seek_requested = Signal(float)

    MARGIN = 8.0  # the track starts and ends this far inside the widget

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "seekbar")
        no_focus(self)
        self.setMinimumHeight(28)
        self.setMouseTracking(True)
        self._position = 0.0
        self._duration = 0.0
        self._chapters: list[float] = []
        self._dragging = False
        self._last_seek = 0.0
        self._last_sent = 0.0

    # --- state -------------------------------------------------------------

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration))
        self.update()

    def set_position(self, position: float) -> None:
        if self._dragging:
            return  # the drag position wins until the mouse is released
        self._position = max(0.0, float(position))
        self.update()

    def set_chapters(self, times: list[float]) -> None:
        self._chapters = sorted(float(t) for t in times)
        self.update()

    @property
    def position(self) -> float:
        return self._position

    @property
    def duration(self) -> float:
        return self._duration

    def chapter_at(self, seconds: float) -> int:
        """The 1-based chapter number containing ``seconds``, 0 without chapters."""
        if not self._chapters:
            return 0
        return max(1, bisect_right(self._chapters, seconds))

    # --- geometry ----------------------------------------------------------

    def _usable_width(self) -> float:
        return max(1.0, float(self.width()) - 2 * self.MARGIN)

    def _time_at(self, x: float) -> float:
        if self._duration <= 0:
            return 0.0
        fraction = (x - self.MARGIN) / self._usable_width()
        return max(0.0, min(1.0, fraction)) * self._duration

    def _x_at(self, seconds: float) -> float:
        if self._duration <= 0:
            return self.MARGIN
        fraction = max(0.0, min(1.0, seconds / self._duration))
        return self.MARGIN + fraction * self._usable_width()

    # --- mouse -------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._duration > 0:
            self._dragging = True
            self._position = self._time_at(event.position().x())
            self.update()
            self._send_seek(force=True)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        x = event.position().x()
        if self._dragging:
            self._position = self._time_at(x)
            self.update()
            self._send_seek(force=False)
        else:
            QToolTip.showText(event.globalPosition().toPoint(), self._hover_text(x), self)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            if self._position != self._last_sent:
                self._send_seek(force=True)  # the final seek is always sent
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)

    def _send_seek(self, force: bool) -> None:
        now = time.monotonic()
        if force or now - self._last_seek >= SEEK_THROTTLE:
            self._last_seek = now
            self._last_sent = self._position
            self.seek_requested.emit(self._position)

    def _hover_text(self, x: float) -> str:
        seconds = self._time_at(x)
        text = timefmt.format_time(seconds)
        chapter = self.chapter_at(seconds)
        if chapter:
            text += f" · Chapter {chapter}"
        return text

    # --- painting ----------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.height() / 2
        # The track.
        painter.setBrush(QColor(theme.LINE))
        painter.drawRoundedRect(QRectF(self.MARGIN, middle - 2, self._usable_width(), 4), 2, 2)
        # The progress.
        progress = self._x_at(self._position) - self.MARGIN
        if progress > 0:
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(QRectF(self.MARGIN, middle - 2, progress, 4), 2, 2)
        # Chapter ticks, drawn over the progress so they stay visible.
        painter.setBrush(QColor(theme.TEXT_DIM))
        for chapter in self._chapters:
            if chapter <= 0 or self._duration <= 0:
                continue
            x = self._x_at(chapter)
            painter.drawRect(QRectF(x - 0.5, middle - 6, 1, 12))
        # The playhead handle.
        painter.setBrush(QColor(theme.TEXT))
        painter.drawEllipse(QRectF(self._x_at(self._position) - 5, middle - 5, 10, 10))
        painter.end()


class TimeLabel(QLabel):
    """A time that keeps a steady width, but grows when the font needs more."""

    WIDTH = 64

    def __init__(self) -> None:
        super().__init__("0:00")
        self.setProperty("role", "secondary")
        self.setFixedWidth(self.WIDTH)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.ensurePolished()  # the stylesheet decides the font size
        self.setFixedWidth(max(self.WIDTH, self.fontMetrics().horizontalAdvance(text)))


class TopBar(OverlayWindow):
    """Back button and disc name at the top of the video (section 8.5)."""

    back_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.SPACING, theme.SPACING, theme.SPACING * 2, theme.SPACING)
        layout.setSpacing(theme.SPACING)
        self._back_button = QToolButton()
        self._back_button.setIcon(icons.icon("back", 24, theme.TEXT))
        self._back_button.setIconSize(QSize(24, 24))  # FIXES E5
        self._back_button.setAccessibleName("Back")
        self._back_button.setToolTip("Back")
        no_focus(self._back_button)
        self._back_button.clicked.connect(self.back_requested.emit)
        layout.addWidget(self._back_button)
        self._disc_name = QLabel()
        self._disc_name.setProperty("role", "secondary")
        layout.addWidget(self._disc_name)
        layout.addStretch(1)
        self.setFixedHeight(TOP_BAR_HEIGHT)

    def set_disc_name(self, name: str) -> None:
        self._disc_name.setText(name)


class BottomBar(OverlayWindow):
    """Seek bar, time labels and the two rows of controls (section 8.5)."""

    back_10_requested = Signal()
    forward_10_requested = Signal()
    play_pause_requested = Signal()
    prev_chapter_requested = Signal()
    next_chapter_requested = Signal()
    volume_selected = Signal(int)
    mute_requested = Signal()
    audio_requested = Signal()
    subtitles_requested = Signal()
    chapters_requested = Signal()
    more_requested = Signal()
    fullscreen_requested = Signal()
    seek_requested = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._volume_blocked = False
        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING * 2, theme.SPACING, theme.SPACING * 2, theme.SPACING)
        root.setSpacing(theme.SPACING)

        # Row 1: elapsed time, the seek bar, the total time.
        row1 = QHBoxLayout()
        row1.setSpacing(theme.SPACING)
        self._elapsed = TimeLabel()
        self._total = TimeLabel()
        self._total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.seek = SeekBar()
        self.seek.seek_requested.connect(self.seek_requested.emit)
        row1.addWidget(self._elapsed)
        row1.addWidget(self.seek, 1)
        row1.addWidget(self._total)
        root.addLayout(row1)

        # Row 2: transport and volume on the left, popups on the right.
        row2 = QHBoxLayout()
        row2.setSpacing(theme.SPACING // 2)
        self.prev_button = self._icon_button(
            "prev", "Previous chapter", self.prev_chapter_requested
        )
        self.back10_button = self._icon_button(
            "rewind10", "Back 10 seconds", self.back_10_requested
        )
        self.play_button = self._icon_button("play", "Play", self.play_pause_requested)
        self.forward10_button = self._icon_button(
            "forward10", "Forward 10 seconds", self.forward_10_requested
        )
        self.next_button = self._icon_button("next", "Next chapter", self.next_chapter_requested)
        self.mute_button = self._icon_button("volume", "Mute", self.mute_requested)
        for button in (
            self.prev_button,
            self.back10_button,
            self.play_button,
            self.forward10_button,
            self.next_button,
            self.mute_button,
        ):
            row2.addWidget(button)
        self._volume_slider = QSlider(Qt.Orientation.Horizontal)
        self._volume_slider.setRange(0, 100)
        self._volume_slider.setValue(100)
        self._volume_slider.setFixedWidth(100)
        no_focus(self._volume_slider)
        self._volume_slider.valueChanged.connect(self._on_volume_slider)
        row2.addWidget(self._volume_slider)
        row2.addStretch(1)
        self.audio_button = self._icon_button("audio", "Audio", self.audio_requested)
        self.subtitle_button = self._icon_button("subtitles", "Subtitles", self.subtitles_requested)
        self.chapters_button = self._icon_button("chapters", "Chapters", self.chapters_requested)
        self.more_button = self._icon_button("more", "More", self.more_requested)
        self.fullscreen_button = self._icon_button(
            "fullscreen", "Fullscreen", self.fullscreen_requested
        )
        for button in (
            self.audio_button,
            self.subtitle_button,
            self.chapters_button,
            self.more_button,
            self.fullscreen_button,
        ):
            row2.addWidget(button)
        root.addLayout(row2)
        self.setFixedHeight(BOTTOM_BAR_HEIGHT)

    def _icon_button(self, icon_name: str, label: str, clicked: Signal) -> QToolButton:
        button = QToolButton()
        button.setIcon(icons.icon(icon_name, 24, theme.TEXT))
        # FIXES E5: without this the icon draws at the 16 px default.
        button.setIconSize(QSize(24, 24))
        button.setAccessibleName(label)
        button.setToolTip(label)
        no_focus(button)
        button.clicked.connect(clicked)
        return button

    def _on_volume_slider(self, value: int) -> None:
        if not self._volume_blocked:
            self.volume_selected.emit(value)

    # --- state -------------------------------------------------------------

    def set_position(self, position: float) -> None:
        self.seek.set_position(position)
        self._elapsed.setText(timefmt.format_time(position))

    def set_duration(self, duration: float) -> None:
        self.seek.set_duration(duration)
        self._total.setText(timefmt.format_time(duration))

    def set_chapters(self, times: list[float]) -> None:
        self.seek.set_chapters(times)

    def set_paused(self, paused: bool) -> None:
        name, label = ("play", "Play") if paused else ("pause", "Pause")
        self.play_button.setIcon(icons.icon(name, 24, theme.TEXT))
        self.play_button.setAccessibleName(label)
        self.play_button.setToolTip(label)

    def set_muted(self, muted: bool) -> None:
        name = "volume-off" if muted else "volume"
        self.mute_button.setIcon(icons.icon(name, 24, theme.TEXT))

    def set_volume(self, volume: int) -> None:
        self._volume_blocked = True
        self._volume_slider.setValue(max(0, min(100, int(volume))))
        self._volume_blocked = False

    def set_passthrough(self, enabled: bool) -> None:
        """Volume has no effect while passthrough is on (section 6.4)."""
        self._volume_slider.setEnabled(not enabled)
        self._volume_slider.setToolTip(VOLUME_PASSTOOLTIP if enabled else "")
