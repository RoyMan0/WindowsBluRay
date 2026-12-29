"""Tests for the playback screen (PLAN.md sections 8.3, 8.5 and 8.6).

The video page is a view: these tests drive its state methods, check the
rendered overlays and the intent signals, and check the auto-hide rules and
the disc-menu pointer forwarding. No player, disc or libmpv is needed.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPointingDevice
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from windowsbluray.player.fake_player import FakePlayer
from windowsbluray.settings import Settings
from windowsbluray.ui import theme, video_page
from windowsbluray.ui.controls import BOTTOM_BAR_HEIGHT, TOP_BAR_HEIGHT
from windowsbluray.ui.keymap import Action
from windowsbluray.ui.overlay import OverlayWindow
from windowsbluray.ui.video_page import VideoPage

AUDIO_TRACKS = [
    {"id": 1, "type": "audio", "lang": "en", "codec": "truehd", "demux-channel-count": 8},
    {"id": 2, "type": "audio", "lang": "de", "codec": "dts-hd-ma"},
    {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
    {"id": 5, "type": "sub", "lang": "fr", "codec": "hdmv-pgs"},
]

CHAPTERS = [{"time": 0.0, "title": "Scene 1"}, {"time": 60.0, "title": ""}]


def make_page(qtbot: QtBot, settings: Settings | None = None) -> VideoPage:
    page = VideoPage(settings if settings is not None else Settings())
    qtbot.addWidget(page)
    page.show()
    return page


def enter_overlay(overlay: OverlayWindow) -> None:
    from PySide6.QtGui import QEnterEvent

    event = QEnterEvent(QPoint(1, 1), QPoint(1, 1), QPoint(1, 1))
    overlay.enterEvent(event)


def leave_overlay(overlay: OverlayWindow) -> None:
    from PySide6.QtGui import QEnterEvent

    event = QEnterEvent(QPoint(1, 1), QPoint(1, 1), QPoint(1, 1))
    overlay.leaveEvent(event)


def move_event(pos: QPoint) -> QMouseEvent:
    """A synthetic mouse move, as a real move would arrive."""
    return QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(pos),
        QPointF(pos),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        QPointingDevice.primaryPointingDevice(),
    )


# --- the surface --------------------------------------------------------------


def test_surface_is_a_native_black_window(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.resize(400, 300)
    QApplication.processEvents()
    surface = page.surface
    assert surface.testAttribute(Qt.WidgetAttribute.WA_NativeWindow)
    assert surface.testAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
    assert surface.focusPolicy() == Qt.FocusPolicy.NoFocus
    image = surface.grab().toImage()
    assert image.pixelColor(200, 150).name() == "#000000"


def test_single_click_toggles_pause_after_the_double_click_delay(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    pauses: list[bool] = []
    page.play_pause_requested.connect(lambda: pauses.append(True))
    interval = QApplication.doubleClickInterval()
    qtbot.mouseClick(page.surface, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    assert pauses == []  # delayed so a double-click does not also pause
    qtbot.wait(interval + 200)
    assert pauses == [True]


def test_double_click_goes_fullscreen_and_does_not_pause(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    doubles: list[bool] = []
    pauses: list[bool] = []
    page.surface.double_clicked.connect(lambda: doubles.append(True))
    page.play_pause_requested.connect(lambda: pauses.append(True))
    qtbot.mouseDClick(page.surface, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    qtbot.wait(2 * QApplication.doubleClickInterval())
    assert doubles == [True]
    assert pauses == []


def test_surface_tracks_the_mouse_without_a_button(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    assert page.surface.hasMouseTracking()


def test_a_move_at_the_same_position_is_ignored(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    moves: list[QPoint] = []
    page.surface.pointer_moved.connect(moves.append)
    event = move_event(QPoint(50, 60))
    page.surface.mouseMoveEvent(event)
    page.surface.mouseMoveEvent(event)  # showing a window can create false moves
    assert moves == [QPoint(50, 60)]


def test_moves_reach_the_disc_menu_only_while_one_is_active(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.mouseMoveEvent(move_event(QPoint(10, 10)))
    assert events == []  # no menu: the move only shows the controls
    page.set_menu_active(True)
    page.surface.mouseMoveEvent(move_event(QPoint(20, 20)))
    assert events == [(QPoint(20, 20), False)]


# --- session state ------------------------------------------------------------


def test_start_playback_resets_and_shows(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_position(99.0)
    page.set_duration(500.0)
    page.start_playback("Demo Disc")
    assert page.top_bar._disc_name.text() == "Demo Disc"
    assert page._position == 0.0
    assert page.bottom_bar._elapsed.text() == "0:00"
    assert page.top_bar.isVisible()
    assert page.bottom_bar.isVisible()
    assert page._hide_timer.isActive()


def test_start_playback_does_not_reset_the_mute_icon(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4: mpv stays muted between titles, so a new playback must not
    reset the mute icon back to unmuted."""
    page = make_page(qtbot)
    page.start_playback("D")
    page.set_muted(True)
    calls: list[bool] = []
    monkeypatch.setattr(page.bottom_bar, "set_muted", lambda muted: calls.append(muted))
    page.start_playback("E")
    assert calls == []  # the icon was never touched
    assert page._muted is True


