"""Drive polling worker and off-thread disc scanner (PLAN.md section 5.5).

``DriveWorker`` holds the logic. Every poll it compares the set of optical
drives that actually hold a disc against the previous set and emits
``disc_inserted`` / ``disc_removed`` on change only. It pauses while a disc is
playing so it does not disturb reading. Scanning a disc means parsing its MPLS
files, which is slow, so ``scan`` runs here, off the UI thread, and reports the
result by signal.

``DriveMonitor`` runs a ``DriveWorker`` on a ``QThread`` with a two-second
timer. The worker logic is fully testable on its own with injected drive
functions, so the tests never need a real optical drive.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from windowsbluray import winapi
from windowsbluray.disc.models import DiscInfo
from windowsbluray.disc.scanner import DiscError, open_source, short_source

log = logging.getLogger(__name__)

POLL_INTERVAL_MS = 2000


def _has_disc(drive: str) -> bool:
    """True when ``X:\\BDMV\\index.bdmv`` exists, so a disc is really inside."""
    try:
        return (Path(drive) / "BDMV" / "index.bdmv").is_file()
    except OSError:
        return False


class DriveWorker(QObject):
    """Polls the optical drives and scans discs, both off the UI thread."""

    disc_inserted = Signal(str)
    disc_removed = Signal(str)
    disc_ready = Signal(object)  # a DiscInfo
    scan_failed = Signal(str)  # a friendly message

    def __init__(
        self,
        drives_func: Callable[[], list[str]] | None = None,
        disc_func: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__()
        self._drives = drives_func if drives_func is not None else winapi.optical_drives
        self._has_disc = disc_func if disc_func is not None else _has_disc
        self._known: set[str] = set()
        self._playing = False

    @Slot()
    def poll(self) -> None:
        """Compare the drives that hold a disc with the last poll, and emit
        changes. A drive that stays present but gains or loses its disc is
        what insert and eject look like, so drives alone are not compared."""
        if self._playing:
            return
        try:
            drives = list(self._drives())
        except Exception:
            log.warning("drive poll failed", exc_info=True)
            return
        current = {drive for drive in drives if self._has_disc(drive)}
        for drive in sorted(current - self._known):
            self.disc_inserted.emit(drive)
        for drive in sorted(self._known - current):
            self.disc_removed.emit(drive)
        self._known = current

    @Slot(bool)
    def set_playing(self, playing: bool) -> None:
        """Pause detection while a disc is playing so reading is not disturbed."""
        self._playing = playing

    @Slot(str)
    def scan(self, path: str) -> None:
        """Parse a disc source off the UI thread and report the result."""
        started = time.monotonic()  # UPDATE2 B2: disc found to scan finished
        short = short_source(path)  # the log never carries a full path
        try:
            info: DiscInfo = open_source(path)
        except DiscError as exc:
            self.scan_failed.emit(str(exc))
        except Exception as exc:
            log.warning("scanning %s failed", short, exc_info=True)
            self.scan_failed.emit(f"The disc could not be read: {exc}")
        else:
            count = len(info.titles)
            log.info(
                "scanned %s in %.1f s: %d %s",
                short,
                time.monotonic() - started,
                count,
                "playlist" if count == 1 else "playlists",
            )
            self.disc_ready.emit(info)


class DriveMonitor(QObject):
    """Runs a :class:`DriveWorker` on its own thread with a two-second timer."""

    disc_inserted = Signal(str)
    disc_removed = Signal(str)
    disc_ready = Signal(object)
    scan_failed = Signal(str)

    # Cross-thread requests: emitted on the UI thread, handled on the worker's.
    _scan_requested = Signal(str)
    _set_playing = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = DriveWorker()
        self._worker.moveToThread(self._thread)
        self._timer = QTimer()
        self._timer.setInterval(POLL_INTERVAL_MS)
        self._timer.moveToThread(self._thread)

        self._thread.started.connect(self._worker.poll)
        self._thread.started.connect(self._timer.start)
        self._timer.timeout.connect(self._worker.poll)
        self._worker.disc_inserted.connect(self.disc_inserted)
        self._worker.disc_removed.connect(self.disc_removed)
        self._worker.disc_ready.connect(self.disc_ready)
        self._worker.scan_failed.connect(self.scan_failed)
        self._scan_requested.connect(self._worker.scan)
        self._set_playing.connect(self._worker.set_playing)

    def start(self) -> None:
        if not self._thread.isRunning():
            self._thread.start()

    def stop(self) -> None:
        self._thread.quit()
        self._thread.wait(5000)

    def set_playing(self, playing: bool) -> None:
        self._set_playing.emit(playing)

    def request_scan(self, path: str) -> None:
        self._scan_requested.emit(path)
