"""Tests for the playback controls (PLAN.md section 8.5).

The seek bar is checked for the click, drag-throttle and tooltip rules; the
top and bottom bars for their intent signals, state rendering and the rule
that every overlay control uses NoFocus.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import QApplication, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from windowsbluray.ui import theme
from windowsbluray.ui.controls import (
    BOTTOM_BAR_HEIGHT,
    TOP_BAR_HEIGHT,
    BottomBar,
    SeekBar,
    TopBar,
)


@pytest.fixture
def themed(qapp: QApplication) -> Iterator[None]:
    """The real application stylesheet, restored afterwards. The bars only
    reach their real sizes under it (FIXES E5)."""
    qapp.setStyleSheet(theme.stylesheet())
    yield
    qapp.setStyleSheet("")


def make_seek(qtbot: QtBot) -> SeekBar:
    seek = SeekBar()
    qtbot.addWidget(seek)
    seek.resize(208, 28)  # 8 px margins leave a 192 px usable track
    return seek


def make_top_bar(qtbot: QtBot) -> TopBar:
    bar = TopBar()
    qtbot.addWidget(bar)
    return bar


def make_bottom_bar(qtbot: QtBot) -> BottomBar:
    bar = BottomBar()
    qtbot.addWidget(bar)
    return bar


# --- the seek bar ------------------------------------------------------------


def test_click_jumps_straight_there(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mouseClick(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))  # middle
    assert seeks == [pytest.approx(50.0)]
    qtbot.mouseClick(seek, Qt.MouseButton.LeftButton, pos=QPoint(8, 14))  # start
    assert seeks[-1] == pytest.approx(0.0)
    qtbot.mouseClick(seek, Qt.MouseButton.LeftButton, pos=QPoint(400, 14))  # clamped
    assert seeks[-1] == pytest.approx(100.0)


def test_click_without_duration_does_nothing(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mouseClick(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    assert seeks == []


def test_drag_sends_at_most_one_seek_per_150ms_and_always_the_final_one(
    qtbot: QtBot,
) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mousePress(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    assert seeks == [pytest.approx(50.0)]  # the press jumps straight there
    qtbot.mouseMove(seek, QPoint(120, 14))
    assert len(seeks) == 1  # throttled: the press was less than 150 ms ago
    time.sleep(0.16)
    qtbot.mouseMove(seek, QPoint(152, 14))
    assert len(seeks) == 2  # 150 ms have passed, so this drag seek goes out
    qtbot.mouseMove(seek, QPoint(184, 14))
    assert len(seeks) == 2  # throttled again
    qtbot.mouseRelease(seek, Qt.MouseButton.LeftButton, pos=QPoint(184, 14))
    assert len(seeks) == 3  # the final seek is always sent
    assert seeks[-1] == pytest.approx((184 - 8) / 192 * 100)


def test_click_sends_exactly_one_seek(qtbot: QtBot) -> None:
    """A plain click jumps once; the release lands where the press already sent."""
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mouseClick(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    assert seeks == [pytest.approx(50.0)]


def test_position_is_ignored_while_dragging(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    qtbot.mousePress(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    seek.set_position(10.0)  # a late player update must not fight the drag
    assert seek.position == pytest.approx(50.0)
    qtbot.mouseRelease(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    seek.set_position(10.0)
    assert seek.position == pytest.approx(10.0)


def test_release_without_a_press_does_nothing(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mouseRelease(seek, Qt.MouseButton.LeftButton, pos=QPoint(104, 14))
    assert seeks == []


def test_hover_shows_a_tooltip_but_seeks_nothing(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seek.set_chapters([0.0, 50.0])
    seeks: list[float] = []
    seek.seek_requested.connect(seeks.append)
    qtbot.mouseMove(seek, QPoint(104, 14))  # no button pressed
    assert seeks == []
    assert seek._hover_text(104) == "0:50 · Chapter 2"
    assert seek._hover_text(8) == "0:00 · Chapter 1"


def test_chapter_at(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_chapters([0.0, 30.0, 60.0])
    assert seek.chapter_at(0.0) == 1
    assert seek.chapter_at(29.9) == 1
    assert seek.chapter_at(30.0) == 2
    assert seek.chapter_at(1000.0) == 3
    seek.set_chapters([])
    assert seek.chapter_at(5.0) == 0


def test_hover_text_without_chapters_is_just_the_time(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(3725.0)
    assert seek._hover_text(8 + 192 * 0.5) == "31:02"


def test_painting_with_chapters_does_not_crash(qtbot: QtBot) -> None:
    seek = make_seek(qtbot)
    seek.set_duration(100.0)
    seek.set_chapters([0.0, 25.0, 50.0, 75.0])
    seek.set_position(60.0)
    assert not seek.grab().isNull()


# --- the top bar -------------------------------------------------------------


def test_top_bar_back_emits(qtbot: QtBot) -> None:
    bar = make_top_bar(qtbot)
    with qtbot.waitSignal(bar.back_requested, timeout=1000):
        bar._back_button.click()
    assert bar._back_button.accessibleName() == "Back"


def test_top_bar_shows_the_disc_name(qtbot: QtBot) -> None:
    bar = make_top_bar(qtbot)
    bar.set_disc_name("Demo Disc")
    assert bar._disc_name.text() == "Demo Disc"
    assert bar.height() == TOP_BAR_HEIGHT


# --- the bottom bar ----------------------------------------------------------


def test_bottom_bar_buttons_emit_their_intents(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    for button, signal in (
        (bar.prev_button, bar.prev_chapter_requested),
        (bar.back10_button, bar.back_10_requested),
        (bar.play_button, bar.play_pause_requested),
        (bar.forward10_button, bar.forward_10_requested),
        (bar.next_button, bar.next_chapter_requested),
        (bar.mute_button, bar.mute_requested),
        (bar.audio_button, bar.audio_requested),
        (bar.subtitle_button, bar.subtitles_requested),
        (bar.chapters_button, bar.chapters_requested),
        (bar.more_button, bar.more_requested),
        (bar.fullscreen_button, bar.fullscreen_requested),
    ):
        with qtbot.waitSignal(signal, timeout=1000):
            button.click()


def test_bottom_bar_time_labels(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    bar.set_position(3725.0)
    bar.set_duration(8040.0)
    assert bar._elapsed.text() == "1:02:05"
    assert bar._total.text() == "2:14:00"
    assert bar.height() == BOTTOM_BAR_HEIGHT


def test_play_button_follows_the_paused_state(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    bar.set_paused(True)
    assert bar.play_button.accessibleName() == "Play"
    bar.set_paused(False)
    assert bar.play_button.accessibleName() == "Pause"


def test_volume_slider(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    values: list[int] = []
    bar.volume_selected.connect(values.append)
    bar.set_volume(40)  # a player update must not echo back
    assert bar._volume_slider.value() == 40
    assert values == []
    bar._volume_slider.setValue(70)  # the user moves the slider
    assert values == [70]


def test_passthrough_disables_the_volume_slider(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    bar.set_passthrough(True)
    assert bar._volume_slider.isEnabled() is False
    assert "receiver" in bar._volume_slider.toolTip()
    bar.set_passthrough(False)
    assert bar._volume_slider.isEnabled() is True


def test_every_control_uses_no_focus(qtbot: QtBot) -> None:
    """All overlay controls use NoFocus, so keys reach the main window."""
    top = make_top_bar(qtbot)
    bottom = make_bottom_bar(qtbot)
    widgets: list[QWidget] = [top._back_button]
    for name in (
        "prev_button",
        "back10_button",
        "play_button",
        "forward10_button",
        "next_button",
        "mute_button",
        "audio_button",
        "subtitle_button",
        "chapters_button",
        "more_button",
        "fullscreen_button",
    ):
        widgets.append(getattr(bottom, name))
    widgets.append(bottom._volume_slider)
    widgets.append(bottom.seek)
    for widget in widgets:
        assert widget.focusPolicy() == Qt.FocusPolicy.NoFocus, widget


def test_seek_bar_chapters_reach_the_widget(qtbot: QtBot) -> None:
    bar = make_bottom_bar(qtbot)
    bar.set_chapters([0.0, 30.0])
    assert bar.seek._chapters == [0.0, 30.0]


# --- Phase 15, FIXES E5: icon sizes and centring ----------------------------

TRANSPORT_BUTTONS = (
    "prev_button",
    "back10_button",
    "play_button",
    "forward10_button",
    "next_button",
    "mute_button",
    "audio_button",
    "subtitle_button",
    "chapters_button",
    "more_button",
    "fullscreen_button",
)


def test_icon_buttons_draw_24px_icons(qtbot: QtBot) -> None:
    """E5: the icons drew at about 12 px inside 36 px buttons — the
    default 16 px icon size scaled the 24 px pixmap down. Every icon
    button sets a 24 px icon size."""
    top = make_top_bar(qtbot)
    bottom = make_bottom_bar(qtbot)
    buttons: list[QToolButton] = [top._back_button]
    buttons.extend(getattr(bottom, name) for name in TRANSPORT_BUTTONS)
    for button in buttons:
        assert button.iconSize() == QSize(24, 24), button.accessibleName()


def test_back_button_is_centred_in_the_top_bar(qtbot: QtBot, themed: None) -> None:
    """E5: the oversized Back button overflowed the top bar and its icon
    sat below the centre. The button is centred in the bar and fits
    inside it."""
    bar = make_top_bar(qtbot)
    bar.resize(400, TOP_BAR_HEIGHT)
    bar.show()
    QApplication.processEvents()
    button = bar._back_button
    centre = button.y() + button.height() / 2
    assert abs(centre - bar.height() / 2) <= 2
    assert button.y() >= 0  # no overflow above the bar
    assert button.y() + button.height() <= bar.height()  # nor below it


def test_volume_slider_is_centred_with_its_neighbours(qtbot: QtBot, themed: None) -> None:
    """E5: the volume slider did not line up with the transport buttons.
    Its centre sits on the same horizontal line as the play button's."""
    bar = make_bottom_bar(qtbot)
    bar.resize(800, BOTTOM_BAR_HEIGHT)
    bar.show()
    QApplication.processEvents()
    slider = bar._volume_slider
    play = bar.play_button
    slider_centre = slider.y() + slider.height() / 2
    play_centre = play.y() + play.height() / 2
    assert abs(slider_centre - play_centre) <= 2
