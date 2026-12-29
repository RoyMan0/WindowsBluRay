"""Tests for the UI startup helpers in ``__main__`` (PLAN.md section 9).

``--demo`` must build a FakePlayer-backed window with an invented disc and work
on Linux with no libmpv. The real player must raise ``RuntimeMissing`` when
libmpv is absent, which ``main`` turns into exit code 1 and a dialog.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from windowsbluray import __main__ as entry
from windowsbluray import paths, runtime, winapi
from windowsbluray.disc.models import MenuKind, SourceKind
from windowsbluray.player.fake_player import FakePlayer
from windowsbluray.settings import Settings


@pytest.fixture(autouse=True)
def hermetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep settings, resume and logs inside the temp folder."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


# --- argument parsing ------------------------------------------------------


def test_parse_start_args() -> None:
    assert entry._parse_start_args(["--demo"]) == (True, False, None)
    assert entry._parse_start_args(["--safe-video", "/disc"]) == (False, True, "/disc")
    assert entry._parse_start_args([]) == (False, False, None)
    assert entry._parse_start_args(["/disc", "--demo"]) == (True, False, "/disc")


# --- the demo disc ---------------------------------------------------------


def test_demo_disc_is_a_complete_invented_disc() -> None:
    disc = entry._demo_disc()
    assert disc.name == "Demo Disc"
    assert disc.is_uhd is True
    assert disc.menu is MenuKind.HDMV
    assert disc.kind is SourceKind.FOLDER
    assert len(disc.titles) == 1


# --- window creation -------------------------------------------------------


def test_demo_window_uses_fake_player_and_shows_the_disc(qtbot: QtBot) -> None:
    app, window = entry._create_window(["--demo"], Settings())
    qtbot.addWidget(window)
    assert isinstance(window._player, FakePlayer)
    assert window._disc is not None
    assert window._home._disc_name.text() == "Demo Disc"
    assert app.applicationName() == "WindowsBluRay"


def test_real_player_raises_when_libmpv_is_missing(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_missing(settings: Settings) -> Path:
        raise runtime.RuntimeMissing("libmpv was not found.")

    monkeypatch.setattr(runtime, "prepare", raise_missing)
    with pytest.raises(runtime.RuntimeMissing):
        entry._create_window([], Settings())


# --- main() dispatch -------------------------------------------------------


def test_version_returns_zero() -> None:
    assert entry.main(["--version"]) == 0


def test_runtime_missing_returns_one_and_shows_a_dialog(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_missing(settings: Settings) -> Path:
        raise runtime.RuntimeMissing("libmpv was not found.")

    monkeypatch.setattr(runtime, "prepare", raise_missing)
    messages: list[str] = []
    monkeypatch.setattr(entry, "_show_dialog", lambda message: messages.append(message))
    original_hook = sys.excepthook
    try:
        assert entry.main([]) == 1
    finally:
        sys.excepthook = original_hook
    assert messages and "libmpv" in messages[0]


def test_demo_window_starts_and_closes_cleanly(qtbot: QtBot) -> None:
    """Closing the window saves the geometry and stops the drive monitor."""
    app, window = entry._create_window(["--demo"], Settings())
    qtbot.addWidget(window)
    window.start()  # starts the real drive-monitor thread
    window.close()  # closeEvent -> save geometry + shutdown
    app.processEvents()
    assert window._settings.window_geometry  # closeEvent ran and saved it


# --- Phase 13, FIXES C1: the app log file ----------------------------------


def test_configure_logging_writes_utf8_to_the_app_log() -> None:
    """C1: Python logging goes to ``paths.app_log()`` in UTF-8."""
    entry.configure_logging()
    logging.getLogger("windowsbluray.c1").warning("hello ünicode wörld")
    text = paths.app_log().read_text(encoding="utf-8")
    assert "hello ünicode wörld" in text


def test_configure_logging_trims_oversized_logs() -> None:
    """C1: startup deletes a log larger than 5 MB before writing."""
    oversized = paths.MAX_LOG_BYTES + 1
    (paths.logs_dir() / "mpv.log").write_bytes(b"x" * oversized)
    (paths.logs_dir() / "app.log").write_bytes(b"x" * oversized)
    entry.configure_logging()
    assert not (paths.logs_dir() / "mpv.log").exists()  # trimmed, mpv never opens it here
    assert paths.app_log().stat().st_size == 0  # trimmed, then recreated empty


def test_configure_logging_twice_does_not_duplicate_lines() -> None:
    """C1: a second call replaces the handler instead of adding another."""
    entry.configure_logging()
    entry.configure_logging()
    logging.getLogger("windowsbluray.c1.twice").warning("only once")
    text = paths.app_log().read_text(encoding="utf-8")
    assert text.count("only once") == 1


# --- Phase 18, UPDATE2 B2: the timing logs reach the file --------------------


def test_info_messages_reach_the_app_log() -> None:
    """B2: the root logger's default level is WARNING, so INFO messages
    never reached app.log; configure_logging must set the level."""
    entry.configure_logging()
    logging.getLogger("windowsbluray.b2").info("opening took 12.3 s")
    text = paths.app_log().read_text(encoding="utf-8")
    assert "opening took 12.3 s" in text


# --- Phase 13, FIXES C3: no Windows disk-error dialogs ----------------------


def test_startup_suppresses_the_disk_dialogs(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3: startup silences the Windows disk-error dialogs."""
    calls: list[bool] = []
    monkeypatch.setattr(winapi, "suppress_disk_dialogs", lambda: calls.append(True))

    def raise_missing(_args: list[str], _settings: Settings) -> None:
        raise runtime.RuntimeMissing("libmpv was not found.")

    monkeypatch.setattr(entry, "_create_window", raise_missing)
    monkeypatch.setattr(entry, "_show_dialog", lambda message: None)
    assert entry.main([]) == 1
    assert calls == [True]
