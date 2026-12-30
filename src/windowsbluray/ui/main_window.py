"""The main window (PLAN.md sections 8.2 and 9).

Owns the home page and the video page in a stacked widget, the drive monitor
and the player. It colours the native title bar, remembers the window
geometry, accepts a dropped folder or ISO and a command-line path, maps the
home page's and the video page's intent signals to player calls, resolves
keys through ``keymap`` on the video page, and saves the playback position
every five seconds and on pause, stop and close. Phase 6 added the settings
dialog, the one-time HDR hint, "subtitles on by default", "start with disc
menu" and the power-based "auto" quality check every ten seconds. Phase 12
added the ISO title list built from the player's editions, leaving playback
properly before scanning another source, the debounced saving of volume and
subtitle brightness, and resolving the "auto" quality choice against the
battery state. Phase 20 reads the home page's Java state from the runtime
and gives the shutdown a watchdog: a hung Java stop ends the process after
eight seconds instead of holding it. Phase 23 (UPDATE3 A5) hides the window
during the shutdown, before the player is stopped, so the close looks
immediate while a disc opens. Phase 24 (UPDATE3 Part B) prepares a drive
disc in the background when a scan puts it on the home page, takes the
prepared disc over when the expected button is pressed, and parks it —
paused and open — when the user goes back. Phase 25 (UPDATE3 Part C) goes
back to the disc menu with ``discnav menu`` when the playback started with
it, instead of opening the disc again.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import threading

from PySide6.QtCore import QByteArray, QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import (
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QKeyEvent,
    QMoveEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from windowsbluray import runtime, winapi
from windowsbluray.disc import scanner
from windowsbluray.disc.drives import DriveMonitor
from windowsbluray.disc.models import DiscInfo, MenuKind, SourceKind, Title
from windowsbluray.player import options as mpv_options
from windowsbluray.player.audio_choice import better_audio_track
from windowsbluray.player.base import Edition, PlayerBase, is_disc_menu
from windowsbluray.resume import MIN_DURATION, ResumeStore
from windowsbluray.settings import Settings
from windowsbluray.settings import save as save_settings
from windowsbluray.ui import keymap, stats, theme
from windowsbluray.ui.home_page import HomePage
from windowsbluray.ui.settings_dialog import SettingsDialog
from windowsbluray.ui.track_menu import audio_channels, audio_codec_name, language_name
from windowsbluray.ui.video_page import VideoPage

log = logging.getLogger(__name__)

DEFAULT_WIDTH = 1180
DEFAULT_HEIGHT = 720
MIN_WIDTH = 800
MIN_HEIGHT = 500
RESUME_SAVE_INTERVAL_MS = 5000  # progress is saved every five seconds
POWER_CHECK_INTERVAL_MS = 10_000  # the power state is checked every ten seconds
SETTINGS_SAVE_INTERVAL_MS = 1000  # FIXES B10: settings save 1 s after the last change
# UPDATE3 C2: after "discnav menu" was sent from a playback that started
# with the menu, the app waits five seconds; if no menu became active and
# the playlist did not change, the menu is loaded again the old way.
MENU_NAV_TIMEOUT_MS = 5000
# UPDATE2 D5: a disc's Java program can hang while it is being stopped, so
# the shutdown is given eight seconds before the process ends anyway.
SHUTDOWN_WATCHDOG_S = 8.0


def _exit_process() -> None:
    """End the process now (UPDATE2 D5).

    A module attribute on purpose: the tests replace it, so a watchdog
    that fires in a test never ends the test run.
    """
    os._exit(0)


def _shutdown_watchdog(done: threading.Event) -> None:
    """End the process when a shutdown runs longer than the wait (D5).

    Runs on its own daemon thread; ``done`` is set when the shutdown
    finishes, which cancels it.
    """
    if done.wait(SHUTDOWN_WATCHDOG_S):
        return
    log.warning("the shutdown did not finish; ending the process")
    _exit_process()


def _same_root(left: str, right: str) -> bool:
    return left.rstrip("\\/").upper() == right.rstrip("\\/").upper()


def _language_matches(preferred: str, lang: object) -> bool:
    """True when a track language is the preferred one (FIXES B5).

    Codes are compared by the language they name, because the two- and
    three-letter codes often differ (``ja`` and ``jpn``, ``de`` and ``ger``).
    A region such as ``en-US`` is ignored, and a full name also works.
    """
    if not isinstance(lang, str):
        return False
    want = language_name(preferred.strip().split("-")[0])
    have = language_name(lang.strip().split("-")[0])
    return bool(want) and want.lower() == have.lower()


def _default_subtitle(tracks: list, preferred: str) -> int | None:
    """The subtitle track id to turn on, or None when there is none (B5).

    A track matching ``preferred`` wins; otherwise the first subtitle
    track. ``None`` means the list holds no usable subtitle track yet.
    """
    fallback: int | None = None
    for entry in tracks:
        if not isinstance(entry, dict) or entry.get("type") != "sub":
            continue
        track_id = entry.get("id")
        if not isinstance(track_id, int) or isinstance(track_id, bool):
            continue
        if fallback is None:
            fallback = track_id
        if _language_matches(preferred, entry.get("lang")):
            return track_id
    return fallback


def _titles_from_editions(editions: list) -> tuple[Title, ...]:
    """Title rows built from mpv editions for a disc with no parsed titles.

    FIXES B8: an ISO is not parsed by the scanner, so its titles arrive from
    the player's ``edition-list`` (section 6.5). Only editions with a
    playlist and a duration become titles; ``Disc Menu`` and unknown entries
    are left out. Pure, so the mapping is testable without a player.
    """
    titles: list[Title] = []
    for edition in editions:
        if not isinstance(edition, Edition):
            continue
        # FIXES C7: the Disc Menu is never a title, even when mpv gives it
        # a playlist and a duration (section 6.5).
        if is_disc_menu(edition):
            continue
        if edition.playlist is None:
            continue
        if edition.duration is None:
            continue
        titles.append(
            Title(
                playlist=edition.playlist,
                duration=edition.duration,
                clips=(),
                chapters=(),
                angles=1,
                video=(),
                audio=(),
                subtitles=(),
            )
        )
    return tuple(titles)


class MainWindow(QMainWindow):
    """The application window: the home page and the playback screen."""

    def __init__(
        self,
        player: PlayerBase,
        settings: Settings,
        resume_store: ResumeStore | None = None,
        initial_path: str | None = None,
        monitor: DriveMonitor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._player = player
        self._settings = settings
        self._resume = resume_store if resume_store is not None else ResumeStore()
        self._monitor = monitor if monitor is not None else DriveMonitor(self)
        self._initial_path = initial_path
        self._disc: DiscInfo | None = None
        # UPDATE2 B3: the source of the scan that is in flight, so an insert
        # event next to the initial-path scan cannot scan the same disc
        # twice. Cleared when the result arrives.
        self._scanning_path: str | None = None
        # FIXES C4: the drives that hold a disc, fed by the insert/remove
        # events; the home page's picker lists them.
        self._drive_discs: list[str] = []
        self._player_attached = False
        # FIXES D1: whether the window was maximized before fullscreen.
        self._was_maximized = False
        self._settings_dialog: SettingsDialog | None = None
        self._subs_applied = False
        # UPDATE2 A1/A3: the target of the current playback, the track list
        # as it last arrived, and the state of the automatic audio choice.
        self._play_target: str | None = None
        self._last_tracks: list = []
        self._audio_choice_done = False
        self._user_chosen_audio = False
        # The preset the player started with, so "auto" only applies a change.
        # FIXES B7: the battery state counts at startup, exactly as it does
        # in MpvPlayer's creation options, so the first power check agrees.
        self._auto_preset = mpv_options.resolve_preset(self._settings.quality, winapi.on_battery())
        self._resume_timer = QTimer(self)
        self._resume_timer.setInterval(RESUME_SAVE_INTERVAL_MS)
        self._resume_timer.timeout.connect(self._save_progress)
        self._power_timer = QTimer(self)
        self._power_timer.setInterval(POWER_CHECK_INTERVAL_MS)
        self._power_timer.timeout.connect(self._sync_auto_quality)
        # FIXES B10: slider changes (volume, subtitle brightness) are stored
        # at once but only written to the file 1 s after the last one, so a
        # drag does not save on every step. Closing the window saves anyway.
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(SETTINGS_SAVE_INTERVAL_MS)
        self._settings_timer.timeout.connect(self._save_settings_file)
        # UPDATE3 C2: whether the current playback's file has loaded, and the
        # single-shot wait after a "discnav menu" that checks whether the
        # disc menu actually came back before reloading it.
        self._file_loaded = False
        self._menu_nav_playlist: int | None = None
        self._menu_nav_timer = QTimer(self)
        self._menu_nav_timer.setSingleShot(True)
        self._menu_nav_timer.setInterval(MENU_NAV_TIMEOUT_MS)
        self._menu_nav_timer.timeout.connect(self._on_menu_nav_timeout)
        # UPDATE2 D5: the watchdog thread of the last shutdown, if any.
        self._shutdown_thread: threading.Thread | None = None
        self._shutdown_done = False
        self._build_ui()
        self._connect()
        self._restore_geometry()
        self.setAcceptDrops(True)

    def _build_ui(self) -> None:
        self.setWindowTitle("WindowsBluRay")
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)
        self._stack = QStackedWidget()
        self._home = HomePage()
        # UPDATE2 D3: the home page needs to know whether the bundled Java
        # could start. ``prepare`` ran when the player was built, before
        # this window, so ``java_ready()`` already reflects the real check.
        self._home.bdj_ready = runtime.java_ready()
        self._stack.addWidget(self._home)
        self._video = VideoPage(self._settings)
        self._stack.addWidget(self._video)
        self.setCentralWidget(self._stack)
        # Overlays are global, so they must follow the window. Moving between
        # screens fires move events; this Qt build has no per-window
        # screenChanged signal, so the primary screen changing is the extra
        # hook, and moveEvent/resizeEvent cover the rest.
        app = QApplication.instance()
        if app is not None:
            app.primaryScreenChanged.connect(lambda _screen: self._video.sync_overlays())

    def _connect(self) -> None:
        self._home.open_folder_requested.connect(self._on_open_folder)
        self._home.open_iso_requested.connect(self._on_open_iso)
        self._home.play_requested.connect(self._on_play)
        self._home.start_over_requested.connect(self._on_start_over)
        self._home.menu_requested.connect(self._on_menu)
        self._home.title_activated.connect(self._on_title)
        self._home.drive_selected.connect(self._on_drive_selected)
        self._home.settings_requested.connect(self._open_settings)
        self._monitor.disc_inserted.connect(self._on_disc_inserted)
        self._monitor.disc_removed.connect(self._on_disc_removed)
        self._monitor.disc_ready.connect(self._on_disc_ready)
        self._monitor.scan_failed.connect(self._on_scan_failed)
        self._connect_video()
        self._connect_player()

    def _connect_video(self) -> None:
        video = self._video
        video.back_requested.connect(self._go_home)
        video.go_home_requested.connect(self._go_home)
        video.play_pause_requested.connect(self._player.toggle_pause)
        video.seek_requested.connect(self._player.seek_to)
        video.back_10_requested.connect(lambda: self._player.seek_by(-10))
        video.forward_10_requested.connect(lambda: self._player.seek_by(10))
        video.prev_chapter_requested.connect(lambda: self._player.chapter_step(-1))
        video.next_chapter_requested.connect(lambda: self._player.chapter_step(1))
        video.volume_selected.connect(self._on_volume_selected)
        video.mute_requested.connect(self._on_mute_requested)
        video.audio_selected.connect(self._on_audio_selected)
        video.subtitle_selected.connect(self._player.set_subtitle)
        video.subtitle_brightness_selected.connect(self._on_brightness_selected)
        video.deinterlace_selected.connect(self._on_deinterlace_selected)
        video.quality_selected.connect(self._on_quality_selected)
        video.fullscreen_requested.connect(self._toggle_fullscreen)
        video.menu_requested.connect(self._on_disc_menu_during_play)
        video.titles_requested.connect(self._go_home)
        video.menu_command_requested.connect(self._player.menu_command)
        video.menu_pointer_requested.connect(self._on_menu_pointer)
        video.error_closed.connect(self._go_home)
        video.settings_requested.connect(self._open_settings)

    def _connect_player(self) -> None:
        video = self._video
        self._player.position_changed.connect(video.set_position)
        self._player.duration_changed.connect(video.set_duration)
        self._player.paused_changed.connect(self._on_paused_changed)
        self._player.tracks_changed.connect(self._on_tracks_changed)
        self._player.chapters_changed.connect(video.set_chapters)
        self._player.editions_changed.connect(self._on_editions_changed)
        # UPDATE3 D5: the disc menu state is part of the session record, so
        # it goes through the handler instead of straight to the page.
        self._player.menu_active_changed.connect(self._on_menu_active_changed)
        self._player.video_info_changed.connect(self._maybe_hdr_hint)
        self._player.buffering_changed.connect(video.set_buffering)
        self._player.volume_changed.connect(video.set_volume)
        self._player.muted_changed.connect(video.set_muted)
        self._player.log_line.connect(video.feed_log)
        self._player.file_loaded.connect(self._on_file_loaded)
        self._player.ended.connect(self._on_ended)
        self._player.failed.connect(video.show_error)
        self._player.failed.connect(self._on_playback_failed)
        # UPDATE3 B8: the one signal the player sends while a prepared disc
        # is quiet drives the home page's secondary line.
        self._player.prepared_changed.connect(self._home.set_prepared)

    # --- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Colour the title bar, begin polling and scan an initial path."""
        self._apply_title_bar()
        self._monitor.start()
        self._power_timer.start()
        if self._initial_path:
            self.scan(self._initial_path)

    def shutdown(self) -> None:
        """Save everything, then stop — a hang can never outlive the wait.

        UPDATE2 D5: a disc's Java program can hang while it is being
        stopped. The position and the settings are written first, then a
        daemon watchdog is armed: if the shutdown does not finish within
        ``SHUTDOWN_WATCHDOG_S``, it logs a warning and ends the process.
        A normal shutdown cancels the watchdog. UPDATE3 A5: the window is
        hidden after the saves and before the player is stopped, so the
        close looks immediate even while a disc opens.
        """
        if self._shutdown_done:
            return  # UPDATE2 D5: closeEvent already saved and stopped everything
        self._shutdown_done = True
        self._save_progress()
        self._save_geometry()
        # UPDATE3 A5: the window disappears at once. Stopping the player can
        # take a long time while a disc opens, and the close must look
        # immediate; the watchdog below still ends the process if it hangs.
        self.hide()
        done = threading.Event()
        self._shutdown_thread = threading.Thread(
            target=_shutdown_watchdog, args=(done,), name="shutdown-watchdog", daemon=True
        )
        self._shutdown_thread.start()
        try:
            self._resume_timer.stop()
            self._power_timer.stop()
            self._settings_timer.stop()
            self._monitor.stop()
            self._player.stop()
            self._player.shutdown()
            # FIXES C2: last, so nothing on the way out (a pause change from the
            # player's stop) can hold the request again after the release.
            winapi.keep_awake(False)
        finally:
            done.set()  # UPDATE2 D5: a finished shutdown cancels the watchdog

    def _apply_title_bar(self) -> None:
        winapi.style_title_bar(int(self.winId()), theme.BG_RGB)

    # --- geometry ----------------------------------------------------------

    def _restore_geometry(self) -> None:
        """FIXES D1: Qt's own serialisation, base64 text.

        The old "x,y,w,h" stored the *frame* position while ``setGeometry``
        expects the position without the frame, so the window crept upward
        on every start. ``saveGeometry``/``restoreGeometry`` handle the
        frame, a maximized window and a missing monitor.
        """
        geo = self._settings.window_geometry
        if geo:
            try:
                data = QByteArray.fromBase64(geo.encode("ascii"))
            except ValueError:
                data = QByteArray()
            if self.restoreGeometry(data):
                return
            log.warning("ignoring bad window geometry %r", geo)
        self.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)

    def _save_geometry(self) -> None:
        self._settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        save_settings(self._settings)

    def closeEvent(self, event: QCloseEvent) -> None:
        # UPDATE2 D5: shutdown saves the position and the settings itself,
        # then stops everything under the watchdog.
        self.shutdown()
        super().closeEvent(event)

    # --- scanning ----------------------------------------------------------

    def scan(self, path: str) -> None:
        # UPDATE2 B3: a disc that is being scanned, or whose disc is already
        # on screen, is not scanned again — the monitor's insert event next
        # to the initial-path scan must not start a second scan of it.
        if self._scanning_path is not None and _same_root(self._scanning_path, path):
            return
        if self._disc is not None and _same_root(self._disc.device, path):
            return
        # FIXES B9: dropping a folder or ISO while a movie plays replaces the
        # current disc without stopping, so the wrong position would be
        # saved under the new disc's id. Leave playback properly first.
        if self._stack.currentWidget() is self._video:
            self._go_home()
        # UPDATE3 B7: another source is scanned, so whatever is open — a
        # parked disc from a previous scan included — is let go.
        self._player.stop()
        self._home.set_scanning(True)
        self._scanning_path = path
        self._monitor.request_scan(path)

    def show_disc(self, info: DiscInfo) -> None:
        """Show a scanned disc on the home page and apply any resume point."""
        # UPDATE3 D5: the session records the found disc by its drive
        # letter or last name — never a full path.
        log.info("disc found: %s", scanner.short_source(info.device))
        self._home.set_scanning(False)
        self._disc = info
        self._home.set_disc(info)
        self._refresh_drive_picker()  # FIXES C4: selection matches the disc
        entry = self._resume.get(info.disc_id) if self._settings.resume_enabled else None
        self._home.set_resume(entry.position if entry is not None else None)
        self._maybe_prepare()  # UPDATE3 B4: open the disc in the background

    def _on_disc_ready(self, info: DiscInfo) -> None:
        self._scanning_path = None  # UPDATE2 B3: the pending scan is over
        self.show_disc(info)

    def _on_scan_failed(self, message: str) -> None:
        log.warning("scan failed: %s", message)
        self._scanning_path = None  # UPDATE2 B3: a failed scan may be retried
        self._home.set_scanning(False)
        self._disc = None
        self._home.set_disc(None)
        self._refresh_drive_picker()  # FIXES C4: nothing on screen matches
        self._home.set_scan_error(message)  # FIXES C5: the scan is not silent

    def _refresh_drive_picker(self) -> None:
        """FIXES C4: the picker lists the drives that hold a disc, and its
        selection matches the disc on screen. ``E:`` and ``E:\\`` are the
        same drive, so the roots compare case- and slash-insensitively."""
        selected = None
        if self._disc is not None:
            for drive in self._drive_discs:
                if _same_root(drive, self._disc.device):
                    selected = drive
                    break
        self._home.set_drives(self._drive_discs, selected=selected)

    def _on_disc_inserted(self, drive: str) -> None:
        if self._stack.currentWidget() is self._video:
            return  # FIXES B9: an automatic insert must not interrupt playback
        # FIXES C4: the drive now holds a disc, so it joins the picker.
        if not any(_same_root(d, drive) for d in self._drive_discs):
            self._drive_discs.append(drive)
        self._refresh_drive_picker()
        self.scan(drive)

    def _on_disc_removed(self, drive: str) -> None:
        # UPDATE3 D5: the session records the removed disc by its drive
        # letter or last name — never a full path.
        log.info("disc removed: %s", scanner.short_source(drive))
        # FIXES C4: the drive no longer holds a disc, so it leaves the picker.
        self._drive_discs = [d for d in self._drive_discs if not _same_root(d, drive)]
        if self._scanning_path is not None and _same_root(self._scanning_path, drive):
            self._scanning_path = None  # the next disc in this drive is a new one
        if self._disc is not None and _same_root(self._disc.device, drive):
            self._disc = None
            self._home.set_disc(None)
            # UPDATE3 B7: the disc is gone, so a prepared file for it is
            # let go. An ejected disc can make the prepared file fail; that
            # is not an error for the user (UPDATE3 A3 keeps it quiet).
            self._player.stop()
            # UPDATE3 C2: the disc is gone, so a waiting "discnav menu"
            # check is cancelled with it.
            self._menu_nav_timer.stop()
            self._menu_nav_playlist = None
        self._refresh_drive_picker()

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
        self._show_video()
        # UPDATE3 B4: the player is created here or already exists, because
        # the background preparation may have attached it earlier.
        self._ensure_player()
        self._subs_applied = False  # "subtitles on by default" is once per session
        # UPDATE2 A1/A3: a new playback remembers its target and starts the
        # automatic audio choice over.
        self._play_target = target
        self._last_tracks = []
        self._audio_choice_done = False
        self._user_chosen_audio = False
        # UPDATE3 C2: the new file has not loaded yet, and starting a
        # playback cancels a waiting "discnav menu" check.
        self._file_loaded = False
        self._menu_nav_timer.stop()
        self._menu_nav_playlist = None
        self._video.set_stats_source(self._player, self._settings)
        self._player.load_disc(info.device, target, start)
        winapi.keep_awake(True)  # FIXES C2: the PC stays awake while it plays
        self._monitor.set_playing(True)
        self._resume_timer.start()

    def _ensure_player(self) -> None:
        """Create the player's mpv instance once, with the video surface's
        window handle (UPDATE3 B4). The player is created before the first
        Play now, because a disc is prepared in the background. It raises
        when libmpv cannot be created; the preparation path catches that
        and prepares nothing, and Play tries again here."""
        if self._player_attached:
            return
        # The player is created once, on first use, with the surface's
        # window handle, and is never reparented afterwards (section 8.3).
        self._player.attach(self._video.surface.winId())
        self._player_attached = True

    def _show_video(self) -> None:
        assert self._disc is not None
        self._stack.setCurrentWidget(self._video)
        self._video.start_playback(self._disc.name)
        self._video.set_passthrough(self._settings.passthrough)
        self._video.sync_overlays()

    def _go_home(self) -> None:
        """Leave the playback screen: save the position, let the player rest
        and show home. UPDATE3 B6: a drive disc with the setting on stays
        open — paused and quiet — so the next press takes it over; every
        other case stops as before."""
        if self._stack.currentWidget() is not self._video:
            return
        # UPDATE3 D5: the session records the way back to the home page.
        log.info("back to the home page")
        self._save_progress()
        self._resume_timer.stop()
        # UPDATE3 C2: leaving the page cancels a waiting "discnav menu"
        # check, and the next playback starts without a loaded file.
        self._menu_nav_timer.stop()
        self._menu_nav_playlist = None
        self._file_loaded = False
        if self._can_park():
            self._player.park()
        else:
            self._player.stop()
        self._monitor.set_playing(False)
        self._video.stop_playback()
        self._stack.setCurrentWidget(self._home)
        winapi.keep_awake(False)  # FIXES C2: leaving playback releases it
        self._refresh_home_resume()

    def _can_park(self) -> bool:
        """UPDATE3 B6: whether the resting player keeps the disc open.

        0.2.1: this includes a disc menu, so Disc menu comes back at once
        instead of opening the disc and its Java program again.
        """
        if self._disc is None or self._disc.kind is not SourceKind.DRIVE:
            return False
        return self._settings.prepare_discs

    def _maybe_prepare(self) -> None:
        """UPDATE3 B4: open the disc in the background once a scan has put
        it on the home page. Only for a drive disc, only with the setting
        on, and only while the home page is shown. Preparing never calls
        ``keep_awake``, never pauses drive detection and never leaves the
        home page."""
        info = self._disc
        if info is None or info.kind is not SourceKind.DRIVE:
            return
        if not self._settings.prepare_discs:
            return
        if self._stack.currentWidget() is not self._home:
            return
        target = self._prepare_target(info)
        if target is None:
            return
        try:
            self._ensure_player()
        except Exception:
            # UPDATE3 B4: a player that cannot be created prepares nothing;
            # Play tries again.
            log.warning("the player could not be created; the disc is not prepared", exc_info=True)
            return
        self._player.prepare_disc(info.device, target)

    def _prepare_target(self, info: DiscInfo) -> str | None:
        """UPDATE3 B4: the target the user is expected to press next, or
        None when nothing should be prepared. A Java menu is never prepared
        — it would run its program behind the user's back."""
        entry = self._resume.get(info.disc_id) if self._settings.resume_enabled else None
        # Resume starts the movie even with "start with disc menu" on.
        starts_with_menu = self._settings.start_with_menu and entry is None
        if self._settings.last_start == "menu" or starts_with_menu:
            if info.menu is MenuKind.HDMV:
                return "menu"
            return None
        if entry is not None:
            return f"mpls/{entry.playlist:05d}"
        return "longest"

    def _on_prepare_discs_changed(self, enabled: bool) -> None:
        """UPDATE3 B7: turning the setting off lets go of a prepared disc.
        The dialog also opens during playback; a playing movie goes on."""
        if not enabled and self._stack.currentWidget() is self._home:
            self._player.stop()

    def _refresh_home_resume(self) -> None:
        """Show the saved position on the home page, if there is one."""
        if self._disc is None or not self._settings.resume_enabled:
            self._home.set_resume(None)
            return
        entry = self._resume.get(self._disc.disc_id)
        self._home.set_resume(entry.position if entry is not None else None)

    def _on_disc_menu_during_play(self) -> None:
        """Disc menu during playback saves the position first.

        UPDATE3 C2: when the current playback started with ``menu`` and its
        file has loaded, ``discnav menu`` goes back to the disc menu without
        opening the disc again, so that is what happens; a single wait then
        reloads the menu the old way if no menu came back. Any other
        playback loads ``bd://menu`` as before.
        """
        log.info("started: menu")  # UPDATE3 D5
        self._save_progress()
        if self._play_target == "menu" and self._file_loaded:
            self._return_to_menu()
            return
        self._play("menu", 0.0)

    def _return_to_menu(self) -> None:
        """Send ``discnav menu`` and start the wait that checks it."""
        self._menu_nav_playlist = self._player.current_playlist()
        self._player.menu_command("menu")
        if self._player.snapshot().get("paused"):
            self._player.set_paused(False)  # a paused player shows no menu
        self._menu_nav_timer.start()

    def _play_menu(self) -> None:
        """Start the disc menu from the home page.

        0.2.1: a disc kept open by Back is taken over inside ``_play``, so
        its file is loaded at once. When it is in a movie that was started
        from the menu, the menu still has to be asked for. 0.2.2: a disc's
        popup over the paused movie also counts as an active menu for mpv, so
        the length decides: a menu is short.
        """
        self._play("menu", 0.0)
        if not self._file_loaded:
            return
        state = self._player.snapshot()
        in_movie = float(state.get("duration") or 0.0) >= MIN_DURATION
        if in_movie or not state.get("menu_active"):
            self._return_to_menu()

    def _on_menu_nav_timeout(self) -> None:
        """UPDATE3 C2: the wait after ``discnav menu`` is over. The menu is
        loaded again only when no menu became active and the playlist did
        not change; leaving the page or starting something else has already
        cancelled the check by stopping this timer."""
        if self._stack.currentWidget() is not self._video:
            return
        state = self._player.snapshot()
        if state.get("menu_active"):
            return  # discnav menu worked
        if self._player.current_playlist() != self._menu_nav_playlist:
            return  # something else is playing now
        self._play("menu", 0.0)

    def _on_ended(self) -> None:
        """The disc reached its last frame: go home; past 95 percent the
        resume entry deletes itself."""
        self._go_home()

    def _on_file_loaded(self) -> None:
        """FIXES C2/C7: FILE_LOADED confirms the movie is playing, so the
        awake request is held there too (B1 sets the position there).
        UPDATE2 B1: the "Opening the disc" message ends here. UPDATE3 C2:
        the flag lets the disc-menu fast path run."""
        self._file_loaded = True
        if self._stack.currentWidget() is self._video:
            winapi.keep_awake(True)
        self._video.opening_finished()

    def _on_menu_active_changed(self, active: bool) -> None:
        """UPDATE3 D5: the session records the disc menu becoming active
        and not active. mpv emits the signal only on a change."""
        self._video.set_menu_active(active)
        if active:
            # UPDATE3 C2: the menu is back, so the wait is over. Without this,
            # starting the same movie from it would load the menu again.
            self._menu_nav_timer.stop()
        log.info("disc menu %s", "active" if active else "not active")

    def _on_playback_failed(self, message: str) -> None:
        # UPDATE3 D5: the session names the error the user sees — its
        # title, the same split the error screen shows.
        log.info("error shown: %s", message.partition(". ")[0])
        winapi.keep_awake(False)  # FIXES C2: an error releases the request

    def _on_paused_changed(self, paused: bool) -> None:
        self._video.set_paused(paused)
        # FIXES C2: pause lets the PC sleep, resuming holds it again.
        winapi.keep_awake(not paused)
        if paused:
            self._save_progress()  # progress is saved on pause (section 7.4)

    def _on_mute_requested(self) -> None:
        self._player.set_muted(not self._player.snapshot().get("muted", False))

    def _on_deinterlace_selected(self, mode: str) -> None:
        self._settings.deinterlace = mode
        self._player.set_deinterlace(mode)
        save_settings(self._settings)

    def _on_quality_selected(self, preset: str) -> None:
        """Apply a quality choice (FIXES B7).

        ``"auto"`` is resolved with the current battery state before it
        reaches the player, which only knows Quality and Performance, and
        ``_auto_preset`` follows it so the ten-second power check does not
        apply the same preset twice.
        """
        self._settings.quality = preset
        if preset == "auto":
            resolved = mpv_options.resolve_preset("auto", winapi.on_battery())
            self._auto_preset = resolved
            self._player.apply_quality(resolved)
        else:
            self._auto_preset = None
            self._player.apply_quality(preset)
        save_settings(self._settings)

    def _on_passthrough_changed(self, enabled: bool) -> None:
        """The settings dialog's passthrough switch applies at once (section 6.4)."""
        self._player.set_passthrough(enabled)
        self._video.set_passthrough(enabled)
        save_settings(self._settings)

    def _on_volume_selected(self, volume: int) -> None:
        """FIXES B10: remember the volume; the file is saved 1 s later."""
        self._settings.volume = int(volume)
        self._player.set_volume(int(volume))
        self._settings_timer.start()  # restarts the single-shot timer

    def _on_brightness_selected(self, nits: int) -> None:
        """FIXES B10: remember the subtitle brightness from the popup or
        the dialog; the file is saved 1 s after the last change."""
        self._settings.subtitle_brightness = int(nits)
        self._player.set_subtitle_brightness(int(nits))
        self._settings_timer.start()

    def _save_settings_file(self) -> None:
        save_settings(self._settings)

    def _on_menu_pointer(self, pos: QPoint, is_click: bool) -> None:
        """Forward a pointer event to the disc menu (section 3, fact 6).

        mpv disables input on its embedded window, so Qt forwards the events
        with ``discnav mouse-move`` and ``discnav mouse-click``. Coordinates
        run from 0 to 1 across the video picture, excluding black bars.
        """
        point = keymap.menu_point(
            (pos.x(), pos.y()), self.devicePixelRatioF(), self._player.video_rect()
        )
        if point is None:
            return
        action = "mouse-click" if is_click else "mouse-move"
        self._player.menu_command(action, point[0], point[1])

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            # FIXES D1: leaving fullscreen returns to maximized when the
            # window was maximized before, and to normal otherwise.
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self._was_maximized = False
        else:
            self._was_maximized = bool(self.windowState() & Qt.WindowState.WindowMaximized)
            self.showFullScreen()
        self._video.sync_overlays()

    def _save_progress(self) -> None:
        """Store the playback position so the disc can be resumed (section 7.4)."""
        if not self._settings.resume_enabled or self._disc is None:
            return
        if self._stack.currentWidget() is not self._video:
            return  # nothing is playing; the player may hold the last movie's data
        state = self._player.snapshot()
        self._resume.record(
            self._disc.disc_id,
            self._player.current_playlist(),  # FIXES C7: the playing edition
            float(state.get("position") or 0.0),
            float(state.get("duration") or 0.0),
            self._disc.name,
            menu_active=bool(state.get("menu_active")),
        )

    # --- settings, info and power (Phase 6) ----------------------------------

    def _open_settings(self) -> None:
        """Open the settings dialog; live changes reach the player at once."""
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(self._settings, self)
        dialog.quality_selected.connect(self._on_quality_selected)
        dialog.deinterlace_selected.connect(self._on_deinterlace_selected)
        dialog.passthrough_changed.connect(self._on_passthrough_changed)
        dialog.brightness_changed.connect(self._on_brightness_selected)
        # UPDATE3 B7: turning the background preparation off lets a prepared
        # disc go at once.
        dialog.prepare_discs_changed.connect(self._on_prepare_discs_changed)
        dialog.finished.connect(lambda _result: save_settings(self._settings))
        self._settings_dialog = dialog
        dialog.show()

    def _on_editions_changed(self, editions: list) -> None:
        """FIXES B8: an ISO disc has no titles until the player loads it.

        The editions that arrive with the first playback become the title
        list, kept on the home page so "All titles" works afterwards. A disc
        whose titles the scanner already parsed keeps them. UPDATE2 A3: the
        automatic audio choice also runs here, because the playing playlist
        may only become known with the edition list.
        """
        if self._disc is not None and not self._disc.titles:
            titles = _titles_from_editions(editions)
            if titles:
                self.show_disc(dataclasses.replace(self._disc, titles=titles))
        self._maybe_choose_audio(self._last_tracks)

    def _on_tracks_changed(self, tracks: list) -> None:
        """Render the tracks, and turn subtitles on once per session (8.8)."""
        self._last_tracks = list(tracks)
        self._video.set_tracks(tracks)
        self._maybe_choose_audio(tracks)
        if self._play_target == "menu":
            return  # UPDATE2 A1: the disc's own menu drives the tracks there
        if self._subs_applied or not self._settings.subtitles_on:
            return
        # FIXES B5: prefer the configured language, but only mark the job
        # done after choosing one; a list without subtitles yet tries again.
        track_id = _default_subtitle(tracks, self._settings.subtitle_language)
        if track_id is None:
            return
        self._subs_applied = True  # a later user choice is never overridden
        self._player.set_subtitle(track_id)

    def _maybe_choose_audio(self, tracks: list) -> None:
        """UPDATE2 A3: do not start with a descriptive or commentary track.

        Runs on every track-list and edition change until the playing title
        is known and a track is selected, then applies the choice at most
        once per playback. It never runs for the target ``menu`` (the disc's
        own menu drives the tracks there), never for a disc without parsed
        titles (an ISO), and never after the user has chosen an audio
        track. The choice is logged with the language, codec and channels.
        """
        if self._play_target == "menu":
            return
        if self._audio_choice_done or self._user_chosen_audio:
            return
        disc = self._disc
        if disc is None or disc.kind is SourceKind.ISO:
            return  # an ISO is never parsed, so there are no parsed titles
        playlist = self._player.current_playlist()
        if playlist is None:
            return  # the playing title is not known yet
        title = next((item for item in disc.titles if item.playlist == playlist), None)
        if title is None or not title.audio:
            return
        chosen = better_audio_track(tracks, title.audio)
        if chosen is None:
            return
        self._audio_choice_done = True
        self._player.set_audio(chosen)
        entry = next(
            (item for item in tracks if isinstance(item, dict) and item.get("id") == chosen), None
        )
        if isinstance(entry, dict):
            log.info(
                "audio choice: %s · %s · %s",
                entry.get("lang") or "?",
                audio_codec_name(entry) or "?",
                audio_channels(entry) or "?",
            )

    def _on_audio_selected(self, track_id: int) -> None:
        """A track the user picked in our popup or with a key always applies,
        and once picked, the automatic audio choice never runs again for this
        playback (UPDATE2 A1/A3)."""
        self._user_chosen_audio = True
        self._player.set_audio(track_id)

    def _maybe_hdr_hint(self, _info: dict) -> None:
        """Show the one-time HDR hint when HDR is tone-mapped to SDR (8.7)."""
        if self._settings.hdr_hint_shown:
            return
        state = self._player.snapshot()
        video = state.get("video") if isinstance(state.get("video"), dict) else {}
        tracks = state.get("tracks") if isinstance(state.get("tracks"), list) else []
        if stats.needs_hdr_hint(video, tracks):
            self._settings.hdr_hint_shown = True
            save_settings(self._settings)
            self._video.show_notice(stats.HDR_HINT_TITLE, stats.HDR_HINT)

    def _sync_auto_quality(self) -> None:
        """Apply the "auto" quality preset when the power state asks for it.

        Section 6.3: Auto means Performance on battery and Quality otherwise;
        the power state is checked every ten seconds and applied only on
        change. An explicit Quality or Performance choice is left alone.
        """
        if self._settings.quality != "auto":
            self._auto_preset = None
            return
        desired = mpv_options.resolve_preset("auto", winapi.on_battery())
        if desired != self._auto_preset:
            self._auto_preset = desired
            self._player.apply_quality(desired)

    # --- keys and window events ---------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._stack.currentWidget() is self._video:
            action = keymap.resolve(
                event.key(), event.modifiers(), self._video.menu_active, self.isFullScreen()
            )
            if action is not None:
                event.accept()
                self._video.perform(action)
                return
        super().keyPressEvent(event)

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self._video.sync_overlays()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._video.sync_overlays()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._video.sync_overlays()
        super().changeEvent(event)

    def _on_play(self) -> None:
        info = self._disc
        if info is None:
            return
        # UPDATE3 B4: the next disc is expected to start with the movie.
        self._remember_last_start("movie")
        resumed = self._resume.resume(info.disc_id) if self._settings.resume_enabled else None
        if resumed is not None:
            target, start = resumed
            entry = self._resume.get(info.disc_id)
            if entry is not None and self._player.holds_menu_title(info.device, entry.playlist):
                # 0.2.1: this movie was started from the disc menu and is
                # still open, so it goes on without closing the menu.
                target = "menu"
            log.info("started: resume")  # UPDATE3 D5
        elif self._settings.start_with_menu:
            log.info("started: menu")  # UPDATE3 D5
            self._play_menu()
            return
        else:
            target, start = "longest", 0.0
            log.info("started: movie")  # UPDATE3 D5
        self._play(target, start)

    def _on_start_over(self) -> None:
        # UPDATE3 B4: start over is a movie start too.
        self._remember_last_start("movie")
        log.info("started: start over")  # UPDATE3 D5
        self._play("longest", 0.0)

    def _on_menu(self) -> None:
        # UPDATE3 B4: the home page's Disc menu expects the menu next.
        self._remember_last_start("menu")
        log.info("started: menu")  # UPDATE3 D5
        self._play_menu()

    def _remember_last_start(self, what: str) -> None:
        """UPDATE3 B4: remember what the user pressed, so the next disc is
        prepared for the same button."""
        if self._settings.last_start != what:
            self._settings.last_start = what
            save_settings(self._settings)

    def _on_title(self, title: Title) -> None:
        log.info("started: title %05d", title.playlist)  # UPDATE3 D5
        self._play(f"mpls/{title.playlist:05d}", 0.0)

    # --- drag and drop ----------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.scan(url.toLocalFile())
                break
        event.acceptProposedAction()
