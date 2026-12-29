"""The playback screen (PLAN.md sections 8.3 and 8.5).

The video page is a view, like the home page: it renders player state, owns
the overlays that float above the mpv window, and emits intent signals that
the main window maps to player calls. The black native window the player
renders into lives in ``surface.py``; it is created once, on first playback,
using its ``winId()``, and is never reparented afterwards, because that
changes the window handle. The controls hide after 2.5 seconds without mouse
movement and stay visible while paused, while a popup is open, or while the
pointer is over them.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QPoint, QRect, QTimer, Signal
from PySide6.QtWidgets import QToolButton, QVBoxLayout, QWidget

from windowsbluray import errors
from windowsbluray.player.base import PlayerBase
from windowsbluray.settings import Settings
from windowsbluray.ui import theme
from windowsbluray.ui.controls import BOTTOM_BAR_HEIGHT, TOP_BAR_HEIGHT, BottomBar, TopBar
from windowsbluray.ui.keymap import Action
from windowsbluray.ui.overlay import MessageOverlay, Toast
from windowsbluray.ui.stats import StatsPanel
from windowsbluray.ui.surface import VideoSurface
from windowsbluray.ui.track_menu import (
    ChapterPopup,
    MorePopup,
    TrackPopup,
    chapter_times,
    next_track_id,
    track_labels,
)

log = logging.getLogger(__name__)

HIDE_AFTER_MS = 2500  # controls hide after 2.5 s without mouse movement
RECENT_LOG_LINES = 50  # warn and error lines kept for the BD-J notice
# UPDATE3 C3: a real mouse caused 6372 mouse-move commands in four minutes,
# each a synchronous call on the UI thread. While a menu is active at most
# one move is forwarded per interval; the timer sends the last position.
MENU_MOVE_INTERVAL_MS = 30

# UPDATE2 B1: the disc can take about a minute to open, with nothing on screen
# to explain it. The opening message shows only after half a second, so a fast
# load never flashes it; after five seconds the elapsed time is appended and
# kept current once per second.
OPENING_DELAY_MS = 500
OPENING_ELAPSED_S = 5.0
OPENING_TICK_MS = 1000
OPENING_TITLE = "Opening the disc"
OPENING_DETAIL = "This can take up to a minute."

# Key map actions that forward straight to a disc-menu command (section 8.6).
_MENU_COMMANDS = {
    Action.MENU_LEFT: "left",
    Action.MENU_RIGHT: "right",
    Action.MENU_UP: "up",
    Action.MENU_DOWN: "down",
    Action.MENU_SELECT: "select",
    Action.MENU_PREV: "prev",  # mpv's discnav action is "prev"; there is no "back"
    Action.MENU_POPUP: "popup",
    Action.MENU_MENU: "menu",
    # UPDATE2 D4: the remote's four colour buttons, for Java menus.
    Action.MENU_RED: "red",
    Action.MENU_GREEN: "green",
    Action.MENU_YELLOW: "yellow",
    Action.MENU_BLUE: "blue",
}

_DEINTERLACE_CYCLE = ("auto", "yes", "no")


class VideoPage(QWidget):
    """The playback screen: surface, overlays and their intent signals."""

    back_requested = Signal()
    play_pause_requested = Signal()
    seek_requested = Signal(float)
    back_10_requested = Signal()
    forward_10_requested = Signal()
    prev_chapter_requested = Signal()
    next_chapter_requested = Signal()
    volume_selected = Signal(int)
    mute_requested = Signal()
    audio_selected = Signal(int)
    subtitle_selected = Signal(object)  # a track id, or None for "Off"
    subtitle_brightness_selected = Signal(int)
    deinterlace_selected = Signal(str)
    quality_selected = Signal(str)
    fullscreen_requested = Signal()
    menu_requested = Signal()  # open the disc menu; the position is saved first
    titles_requested = Signal()
    playback_info_requested = Signal()
    settings_requested = Signal()
    go_home_requested = Signal()
    menu_command_requested = Signal(str)
    menu_pointer_requested = Signal(QPoint, bool)  # widget position, is a click
    error_closed = Signal()

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._position = 0.0
        self._duration = 0.0
        self._paused = False
        self._volume = settings.volume
        self._muted = False
        self._tracks: list = []
        self._chapter_times: list[float] = []
        self._chapter_titles: list[str] = []
        self._last_track: dict[str, int | None] = {"audio": None, "sub": None}
        self._menu_active = False
        # UPDATE3 C3: the mouse-move throttle of an active disc menu.
        self._pending_menu_move: QPoint | None = None
        self._menu_move_timer = QTimer(self)
        self._menu_move_timer.setSingleShot(True)
        self._menu_move_timer.setInterval(MENU_MOVE_INTERVAL_MS)
        self._menu_move_timer.timeout.connect(self._on_menu_move_timeout)
        self._deinterlace = settings.deinterlace
        self._quality = settings.quality
        self._error_open = False
        self._notice_shown = False
        self._message_kind: str | None = None
        self._recent_logs: deque[str] = deque(maxlen=RECENT_LOG_LINES)
        self._open_popup = None
        self._popup_anchor = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.surface = VideoSurface(self)
        layout.addWidget(self.surface)
        self.surface.clicked.connect(self._on_surface_clicked)
        self.surface.double_clicked.connect(self.fullscreen_requested.emit)
        self.surface.pointer_moved.connect(self._on_surface_pointer_moved)
        self.surface.pointer_clicked.connect(self._on_surface_pointer_clicked)

        self.top_bar = TopBar(self)
        self.bottom_bar = BottomBar(self)
        self.audio_popup = TrackPopup(self)
        self.subtitle_popup = TrackPopup(self)
        self.chapter_popup = ChapterPopup(self)
        self.more_popup = MorePopup(self)
        self.stats_panel = StatsPanel(self)
        self.message_overlay = MessageOverlay(self)
        self.message_overlay.closed.connect(self._on_message_closed)
        self.toast = Toast(self)  # UPDATE2 A4: "Audio: ..." / "Subtitles: ..."
        # UPDATE2 B1: the opening message and its two timers.
        self._opening = False
        self._opening_started = 0.0
        self._opening_show_timer = QTimer(self)
        self._opening_show_timer.setSingleShot(True)
        self._opening_show_timer.setInterval(OPENING_DELAY_MS)
        self._opening_show_timer.timeout.connect(self._on_opening_show)
        self._opening_elapsed_timer = QTimer(self)
        self._opening_elapsed_timer.setInterval(OPENING_TICK_MS)
        self._opening_elapsed_timer.timeout.connect(self._on_opening_elapsed)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(HIDE_AFTER_MS)
        self._hide_timer.timeout.connect(self._on_hide_timeout)

        self._connect()
        self.bottom_bar.set_volume(self._volume)

    def _connect(self) -> None:
        # Bottom bar and top bar intents are relayed unchanged.
        self.top_bar.back_requested.connect(self.go_home_requested)
        for name in (
            "play_pause_requested",
            "back_10_requested",
            "forward_10_requested",
            "prev_chapter_requested",
            "next_chapter_requested",
            "volume_selected",
            "mute_requested",
            "fullscreen_requested",
            "seek_requested",
        ):
            getattr(self.bottom_bar, name).connect(getattr(self, name))
        self.bottom_bar.audio_requested.connect(self._on_audio_requested)
        self.bottom_bar.subtitles_requested.connect(self._on_subtitles_requested)
        self.bottom_bar.chapters_requested.connect(self._on_chapters_requested)
        self.bottom_bar.more_requested.connect(self._on_more_requested)
        # Popups.
        self.audio_popup.track_selected.connect(self._on_audio_track_selected)
        self.subtitle_popup.track_selected.connect(self._on_subtitle_track_selected)
        self.chapter_popup.chapter_selected.connect(self._on_chapter_selected)
        self.more_popup.menu_requested.connect(self._on_more_menu)
        self.more_popup.titles_requested.connect(self._on_more_titles)
        self.more_popup.deinterlace_selected.connect(self._on_more_deinterlace)
        self.more_popup.quality_selected.connect(self._on_more_quality)
        # UPDATE2 A6: the brightness slider lives in the More popup now.
        self.more_popup.brightness_changed.connect(self.subtitle_brightness_selected.emit)
        self.more_popup.playback_info_requested.connect(self.playback_info_requested.emit)
        self.more_popup.settings_requested.connect(self.settings_requested.emit)
        # "Playback info" toggles the stats panel, which lives on this page.
        self.playback_info_requested.connect(self._toggle_stats)
        # Bars keep the controls visible while the pointer is over them.
        self.top_bar.pointer_changed.connect(self._on_bar_pointer)
        self.bottom_bar.pointer_changed.connect(self._on_bar_pointer)

    @property
    def menu_active(self) -> bool:
        return self._menu_active

    def set_stats_source(self, player: PlayerBase, settings: Settings) -> None:
        """Hand the stats panel its data source; called on first playback."""
        self.stats_panel.set_source(player, settings)

    def _toggle_stats(self) -> None:
        """Show or hide the playback info panel (key I, the More popup)."""
        if self.stats_panel.isVisible():
            self.stats_panel.hide()
            return
        self.stats_panel.show()
        self._place_overlays()

    # --- session lifecycle --------------------------------------------------

    def start_playback(self, disc_name: str) -> None:
        """Begin a playback session: reset the state and show the controls."""
        self._position = 0.0
        self._duration = 0.0
        self._paused = False
        # FIXES B4: the mute icon is deliberately not reset. mpv stays
        # muted between titles, and the icon must keep showing that.
        self._tracks = []
        self._chapter_times = []
        self._chapter_titles = []
        self._last_track = {"audio": None, "sub": None}
        self._error_open = False
        self._notice_shown = False
        self._message_kind = None
        self._recent_logs.clear()
        self.close_popups()
        self.message_overlay.hide()
        self.toast.hide()  # UPDATE2 A4: no toast from an earlier session
        self.top_bar.set_disc_name(disc_name)
        self.bottom_bar.set_position(0.0)
        self.bottom_bar.set_duration(0.0)
        self.bottom_bar.set_paused(False)
        self.bottom_bar.set_chapters([])
        self._menu_active = False
        self.surface.set_menu_mode(False)
        self._drop_pending_menu_move()  # UPDATE3 C3: a new session starts clean
        self.surface.set_cursor_hidden(False)
        self.stats_panel.hide()
        self._start_opening()  # UPDATE2 B1: the disc may take a minute to open
        self._activity()

    def stop_playback(self) -> None:
        """Leave the playback screen: hide every overlay and stop the timer."""
        self._hide_timer.stop()
        self._opening = False  # UPDATE2 B1: leaving the screen ends the message
        self._opening_show_timer.stop()
        self._opening_elapsed_timer.stop()
        self._drop_pending_menu_move()  # UPDATE3 C3: a waiting move never leaves
        self.close_popups()
        for overlay in self._all_overlays():
            overlay.hide()
        self.surface.set_cursor_hidden(False)

    # --- the opening message (UPDATE2 B1) ----------------------------------

    def _start_opening(self) -> None:
        """Arm the "Opening the disc" message. It shows only if the file has
        not loaded within half a second, so a fast load never flashes it."""
        self._opening = True
        self._opening_started = time.monotonic()
        self._opening_show_timer.start()

    def _on_opening_show(self) -> None:
        if not self._opening or self._message_kind is not None:
            return  # an error, notice or buffering message owns the overlay
        self._message_kind = "opening"
        self._set_opening_message()
        self.message_overlay.show()
        self._place_overlays()
        self._opening_elapsed_timer.start()

    def _set_opening_message(self) -> None:
        detail = OPENING_DETAIL
        elapsed = time.monotonic() - self._opening_started
        if elapsed >= OPENING_ELAPSED_S:
            detail = f"{OPENING_DETAIL} {int(elapsed)} s"
        self.message_overlay.set_message(OPENING_TITLE, detail, button_text="Back")

    def _on_opening_elapsed(self) -> None:
        if self._message_kind != "opening":
            self._opening_elapsed_timer.stop()
            return
        self._set_opening_message()
        self._place_overlays()

    def opening_finished(self) -> None:
        """UPDATE2 B1: the disc opened (FILE_LOADED); the message goes away."""
        self._opening = False
        self._opening_show_timer.stop()
        self._opening_elapsed_timer.stop()
        if self._message_kind == "opening":
            self._message_kind = None
            self.message_overlay.hide()

    # --- state from the player ----------------------------------------------

    def set_position(self, position: float) -> None:
        self._position = float(position)
        self.bottom_bar.set_position(self._position)

    def set_duration(self, duration: float) -> None:
        self._duration = float(duration)
        self.bottom_bar.set_duration(self._duration)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.bottom_bar.set_paused(paused)
        if paused:
            self._activity()  # controls stay visible while paused

    def set_volume(self, volume: int) -> None:
        self._volume = int(volume)
        self.bottom_bar.set_volume(self._volume)

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.bottom_bar.set_muted(muted)

    def set_tracks(self, tracks: list) -> None:
        self._tracks = list(tracks)
        if self._open_popup is self.audio_popup:
            self.audio_popup.set_audio(self._tracks, self._current_track_id("audio"))
        elif self._open_popup is self.subtitle_popup:
            self.subtitle_popup.set_subtitles(self._tracks, self._current_track_id("sub"))

    def set_chapters(self, entries: list) -> None:
        self._chapter_times, self._chapter_titles = chapter_times(entries)
        self.bottom_bar.set_chapters(self._chapter_times)
        if self._open_popup is self.chapter_popup:
            self.chapter_popup.set_chapters(self._chapter_times, self._chapter_titles)

    def set_menu_active(self, active: bool) -> None:
        """A disc menu is active: no bottom bar, pointer input is forwarded."""
        self._menu_active = active
        self.surface.set_menu_mode(active)
        if active:
            self.close_popups()
            self.bottom_bar.hide()  # it would cover the menu buttons
        else:
            self._drop_pending_menu_move()  # UPDATE3 C3: nothing waits on

    def set_passthrough(self, enabled: bool) -> None:
        self.bottom_bar.set_passthrough(enabled)

    def set_buffering(self, buffering: bool) -> None:
        if (
            buffering
            and not self._error_open
            and self._message_kind
            not in (
                "notice",
                "opening",
            )
        ):
            self._message_kind = "buffering"
            self.message_overlay.set_message("Buffering...", "", copy_text=None)
            self.message_overlay.show()
            self._place_overlays()
        elif not buffering and self._message_kind == "buffering":
            self._message_kind = None
            self.message_overlay.hide()

    def feed_log(self, level: str, prefix: str, text: str) -> None:
        """Collect warn and error lines so a BD-J notice can be explained."""
        if level not in ("warn", "error", "fatal"):
            return
        self._recent_logs.append(text)
        if self._notice_shown:
            return
        explained = errors.explain(self._recent_logs)
        if explained.kind is errors.ErrorKind.NOTICE:
            self._notice_shown = True
            self.show_notice(explained.title, explained.detail)

    def show_error(self, message: str) -> None:
        """Show a failure message; every error screen has a Copy details button."""
        title, _, detail = message.partition(". ")
        self._error_open = True
        self._opening = False  # UPDATE2 B1: an error replaces the opening message
        self._opening_show_timer.stop()
        self._opening_elapsed_timer.stop()
        self._message_kind = "error"
        self.close_popups()
        self.message_overlay.set_message(title, detail, copy_text=message)
        self.message_overlay.show()
        self._place_overlays()

    def show_notice(self, title: str, detail: str) -> None:
        self._opening = False  # UPDATE2 B1: a notice replaces it too
        self._opening_show_timer.stop()
        self._opening_elapsed_timer.stop()
        self._message_kind = "notice"
        self.message_overlay.set_message(title, detail, copy_text=None)
        self.message_overlay.show()
        self._place_overlays()

    # --- key map ------------------------------------------------------------

    def perform(self, action: Action) -> None:
        """Run the action the key map resolved (section 8.6)."""
        if action is Action.PLAY_PAUSE:
            self.play_pause_requested.emit()
        elif action is Action.BACK_10:
            self.back_10_requested.emit()
        elif action is Action.FORWARD_10:
            self.forward_10_requested.emit()
        elif action is Action.PREV_CHAPTER:
            self.prev_chapter_requested.emit()
        elif action is Action.NEXT_CHAPTER:
            self.next_chapter_requested.emit()
        elif action is Action.VOLUME_UP:
            self._change_volume(+5)
        elif action is Action.VOLUME_DOWN:
            self._change_volume(-5)
        elif action in (Action.FULLSCREEN, Action.EXIT_FULLSCREEN):
            self.fullscreen_requested.emit()
        elif action is Action.MUTE:
            self.mute_requested.emit()
        elif action is Action.NEXT_AUDIO:
            track_id = next_track_id(self._tracks, "audio", self._current_track_id("audio"))
            if track_id is not None:
                self.audio_selected.emit(track_id)
                self._show_track_toast("audio", track_id)  # UPDATE2 A4
        elif action is Action.NEXT_SUBTITLE:
            track_id = next_track_id(self._tracks, "sub", self._current_track_id("sub"))
            if track_id is not None:
                self.subtitle_selected.emit(track_id)
                self._show_track_toast("sub", track_id)  # UPDATE2 A4
        elif action is Action.CYCLE_DEINTERLACE:
            self._cycle_deinterlace()
        elif action is Action.PLAYBACK_INFO:
            self.playback_info_requested.emit()
        elif action is Action.OPEN_DISC_MENU:
            self.menu_requested.emit()
        elif action is Action.GO_HOME:
            self.go_home_requested.emit()
        elif action in _MENU_COMMANDS:
            self.menu_command_requested.emit(_MENU_COMMANDS[action])

    def _change_volume(self, delta: int) -> None:
        self.volume_selected.emit(max(0, min(100, self._volume + delta)))

    def _cycle_deinterlace(self) -> None:
        current = self._deinterlace if self._deinterlace in _DEINTERLACE_CYCLE else "auto"
        self._deinterlace = _DEINTERLACE_CYCLE[(_DEINTERLACE_CYCLE.index(current) + 1) % 3]
        self.deinterlace_selected.emit(self._deinterlace)

    # --- surface input ------------------------------------------------------

    def _on_surface_clicked(self) -> None:
        if self._open_popup is not None:
            self.close_popups()
            return
        if self._error_open:
            return
        self.play_pause_requested.emit()

    def _on_surface_pointer_moved(self, pos: QPoint) -> None:
        self._activity()
        if not self._menu_active:
            return
        # UPDATE3 C3: at most one move per interval reaches the player. The
        # first move of a quiet window goes at once and starts the cooldown;
        # moves inside the window only replace the pending one.
        self._pending_menu_move = pos
        if not self._menu_move_timer.isActive():
            self._flush_menu_move()
            self._menu_move_timer.start()

    def _on_surface_pointer_clicked(self, pos: QPoint) -> None:
        if not self._menu_active:
            return
        # UPDATE3 C3: a click first sends the move that is still waiting,
        # then the click itself.
        self._flush_menu_move()
        self.menu_pointer_requested.emit(pos, True)

    def _flush_menu_move(self) -> None:
        """Send the waiting mouse-move, if one is waiting (UPDATE3 C3)."""
        pos = self._pending_menu_move
        if pos is None:
            return
        self._pending_menu_move = None
        self.menu_pointer_requested.emit(pos, False)

    def _on_menu_move_timeout(self) -> None:
        """UPDATE3 C3: the cooldown is over, so the last position must
        always arrive: a waiting move is sent now."""
        if self._pending_menu_move is None:
            return
        self._flush_menu_move()
        self._menu_move_timer.start()

    def _drop_pending_menu_move(self) -> None:
        """UPDATE3 C3: a waiting move never crosses the end of the menu."""
        self._pending_menu_move = None
        self._menu_move_timer.stop()

    # --- popups --------------------------------------------------------------

    def _on_bar_pointer(self, inside: bool) -> None:
        if inside:
            self._activity()

    def _on_audio_requested(self) -> None:
        self._toggle_popup(
            self.audio_popup,
            self.bottom_bar.audio_button,
            lambda: self.audio_popup.set_audio(self._tracks, self._current_track_id("audio")),
        )

    def _on_subtitles_requested(self) -> None:
        self._toggle_popup(
            self.subtitle_popup,
            self.bottom_bar.subtitle_button,
            lambda: self.subtitle_popup.set_subtitles(
                self._tracks,
                self._current_track_id("sub"),
            ),
        )

    def _on_chapters_requested(self) -> None:
        self._toggle_popup(
            self.chapter_popup,
            self.bottom_bar.chapters_button,
            lambda: self.chapter_popup.set_chapters(self._chapter_times, self._chapter_titles),
        )

    def _on_more_requested(self) -> None:
        self._toggle_popup(
            self.more_popup,
            self.bottom_bar.more_button,
            lambda: self.more_popup.refresh(
                self._deinterlace, self._quality, self._settings.subtitle_brightness
            ),
        )

    def _toggle_popup(
        self,
        popup: TrackPopup | ChapterPopup | MorePopup,
        anchor: QToolButton,
        build: Callable[[], None],
    ) -> None:
        if self._open_popup is popup:
            self.close_popups()
            return
        self.close_popups()
        build()
        self._open_popup = popup
        self._popup_anchor = anchor
        popup.show()
        self._place_overlays()
        self._hide_timer.start()  # controls stay visible while a popup is open

    def close_popups(self) -> None:
        for popup in (
            self.audio_popup,
            self.subtitle_popup,
            self.chapter_popup,
            self.more_popup,
        ):
            popup.hide()
        self._open_popup = None
        self._popup_anchor = None

    def _on_audio_track_selected(self, value: int | None) -> None:
        if value is not None:
            self._last_track["audio"] = int(value)
            self.audio_selected.emit(int(value))
            self._show_track_toast("audio", int(value))  # UPDATE2 A4
        self.close_popups()

    def _on_subtitle_track_selected(self, value: int | None) -> None:
        self._last_track["sub"] = int(value) if value is not None else None
        self.subtitle_selected.emit(value)
        self._show_track_toast("sub", value)  # UPDATE2 A4
        self.close_popups()

    def _show_track_toast(self, kind: str, track_id: int | None) -> None:
        """UPDATE2 A4: show what a key or a popup just changed, with the
        same numbered label the popup row shows (A5)."""
        if kind == "sub" and track_id is None:
            text = "Subtitles: Off"
        else:
            prefix = "Audio: " if kind == "audio" else "Subtitles: "
            text = ""
            for tid, label in track_labels(self._tracks, kind):
                if tid == track_id:
                    text = prefix + label
                    break
        if text:
            self.toast.show_message(text)
            self._place_overlays()

    def _on_chapter_selected(self, moment: float) -> None:
        self.seek_requested.emit(moment)
        self.close_popups()

    def _on_more_menu(self) -> None:
        self.close_popups()
        self.menu_requested.emit()

    def _on_more_titles(self) -> None:
        self.close_popups()
        self.titles_requested.emit()

    def _on_more_deinterlace(self, value: str) -> None:
        self._deinterlace = value
        self.deinterlace_selected.emit(value)
        self.close_popups()

    def _on_more_quality(self, value: str) -> None:
        self._quality = value
        self.quality_selected.emit(value)
        self.close_popups()

    def _on_message_closed(self) -> None:
        if self._message_kind == "error":
            self._error_open = False
            self._message_kind = None
            self.message_overlay.hide()
            self.error_closed.emit()
        elif self._message_kind == "opening":
            # UPDATE2 B1: the Back button returns to the home page.
            self._opening = False
            self._opening_show_timer.stop()
            self._opening_elapsed_timer.stop()
            self._message_kind = None
            self.message_overlay.hide()
            self.go_home_requested.emit()
        elif self._message_kind is not None:
            self._message_kind = None
            self.message_overlay.hide()

    def _current_track_id(self, kind: str) -> int | None:
        """The current track id: mpv's selected flag, else the last choice."""
        for entry in self._tracks:
            if isinstance(entry, dict) and entry.get("type") == kind and entry.get("selected"):
                track_id = entry.get("id")
                if isinstance(track_id, int) and not isinstance(track_id, bool):
                    return track_id
        return self._last_track.get(kind)

    # --- overlay visibility and placement ------------------------------------

    def _overlays_allowed(self) -> bool:
        window = self.window()
        return self.isVisible() and not window.isMinimized()

    def _all_overlays(self) -> tuple:
        return (
            self.top_bar,
            self.bottom_bar,
            self.audio_popup,
            self.subtitle_popup,
            self.chapter_popup,
            self.more_popup,
            self.stats_panel,
            self.message_overlay,
            self.toast,
        )

    def _activity(self) -> None:
        """Any mouse movement shows the controls and the cursor (section 8.3)."""
        if not self._overlays_allowed():
            return
        self.surface.set_cursor_hidden(False)
        self.top_bar.show()
        if not self._menu_active:
            self.bottom_bar.show()
        self._place_overlays()
        self._hide_timer.start()

    def _on_hide_timeout(self) -> None:
        if self._stay_visible():
            self._hide_timer.start()
            return
        self.top_bar.hide()
        self.bottom_bar.hide()
        if not self._menu_active:
            self.surface.set_cursor_hidden(True)

    def _stay_visible(self) -> bool:
        """Controls stay visible while paused, a popup is open, or the pointer
        is over them."""
        if self._paused or self._open_popup is not None:
            return True
        return any(bar.pointer_inside for bar in (self.top_bar, self.bottom_bar))

    def sync_overlays(self) -> None:
        """Reposition or hide the overlays after the window moved or changed."""
        self._place_overlays()

    def _place_overlays(self) -> None:
        if not self._overlays_allowed():
            for overlay in self._all_overlays():
                overlay.hide()
            return
        origin = self.surface.mapToGlobal(QPoint(0, 0))
        width = self.surface.width()
        height = self.surface.height()
        if self.top_bar.isVisible():
            self.top_bar.place(QRect(origin.x(), origin.y(), width, TOP_BAR_HEIGHT))
        if self.bottom_bar.isVisible():
            self.bottom_bar.place(
                QRect(
                    origin.x(),
                    origin.y() + height - BOTTOM_BAR_HEIGHT,
                    width,
                    BOTTOM_BAR_HEIGHT,
                )
            )
        if self._open_popup is not None:
            self._place_popup(self._open_popup)
        if self.stats_panel.isVisible():
            panel_width = self.stats_panel.width()
            x = origin.x() + width - panel_width - theme.SPACING
            y = origin.y() + TOP_BAR_HEIGHT + theme.SPACING
            self.stats_panel.place(QRect(x, y, panel_width, self.stats_panel.height()))
        if self.message_overlay.isVisible():
            self._place_message()
        if self.toast.isVisible():
            # UPDATE2 A4: top centre of the video, just below the top bar,
            # so it never covers the Back button or the disc name.
            width = self.toast.width()
            x = origin.x() + max(0, (self.surface.width() - width) // 2)
            y = origin.y() + TOP_BAR_HEIGHT + theme.SPACING
            self.toast.place(QRect(x, y, width, self.toast.height()))

    def _place_popup(self, popup: TrackPopup | ChapterPopup | MorePopup) -> None:
        origin = self.surface.mapToGlobal(QPoint(0, 0))
        surface_width = self.surface.width()
        surface_height = self.surface.height()
        width = popup.width()
        height = min(popup.content_height(), surface_height - 2 * theme.SPACING)
        anchor = self._popup_anchor
        if anchor is None:
            x = origin.x() + (surface_width - width) // 2
            y = origin.y() + (surface_height - height) // 2
        else:
            anchor_origin = anchor.mapToGlobal(QPoint(0, 0))
            x = anchor_origin.x() + anchor.width() // 2 - width // 2
            bottom = anchor_origin.y() - theme.SPACING  # above the bottom bar
            y = max(origin.y() + theme.SPACING, bottom - height)
            if bottom - height < origin.y() + theme.SPACING:
                height = max(120, bottom - origin.y() - theme.SPACING)
                y = bottom - height
        x = max(
            origin.x() + theme.SPACING,
            min(x, origin.x() + surface_width - width - theme.SPACING),
        )
        popup.place(QRect(x, y, width, max(120, height)))

    def _place_message(self) -> None:
        overlay = self.message_overlay
        origin = self.surface.mapToGlobal(QPoint(0, 0))
        width = overlay.width()
        height = overlay.height()
        x = origin.x() + max(0, (self.surface.width() - width) // 2)
        y = origin.y() + max(0, (self.surface.height() - height) // 2)
        overlay.place(QRect(x, y, width, height))
