"""Tests for the main window (PLAN.md sections 8.2, 8.5 and 9).

A stub drive monitor and a FakePlayer keep these tests off real threads, discs
and libmpv. They check geometry, the initial scan, that the home page's
intents reach the player with the right arguments, and that the playback
screen's intents, keys, error screen and resume saving work end to end.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray, QEvent, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from pytestqt.qtbot import QtBot

from windowsbluray import paths, winapi
from windowsbluray.disc.models import AudioStream, DiscInfo, MenuKind, SourceKind, Title
from windowsbluray.player.base import Edition
from windowsbluray.player.fake_player import FakePlayer
from windowsbluray.resume import ResumeStore
from windowsbluray.settings import Settings
from windowsbluray.ui import main_window, stats
from windowsbluray.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def hermetic_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every file write inside the temporary folder.

    Without this, ``closeEvent`` saves the settings to the real per-user data
    folder (PLAN.md section 7.1), which leaks test state into the machine.
    """
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


class StubMonitor(QObject):
    """A DriveMonitor stand-in that records requests and emits on demand."""

    disc_inserted = Signal(str)
    disc_removed = Signal(str)
    disc_ready = Signal(object)
    scan_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.scan_requests: list[str] = []
        self.started = False
        self.stopped = False
        self.playing: list[bool] = []

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def request_scan(self, path: str) -> None:
        self.scan_requests.append(path)

    def set_playing(self, playing: bool) -> None:
        self.playing.append(playing)


def make_disc(
    device: str = "/disc",
    disc_id: str = "abc123",
    name: str = "Test Disc",
    titles: tuple[Title, ...] = (),
) -> DiscInfo:
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device=device,
        root=None,
        name=name,
        disc_id=disc_id,
        is_uhd=False,
        menu=MenuKind.HDMV,
        titles=titles,
        encrypted=False,
    )


def make_iso(disc_id: str = "iso123") -> DiscInfo:
    """An ISO disc: the scanner cannot list its titles (section 5.4)."""
    return DiscInfo(
        kind=SourceKind.ISO,
        device="/movie.iso",
        root=None,
        name="Movie",
        disc_id=disc_id,
        is_uhd=True,
        menu=MenuKind.UNKNOWN,
        titles=(),
        encrypted=False,
    )


def make_editions() -> list[Edition]:
    return [
        Edition(
            index=0,
            label="title: 1 (00:20:00) (00001.mpls)",
            name="title: 1",
            playlist=1,
            duration=1200.0,
        ),
        Edition(
            index=1,
            label="title: 3 (01:52:10) (00800.mpls)",
            name="title: 3",
            playlist=800,
            duration=6730.0,
        ),
        Edition(index=2, label="Disc Menu", name="Disc Menu", playlist=None, duration=None),
    ]


def make_title(playlist: int = 801) -> Title:
    return Title(
        playlist=playlist,
        duration=6000.0,
        clips=(),
        chapters=(),
        angles=1,
        video=(),
        audio=(),
        subtitles=(),
    )


def make_audio_title(playlist: int = 801) -> Title:
    """A parsed title with audio streams: a mono track, a stereo commentary
    and a 5.1 main track (UPDATE2 A3)."""
    return Title(
        playlist=playlist,
        duration=6000.0,
        clips=(),
        chapters=(),
        angles=1,
        video=(),
        audio=(
            AudioStream(codec="Dolby Digital", channels="Mono", language="eng", pid=0x1011),
            AudioStream(codec="Dolby Digital", channels="Stereo", language="eng", pid=0x1012),
            AudioStream(codec="Dolby TrueHD", channels="Surround", language="eng", pid=0x1013),
        ),
        subtitles=(),
    )


def make_window(
    qtbot: QtBot,
    tmp_path: Path,
    *,
    player: FakePlayer | None = None,
    monitor: StubMonitor | None = None,
    resume: ResumeStore | None = None,
    initial_path: str | None = None,
    geometry: str = "",
) -> tuple[MainWindow, FakePlayer, StubMonitor]:
    settings = Settings()
    settings.window_geometry = geometry
    p = player if player is not None else FakePlayer()
    m = monitor if monitor is not None else StubMonitor()
    r = resume if resume is not None else ResumeStore(tmp_path / "resume.json")
    win = MainWindow(p, settings, resume_store=r, initial_path=initial_path, monitor=m)
    qtbot.addWidget(win)
    return win, p, m


# --- geometry --------------------------------------------------------------


