"""Tests for the main window (PLAN.md sections 8.2 and 9).

A stub drive monitor and a FakePlayer keep these tests off real threads, discs
and libmpv. They check geometry, the initial scan, and that the home page's
intents reach the player with the right arguments.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from pytestqt.qtbot import QtBot

from windowsbluray.disc.models import DiscInfo, MenuKind, SourceKind, Title
from windowsbluray.player.fake_player import FakePlayer
from windowsbluray.resume import ResumeStore
from windowsbluray.settings import Settings
from windowsbluray.ui import main_window
from windowsbluray.ui.main_window import MainWindow


class StubMonitor(QObject):
    """A DriveMonitor stand-in that records requests and emits on demand."""

    disc_inserted = Signal(str)
    disc_removed = Signal(str)
    disc_ready = Signal(object)
    scan_failed = Signal(str)
    scan_started = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.scan_requests: list[str] = []
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def request_scan(self, path: str) -> None:
        self.scan_requests.append(path)


def make_disc(device: str = "/disc", disc_id: str = "abc123", name: str = "Test Disc") -> DiscInfo:
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device=device,
        root=None,
        name=name,
        disc_id=disc_id,
        is_uhd=False,
        menu=MenuKind.HDMV,
        titles=(),
        encrypted=False,
    )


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


def make_window(
    qtbot: QtBot,
    tmp_path,
    *,
    player: FakePlayer | None = None,
    monitor: StubMonitor | None = None,
    resume: ResumeStore | None = None,
    initial_path: str | None = None,
    geometry: str = "",
):
    settings = Settings()
    settings.window_geometry = geometry
    p = player if player is not None else FakePlayer()
    m = monitor if monitor is not None else StubMonitor()
    r = resume if resume is not None else ResumeStore(tmp_path / "resume.json")
    win = MainWindow(p, settings, resume_store=r, initial_path=initial_path, monitor=m)
    qtbot.addWidget(win)
    return win, p, m


# --- geometry --------------------------------------------------------------


def test_default_geometry_and_minimum(qtbot: QtBot, tmp_path) -> None:
    win, _, _ = make_window(qtbot, tmp_path)
    assert win.width() == 1180
    assert win.height() == 720
    assert win.minimumWidth() == 800
    assert win.minimumHeight() == 500


def test_restores_saved_geometry(qtbot: QtBot, tmp_path) -> None:
    win, _, _ = make_window(qtbot, tmp_path, geometry="100,50,900,600")
    assert win.width() == 900
    assert win.height() == 600


def test_bad_geometry_falls_back_to_default(qtbot: QtBot, tmp_path) -> None:
    win, _, _ = make_window(qtbot, tmp_path, geometry="a,b,c,d")
    assert win.width() == 1180
    assert win.height() == 720


# --- startup ---------------------------------------------------------------


def test_start_scans_the_initial_path(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path, initial_path="/disc")
    win.start()
    assert mon.started
    assert mon.scan_requests == ["/disc"]
    assert win._home._empty_message.text() == "Reading disc..."


def test_bdj_ready_comes_from_settings(qtbot: QtBot, tmp_path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    settings = Settings()
    settings.java_home = ""
    settings.bdj_jar = ""
    win = MainWindow(FakePlayer(), settings, resume_store=resume, monitor=StubMonitor())
    qtbot.addWidget(win)
    assert win._home.bdj_ready is False
    settings.java_home = "C:\\java"
    settings.bdj_jar = "C:\\bdj.jar"
    win2 = MainWindow(FakePlayer(), settings, resume_store=resume, monitor=StubMonitor())
    qtbot.addWidget(win2)
    assert win2._home.bdj_ready is True


# --- disc state and playback ---------------------------------------------


def test_disc_ready_shows_the_disc(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    info = make_disc()
    mon.disc_ready.emit(info)
    assert win._disc is info
    assert win._home._disc_name.text() == "Test Disc"
    assert win._home._stack.currentIndex() == 1


def test_disc_ready_shows_resume(qtbot: QtBot, tmp_path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, _, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    assert win._home._play_button.text() == "Resume at 1:02:15"


def test_play_without_resume_uses_longest(qtbot: QtBot, tmp_path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(device="/disc"))
    win._on_play()
    assert player.loaded == ("/disc", "longest", 0.0)


def test_play_with_resume_uses_the_saved_position(qtbot: QtBot, tmp_path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    win._on_play()
    assert player.loaded == ("/disc", "mpls/00800", 3730.0)


def test_start_over_ignores_resume(qtbot: QtBot, tmp_path) -> None:
    resume = ResumeStore(tmp_path / "resume.json")
    resume.record("abc123", 800, 3735.0, 8040.0, "Test")
    win, player, mon = make_window(qtbot, tmp_path, resume=resume)
    mon.disc_ready.emit(make_disc())
    win._on_start_over()
    assert player.loaded == ("/disc", "longest", 0.0)


def test_menu_plays_the_menu(qtbot: QtBot, tmp_path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_menu()
    assert player.loaded == ("/disc", "menu", 0.0)


def test_title_plays_its_playlist(qtbot: QtBot, tmp_path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    win._on_title(make_title(playlist=801))
    assert player.loaded == ("/disc", "mpls/00801", 0.0)


def test_play_without_a_disc_does_nothing(qtbot: QtBot, tmp_path) -> None:
    win, player, _ = make_window(qtbot, tmp_path)
    win._on_play()
    assert player.loaded is None


# --- drive events ---------------------------------------------------------


def test_scan_failed_clears_the_disc(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc())
    mon.scan_failed.emit("bad disc")
    assert win._disc is None
    assert win._home._stack.currentIndex() == 0


def test_disc_inserted_scans_the_drive(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_inserted.emit("E:\\")
    assert mon.scan_requests == ["E:\\"]


def test_disc_removed_clears_the_current_disc(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    mon.disc_ready.emit(make_disc(device="E:\\"))
    mon.disc_removed.emit("E:\\")
    assert win._disc is None


def test_drive_selected_scans(qtbot: QtBot, tmp_path) -> None:
    win, _, mon = make_window(qtbot, tmp_path)
    win._home.drive_selected.emit("F:\\")
    assert mon.scan_requests == ["F:\\"]


# --- shutdown and geometry saving ----------------------------------------


def test_shutdown_stops_monitor_and_player(qtbot: QtBot, tmp_path) -> None:
    win, player, mon = make_window(qtbot, tmp_path)
    win.shutdown()
    assert mon.stopped
    assert player.called("stop")
    assert player.called("shutdown")


def test_save_geometry_updates_settings(qtbot: QtBot, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main_window, "save_settings", lambda _s: None)
    win, _, _ = make_window(qtbot, tmp_path)
    win.resize(900, 600)
    win._save_geometry()
    parts = win._settings.window_geometry.split(",")
    assert parts[2] == "900"
    assert parts[3] == "600"
