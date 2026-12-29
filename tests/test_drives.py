"""Tests for the drive polling worker (PLAN.md section 5.5).

``DriveWorker``'s logic is tested with injected drive functions, so no real
optical drive is needed. ``DriveMonitor`` gets a start/stop smoke test on the
offscreen platform.
"""

from __future__ import annotations

import dataclasses
import logging
import re

import pytest
from pytestqt.qtbot import QtBot

from windowsbluray.disc import drives, scanner
from windowsbluray.disc.drives import DriveMonitor, DriveWorker
from windowsbluray.disc.models import DiscInfo, MenuKind, SourceKind, Title


def _worker(inserted: list[str], has_disc: bool = True) -> DriveWorker:
    return DriveWorker(drives_func=lambda: list(inserted), disc_func=lambda _d: has_disc)


def _info() -> DiscInfo:
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device="/disc",
        root=None,
        name="Test Disc",
        disc_id="abc",
        is_uhd=False,
        menu=MenuKind.HDMV,
        titles=(),
        encrypted=False,
    )


# --- DriveWorker.poll -------------------------------------------------------


def test_first_poll_emits_inserted_only_for_a_drive_with_a_disc() -> None:
    emitted: list[str] = []
    worker = _worker(["E:\\"], has_disc=True)
    worker.disc_inserted.connect(emitted.append)
    worker.poll()
    assert emitted == ["E:\\"]


def test_poll_emits_nothing_when_the_drive_has_no_disc() -> None:
    emitted: list[str] = []
    worker = _worker(["E:\\"], has_disc=False)
    worker.disc_inserted.connect(emitted.append)
    worker.poll()
    assert emitted == []


def test_unchanged_drives_emit_only_once() -> None:
    inserted: list[str] = []
    removed: list[str] = []
    worker = _worker(["E:\\"])
    worker.disc_inserted.connect(inserted.append)
    worker.disc_removed.connect(removed.append)
    worker.poll()
    worker.poll()
    worker.poll()
    assert inserted == ["E:\\"]
    assert removed == []


def test_removal_emits_disc_removed() -> None:
    state = {"drives": ["E:\\"]}
    worker = DriveWorker(drives_func=lambda: list(state["drives"]), disc_func=lambda _d: True)
    inserted: list[str] = []
    removed: list[str] = []
    worker.disc_inserted.connect(inserted.append)
    worker.disc_removed.connect(removed.append)
    worker.poll()
    state["drives"] = []
    worker.poll()
    assert inserted == ["E:\\"]
    assert removed == ["E:\\"]


def test_poll_is_paused_while_playing() -> None:
    state = {"drives": []}
    worker = DriveWorker(drives_func=lambda: list(state["drives"]), disc_func=lambda _d: True)
    inserted: list[str] = []
    worker.disc_inserted.connect(inserted.append)
    worker.set_playing(True)
    state["drives"] = ["E:\\"]
    worker.poll()  # paused: nothing detected
    assert inserted == []
    worker.set_playing(False)
    worker.poll()  # resumed: the disc is seen
    assert inserted == ["E:\\"]


def test_insert_and_eject_on_a_drive_that_stays_present() -> None:
    # The drive never disappears; only the disc inside it changes. Polling
    # drives alone would miss every insert and eject.
    state = {"disc": False}
    worker = DriveWorker(drives_func=lambda: ["E:\\"], disc_func=lambda _d: state["disc"])
    inserted: list[str] = []
    removed: list[str] = []
    worker.disc_inserted.connect(inserted.append)
    worker.disc_removed.connect(removed.append)
    worker.poll()  # drive present, no disc
    assert inserted == []
    assert removed == []
    state["disc"] = True
    worker.poll()  # disc inserted
    assert inserted == ["E:\\"]
    state["disc"] = False
    worker.poll()  # disc ejected
    assert removed == ["E:\\"]
    state["disc"] = True
    worker.poll()  # disc inserted again
    assert inserted == ["E:\\", "E:\\"]


def test_poll_survives_a_failing_drive_function() -> None:
    def boom() -> list[str]:
        raise OSError("drive enumeration failed")

    worker = DriveWorker(drives_func=boom)
    worker.poll()  # must not raise


# --- DriveWorker.scan -------------------------------------------------------


def test_scan_emits_disc_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    info = _info()
    monkeypatch.setattr(drives, "open_source", lambda _path: info)
    ready: list[object] = []
    worker = DriveWorker()
    worker.disc_ready.connect(ready.append)
    worker.scan("/disc")
    assert ready == [info]


def test_scan_reports_a_disc_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_path: str) -> DiscInfo:
        raise scanner.DiscError("That folder does not contain a Blu-ray disc.")

    monkeypatch.setattr(drives, "open_source", boom)
    failed: list[str] = []
    worker = DriveWorker()
    worker.scan_failed.connect(failed.append)
    worker.scan("/empty")
    assert failed == ["That folder does not contain a Blu-ray disc."]


def test_scan_reports_an_unexpected_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_path: str) -> DiscInfo:
        raise ValueError("unexpected")

    monkeypatch.setattr(drives, "open_source", boom)
    failed: list[str] = []
    worker = DriveWorker()
    worker.scan_failed.connect(failed.append)
    worker.scan("/disc")
    assert len(failed) == 1
    assert "could not be read" in failed[0]


# --- Phase 18, UPDATE2 B2: the scan timing ------------------------------------


def test_scan_logs_the_time_and_the_playlist_count(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: disc found to scan finished is logged at INFO, with the number of
    playlists and seconds to one decimal; the log carries the drive letter or
    the last folder or file name, never a full path."""
    title = Title(
        playlist=800,
        duration=1.0,
        clips=(),
        chapters=(),
        angles=1,
        video=(),
        audio=(),
        subtitles=(),
    )
    info = dataclasses.replace(_info(), titles=(title, title))
    monkeypatch.setattr(drives, "open_source", lambda _path: info)
    worker = DriveWorker()
    with caplog.at_level(logging.INFO, logger="windowsbluray.disc.drives"):
        worker.scan("E:\\")
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "E:" in message and "2 playlists" in message and re.search(r"\d+\.\d s", message)
        for message in messages
    )
    assert not any("E:\\" in message for message in messages)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="windowsbluray.disc.drives"):
        worker.scan("C:\\Movies\\SECRET\\movie.iso")
    messages = [record.getMessage() for record in caplog.records]
    assert any("movie.iso" in message for message in messages)
    assert not any("SECRET" in message or "Movies" in message for message in messages)


# --- DriveMonitor -----------------------------------------------------------


def test_drive_monitor_starts_and_stops(qtbot: QtBot) -> None:
    monitor = DriveMonitor()
    monitor.start()
    monitor.set_playing(True)
    monitor.set_playing(False)
    monitor.request_scan("/nonexistent")  # queued; must not crash
    monitor.stop()