def test_default_geometry_and_minimum(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    assert win.width() == 1180
    assert win.height() == 720
    assert win.minimumWidth() == 800
    assert win.minimumHeight() == 500


def test_saved_geometry_round_trips(qtbot: QtBot, tmp_path: Path) -> None:
    """D1: the saved geometry restores position and size exactly.

    The window is at least 800 px wide and the offscreen screen is 800 x
    800, so Qt clamps any other position on restore; the geometry here is
    the one that fits. On Windows the frame offset is what saveGeometry
    handles (see the fix in ``_restore_geometry``); needs a Windows check.
    """
    first, _, _ = make_window(qtbot, tmp_path)
    first.setGeometry(0, 40, 800, 600)
    first._save_geometry()
    blob = first._settings.window_geometry
    assert blob, "closeEvent-style saving must store something"
    win, _, _ = make_window(qtbot, tmp_path, geometry=blob)
    assert (win.x(), win.y(), win.width(), win.height()) == (0, 40, 800, 600)


def test_bad_geometry_falls_back_to_default(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path, geometry="!!!not a geometry!!!")
    assert win.width() == 1180
    assert win.height() == 720


def test_leaving_fullscreen_returns_to_maximized(qtbot: QtBot, tmp_path: Path) -> None:
    """D1: a window maximized before fullscreen is maximized again after."""
    win, _, _ = make_window(qtbot, tmp_path)
    win.show()
    win.showMaximized()
    assert win.windowState() & Qt.WindowState.WindowMaximized
    win._toggle_fullscreen()
    assert win.isFullScreen()
    win._toggle_fullscreen()
    assert not win.isFullScreen()
    assert win.windowState() & Qt.WindowState.WindowMaximized


def test_leaving_fullscreen_without_maximized_is_normal(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win.show()
    win._toggle_fullscreen()
    assert win.isFullScreen()
    win._toggle_fullscreen()
    assert not win.isFullScreen()
    assert not win.windowState() & Qt.WindowState.WindowMaximized


# --- startup ---------------------------------------------------------------


def test_start_scans_the_initial_path(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path, initial_path="/disc")
    win.start()
    assert mon.started
    assert mon.scan_requests == ["/disc"]
    assert win._home._empty_message.text() == "Reading disc..."


def test_bdj_ready_comes_from_runtime(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE2 D3: ``bdj_ready`` comes from ``runtime.java_ready()``, which
    ``prepare`` has run before the window is built; the old settings no
    longer decide it."""
    from windowsbluray import runtime

    monkeypatch.setattr(runtime, "java_ready", lambda: True)
    win, _, _ = make_window(qtbot, tmp_path)
    assert win._home.bdj_ready is True
    monkeypatch.setattr(runtime, "java_ready", lambda: False)
    win2, _, _ = make_window(qtbot, tmp_path)
    assert win2._home.bdj_ready is False


# --- disc state and playback ---------------------------------------------


def test_disc_ready_shows_the_disc(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    info = make_disc()
    mon.disc_ready.emit(info)
    assert win._disc is info
    assert win._home._disc_name.text() == "Test Disc"
    assert win._home._stack.currentIndex() == 1


def test_disc_ready_shows_resume(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, _, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    assert win._home._play_button.text() == "Resume at 1:02:15"


def test_play_without_resume_uses_longest(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(device="/disc"))
    win._on_play()
    assert player.loaded == ("/disc", "longest", 0.0)


def test_play_with_resume_uses_the_saved_position(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert player.loaded == ("/disc", "mpls/00800", 3730.0)


def test_start_over_ignores_resume(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    win._on_start_over()
    assert player.loaded == ("/disc", "longest", 0.0)


def test_menu_plays_the_menu(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    assert player.loaded == ("/disc", "menu", 0.0)


def test_title_plays_its_playlist(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_title(make_title(playlist=801))
    assert player.loaded == ("/disc", "mpls/00801", 0.0)


def test_play_without_a_disc_does_nothing(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._on_play()
    assert player.loaded is None


# --- drive events ---------------------------------------------------------


def test_scan_failed_clears_the_disc(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    mon.scan_failed.emit("bad disc")
    assert win._disc is None
    assert win._home._stack.currentIndex() == 0


def test_disc_inserted_scans_the_drive(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == ["E:\\"]


def test_disc_removed_clears_the_current_disc(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(device="E:\\"))
    mon.disc_removed.emit("E:\\")
    assert win._disc is None


def test_drive_selected_scans(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    win._home.drive_selected.emit("F:\\")
    assert mon.scan_requests == ["F:\\"]


# --- shutdown and geometry saving ----------------------------------------


def test_shutdown_stops_monitor_and_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.shutdown()
    assert mon.stopped
    assert player.called("stop")
    assert player.called("shutdown")


def test_shutdown_hides_the_window_after_saving_and_before_stopping(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE3 A5: closing the window looks immediate — everything is saved
    first, the window is hidden before the player is stopped (a stop can
    take a long time while a disc opens), and the window is gone."""
    order: list[str] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: order.append("settings"))
    win, player, _ = make_window(qtbot, tmp_path)
    win.show()

    def stop_spy() -> None:
        order.append("hidden" if not win.isVisible() else "visible")
        order.append("stop")

    player.stop = stop_spy  # type: ignore[method-assign]
    win.shutdown()
    assert order == ["settings", "hidden", "stop"]
    assert not win.isVisible()


def test_shutdown_saves_everything_first(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE2 D5: the position and the settings are written before
    anything that could hang, so a hung stop loses nothing."""
    order: list[str] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: order.append("settings"))
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)

    def slow_shutdown() -> None:
        order.append("shutdown")

    player.shutdown = slow_shutdown  # type: ignore[method-assign]
    win.shutdown()
    assert order.index("settings") < order.index("shutdown")
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0


def test_shutdown_watchdog_ends_a_hung_shutdown(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE2 D5: a disc's Java program can hang while it is stopped.
    The wait is shrunk here and the exit is replaced, so the test run
    itself never ends."""
    monkeypatch.setattr(main_window, "SHUTDOWN_WATCHDOG_S", 0.1)
    exits: list[int] = []
    monkeypatch.setattr(main_window, "_exit_process", lambda: exits.append(1))
    win, player, _ = make_window(qtbot, tmp_path)
    player.shutdown = lambda: time.sleep(0.5)  # type: ignore[method-assign]
    win.shutdown()  # takes half a second; the watchdog fires at 0.1 s
    assert exits, "the watchdog should have ended a hung shutdown"


def test_normal_shutdown_cancels_the_watchdog(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE2 D5: a shutdown that finishes in time cancels the watchdog;
    the exit function is never called."""
    monkeypatch.setattr(main_window, "SHUTDOWN_WATCHDOG_S", 0.3)
    exits: list[int] = []
    monkeypatch.setattr(main_window, "_exit_process", lambda: exits.append(1))
    win, _, _ = make_window(qtbot, tmp_path)
    win.shutdown()
    assert win._shutdown_thread is not None
    win._shutdown_thread.join(timeout=2.0)
    assert not exits


def test_shutdown_runs_once(qtbot: QtBot, tmp_path: Path) -> None:
    """UPDATE2 D5: ``run_ui`` calls ``shutdown`` again after ``closeEvent``
    already ran it. A second run must be a no-op, or it would re-save the
    resume position from the now-stopped player (position 0) and overwrite
    the real one."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)
    win.shutdown()
    stops_after_first = sum(1 for call in player.calls if call[0] == "stop")
    win.shutdown()  # the run_ui second call
    assert sum(1 for call in player.calls if call[0] == "stop") == stops_after_first
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0  # not overwritten with the stopped position


def test_save_geometry_updates_settings(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1: the geometry is stored as base64 text of Qt's saveGeometry()."""
    monkeypatch.setattr(main_window, "save_settings", lambda _s: None)
    win, _, _ = make_window(qtbot, tmp_path)
    win.setGeometry(120, 60, 900, 600)
    win._save_geometry()
    blob = win._settings.window_geometry
    assert bytes(QByteArray.fromBase64(blob.encode("ascii"))) == bytes(win.saveGeometry())


# --- playback screen integration (Phase 5) ---------------------------------


def press(
    win: MainWindow, key: int, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier
) -> None:
    """Send a key press to the main window, as Qt would."""
    event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
    win.keyPressEvent(event)


def start_with_position(win: MainWindow, player: FakePlayer, position: float = 3735.0) -> None:
    """Put the fake player into a resumable mid-film state."""
    player.state["playlist"] = 800
    player.state["duration"] = 8040.0
    player.set_position(position)


def test_first_playback_attaches_the_player_once(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._on_play()  # already attached: a second attach would lose the window
    assert win._player_attached is True
    attaches = [call for call in player.calls if call[0] == "attach"]
    assert len(attaches) == 1
    assert win._stack.currentIndex() == 1  # the video page is showing


def test_play_pauses_the_drive_monitor_and_home_resumes_it(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert mon.playing == [True]
    assert win._resume_timer.isActive()
    win._go_home()
    assert mon.playing == [True, False]
    assert win._resume_timer.isActive() is False
    assert win._stack.currentIndex() == 0


def test_keys_only_reach_the_player_during_playback(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    press(win, Qt.Key.Key_Space)  # on the home page nothing happens
    assert not player.called("toggle_pause")
    win._on_play()
    press(win, Qt.Key.Key_Space)
    assert player.called("toggle_pause")
    press(win, Qt.Key.Key_Right)
    assert player.calls[-1] == ("seek_by", (10,))
    press(win, Qt.Key.Key_Left)
    assert player.calls[-1] == ("seek_by", (-10,))
    press(win, Qt.Key.Key_Up)
    assert player.calls[-1] == ("set_volume", (100,))  # clamped at the top


def test_backspace_goes_home_and_stops_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    press(win, Qt.Key.Key_Backspace)
    assert win._stack.currentIndex() == 0
    assert player.called("stop")
    assert mon.playing == [True, False]


def test_menu_pointer_is_forwarded_with_normalised_coordinates(
    qtbot: QtBot, tmp_path: Path
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    # The picture fills the 1920x1080 surface, so the middle is 0.5, 0.5.
    win._video.menu_pointer_requested.emit(QPoint(960, 540), True)
    assert player.calls[-1] == ("menu_command", ("mouse-click", 0.5, 0.5))
    win._video.menu_pointer_requested.emit(QPoint(0, 0), False)
    assert player.calls[-1] == ("menu_command", ("mouse-move", 0.0, 0.0))


def test_menu_keys_reach_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.menu_active_changed.emit(True)
    press(win, Qt.Key.Key_Left)
    assert player.calls[-1] == ("menu_command", ("left", None, None))
    press(win, Qt.Key.Key_Return)
    assert player.calls[-1] == ("menu_command", ("select", None, None))
    player.menu_active_changed.emit(False)
    press(win, Qt.Key.Key_Left)  # back to seeking
    assert player.calls[-1] == ("seek_by", (-10,))


def test_failed_shows_the_error_screen_and_closing_it_goes_home(
    qtbot: QtBot, tmp_path: Path
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()  # overlays only place while the window is visible
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.fail("This disc is encrypted. Playing it needs an AACS library.")
    assert win._stack.currentIndex() == 1
    assert win._video.message_overlay.isVisible()
    assert win._video.message_overlay.title == "This disc is encrypted"
    win._video.message_overlay.closed.emit()
    assert win._stack.currentIndex() == 0


def test_ended_goes_home_and_saves_the_position(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player, position=1000.0)
    player.end_playback()
    assert win._stack.currentIndex() == 0
    assert player.called("stop")
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 1000.0
    # The home page now offers the resume point.
    assert "Resume at" in win._home._play_button.text()


def test_ended_near_the_end_deletes_the_resume_entry(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player, position=8000.0)  # past 95 percent
    player.end_playback()
    assert win._resume.get("abc123") is None
    assert win._home._play_button.text() == "Play movie"  # nothing left to resume


def test_pause_saves_the_position(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)
    player.set_paused(True)
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0


def test_close_while_playing_saves_the_position(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)
    win.close()
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0
    assert player.called("shutdown")


def test_disc_menu_during_play_saves_then_loads_the_menu(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)
    win._video.menu_requested.emit()  # the More popup's "Disc menu"
    assert player.loaded == ("/disc", "menu", 0.0)
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0


def count_loads(player: FakePlayer) -> int:
    return sum(1 for call in player.calls if call[0] == "load_disc")


def test_disc_menu_from_a_menu_playback_uses_discnav_menu(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE3 C2: when the playback started with ``menu`` and its file has
    loaded, "Disc menu" sends ``discnav menu`` instead of opening the disc
    again, after saving the position."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    start_with_position(win, player)
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    assert ("menu_command", ("menu", None, None)) in player.calls
    assert count_loads(player) == 1  # the disc was not opened again
    assert win._menu_nav_timer.isActive()
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 3735.0


def test_disc_menu_fallback_reloads_the_menu_after_the_wait(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: after the wait no menu is active and the playlist is unchanged,
    so the menu is loaded again the old way."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    qtbot.waitUntil(lambda: count_loads(player) == 2, timeout=2000)
    assert player.loaded == ("/disc", "menu", 0.0)


def test_disc_menu_no_fallback_when_the_menu_became_active(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: ``discnav menu`` worked — a menu is active — so nothing reloads."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    player.state["menu_active"] = True
    qtbot.wait(200)
    assert count_loads(player) == 1


def test_disc_menu_no_fallback_when_the_playlist_changed(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: the playlist changed while waiting, so the old menu is not
    loaded over whatever is playing now."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    player.state["playlist"] = 802  # the menu command did something else
    qtbot.wait(200)
    assert count_loads(player) == 1


def test_disc_menu_before_the_file_loaded_reloads_the_menu(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: the fast path needs the file to have loaded; before that the
    menu is loaded the old way."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()  # no mark_loaded(): the disc is still opening
    win._video.menu_requested.emit()
    assert count_loads(player) == 2
    assert player.loaded == ("/disc", "menu", 0.0)
    assert not win._menu_nav_timer.isActive()


def test_leaving_the_page_cancels_the_menu_check(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: leaving the page cancels the check; nothing loads afterwards."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    win._go_home()
    assert not win._menu_nav_timer.isActive()
    qtbot.wait(200)
    assert count_loads(player) == 1


def test_starting_something_else_cancels_the_menu_check(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: starting a movie cancels the check; the menu is not loaded
    over it afterwards."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    win._on_play()  # a movie start cancels the check
    assert player.loaded == ("/disc", "longest", 0.0)
    qtbot.wait(200)
    assert count_loads(player) == 2


def test_disc_removal_cancels_the_menu_check(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: the disc is gone, so the check is cancelled with it."""
    monkeypatch.setattr(main_window, "MENU_NAV_TIMEOUT_MS", 60)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    player.mark_loaded()
    player.state["playlist"] = 801
    win._video.menu_requested.emit()
    mon.disc_removed.emit("/disc")
    assert not win._menu_nav_timer.isActive()
    qtbot.wait(200)
    assert count_loads(player) == 1


def test_resume_disabled_hides_the_button_and_skips_saving(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    win._settings.resume_enabled = False
    mon.disc_ready.emit(make_disc())
    assert win._home._play_button.text() == "Play movie"
    win._on_play()
    assert player.loaded == ("/disc", "longest", 0.0)  # no resume despite the entry
    start_with_position(win, player)
    win._go_home()
    assert win._resume.get("abc123").position == 3735.0  # the entry was left alone


def test_passthrough_disables_the_volume_slider(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.passthrough = True
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert win._video.bottom_bar._volume_slider.isEnabled() is False
    assert "receiver" in win._video.bottom_bar._volume_slider.toolTip()


def test_deinterlace_and_quality_reach_the_player_and_settings(
    qtbot: QtBot, tmp_path: Path
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._video._on_more_deinterlace("yes")
    assert player.calls[-1] == ("set_deinterlace", ("yes",))
    assert win._settings.deinterlace == "yes"
    win._video._on_more_quality("performance")
    assert player.calls[-1] == ("apply_quality", ("performance",))
    assert win._settings.quality == "performance"


def test_mute_toggles(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._video.mute_requested.emit()
    assert player.calls[-1] == ("set_muted", (True,))
    win._video.mute_requested.emit()
    assert player.calls[-1] == ("set_muted", (False,))


def test_bdj_notice_reaches_the_video_page(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()  # overlays only place while the window is visible
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.log_line.emit("warn", "", "The disc uses BD-J menus but no Java runtime was found.")
    assert win._video.message_overlay.isVisible()
    assert win._video.message_overlay.title == "Menu needs Java"


# --- Phase 6: settings dialog, playback info, HDR hint, power quality ----------


def test_home_settings_icon_opens_the_dialog(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    assert win._settings_dialog is not None
    assert win._settings_dialog.isVisible()


def test_video_settings_item_opens_the_dialog(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win._video.settings_requested.emit()
    assert win._settings_dialog is not None
    assert win._settings_dialog.isVisible()


def test_reopening_settings_keeps_the_one_open_dialog(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    first = win._settings_dialog
    win._home.settings_requested.emit()
    assert win._settings_dialog is first


def test_dialog_quality_change_reaches_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    win._settings_dialog._quality_combo.setCurrentIndex(2)  # Performance
    assert player.calls[-1] == ("apply_quality", ("performance",))
    assert win._settings.quality == "performance"


def test_dialog_passthrough_reaches_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    win._settings_dialog._passthrough_check.setChecked(True)
    assert player.calls[-1] == ("set_passthrough", (True,))
    assert win._video.bottom_bar._volume_slider.isEnabled() is False


def test_dialog_brightness_reaches_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    win._settings_dialog._brightness_slider.setValue(400)
    assert player.calls[-1] == ("set_subtitle_brightness", (400,))


def test_dialog_saves_on_close(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    win._settings_dialog._audio_language.setText("en")
    win._settings_dialog.close()
    saved = json.loads((paths.data_dir() / "settings.json").read_text())
    assert saved["audio_language"] == "en"


def test_playback_info_toggles_the_stats_panel(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()  # overlays only place while the window is visible
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert win._video.stats_panel._player is player
    win._video.playback_info_requested.emit()
    assert win._video.stats_panel.isVisible()
    win._video.playback_info_requested.emit()
    assert not win._video.stats_panel.isVisible()


def test_hdr_hint_shows_once(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()  # overlays only place while the window is visible
    mon.disc_ready.emit(make_disc())
    win._on_play()
    video = {"gamma": "pq", "target_gamma": "srgb"}
    player.state["video"] = video
    player.video_info_changed.emit(video)
    assert win._video.message_overlay.isVisible()
    assert win._video.message_overlay.title == stats.HDR_HINT_TITLE
    assert win._video.message_overlay.detail == stats.HDR_HINT
    assert win._settings.hdr_hint_shown is True
    win._video.message_overlay.closed.emit()
    video_again = {"gamma": "pq", "target_gamma": "srgb"}
    player.state["video"] = video_again
    player.video_info_changed.emit(video_again)
    assert not win._video.message_overlay.isVisible()  # once ever, not per session


def test_hdr_hint_is_persisted(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    video = {"gamma": "pq", "target_gamma": "srgb"}
    player.state["video"] = video
    player.video_info_changed.emit(video)
    saved = json.loads((paths.data_dir() / "settings.json").read_text())
    assert saved["hdr_hint_shown"] is True


def test_hdr_hint_not_shown_for_hdr_output(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    video = {"gamma": "pq", "target_gamma": "pq"}
    player.state["video"] = video
    player.video_info_changed.emit(video)
    assert not win._video.message_overlay.isVisible()
    assert win._settings.hdr_hint_shown is False


def test_subtitles_on_by_default_applies_once(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.subtitles_on = True
    mon.disc_ready.emit(make_disc())
    win._on_play()
    tracks = [{"id": 1, "type": "audio", "selected": True}, {"id": 4, "type": "sub", "lang": "en"}]
    player.tracks_changed.emit(tracks)
    assert player.calls[-1] == ("set_subtitle", (4,))
    player.tracks_changed.emit(tracks)
    assert sum(1 for call in player.calls if call[0] == "set_subtitle") == 1


def test_subtitles_off_by_default_does_nothing(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.tracks_changed.emit([{"id": 4, "type": "sub", "lang": "en"}])
    assert not any(call[0] == "set_subtitle" for call in player.calls)


def test_subtitles_prefer_the_preferred_language(qtbot: QtBot, tmp_path: Path) -> None:
    """B5: the configured language beats the first subtitle track."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.subtitles_on = True
    win._settings.subtitle_language = "en"
    mon.disc_ready.emit(make_disc())
    win._on_play()
    tracks = [
        {"id": 2, "type": "sub", "lang": "fr"},
        {"id": 4, "type": "sub", "lang": "eng"},
    ]
    player.tracks_changed.emit(tracks)
    assert player.calls[-1] == ("set_subtitle", (4,))


@pytest.mark.parametrize(("preferred", "lang"), [("en", "eng"), ("eng", "en")])
def test_two_and_three_letter_language_codes_match(
    qtbot: QtBot, tmp_path: Path, preferred: str, lang: str
) -> None:
    """B5: 2- and 3-letter codes match in either direction."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.subtitles_on = True
    win._settings.subtitle_language = preferred
    mon.disc_ready.emit(make_disc())
    win._on_play()
    tracks = [{"id": 2, "type": "sub", "lang": "fr"}, {"id": 5, "type": "sub", "lang": lang}]
    player.tracks_changed.emit(tracks)
    assert player.calls[-1] == ("set_subtitle", (5,))


def test_subtitles_wait_for_a_track_list(qtbot: QtBot, tmp_path: Path) -> None:
    """B5: a track list without subtitles must not mark the job done,
    so the choice is made once subtitle tracks arrive."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.subtitles_on = True
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.tracks_changed.emit([{"id": 1, "type": "audio", "selected": True}])
    assert not any(call[0] == "set_subtitle" for call in player.calls)
    assert win._subs_applied is False
    player.tracks_changed.emit(
        [{"id": 1, "type": "audio", "selected": True}, {"id": 4, "type": "sub", "lang": "en"}]
    )
    assert player.calls[-1] == ("set_subtitle", (4,))
    assert win._subs_applied is True


# --- UPDATE2 A3: no descriptive or commentary track --------------------------

AUDIO_TRACKS_A3 = [
    {"id": 1, "type": "audio", "lang": "eng", "src-id": 0x1011, "selected": True, "codec": "dts"},
    {"id": 2, "type": "audio", "lang": "eng", "src-id": 0x1012, "codec": "ac3"},
    {
        "id": 3,
        "type": "audio",
        "lang": "eng",
        "src-id": 0x1013,
        "codec": "truehd",
        "demux-channel-count": 6,
    },
]


def test_audio_choice_switches_to_the_multichannel_track(qtbot: QtBot, tmp_path: Path) -> None:
    """A3: the selected track is mono, so the first multichannel track of the
    same language in disc order takes over."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert player.calls[-1] == ("set_audio", (3,))
    assert win._audio_choice_done is True


def test_audio_choice_waits_for_the_playlist(qtbot: QtBot, tmp_path: Path) -> None:
    """A3: it runs until the playing title is known and a track is selected."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.tracks_changed.emit(AUDIO_TRACKS_A3)  # no playlist yet
    assert not any(call[0] == "set_audio" for call in player.calls)
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert player.calls[-1] == ("set_audio", (3,))


def test_audio_choice_runs_on_edition_change(qtbot: QtBot, tmp_path: Path) -> None:
    """A3: the playlist may only become known with the edition list, so the
    choice also runs when the editions change."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.tracks_changed.emit(AUDIO_TRACKS_A3)  # no playlist yet
    assert not any(call[0] == "set_audio" for call in player.calls)
    player.state["playlist"] = 801
    player.editions_changed.emit(
        [
            Edition(
                index=0,
                label="title: 1 (00:20:00) (00801.mpls)",
                name="title: 1",
                playlist=801,
                duration=1200.0,
            )
        ]
    )
    assert player.calls[-1] == ("set_audio", (3,))


def test_audio_choice_runs_once_per_playback(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert sum(1 for call in player.calls if call[0] == "set_audio") == 1


def test_audio_choice_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A3: the choice is logged with the language, codec and channels."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.state["playlist"] = 801
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert any(
        "audio choice" in record.getMessage()
        and "eng" in record.getMessage()
        and "Dolby TrueHD" in record.getMessage()
        and "5.1" in record.getMessage()
        for record in caplog.records
    )


def test_audio_choice_never_runs_for_the_menu_target(qtbot: QtBot, tmp_path: Path) -> None:
    """A1: while the disc menu drives the playback, no audio or subtitle
    track is chosen automatically — but a user choice still applies."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.subtitles_on = True
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_menu()
    assert player.loaded == ("/disc", "menu", 0.0)
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3 + [{"id": 4, "type": "sub", "lang": "en"}])
    assert not any(call[0] in ("set_audio", "set_subtitle") for call in player.calls)
    win._video.audio_selected.emit(2)  # the user picks a track in our popup
    assert player.calls[-1] == ("set_audio", (2,))


def test_audio_choice_never_runs_for_an_iso(qtbot: QtBot, tmp_path: Path) -> None:
    """A3: an ISO disc has no parsed titles, so nothing is chosen."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_iso())
    win._on_play()
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert not any(call[0] == "set_audio" for call in player.calls)


def test_audio_choice_never_runs_after_a_user_choice(qtbot: QtBot, tmp_path: Path) -> None:
    """A1/A3: a track the user picked always applies, and once picked, the
    automatic choice never runs again for this playback."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_audio_title(),)))
    win._on_play()
    player.state["playlist"] = 801
    win._video.audio_selected.emit(2)  # the user picks the commentary
    assert player.calls[-1] == ("set_audio", (2,))
    assert win._user_chosen_audio is True
    player.tracks_changed.emit(AUDIO_TRACKS_A3)
    assert sum(1 for call in player.calls if call[0] == "set_audio") == 1


def test_audio_choice_keeps_a_mono_film_on_its_mono_track(qtbot: QtBot, tmp_path: Path) -> None:
    """A3: a stereo commentary is not multichannel, so an old mono film
    stays on its mono track."""
    title = Title(
        playlist=801,
        duration=6000.0,
        clips=(),
        chapters=(),
        angles=1,
        video=(),
        audio=(
            AudioStream(codec="Dolby Digital", channels="Mono", language="eng", pid=0x1011),
            AudioStream(codec="Dolby Digital", channels="Stereo", language="eng", pid=0x1012),
        ),
        subtitles=(),
    )
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(title,)))
    win._on_play()
    player.state["playlist"] = 801
    player.tracks_changed.emit(AUDIO_TRACKS_A3[:2])
    assert not any(call[0] == "set_audio" for call in player.calls)


def test_start_with_menu_plays_the_menu(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.start_with_menu = True
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert player.loaded == ("/disc", "menu", 0.0)


def test_resume_wins_over_start_with_menu(qtbot: QtBot, tmp_path: Path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    win._settings.start_with_menu = True
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert player.loaded == ("/disc", "mpls/00800", 3730.0)


def test_power_sync_applies_performance_on_battery(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win._sync_auto_quality()
    assert player.calls[-1] == ("apply_quality", ("performance",))
    win._sync_auto_quality()  # the state did not change: nothing new is applied
    assert sum(1 for call in player.calls if call[0] == "apply_quality") == 1


def test_power_sync_applies_quality_on_ac(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win._sync_auto_quality()
    monkeypatch.setattr(winapi, "on_battery", lambda: False)
    win._sync_auto_quality()
    assert player.calls[-1] == ("apply_quality", ("quality",))


def test_power_sync_leaves_explicit_quality_alone(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._settings.quality = "performance"
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win._sync_auto_quality()
    assert not any(call[0] == "apply_quality" for call in player.calls)


def test_power_timer_runs_while_the_window_runs(qtbot: QtBot, tmp_path: Path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    win.start()
    assert win._power_timer.isActive()
    win.shutdown()
    assert not win._power_timer.isActive()


# --- Phase 12, FIXES B7: the "auto" quality choice ----------------------------


def test_auto_quality_is_resolved_before_the_player_sees_it(qtbot: QtBot, tmp_path: Path) -> None:
    """B7: "auto" is resolved to the preset the power state asks for;
    the player never sees the word "auto"."""
    win, player, _ = make_window(qtbot, tmp_path)
    win._on_quality_selected("auto")
    assert player.calls[-1] == ("apply_quality", ("quality",))  # on AC power
    assert win._settings.quality == "auto"
    assert win._auto_preset == "quality"


def test_auto_quality_uses_the_battery_state(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win._on_quality_selected("auto")
    assert player.calls[-1] == ("apply_quality", ("performance",))
    assert win._auto_preset == "performance"


def test_auto_quality_choice_is_not_applied_twice(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B7: the power timer must not re-apply what the choice already applied."""
    win, player, _ = make_window(qtbot, tmp_path)
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win._on_quality_selected("auto")
    win._sync_auto_quality()
    assert sum(1 for call in player.calls if call[0] == "apply_quality") == 1


def test_explicit_quality_choice_clears_the_auto_preset(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._on_quality_selected("performance")
    assert player.calls[-1] == ("apply_quality", ("performance",))
    assert win._auto_preset is None


def test_battery_state_counts_at_startup(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B7: a laptop on battery starts on the performance preset."""
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    win, _, _ = make_window(qtbot, tmp_path)
    assert win._auto_preset == "performance"


# --- Phase 12, FIXES B8: ISO titles come from the player's editions --------


def test_iso_titles_come_from_the_editions(qtbot: QtBot, tmp_path: Path) -> None:
    """B8: an ISO disc builds its title list from the editions that arrive
    with the first playback, and keeps them on the home page."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_iso())
    player.editions_changed.emit(make_editions())
    assert win._disc is not None
    assert win._disc.disc_id == "iso123"  # the same disc, now with titles
    assert [title.playlist for title in win._disc.titles] == [1, 800]
    assert "1 h 52 min" in win._home._facts.text()  # the longest title
    win._home._all_titles_button.click()
    assert win._home._title_list.count() == 2  # "Disc Menu" is not a title
    assert not win._home._titles_pending.isVisible()


def test_editions_do_not_replace_parsed_titles(qtbot: QtBot, tmp_path: Path) -> None:
    """B8: a folder disc keeps the titles the scanner parsed."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(titles=(make_title(playlist=801),)))
    player.editions_changed.emit(make_editions())
    assert [title.playlist for title in win._disc.titles] == [801]


def test_editions_without_a_disc_are_ignored(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    player.editions_changed.emit(make_editions())
    assert win._disc is None


def test_titles_from_editions_skip_incomplete_entries() -> None:
    """B8: only editions with a playlist and a duration become titles."""
    editions = [
        Edition(index=0, label="t", name="t", playlist=5, duration=None),
        Edition(index=1, label="t", name="t", playlist=None, duration=60.0),
        Edition(index=2, label="t", name="t", playlist=7, duration=60.0),
        "not an edition",
    ]
    titles = main_window._titles_from_editions(editions)
    assert [title.playlist for title in titles] == [7]
    assert titles[0].duration == 60.0


# --- Phase 12, FIXES B9: opening another source during playback --------------


def test_scan_during_playback_leaves_playback_first(qtbot: QtBot, tmp_path: Path) -> None:
    """B9: dropping another source while a movie plays would replace the
    current disc without stopping, so the wrong position would be saved.
    ``scan()`` leaves playback properly first."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player, position=1000.0)
    win.scan("/other")
    assert win._stack.currentIndex() == 0  # the home page is showing again
    assert player.called("stop")
    assert win._resume_timer.isActive() is False
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.position == 1000.0  # the saved position is the right one
    assert mon.scan_requests == ["/other"]


def test_disc_inserted_is_ignored_during_playback(qtbot: QtBot, tmp_path: Path) -> None:
    """B9: an automatic insert event must not interrupt the movie."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    mon.scan_requests.clear()
    mon.disc_inserted.emit("F:\\")
    assert mon.scan_requests == []
    assert win._stack.currentIndex() == 1  # still on the video page
    assert player.called("stop") is False


def test_scan_without_playback_scans_normally(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.scan("/disc")
    assert mon.scan_requests == ["/disc"]
    assert win._stack.currentIndex() == 0


# --- Phase 12, FIXES B10: slider values are remembered ----------------------


def test_volume_is_stored_and_saved_after_a_second(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B10: the volume slider updates ``Settings`` and the file is saved
    1 s after the last change, not on every step of the slider."""
    saves: list[int] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: saves.append(1))
    win, player, _ = make_window(qtbot, tmp_path)
    slider = win._video.bottom_bar._volume_slider
    slider.setValue(60)
    slider.setValue(50)
    slider.setValue(40)
    assert win._settings.volume == 40
    assert player.calls[-1] == ("set_volume", (40,))
    assert saves == []  # the steps alone never save
    qtbot.waitUntil(lambda: len(saves) == 1, timeout=3000)


def test_volume_is_saved_when_closing(qtbot: QtBot, tmp_path: Path) -> None:
    """B10: closing the window flushes a pending volume change."""
    win, player, _ = make_window(qtbot, tmp_path)
    win._video.bottom_bar._volume_slider.setValue(35)
    win.close()
    saved = json.loads((paths.data_dir() / "settings.json").read_text())
    assert saved["volume"] == 35


def test_volume_keys_update_the_stored_value(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B10: the Up/Down volume keys go through the same storage."""
    saves: list[int] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: saves.append(1))
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._video._change_volume(-25)  # 100 -> 75
    assert win._settings.volume == 75
    assert player.calls[-1] == ("set_volume", (75,))
    qtbot.waitUntil(lambda: len(saves) == 1, timeout=3000)


def test_subtitle_brightness_is_stored_and_saved(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B10, A6: the brightness slider in the More popup updates ``Settings``
    and saves 1 s after the last change."""
    saves: list[int] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: saves.append(1))
    win, player, _ = make_window(qtbot, tmp_path)
    popup = win._video.more_popup
    popup.refresh("auto", "auto", 150)
    assert popup.brightness_slider is not None
    popup.brightness_slider.setValue(300)
    popup.brightness_slider.setValue(400)
    assert win._settings.subtitle_brightness == 400
    assert player.calls[-1] == ("set_subtitle_brightness", (400,))
    assert saves == []
    qtbot.waitUntil(lambda: len(saves) == 1, timeout=3000)


def test_dialog_brightness_is_not_saved_on_every_step(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B10: the settings dialog's brightness slider also saves 1 s after the
    last change, and the dialog's close saves whatever is pending."""
    saves: list[int] = []
    monkeypatch.setattr(main_window, "save_settings", lambda _s: saves.append(1))
    win, player, _ = make_window(qtbot, tmp_path)
    win._home.settings_requested.emit()
    assert win._settings_dialog is not None
    win._settings_dialog._brightness_slider.setValue(200)
    win._settings_dialog._brightness_slider.setValue(500)
    assert win._settings.subtitle_brightness == 500
    assert saves == []
    win._settings_dialog.close()  # closing saves the pending change
    assert saves == [1]


# --- Phase 13, FIXES C2: the PC stays awake only while the movie plays -----


def make_awake_recorder(
    monkeypatch: pytest.MonkeyPatch,
) -> list[bool]:
    """Record every ``winapi.keep_awake`` call."""
    calls: list[bool] = []
    monkeypatch.setattr(winapi, "keep_awake", lambda active: calls.append(active))
    return calls


def test_keep_awake_is_held_while_playing_and_released_on_pause(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: playing holds the awake request; pausing releases it, resuming
    holds it again."""
    calls = make_awake_recorder(monkeypatch)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert calls == [True]
    player.set_paused(True)
    assert calls == [True, False]
    player.set_paused(False)
    assert calls == [True, False, True]


def test_keep_awake_is_released_on_stop_error_and_end(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: going home (stop), an error and the end of the movie all
    release the request."""
    calls = make_awake_recorder(monkeypatch)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._go_home()
    assert calls[-1] is False
    win._on_play()
    player.fail("This disc is encrypted.")
    assert calls[-1] is False
    win._on_play()
    start_with_position(win, player, position=1000.0)
    player.end_playback()
    assert calls[-1] is False


def test_keep_awake_is_released_on_close(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: closing the window releases the request."""
    calls = make_awake_recorder(monkeypatch)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win.close()
    assert calls[-1] is False


def test_file_loaded_holds_the_pc_awake(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2/C7: FILE_LOADED confirms the movie is playing, so the request is
    held there too — and only while the video page is showing."""
    calls = make_awake_recorder(monkeypatch)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    calls.clear()
    player.mark_loaded()
    assert calls == [True]
    win._go_home()
    calls.clear()
    player.mark_loaded()  # a stale load event after leaving playback: nothing
    assert calls == []


# --- Phase 13, FIXES C4: the drive picker ----------------------------------


def test_drive_picker_tracks_drives_that_hold_a_disc(qtbot: QtBot, tmp_path: Path) -> None:
    """C4: a drive joins the picker when its disc is inserted, and the
    picker appears once more than one drive holds a disc."""
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    assert win._home._drive_picker.count() == 1
    assert win._home._drive_picker.isHidden()  # one drive: no picker
    mon.disc_inserted.emit("F:\\")
    assert win._home._drive_picker.count() == 2
    assert not win._home._drive_picker.isHidden()
    assert mon.scan_requests == ["E:\\", "F:\\"]  # both drives still scan


def test_drive_picker_selection_matches_the_disc_on_screen(qtbot: QtBot, tmp_path: Path) -> None:
    """C4: the picker selects the drive the disc on screen came from, even
    though the scanner writes ``E:`` and the monitor writes ``E:\\``. The
    re-selection must not start another scan."""
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    mon.disc_inserted.emit("F:\\")
    mon.disc_ready.emit(make_disc(device="E:"))  # the scanner's format
    picker = win._home._drive_picker
    assert picker.currentText() == "E:\\"
    assert mon.scan_requests == ["E:\\", "F:\\"]


def test_drive_picker_drops_an_ejected_drive(qtbot: QtBot, tmp_path: Path) -> None:
    """C4: ejecting takes the drive out of the picker; ejecting the drive
    the disc came from also clears the disc and the selection."""
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    mon.disc_inserted.emit("F:\\")
    mon.disc_ready.emit(make_disc(device="E:"))
    mon.disc_removed.emit("F:\\")
    picker = win._home._drive_picker
    assert picker.count() == 1
    assert picker.isHidden()  # one drive left: no picker
    assert win._disc is not None  # the disc on screen stays
    mon.disc_removed.emit("E:\\")
    assert win._disc is None
    assert picker.count() == 0


def test_a_disc_from_nowhere_selects_no_drive(qtbot: QtBot, tmp_path: Path) -> None:
    """C4: a disc that did not come from a drive leaves nothing selected."""
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    mon.disc_inserted.emit("F:\\")
    mon.disc_ready.emit(make_disc())  # the default device is "/disc"
    picker = win._home._drive_picker
    assert picker.currentIndex() == -1
    assert not picker.isHidden()  # two drives still hold discs


# --- Phase 13, FIXES C5: failed scans are not silent ------------------------


def test_scan_failure_shows_its_message(qtbot: QtBot, tmp_path: Path) -> None:
    """C5: a failed scan shows why on the home page, above the Open
    buttons, and the next disc clears it."""
    win, _, mon = make_window(qtbot, tmp_path)
    win.scan("/disc")
    mon.scan_failed.emit("The disc could not be read.")
    assert win._home._scan_error.text() == "The disc could not be read."
    assert not win._home._scan_error.isHidden()
    assert win._disc is None
    assert win._home._empty_message.text() == "Insert a Blu-ray disc"
    mon.disc_ready.emit(make_disc())  # the next disc clears the error
    assert win._home._scan_error.isHidden()


# --- Phase 13, FIXES C7: planned features get real callers -------------------


def test_titles_from_editions_skip_the_disc_menu() -> None:
    """C7: the Disc Menu is never a title, even when mpv gives that
    edition a playlist and a duration."""
    editions = [
        Edition(index=0, label="Disc Menu", name="Disc Menu", playlist=9, duration=60.0),
        Edition(index=1, label="t", name="t", playlist=7, duration=60.0),
    ]
    titles = main_window._titles_from_editions(editions)
    assert [title.playlist for title in titles] == [7]


def test_resume_saves_the_current_playlist(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C7: the saved playlist is what the player reports as the current
    one — ``current_playlist()`` — not a field copied earlier."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    start_with_position(win, player)  # the state carries playlist 800
    monkeypatch.setattr(player, "current_playlist", lambda: 42)
    win._go_home()
    entry = win._resume.get("abc123")
    assert entry is not None
    assert entry.playlist == 42


@pytest.mark.parametrize(
    ("preferred", "lang", "expected"),
    [
        ("ja", "jpn", True),
        ("es", "spa", True),
        ("de", "ger", True),
        ("de", "deu", True),
        ("ger", "deu", True),
        ("zh", "chi", True),
        ("SV", "swe", True),
        ("Japanese", "jpn", True),
        ("en-US", "eng", True),
        ("xx", "xx", True),
        ("es", "est", False),
        ("en", "jpn", False),
        ("", "eng", False),
        ("en", None, False),
    ],
)
def test_language_codes_match_by_language(preferred: str, lang: object, expected: bool) -> None:
    """The two- and three-letter codes of a language often share no prefix."""
    assert main_window._language_matches(preferred, lang) is expected


def test_closing_after_loading_another_disc_keeps_its_resume_empty(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """The player may still hold the last movie's position once it stopped."""
    player = FakePlayer()
    store = ResumeStore(tmp_path / "resume.json")
    win = MainWindow(player, Settings(), resume_store=store, monitor=StubMonitor())
    qtbot.addWidget(win)
    win.show_disc(make_disc(disc_id="first"))
    win._on_play()
    win._go_home()
    stale = {"position": 3000.0, "duration": 7200.0, "menu_active": False}
    player.snapshot = lambda: dict(stale)  # type: ignore[method-assign]
    player.current_playlist = lambda: 800  # type: ignore[method-assign]
    win.show_disc(make_disc(disc_id="second"))
    win.close()
    assert store.get("second") is None


# --- Phase 18, UPDATE2 B1: the opening message --------------------------------


def test_opening_message_shows_while_the_disc_opens(qtbot: QtBot, tmp_path: Path) -> None:
    """B1: from load_disc until file_loaded the message overlay says what is
    happening, and the file loading ends it."""
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()
    mon.disc_ready.emit(make_disc())
    win._on_play()
    qtbot.waitUntil(lambda: win._video.message_overlay.isVisible(), timeout=2000)
    assert win._video.message_overlay.title == "Opening the disc"
    assert win._video.message_overlay.detail == "This can take up to a minute."
    player.mark_loaded()
    assert not win._video.message_overlay.isVisible()


def test_opening_message_back_button_goes_home(qtbot: QtBot, tmp_path: Path) -> None:
    """B1: the Back button on the opening message returns to the home page
    and stops the player."""
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._video._on_opening_show()
    win._video.message_overlay.closed.emit()
    assert win._stack.currentIndex() == 0
    assert player.called("stop")


def test_no_opening_message_when_the_file_loads_fast(qtbot: QtBot, tmp_path: Path) -> None:
    """B1: a disc that opens within half a second never flashes the message."""
    win, player, mon = make_window(qtbot, tmp_path)
    win.show()
    mon.disc_ready.emit(make_disc())
    win._on_play()
    player.mark_loaded()
    qtbot.wait(700)
    assert not win._video.message_overlay.isVisible()


# --- Phase 18, UPDATE2 B3: no second scan of the same disc -------------------


def test_an_insert_event_does_not_rescan_a_disc_being_scanned(qtbot: QtBot, tmp_path: Path) -> None:
    """B3: the initial-path scan is still in flight when the monitor notices
    the same disc; the insert event must not start a second scan."""
    win, _, mon = make_window(qtbot, tmp_path, initial_path="E:\\")
    win.start()
    assert mon.scan_requests == ["E:\\"]
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == ["E:\\"]


def test_a_disc_on_screen_is_not_scanned_again(qtbot: QtBot, tmp_path: Path) -> None:
    """B3: the disc has just been scanned and is on screen; neither the
    insert event nor a re-pick of the same source starts a new scan."""
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    mon.disc_ready.emit(make_disc(device="E:"))
    mon.scan_requests.clear()
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == []
    win.scan("E:\\")
    assert mon.scan_requests == []


def test_a_failed_scan_can_be_retried(qtbot: QtBot, tmp_path: Path) -> None:
    """B3: the pending path is cleared when the result arrives, so a disc
    that failed to scan is scanned again on the next event."""
    win, _, mon = make_window(qtbot, tmp_path)
    win.scan("E:\\")
    mon.scan_failed.emit("bad disc")
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == ["E:\\", "E:\\"]


def test_a_different_source_is_scanned_while_one_is_in_flight(qtbot: QtBot, tmp_path: Path) -> None:
    """B3: the skip is per source — another disc still scans."""
    win, _, mon = make_window(qtbot, tmp_path)
    win.scan("E:\\")
    win.scan("F:\\")
    assert mon.scan_requests == ["E:\\", "F:\\"]


def test_a_disc_swapped_during_a_scan_is_scanned(qtbot: QtBot, tmp_path: Path) -> None:
    """Ejecting during a scan ends the wait for it, so the next disc in the
    same drive is scanned instead of being taken for the first one."""
    win, _, mon = make_window(qtbot, tmp_path)
    win.scan("E:\\")
    mon.disc_removed.emit("E:\\")
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == ["E:\\", "E:\\"]


# --- Phase 24, UPDATE3 Part B: the app prepares the disc --------------------


def make_drive_disc(
    device: str = "E:",
    disc_id: str = "drive123",
    name: str = "Drive Disc",
    menu: MenuKind = MenuKind.HDMV,
) -> DiscInfo:
    """A disc from a drive — the one kind UPDATE3 B4 prepares."""
    return DiscInfo(
        kind=SourceKind.DRIVE,
        device=device,
        root=None,
        name=name,
        disc_id=disc_id,
        is_uhd=False,
        menu=menu,
        titles=(),
        encrypted=False,
    )


def test_a_scanned_drive_disc_is_prepared(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: a scan that puts a drive disc on the home page opens it in the
    background; the player is created first."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    assert ("prepare_disc", ("E:", "longest")) in player.calls
    assert player.called("attach")  # the player exists before the first Play
    assert win._stack.currentIndex() == 0  # the home page is still shown
    assert mon.playing == []  # drive detection is never paused


def test_preparing_never_calls_keep_awake(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4: preparing never calls keep_awake."""
    calls = make_awake_recorder(monkeypatch)
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    assert calls == []
    win._on_play()
    assert calls == [True]  # only the playback holds it


def test_the_player_is_created_once(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: the preparation creates the player; the first Play does not
    attach a second time."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_play()
    attaches = [call for call in player.calls if call[0] == "attach"]
    assert len(attaches) == 1
    assert win._player_attached is True


def test_a_failed_creation_prepares_nothing_and_play_tries_again(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    """B4: if the player cannot be created, nothing is prepared and the log
    says so; Play tries again."""
    win, player, mon = make_window(qtbot, tmp_path)
    attempts = [0]
    original_attach = player.attach

    def flaky_attach(window_id: int) -> None:
        attempts[0] += 1
        if attempts[0] == 1:
            raise OSError("no libmpv")
        original_attach(window_id)

    monkeypatch.setattr(player, "attach", flaky_attach)
    with caplog.at_level(logging.WARNING, logger="windowsbluray.ui.main_window"):
        mon.disc_ready.emit(make_drive_disc())
    assert not player.called("prepare_disc")
    assert win._player_attached is False
    assert any("could not be created" in record.getMessage() for record in caplog.records)
    win._on_play()  # Play tries again and succeeds
    assert win._player_attached is True
    assert player.called("load_disc")


def test_a_folder_and_an_iso_are_never_prepared(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: only a drive disc is prepared."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())  # a folder
    mon.disc_ready.emit(make_iso())  # an ISO
    assert not player.called("prepare_disc")


def test_no_preparing_with_the_setting_off(qtbot: QtBot, tmp_path: Path) -> None:
    """B9: with the setting off, exactly the phase-23 behaviour remains."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.prepare_discs = False
    mon.disc_ready.emit(make_drive_disc())
    assert not player.called("prepare_disc")
    assert not player.called("attach")


def test_no_preparing_while_the_video_page_is_shown(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: a disc is prepared only while the home page is shown."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())  # a folder disc is played
    win._on_play()
    assert win._stack.currentIndex() == 1
    mon.disc_ready.emit(make_drive_disc())  # a drive disc arrives during playback
    assert not player.called("prepare_disc")


def test_the_expected_target_comes_from_last_start(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: the target is what the user is expected to press."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.last_start = "menu"
    mon.disc_ready.emit(make_drive_disc())
    assert ("prepare_disc", ("E:", "menu")) in player.calls
    player.calls.clear()
    mon.disc_ready.emit(make_drive_disc(disc_id="other", device="F:"))
    assert ("prepare_disc", ("F:", "menu")) in player.calls
    player.calls.clear()
    mon.disc_ready.emit(make_disc(device="G:"))  # the same expectation, a folder
    assert not player.called("prepare_disc")


def test_a_java_menu_is_never_prepared(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: a Java menu runs its program behind the user's back, so nothing
    is prepared for it."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.last_start = "menu"
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    assert not player.called("prepare_disc")
    player.calls.clear()
    win._settings.start_with_menu = True
    win._settings.last_start = "movie"
    mon.disc_ready.emit(make_drive_disc(disc_id="bdj2", device="F:", menu=MenuKind.BDJ))
    assert not player.called("prepare_disc")


def test_start_with_menu_expects_the_menu(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: with start_with_menu on, the expectation is the menu too."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.start_with_menu = True
    mon.disc_ready.emit(make_drive_disc())
    assert ("prepare_disc", ("E:", "menu")) in player.calls


def test_a_resume_position_sets_the_prepare_target(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: for a movie start, a resume position means the title's mpls."""
    store = ResumeStore(tmp_path / "resume.json")
    store.record("drive123", 800, 1000.0, 8000.0, "Drive Disc")
    win, player, mon = make_window(qtbot, tmp_path, resume=store)
    mon.disc_ready.emit(make_drive_disc())
    assert ("prepare_disc", ("E:", "mpls/00800")) in player.calls


def test_the_home_buttons_remember_what_was_pressed(qtbot: QtBot, tmp_path: Path) -> None:
    """B4: Play movie, Resume and Start over store "movie"; the home page's
    Disc menu stores "menu"."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_menu()
    assert win._settings.last_start == "menu"
    win._go_home()
    win._on_play()
    assert win._settings.last_start == "movie"
    win._go_home()
    win._on_start_over()
    assert win._settings.last_start == "movie"
    # The choice is written to the settings file.
    assert json.loads((paths.settings_file()).read_text())["last_start"] == "movie"


def test_go_home_parks_a_prepared_drive_disc(qtbot: QtBot, tmp_path: Path) -> None:
    """B6: going back keeps a drive disc open — it parks instead of
    stopping."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_play()
    win._go_home()
    assert player.called("park")
    assert not player.called("stop")
    assert win._stack.currentIndex() == 0


def test_go_home_stops_a_folder_disc(qtbot: QtBot, tmp_path: Path) -> None:
    """B6: a folder disc is stopped as before."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    win._go_home()
    assert player.called("stop")
    assert not player.called("park")


def test_go_home_parks_a_menu_playback(qtbot: QtBot, tmp_path: Path) -> None:
    """0.2.1: a disc menu stays open too. Closing it ends the disc's Java
    program, and some discs cannot start it a second time."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_menu()
    win._go_home()
    assert player.called("park")
    assert not player.called("stop")


def take_over_on_load(player: FakePlayer, monkeypatch: pytest.MonkeyPatch, active: bool) -> None:
    """Make the fake answer ``load_disc`` as a takeover does: at once."""
    load = player.load_disc

    def load_disc(device: str, target: str, start: float = 0.0) -> None:
        load(device, target, start)
        player.state["menu_active"] = active
        player.mark_loaded()

    monkeypatch.setattr(player, "load_disc", load_disc)


def test_disc_menu_goes_from_a_kept_movie_to_the_menu(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0.2.1: Back during a movie that was started from the disc menu, then
    Disc menu: the menu is asked for, not only the movie continued."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_menu()
    win._go_home()
    take_over_on_load(player, monkeypatch, active=False)
    win._on_menu()
    assert ("menu_command", ("menu", None, None)) in player.calls
    assert win._menu_nav_timer.isActive()


def test_disc_menu_leaves_a_kept_movie_with_a_popup(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0.2.2: a popup over the paused movie looks like an active menu."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_menu()
    win._go_home()
    take_over_on_load(player, monkeypatch, active=True)
    player.state["duration"] = 8961.9
    win._on_menu()
    assert ("menu_command", ("menu", None, None)) in player.calls


def test_disc_menu_shows_a_kept_menu_as_it_was(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0.2.1: the kept disc is already in its menu, so nothing is sent."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_menu()
    win._go_home()
    take_over_on_load(player, monkeypatch, active=True)
    win._on_menu()
    assert not player.called("menu_command")


def test_disc_menu_sends_nothing_while_the_disc_opens(qtbot: QtBot, tmp_path: Path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_menu()
    assert not player.called("menu_command")


def test_resume_continues_a_movie_kept_open_from_the_menu(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0.2.1: the movie on screen before Back was started from the disc menu;
    Resume continues it instead of closing the menu's program."""
    store = ResumeStore(tmp_path / "resume.json")
    store.record("drive123", 800, 1000.0, 8000.0, "Drive Disc")
    win, player, mon = make_window(qtbot, tmp_path, resume=store)
    mon.disc_ready.emit(make_drive_disc(menu=MenuKind.BDJ))
    win._on_play()
    assert player.loaded is not None and player.loaded[1] == "mpls/00800"
    win._go_home()
    asked: list[tuple[str, int]] = []

    def holds(device: str, playlist: int) -> bool:
        asked.append((device, playlist))
        return True

    monkeypatch.setattr(player, "holds_menu_title", holds)
    win._on_play()
    assert asked == [("E:", 800)]
    assert player.loaded[1] == "menu"
    assert player.loaded[2] > 0


def test_go_home_stops_when_the_setting_is_off(qtbot: QtBot, tmp_path: Path) -> None:
    """B6/B9: with the setting off, going back stops as before."""
    win, player, mon = make_window(qtbot, tmp_path)
    win._settings.prepare_discs = False
    mon.disc_ready.emit(make_drive_disc())
    win._on_play()
    win._go_home()
    assert player.called("stop")
    assert not player.called("park")


def test_disc_removed_stops_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    """B7: the disc is removed, so whatever is prepared for it is let go."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    player.calls.clear()
    mon.disc_removed.emit("F:")  # another drive: nothing happens
    assert not player.called("stop")
    mon.disc_removed.emit("E:")
    assert player.called("stop")


def test_a_disc_swap_lets_go_of_the_old_and_prepares_the_new(qtbot: QtBot, tmp_path: Path) -> None:
    """B7 and the spec's disc-swap case: a disc is removed and a new one
    takes its place. The old prepared disc is let go (stop) and the new one
    is prepared."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc(device="E:", disc_id="old"))
    assert ("prepare_disc", ("E:", "longest")) in player.calls
    mon.disc_removed.emit("E:")  # the old disc is gone
    assert player.called("stop")
    player.calls.clear()
    mon.disc_ready.emit(make_drive_disc(device="E:", disc_id="new"))
    assert ("prepare_disc", ("E:", "longest")) in player.calls


def test_scanning_another_source_stops_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    """B7: another source is scanned, so a parked disc is let go."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    player.calls.clear()
    win.scan("F:\\")
    assert player.called("stop")
    assert mon.scan_requests == ["F:\\"]


def test_turning_the_setting_off_stops_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    """B7: when the setting is turned off, the prepared disc is let go."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    player.calls.clear()
    win._on_prepare_discs_changed(False)
    assert player.called("stop")
    player.calls.clear()
    win._on_prepare_discs_changed(True)  # turning it on lets go of nothing
    assert not player.called("stop")


def test_the_home_line_follows_the_player(qtbot: QtBot, tmp_path: Path) -> None:
    """B8: the player's prepared_changed drives the home page's line."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    player.prepared_changed.emit("opening")
    assert win._home._prepared_line.text() == "Getting the disc ready..."
    player.prepared_changed.emit("ready")
    assert win._home._prepared_line.text() == "Ready to play"
    player.prepared_changed.emit("")
    assert win._home._prepared_line.text() == ""


def test_the_buttons_stay_enabled_in_every_preparation_state(qtbot: QtBot, tmp_path: Path) -> None:
    """B8: all buttons stay enabled while a disc is prepared."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    for state in ("opening", "ready", ""):
        player.prepared_changed.emit(state)
        assert win._home._play_button.isEnabled()
        assert win._home._menu_button.isEnabled()
        assert win._home._all_titles_button.isEnabled()


def test_the_parked_disc_keeps_every_button_enabled(qtbot: QtBot, tmp_path: Path) -> None:
    """B6/B8 and the spec's "parked" state: after going home the disc is
    parked instead of stopped, the home page shows it is ready, and every
    button — Start over included, which a resume makes visible — stays
    enabled."""
    store = ResumeStore(tmp_path / "resume.json")
    store.record("drive123", 800, 1000.0, 8000.0, "Drive Disc")
    win, player, mon = make_window(qtbot, tmp_path, resume=store)
    mon.disc_ready.emit(make_drive_disc())
    assert not win._home._start_over_button.isHidden()  # the resume shows it
    win._on_play()  # playback starts on the drive disc
    win._go_home()  # the disc is parked instead of stopped
    assert player.called("park")
    # the parked disc is reported ready; every home button stays enabled
    player.prepared_changed.emit("ready")
    assert win._home._prepared_line.text() == "Ready to play"
    for button in (
        win._home._play_button,
        win._home._menu_button,
        win._home._all_titles_button,
        win._home._start_over_button,
    ):
        assert button.isEnabled()


# --- Phase 26, UPDATE3 D5: the session lines in app.log --------------------


def _session_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


def test_a_found_disc_is_logged_by_its_drive_letter(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """D5: a found disc is named by its drive letter, never a full path."""
    win, player, mon = make_window(qtbot, tmp_path)
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        mon.disc_ready.emit(make_drive_disc(device="E:\\"))
    assert any("disc found: E:" in line for line in _session_lines(caplog))


def test_a_found_folder_is_logged_by_its_last_name(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        mon.disc_ready.emit(make_disc(device="/disc"))
    assert any("disc found: disc" in line for line in _session_lines(caplog))


def test_a_removed_disc_is_logged_by_its_drive_letter(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        mon.disc_removed.emit("E:\\")
    assert any("disc removed: E:" in line for line in _session_lines(caplog))


def test_playing_a_movie_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """D5: the session names what the user started."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_play()
    assert any("started: movie" in line for line in _session_lines(caplog))


def test_resuming_a_movie_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_play()
    assert any("started: resume" in line for line in _session_lines(caplog))


def test_starting_over_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_start_over()
    assert any("started: start over" in line for line in _session_lines(caplog))


def test_starting_the_disc_menu_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_menu()
    assert any("started: menu" in line for line in _session_lines(caplog))


def test_starting_a_title_is_logged_with_its_number(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_title(make_title(playlist=801))
    assert any("started: title 00801" in line for line in _session_lines(caplog))


def test_the_disc_menu_during_play_is_logged_as_a_menu_start(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._on_disc_menu_during_play()
    assert any("started: menu" in line for line in _session_lines(caplog))


def test_the_menu_active_change_is_logged_and_still_reaches_the_page(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """D5: the session records the disc menu becoming active and not
    active; the video page still learns about it."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        player.menu_active_changed.emit(True)
        assert win._video._menu_active is True
        player.menu_active_changed.emit(False)
        assert win._video._menu_active is False
    lines = _session_lines(caplog)
    assert any("disc menu active" in line for line in lines)
    assert any("disc menu not active" in line for line in lines)


def test_going_back_to_the_home_page_is_logged(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._go_home()
    assert any("back to the home page" in line for line in _session_lines(caplog))


def test_no_home_line_when_the_page_was_already_home(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        win._go_home()  # the guard returns before anything happens
    assert not any("back to the home page" in line for line in _session_lines(caplog))


def test_a_shown_error_is_logged_with_its_title(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """D5: the session names the error the user sees — its title, and the
    full message never carries a path into the log line."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    with caplog.at_level(logging.INFO, logger="windowsbluray.ui.main_window"):
        player.fail("This disc is encrypted. Playing it needs an AACS library.")
    assert any("error shown: This disc is encrypted" in line for line in _session_lines(caplog))


# --- review of the third update ----------------------------------------------


def test_turning_preparing_off_during_a_movie_keeps_it_playing(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """The settings dialog also opens during playback."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_play()
    player.calls.clear()
    win._on_prepare_discs_changed(False)
    assert not player.called("stop")


def test_a_menu_that_came_back_ends_the_wait(qtbot: QtBot, tmp_path: Path) -> None:
    """The user returns to the menu and starts the same movie again within
    five seconds; the menu must not be loaded over it."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_menu()
    player.file_loaded.emit()
    win._on_disc_menu_during_play()
    assert win._menu_nav_timer.isActive()
    player.menu_active_changed.emit(True)
    player.menu_active_changed.emit(False)
    assert not win._menu_nav_timer.isActive()


def test_disc_menu_from_a_paused_movie_resumes(qtbot: QtBot, tmp_path: Path) -> None:
    """A paused player would never show the menu."""
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_drive_disc())
    win._on_menu()
    player.file_loaded.emit()
    player.set_paused(True)
    win._on_disc_menu_during_play()
    assert player.state["paused"] is False


def test_a_resume_position_wins_over_start_with_menu_when_preparing(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """Resume starts the movie even with "start with disc menu" on, so the
    movie is what must be prepared."""
    store = ResumeStore(tmp_path / "resume.json")
    store.record("drive123", 800, 1000.0, 8000.0, "Drive Disc")
    win, player, mon = make_window(qtbot, tmp_path, resume=store)
    win._settings.start_with_menu = True
    mon.disc_ready.emit(make_drive_disc())
    assert ("prepare_disc", ("E:", "mpls/00800")) in player.calls
