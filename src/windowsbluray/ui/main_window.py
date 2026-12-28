"""The main window (PLAN.md sections 8.2 and 9).

Owns the home page (and, from Phase 5, the video page) in a stacked widget,
the drive monitor and the player. It colours the native title bar, remembers
the window geometry, accepts a dropped folder or ISO and a command-line path,
and turns the home page's intent signals into player calls.
"""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QFileDialog, QMainWindow, QStackedWidget

from windowsbluray import winapi
from windowsbluray.disc.drives import DriveMonitor
from windowsbluray.disc.models import DiscInfo, Title
from windowsbluray.player.base import PlayerBase
from windowsbluray.resume import ResumeStore
from windowsbluray.settings import Settings
from windowsbluray.settings import save as save_settings
from windowsbluray.ui import theme
from windowsbluray.ui.home_page import HomePage

log = logging.getLogger(__name__)

DEFAULT_WIDTH = 1180
DEFAULT_HEIGHT = 720
MIN_WIDTH = 800
MIN_HEIGHT = 500


def _same_root(left: str, right: str) -> bool:
    return left.rstrip("\\/").upper() == right.rstrip("\\/").upper()


class MainWindow(QMainWindow):
    """The application window: home page now, video page from Phase 5."""

    def __init__(
        self,
        player: PlayerBase,
        settings: Settings,
        resume_store: ResumeStore | None = None,
        initial_path: str | None = None,
        monitor: DriveMonitor | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._player = player
        self._settings = settings
        self._resume = resume_store if resume_store is not None else ResumeStore()
        self._monitor = monitor if monitor is not None else DriveMonitor(self)
        self._initial_path = initial_path
        self._disc: DiscInfo | None = None
        self._build_ui()
        self._connect()
        self._restore_geometry()
        self.setAcceptDrops(True)

    def _build_ui(self) -> None:
        self.setWindowTitle("WindowsBluRay")
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)
        self._stack = QStackedWidget()
        self._home = HomePage()
        # The home page needs to know whether BD-J is configured (section 8.4).
        self._home.bdj_ready = bool(self._settings.java_home and self._settings.bdj_jar)
        self._stack.addWidget(self._home)
        self.setCentralWidget(self._stack)

    def _connect(self) -> None:
        self._home.open_folder_requested.connect(self._on_open_folder)
        self._home.open_iso_requested.connect(self._on_open_iso)
        self._home.play_requested.connect(self._on_play)
        self._home.start_over_requested.connect(self._on_start_over)
        self._home.menu_requested.connect(self._on_menu)
        self._home.title_activated.connect(self._on_title)
        self._home.drive_selected.connect(self._on_drive_selected)
        self._monitor.disc_inserted.connect(self._on_disc_inserted)
        self._monitor.disc_removed.connect(self._on_disc_removed)
        self._monitor.disc_ready.connect(self._on_disc_ready)
        self._monitor.scan_failed.connect(self._on_scan_failed)

    # --- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Colour the title bar, begin polling and scan an initial path."""
        self._apply_title_bar()
        self._monitor.start()
        if self._initial_path:
            self.scan(self._initial_path)

    def shutdown(self) -> None:
        self._monitor.stop()
        self._player.stop()
        self._player.shutdown()

    def _apply_title_bar(self) -> None:
        winapi.style_title_bar(int(self.winId()), theme.BG_RGB)

    # --- geometry ----------------------------------------------------------

    def _restore_geometry(self) -> None:
        geo = self._settings.window_geometry
        parts = geo.split(",") if geo else []
        if len(parts) == 4:
            try:
                x, y, width, height = (int(part) for part in parts)
                self.setGeometry(x, y, width, height)
                return
            except ValueError:
                log.warning("ignoring bad window geometry %r", geo)
        self.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)

    def _save_geometry(self) -> None:
        self._settings.window_geometry = f"{self.x()},{self.y()},{self.width()},{self.height()}"
        save_settings(self._settings)

    def closeEvent(self, event) -> None:
        self._save_geometry()
        self.shutdown()
        super().closeEvent(event)

    # --- scanning ----------------------------------------------------------

    def scan(self, path: str) -> None:
        self._home.set_scanning(True)
        self._monitor.request_scan(path)

    def show_disc(self, info: DiscInfo) -> None:
        """Show a scanned disc on the home page and apply any resume point."""
        self._home.set_scanning(False)
        self._disc = info
        self._home.set_disc(info)
        entry = self._resume.get(info.disc_id)
        self._home.set_resume(entry.position if entry is not None else None)

    def _on_disc_ready(self, info: DiscInfo) -> None:
        self.show_disc(info)

    def _on_scan_failed(self, message: str) -> None:
        log.warning("scan failed: %s", message)
        self._home.set_scanning(False)
        self._disc = None
        self._home.set_disc(None)

    def _on_disc_inserted(self, drive: str) -> None:
        self.scan(drive)

    def _on_disc_removed(self, drive: str) -> None:
        if self._disc is not None and _same_root(self._disc.device, drive):
            self._disc = None
            self._home.set_disc(None)

    def _on_drive_selected(self, drive: str) -> None:
        self.scan(drive)

    def _on_open_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Open folder")
        if path:
            self.scan(path)

    def _on_open_iso(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open ISO", "", "ISO files (*.iso)")
        if path:
            self.scan(path)

    # --- playback ----------------------------------------------------------

    def _play(self, target: str, start: float = 0.0) -> None:
        info = self._disc
        if info is None:
            return
        self._player.load_disc(info.device, target, start)

    def _on_play(self) -> None:
        info = self._disc
        if info is None:
            return
        resumed = self._resume.resume(info.disc_id)
        if resumed is not None:
            target, start = resumed
        else:
            target, start = "longest", 0.0
        self._play(target, start)

    def _on_start_over(self) -> None:
        self._play("longest", 0.0)

    def _on_menu(self) -> None:
        self._play("menu", 0.0)

    def _on_title(self, title: Title) -> None:
        self._play(f"mpls/{title.playlist:05d}", 0.0)

    # --- drag and drop ----------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.scan(url.toLocalFile())
                break
        event.acceptProposedAction()
