"""Tests for the overlay windows (PLAN.md section 8.3).

The overlays are top-level widgets that float above the mpv window: they must
never take focus, never stay on top of other apps, and must be translucent.
The message panel carries the error screen's "Copy details" button.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QEnterEvent
from pytestqt.qtbot import QtBot

from windowsbluray.ui.overlay import MessageOverlay, OverlayWindow, Toast, no_focus


def make_overlay(qtbot: QtBot) -> OverlayWindow:
    overlay = OverlayWindow()
    qtbot.addWidget(overlay)
    return overlay


def enter(overlay: OverlayWindow) -> None:
    """Deliver a real enter event to the overlay."""
    overlay.enterEvent(QEnterEvent(QPoint(1, 1), QPoint(1, 1), QPoint(1, 1)))


def leave(overlay: OverlayWindow) -> None:
    overlay.leaveEvent(QEnterEvent(QPoint(1, 1), QPoint(1, 1), QPoint(1, 1)))


# --- the window itself -------------------------------------------------------


def test_flags_match_the_plan(qtbot: QtBot) -> None:
    overlay = make_overlay(qtbot)
    flags = overlay.windowFlags()
    assert flags & Qt.WindowType.Tool
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    # WindowStaysOnTopHint would cover other apps (section 8.3).
    assert not flags & Qt.WindowType.WindowStaysOnTopHint


def test_translucent_and_never_activate(qtbot: QtBot) -> None:
    overlay = make_overlay(qtbot)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_place_moves_the_overlay(qtbot: QtBot) -> None:
    overlay = make_overlay(qtbot)
    overlay.place(QRect(120, 60, 320, 96))
    assert overlay.x() == 120
    assert overlay.y() == 60
    assert overlay.width() == 320
    assert overlay.height() == 96


def test_pointer_inside_tracks_enter_and_leave(qtbot: QtBot) -> None:
    overlay = make_overlay(qtbot)
    states: list[bool] = []
    overlay.pointer_changed.connect(states.append)
    assert overlay.pointer_inside is False
    enter(overlay)
    assert overlay.pointer_inside is True
    leave(overlay)
    assert overlay.pointer_inside is False
    assert states == [True, False]


def test_no_focus_helper(qtbot: QtBot) -> None:
    from PySide6.QtWidgets import QPushButton

    button = no_focus(QPushButton("x"))
    assert button.focusPolicy() == Qt.FocusPolicy.NoFocus


# --- the message panel -------------------------------------------------------


def make_message(qtbot: QtBot) -> MessageOverlay:
    overlay = MessageOverlay()
    qtbot.addWidget(overlay)
    return overlay


def test_message_sets_title_and_detail(qtbot: QtBot) -> None:
    overlay = make_message(qtbot)
    overlay.set_message("Could not open the disc", "Check that the disc is inserted.")
    assert overlay.title == "Could not open the disc"
    assert overlay.detail == "Check that the disc is inserted."
    assert overlay.has_copy_button() is False  # only errors get the button
    # UPDATE2 B1: set_message gained button_text, defaulting to "Close".
    assert overlay._close_button.text() == "Close"


def test_error_message_has_a_copy_button(qtbot: QtBot) -> None:
    overlay = make_message(qtbot)
    overlay.set_message(
        "This disc is encrypted",
        "Playing it needs an AACS library.",
        copy_text="This disc is encrypted. Playing it needs an AACS library.",
    )
    assert overlay.has_copy_button() is True


def test_copy_details_puts_the_text_on_the_clipboard(qtbot: QtBot) -> None:
    from PySide6.QtWidgets import QApplication

    overlay = make_message(qtbot)
    overlay.set_message("Playback failed", "details", copy_text="the raw message")
    overlay._copy_button.click()
    assert QApplication.clipboard().text() == "the raw message"


def test_close_emits_closed(qtbot: QtBot) -> None:
    overlay = make_message(qtbot)
    with qtbot.waitSignal(overlay.closed, timeout=1000):
        overlay._close_button.click()


def test_empty_detail_is_hidden(qtbot: QtBot) -> None:
    overlay = make_message(qtbot)
    overlay.set_message("Buffering...", "")
    assert overlay._detail.isVisibleTo(overlay) is False


# --- the toast (UPDATE2 A4) ---------------------------------------------------


def make_toast(qtbot: QtBot) -> Toast:
    toast = Toast()
    qtbot.addWidget(toast)
    return toast


def test_toast_shows_its_text(qtbot: QtBot) -> None:
    toast = make_toast(qtbot)
    assert toast.text == ""
    assert not toast.isVisible()
    toast.show_message("Audio: English · Dolby TrueHD · 7.1")
    assert toast.isVisible()
    assert toast.text == "Audio: English · Dolby TrueHD · 7.1"


def test_toast_takes_no_focus_and_lets_clicks_pass(qtbot: QtBot) -> None:
    """A4: the toast never takes focus, and mouse clicks go through it to
    the video underneath."""
    toast = make_toast(qtbot)
    flags = toast.windowFlags()
    assert flags & Qt.WindowType.Tool
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert toast.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    # The attribute only works inside one window. A toast is its own window,
    # so Windows needs the flag to hand the click to the video window.
    assert flags & Qt.WindowType.WindowTransparentForInput


def test_toast_hides_after_its_duration(qtbot: QtBot) -> None:
    toast = make_toast(qtbot)
    toast.show_message("Subtitles: Off", duration_ms=60)
    assert toast.isVisible()
    qtbot.waitUntil(lambda: not toast.isVisible(), timeout=3000)


def test_toast_default_duration_is_two_seconds() -> None:
    """A4: the toast shows for two seconds; the show/hide mechanism is
    tested with a short duration, so the spec value is pinned here."""
    from windowsbluray.ui.overlay import TOAST_MS

    assert TOAST_MS == 2000


def test_toast_restarting_resets_the_timer(qtbot: QtBot) -> None:
    toast = make_toast(qtbot)
    toast.show_message("Subtitles: Off", duration_ms=60)
    qtbot.wait(30)
    toast.show_message("Audio: German", duration_ms=60)  # restarts the timer
    qtbot.wait(30)
    assert toast.isVisible()  # still up: the second message restarted it
    assert toast.text == "Audio: German"
    qtbot.waitUntil(lambda: not toast.isVisible(), timeout=3000)