def test_position_and_duration_render(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_position(3725.0)
    page.set_duration(8040.0)
    assert page.bottom_bar._elapsed.text() == "1:02:05"
    assert page.bottom_bar._total.text() == "2:14:00"
    assert page.bottom_bar.seek.position == 3725.0
    assert page.bottom_bar.seek.duration == 8040.0


def test_stop_playback_hides_everything(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page.stop_playback()
    assert not page.top_bar.isVisible()
    assert not page.bottom_bar.isVisible()
    assert not page.message_overlay.isVisible()
    assert page._hide_timer.isActive() is False


# --- auto-hide ----------------------------------------------------------------


def test_controls_hide_after_the_timeout(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_hide_timeout()
    assert not page.top_bar.isVisible()
    assert not page.bottom_bar.isVisible()
    assert page.surface.cursor().shape() == Qt.CursorShape.BlankCursor


def test_mouse_movement_over_the_video_brings_the_controls_back(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.resize(800, 500)
    QApplication.processEvents()
    page.start_playback("D")
    moved: list[QPoint] = []
    page.surface.pointer_moved.connect(moved.append)
    page._on_hide_timeout()
    assert not page.bottom_bar.isVisible()
    # QTest delivers the move only because the surface tracks the mouse;
    # without tracking the hidden controls could never come back.
    qtbot.mouseMove(page.surface, QPoint(120, 140))
    QApplication.processEvents()
    assert moved == [QPoint(120, 140)]  # the move reached the surface at all
    assert page.top_bar.isVisible()
    assert page.bottom_bar.isVisible()
    assert page.surface.cursor().shape() == Qt.CursorShape.ArrowCursor
    assert page._hide_timer.isActive()  # and they hide again after the timeout


def test_paused_controls_stay_visible(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_hide_timeout()
    assert not page.bottom_bar.isVisible()
    page.set_paused(True)
    assert page.bottom_bar.isVisible()  # pausing shows them again
    page._on_hide_timeout()
    assert page.bottom_bar.isVisible()  # and they stay while paused


def test_open_popup_keeps_controls_visible(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_audio_requested()
    assert page.audio_popup.isVisible()
    page._on_hide_timeout()
    assert page.bottom_bar.isVisible()
    assert page.audio_popup.isVisible()


def test_pointer_over_a_bar_keeps_controls_visible(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_hide_timeout()
    assert not page.bottom_bar.isVisible()
    enter_overlay(page.top_bar)
    assert page.top_bar.isVisible()  # any mouse movement shows them
    page._on_hide_timeout()
    assert page.bottom_bar.isVisible()  # the pointer is over a bar
    leave_overlay(page.top_bar)
    page._on_hide_timeout()
    assert not page.bottom_bar.isVisible()


def test_menu_mode_hides_the_bottom_bar(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page.set_menu_active(True)
    assert page.surface.menu_mode is True
    assert not page.bottom_bar.isVisible()  # it would cover menu buttons
    assert page.top_bar.isVisible()  # the top bar, with Back, may appear
    page._activity()  # mouse movement during the menu
    assert not page.bottom_bar.isVisible()
    page.set_menu_active(False)
    page._activity()
    assert page.bottom_bar.isVisible()


def test_sync_overlays_hides_them_when_the_page_is_hidden(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page.hide()
    page.sync_overlays()
    for overlay in page._all_overlays():
        assert not overlay.isVisible()


def test_overlays_follow_the_window(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.resize(1000, 600)
    page.move(100, 100)
    QApplication.processEvents()
    page.start_playback("D")
    QApplication.processEvents()
    # Compare against the surface's real global position: the offscreen
    # platform may add a frame offset to where the window is placed.
    origin = page.surface.mapToGlobal(QPoint(0, 0))
    assert page.top_bar.x() == origin.x()
    assert page.top_bar.y() == origin.y()
    assert page.top_bar.width() == 1000
    assert page.top_bar.height() == TOP_BAR_HEIGHT
    assert page.bottom_bar.y() == origin.y() + 600 - BOTTOM_BAR_HEIGHT
    assert page.bottom_bar.height() == BOTTOM_BAR_HEIGHT


# --- disc-menu pointer forwarding ----------------------------------------------


def test_menu_pointer_events_are_forwarded(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_menu_active(True)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 20))
    page.surface.pointer_clicked.emit(QPoint(30, 40))
    assert events == [(QPoint(10, 20), False), (QPoint(30, 40), True)]


def test_no_pointer_forwarding_outside_menu_mode(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 20))
    assert events == []  # moves only matter while a menu is active


def test_menu_move_interval_is_thirty_ms() -> None:
    """UPDATE3 C3 pins the interval: at most one mouse-move per 30 ms."""
    assert video_page.MENU_MOVE_INTERVAL_MS == 30


def test_menu_moves_are_throttled_and_the_last_arrives(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE3 C3: a real mouse caused 6372 moves in four minutes, each a
    synchronous call on the UI thread. While a menu is active at most one
    move is forwarded per interval; moves inside the window are coalesced
    and the timer sends the last position."""
    monkeypatch.setattr(video_page, "MENU_MOVE_INTERVAL_MS", 200)
    page = make_page(qtbot)
    page.set_menu_active(True)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 10))  # the first goes at once
    page.surface.pointer_moved.emit(QPoint(20, 20))  # waiting
    page.surface.pointer_moved.emit(QPoint(30, 30))  # replaces the waiting one
    assert events == [(QPoint(10, 10), False)]
    qtbot.wait(600)  # past the 200 ms window and the idle restart after it
    assert events == [(QPoint(10, 10), False), (QPoint(30, 30), False)]
    assert not page._menu_move_timer.isActive()  # nothing waits any more


def test_click_sends_a_waiting_move_first(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3: a click first sends the move that is still waiting, then the
    click itself."""
    monkeypatch.setattr(video_page, "MENU_MOVE_INTERVAL_MS", 200)
    page = make_page(qtbot)
    page.set_menu_active(True)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 10))  # sent at once
    page.surface.pointer_moved.emit(QPoint(20, 20))  # waiting
    page.surface.pointer_clicked.emit(QPoint(30, 30))
    assert events == [
        (QPoint(10, 10), False),
        (QPoint(20, 20), False),
        (QPoint(30, 30), True),
    ]


def test_menu_close_drops_a_waiting_move(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3: a waiting move never crosses the end of the menu."""
    monkeypatch.setattr(video_page, "MENU_MOVE_INTERVAL_MS", 200)
    page = make_page(qtbot)
    page.set_menu_active(True)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 10))  # sent at once
    page.surface.pointer_moved.emit(QPoint(20, 20))  # waiting
    page.set_menu_active(False)
    qtbot.wait(400)
    assert events == [(QPoint(10, 10), False)]
    assert not page._menu_move_timer.isActive()


def test_stop_playback_drops_a_waiting_move(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3: leaving the screen drops the waiting move too."""
    monkeypatch.setattr(video_page, "MENU_MOVE_INTERVAL_MS", 200)
    page = make_page(qtbot)
    page.start_playback("D")
    page.set_menu_active(True)
    events: list[tuple] = []
    page.menu_pointer_requested.connect(lambda pos, click: events.append((pos, click)))
    page.surface.pointer_moved.emit(QPoint(10, 10))  # sent at once
    page.surface.pointer_moved.emit(QPoint(20, 20))  # waiting
    page.stop_playback()
    qtbot.wait(400)
    assert events == [(QPoint(10, 10), False)]


def test_surface_click_closes_a_popup_instead_of_pausing(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_audio_requested()
    pauses: list[bool] = []
    page.play_pause_requested.connect(lambda: pauses.append(True))
    page.surface.clicked.emit()
    assert not page.audio_popup.isVisible()
    assert pauses == []


# --- the key map ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("action", "signal"),
    [
        (Action.PLAY_PAUSE, "play_pause_requested"),
        (Action.BACK_10, "back_10_requested"),
        (Action.FORWARD_10, "forward_10_requested"),
        (Action.PREV_CHAPTER, "prev_chapter_requested"),
        (Action.NEXT_CHAPTER, "next_chapter_requested"),
        (Action.MUTE, "mute_requested"),
        (Action.FULLSCREEN, "fullscreen_requested"),
        (Action.EXIT_FULLSCREEN, "fullscreen_requested"),
        (Action.PLAYBACK_INFO, "playback_info_requested"),
        (Action.OPEN_DISC_MENU, "menu_requested"),
        (Action.GO_HOME, "go_home_requested"),
    ],
)
def test_perform_relays_simple_actions(qtbot: QtBot, action: Action, signal: str) -> None:
    page = make_page(qtbot)
    fired: list[tuple] = []
    getattr(page, signal).connect(lambda *args: fired.append(args))
    page.perform(action)
    assert fired == [()]


@pytest.mark.parametrize(
    ("action", "command"),
    [
        (Action.MENU_LEFT, "left"),
        (Action.MENU_RIGHT, "right"),
        (Action.MENU_UP, "up"),
        (Action.MENU_DOWN, "down"),
        (Action.MENU_SELECT, "select"),
        (Action.MENU_PREV, "prev"),  # mpv's action is "prev"; there is no "back"
        (Action.MENU_POPUP, "popup"),
        (Action.MENU_MENU, "menu"),
        # UPDATE2 D4: the remote's four colour buttons.
        (Action.MENU_RED, "red"),
        (Action.MENU_GREEN, "green"),
        (Action.MENU_YELLOW, "yellow"),
        (Action.MENU_BLUE, "blue"),
    ],
)
def test_perform_forwards_menu_commands(qtbot: QtBot, action: Action, command: str) -> None:
    page = make_page(qtbot)
    commands: list[str] = []
    page.menu_command_requested.connect(commands.append)
    page.perform(action)
    assert commands == [command]


def test_volume_keys_clamp_at_the_ends(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    volumes: list[int] = []
    page.volume_selected.connect(volumes.append)
    page.set_volume(98)
    page.perform(Action.VOLUME_UP)
    page.set_volume(2)
    page.perform(Action.VOLUME_DOWN)
    assert volumes == [100, 0]


def test_deinterlace_cycles(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    modes: list[str] = []
    page.deinterlace_selected.connect(modes.append)
    page.perform(Action.CYCLE_DEINTERLACE)
    page.perform(Action.CYCLE_DEINTERLACE)
    page.perform(Action.CYCLE_DEINTERLACE)
    assert modes == ["yes", "no", "auto"]


def test_next_audio_and_subtitle_track(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    audio: list[int] = []
    subtitles: list[object] = []
    page.audio_selected.connect(audio.append)
    page.subtitle_selected.connect(subtitles.append)
    page.perform(Action.NEXT_AUDIO)  # nothing chosen yet: the first track
    page.perform(Action.NEXT_SUBTITLE)
    assert audio == [1]
    assert subtitles == [4]
    page._last_track["audio"] = 2
    page.perform(Action.NEXT_AUDIO)  # wraps around
    assert audio == [1, 1]


def test_selected_flag_marks_the_current_track(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks([{"id": 1, "type": "audio", "selected": True}, {"id": 2, "type": "audio"}])
    audio: list[int] = []
    page.audio_selected.connect(audio.append)
    page.perform(Action.NEXT_AUDIO)
    assert audio == [2]


# --- popups -------------------------------------------------------------------


def test_audio_popup_selection(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page._on_audio_requested()
    rows = page.audio_popup.rows()
    assert [row.text for row in rows] == [
        "English · Dolby TrueHD · 7.1",
        "German · DTS-HD MA",
    ]
    audio: list[int] = []
    page.audio_selected.connect(audio.append)
    rows[1].clicked.emit()
    assert audio == [2]
    assert not page.audio_popup.isVisible()  # selecting closes the popup
    assert page._last_track["audio"] == 2


def test_subtitle_off_row(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page._on_subtitles_requested()
    rows = page.subtitle_popup.rows()
    assert rows[0].text == "Off"
    subtitles: list[object] = []
    page.subtitle_selected.connect(subtitles.append)
    rows[0].clicked.emit()
    assert subtitles == [None]
    assert not page.subtitle_popup.isVisible()


def test_subtitle_brightness_follows_the_settings(qtbot: QtBot) -> None:
    """A6: the slider lives in the More popup now; it shows the stored
    value and a change still reaches the page's signal."""
    settings = Settings()
    settings.subtitle_brightness = 200
    page = make_page(qtbot, settings=settings)
    page.set_tracks(AUDIO_TRACKS)
    page._on_more_requested()
    slider = page.more_popup.brightness_slider
    assert slider is not None
    assert slider.value() == 200
    values: list[int] = []
    page.subtitle_brightness_selected.connect(values.append)
    slider.setValue(500)
    assert values == [500]


def test_subtitle_popup_has_no_brightness_slider(qtbot: QtBot) -> None:
    """A6: the subtitle popup only lists tracks now."""
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page._on_subtitles_requested()
    assert not hasattr(page.subtitle_popup, "brightness_slider")
    assert [row.text for row in page.subtitle_popup.rows()] == ["Off", "English", "French"]


def test_chapter_ticks_and_selection(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_chapters(CHAPTERS)
    assert page.bottom_bar.seek._chapters == [0.0, 60.0]
    page._on_chapters_requested()
    rows = page.chapter_popup.rows()
    assert rows[0].text == "1. 0:00 · Scene 1"
    assert rows[1].text == "2. 1:00"
    seeks: list[float] = []
    page.seek_requested.connect(seeks.append)
    rows[1].clicked.emit()
    assert seeks == [60.0]
    assert not page.chapter_popup.isVisible()


def test_open_chapters_rebuild_live(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page._on_chapters_requested()
    page.set_chapters(CHAPTERS)
    assert len(page.chapter_popup.rows()) == 2


def test_more_popup_actions(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page._on_more_requested()
    assert page.more_popup.isVisible()
    rows = {row.text: row for row in page.more_popup.rows()}
    deinterlace: list[str] = []
    quality: list[str] = []
    menus: list[bool] = []
    titles: list[bool] = []
    page.deinterlace_selected.connect(deinterlace.append)
    page.quality_selected.connect(quality.append)
    page.menu_requested.connect(lambda: menus.append(True))
    page.titles_requested.connect(lambda: titles.append(True))
    rows["On"].clicked.emit()
    assert deinterlace == ["yes"]
    assert page._deinterlace == "yes"
    assert not page.more_popup.isVisible()
    page._on_more_requested()
    rows = {row.text: row for row in page.more_popup.rows()}
    assert rows["On"].checked  # the check mark follows the current value
    rows["Performance"].clicked.emit()
    assert quality == ["performance"]
    page._on_more_requested()
    rows = {row.text: row for row in page.more_popup.rows()}
    rows["Disc menu"].clicked.emit()
    assert menus == [True]
    page._on_more_requested()
    rows = {row.text: row for row in page.more_popup.rows()}
    rows["All titles"].clicked.emit()
    assert titles == [True]


def test_toggling_a_popup_closed(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page._on_more_requested()
    assert page.more_popup.isVisible()
    page._on_more_requested()  # the same button again
    assert not page.more_popup.isVisible()
    page._on_audio_requested()
    assert page.audio_popup.isVisible()
    page._on_more_requested()  # opening another closes the first
    assert not page.audio_popup.isVisible()
    assert page.more_popup.isVisible()


# --- UPDATE2 A4: a toast when a track changes --------------------------------


def test_audio_key_shows_a_toast(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page.perform(Action.NEXT_AUDIO)
    assert page.toast.isVisible()
    assert page.toast.text == "Audio: English · Dolby TrueHD · 7.1"


def test_audio_popup_selection_shows_a_toast(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page._on_audio_requested()
    page.audio_popup.rows()[1].clicked.emit()  # German · DTS-HD MA
    assert page.toast.text == "Audio: German · DTS-HD MA"
    assert page.toast.isVisible()


def test_subtitle_key_shows_a_toast(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page.perform(Action.NEXT_SUBTITLE)
    assert page.toast.text == "Subtitles: English"


def test_subtitle_off_row_shows_a_toast(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    page._on_subtitles_requested()
    page.subtitle_popup.rows()[0].clicked.emit()  # "Off"
    assert page.toast.text == "Subtitles: Off"


def test_toast_uses_the_numbered_label(qtbot: QtBot) -> None:
    """A5 in the toast: the second of two "English" subtitle tracks is
    numbered, exactly like its popup row."""
    page = make_page(qtbot)
    tracks = [
        {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
        {"id": 5, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
    ]
    page.set_tracks(tracks)
    page._on_subtitles_requested()
    page.subtitle_popup.rows()[2].clicked.emit()  # the second "English"
    assert page.toast.text == "Subtitles: English (2)"


def test_toast_is_not_shown_for_track_lists_from_the_player(qtbot: QtBot) -> None:
    """A4: only a key or a popup changes a track with a toast; a track list
    arriving from the player (a disc-menu choice, the automatic audio
    choice) stays quiet."""
    page = make_page(qtbot)
    page.set_tracks(AUDIO_TRACKS)
    assert not page.toast.isVisible()


def test_toast_is_placed_at_the_top_centre_of_the_video(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.resize(800, 500)
    QApplication.processEvents()
    page.set_tracks(AUDIO_TRACKS)
    page.perform(Action.NEXT_AUDIO)
    origin = page.surface.mapToGlobal(QPoint(0, 0))
    expected_x = origin.x() + (page.surface.width() - page.toast.width()) // 2
    assert page.toast.x() == expected_x
    assert page.toast.y() == origin.y() + TOP_BAR_HEIGHT + theme.SPACING


# --- errors, notices and buffering ---------------------------------------------


def test_error_screen(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.show_error("This disc is encrypted. Playing it needs an AACS library.")
    assert page.message_overlay.isVisible()
    assert page.message_overlay.title == "This disc is encrypted"
    assert page.message_overlay.detail == "Playing it needs an AACS library."
    assert page.message_overlay.has_copy_button()  # every error screen has one
    closed: list[bool] = []
    page.error_closed.connect(lambda: closed.append(True))
    page.message_overlay.closed.emit()
    assert closed == [True]
    assert not page.message_overlay.isVisible()


def test_bdj_notice_shows_once(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.feed_log("warn", "", "The disc uses BD-J menus but no Java runtime was found.")
    assert page.message_overlay.isVisible()
    assert page.message_overlay.title == "Menu needs Java"
    assert "Java" in page.message_overlay.detail
    assert page.message_overlay.has_copy_button() is False  # a notice, not an error
    page.message_overlay.closed.emit()
    assert not page.message_overlay.isVisible()
    page.feed_log("warn", "", "uses BD-J menus again")
    assert not page.message_overlay.isVisible()  # only once per session
    page.start_playback("D")
    page.feed_log("warn", "", "uses BD-J menus")
    assert page.message_overlay.isVisible()  # a new session may show it again


def test_info_log_lines_are_ignored(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.feed_log("info", "", "uses BD-J menus")
    assert not page.message_overlay.isVisible()


def test_buffering_message(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.set_buffering(True)
    assert page.message_overlay.isVisible()
    assert page.message_overlay.title == "Buffering..."
    page.set_buffering(False)
    assert not page.message_overlay.isVisible()


def test_buffering_does_not_replace_an_error(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.show_error("Playback failed. The disc could not be read.")
    page.set_buffering(True)
    assert page.message_overlay.title == "Playback failed"
    page.set_buffering(False)
    assert page.message_overlay.isVisible()  # the error stays until closed


# --- the playback info panel (Phase 6) -----------------------------------------


def test_playback_info_toggles_the_stats_panel(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    assert not page.stats_panel.isVisible()
    page.playback_info_requested.emit()
    assert page.stats_panel.isVisible()
    page.playback_info_requested.emit()
    assert not page.stats_panel.isVisible()


def test_more_popup_playback_info_toggles_the_panel(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page._on_more_requested()
    rows = {row.text: row for row in page.more_popup.rows()}
    rows["Playback info"].clicked.emit()
    assert page.stats_panel.isVisible()


def test_stats_panel_starts_hidden_each_session(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.playback_info_requested.emit()
    assert page.stats_panel.isVisible()
    page.start_playback("D")
    assert not page.stats_panel.isVisible()


def test_stop_playback_hides_the_panel(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page.playback_info_requested.emit()
    page.stop_playback()
    assert not page.stats_panel.isVisible()


def test_stats_panel_sits_top_right_below_the_top_bar(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.resize(800, 600)
    page.show()
    QApplication.processEvents()
    page.start_playback("D")
    page.playback_info_requested.emit()
    QApplication.processEvents()
    origin = page.surface.mapToGlobal(QPoint(0, 0))
    panel = page.stats_panel
    assert panel.x() + panel.width() == origin.x() + page.surface.width() - theme.SPACING
    assert panel.y() == origin.y() + TOP_BAR_HEIGHT + theme.SPACING


def test_set_stats_source_feeds_the_panel(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    player = FakePlayer()
    page.set_stats_source(player, Settings())
    player.state["video"] = {"width": 1920, "height": 1080}
    page.playback_info_requested.emit()
    assert "1920x1080" in page.stats_panel.text


# --- UPDATE2 B1: the opening message -----------------------------------------


def test_opening_message_appears_after_half_a_second(qtbot: QtBot) -> None:
    """B1: the message must not flash — it shows only if the disc is still
    opening half a second after playback started."""
    page = make_page(qtbot)
    page.start_playback("D")
    assert not page.message_overlay.isVisible()
    qtbot.waitUntil(lambda: page.message_overlay.isVisible(), timeout=2000)
    assert page.message_overlay.title == "Opening the disc"
    assert page.message_overlay.detail == "This can take up to a minute."
    assert page.message_overlay._close_button.text() == "Back"
    assert not page.message_overlay.has_copy_button()


def test_a_fast_load_never_flashes_the_opening_message(qtbot: QtBot) -> None:
    """B1: the disc opened within the half second, so no message is shown."""
    page = make_page(qtbot)
    page.start_playback("D")
    page.opening_finished()
    qtbot.wait(700)
    assert not page.message_overlay.isVisible()
    assert page._message_kind is None


def test_opening_message_adds_the_elapsed_time(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B1: after five seconds the elapsed time is appended, e.g. "12 s".
    The constants shrink so the test does not need real minutes."""
    monkeypatch.setattr(video_page, "OPENING_DELAY_MS", 20)
    monkeypatch.setattr(video_page, "OPENING_ELAPSED_S", 0.05)
    monkeypatch.setattr(video_page, "OPENING_TICK_MS", 30)
    page = make_page(qtbot)
    page.start_playback("D")
    qtbot.waitUntil(lambda: page.message_overlay.isVisible(), timeout=2000)
    qtbot.waitUntil(lambda: page.message_overlay.detail.endswith(" s"), timeout=2000)
    assert page.message_overlay.detail.startswith("This can take up to a minute.")


def test_opening_message_back_button_goes_home(qtbot: QtBot) -> None:
    """B1: the Back button on the opening message returns to the home page."""
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_opening_show()  # show it without waiting half a second
    homes: list[bool] = []
    page.go_home_requested.connect(lambda: homes.append(True))
    page.message_overlay._close_button.click()
    assert homes == [True]
    assert not page.message_overlay.isVisible()


def test_an_error_replaces_the_opening_message(qtbot: QtBot) -> None:
    """B1: an error replaces the opening message and stops its timers."""
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_opening_show()
    assert page.message_overlay.title == "Opening the disc"
    page.show_error("This disc is encrypted. Playing it needs an AACS library.")
    assert page.message_overlay.title == "This disc is encrypted"
    assert page._opening is False
    assert not page._opening_show_timer.isActive()
    assert not page._opening_elapsed_timer.isActive()


def test_a_notice_replaces_the_opening_message(qtbot: QtBot) -> None:
    """B1: a notice replaces the opening message too."""
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_opening_show()
    page.show_notice("Menu needs Java", "The main title is playing instead.")
    assert page.message_overlay.title == "Menu needs Java"
    assert page._opening is False


def test_buffering_does_not_replace_the_opening_message(qtbot: QtBot) -> None:
    """B1: only an error or a notice replaces the opening message."""
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_opening_show()
    page.set_buffering(True)
    assert page.message_overlay.title == "Opening the disc"
    page.set_buffering(False)
    assert page.message_overlay.title == "Opening the disc"
    assert page.message_overlay.isVisible()


def test_file_loaded_hides_the_opening_message(qtbot: QtBot) -> None:
    page = make_page(qtbot)
    page.start_playback("D")
    page._on_opening_show()
    assert page.message_overlay.isVisible()
    page.opening_finished()
    assert not page.message_overlay.isVisible()
    assert page._message_kind is None
    assert not page._opening_elapsed_timer.isActive()


def test_leaving_the_screen_ends_the_opening(qtbot: QtBot) -> None:
    """B1: leaving the playback screen ends the opening message for good."""
    page = make_page(qtbot)
    page.start_playback("D")
    assert page._opening is True
    page.stop_playback()
    assert page._opening is False
    assert not page._opening_show_timer.isActive()
    assert not page.message_overlay.isVisible()
