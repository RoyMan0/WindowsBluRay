"""The real player: python-mpv behind the PlayerBase interface.

PLAN.md section 6.5. ``import mpv`` happens only inside ``__init__`` because
it fails when libmpv is missing. python-mpv callbacks run on another thread;
they may only emit Qt signals and update plain state, never touch widgets or
call back into mpv.
"""

from __future__ import annotations

import logging
import re
import time
from collections import deque
from typing import Any

from windowsbluray import errors, runtime, winapi
from windowsbluray.player import options as mpv_options
from windowsbluray.player.base import Edition, PlayerBase, initial_state
from windowsbluray.settings import Settings

log = logging.getLogger(__name__)

POSITION_INTERVAL = 0.2  # at most five position_changed signals per second
MAX_LOG_LINES = 50  # warning and error lines kept for a failed message

# Every property MpvPlayer observes (section 6.5). All can be None. The last
# two feed the playback info panel of section 8.7 (dropped frames, frame rate).
_OBSERVED = (
    "time-pos",
    "duration",
    "pause",
    "track-list",
    "chapter-list",
    "chapter",
    "edition-list",
    "current-edition",
    "disc-menu-active",
    "video-params",
    "video-target-params",
    "hwdec-current",
    "frame-drop-count",
    "container-fps",
    "paused-for-cache",
    "volume",
    "mute",
)

_PLAYLIST_RE = re.compile(r"\((\d{5})\.mpls\)")
_DURATION_RE = re.compile(r"\((?:(\d+):)?(\d{2}):(\d{2})\)")


def _label_of(entry: object) -> str:
    if isinstance(entry, dict):
        title = entry.get("title")
        if isinstance(title, str):
            return title
    if isinstance(entry, str):
        return entry
    return ""


def _entry_index(entry: object, position: int) -> int:
    """An explicit index or id when the entry carries one, else the position."""
    if isinstance(entry, dict):
        for key in ("index", "id"):
            value = entry.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                return value
    return position


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def _as_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def parse_duration(label: str) -> float | None:
    """Seconds from the first time-like parenthesis, e.g. ``(01:52:10)``."""
    match = _DURATION_RE.search(label)
    if match is None:
        return None
    hours = int(match.group(1) or 0)
    return float(hours * 3600 + int(match.group(2)) * 60 + int(match.group(3)))


def parse_editions(entries: object) -> list[Edition]:
    """Turn mpv's ``edition-list`` value into Edition records.

    Labels look like ``title: 3 (01:52:10) (00800.mpls)``, sometimes with a
    name after. A final edition named ``Disc Menu`` carries neither a
    playlist nor a duration.
    """
    if not isinstance(entries, list):
        return []
    editions: list[Edition] = []
    for position, entry in enumerate(entries):
        label = _label_of(entry)
        if not label:
            continue
        playlist_match = _PLAYLIST_RE.search(label)
        name = label
        if playlist_match is not None:
            tail = label[playlist_match.end() :].strip(" -\u2013:")
            name = tail or label
        editions.append(
            Edition(
                index=_entry_index(entry, position),
                label=label,
                name=name,
                playlist=int(playlist_match.group(1)) if playlist_match else None,
                duration=parse_duration(label),
            )
        )
    return editions


class MpvPlayer(PlayerBase):
    """Drives a real libmpv instance (PLAN.md section 6.5)."""

    def __init__(self, settings: Settings, safe_video: bool = False) -> None:
        super().__init__()
        runtime.prepare(settings)  # must run before the import
        import mpv  # fails when libmpv is missing; that is expected

        self._mpv_module = mpv
        self._settings = settings
        # FIXES B7: "auto" resolves with the battery state at startup, so the
        # first creation options already match what the power check expects.
        preset = (
            "performance"
            if safe_video
            else mpv_options.resolve_preset(settings.quality, winapi.on_battery())
        )
        self._options: dict[str, str] = mpv_options.base_options(settings, safe_video)
        self._options.update(mpv_options.quality_options(preset))
        self._m = None
        self._editions: list[Edition] = []
        self._log_lines: deque[str] = deque(maxlen=MAX_LOG_LINES)
        self._state = initial_state()
        self._last_position = 0.0
        self._shut_down = False
        # FIXES B1: no playlist or position exists until a file has loaded.
        self._loaded = False
        self._start = 0.0
        # UPDATE2 B2: the opening timings behind the INFO log lines. Every
        # load_disc re-arms them, so each opening is timed on its own.
        self._load_started: float | None = None
        self._loaded_at: float | None = None
        self._first_position_logged = False

    # -- lifecycle ---------------------------------------------------------

    def attach(self, window_id: int) -> None:
        if self._m is not None or self._shut_down:
            return
        self._m = self._mpv_module.MPV(
            wid=str(int(window_id)),
            log_handler=self._on_log,
            loglevel="warn",
            **self._options,
        )
        self._subscribe()
        # Settings that are not creation options take effect right away.
        self._apply_all(mpv_options.passthrough_options(self._settings.passthrough))
        self._apply_all(
            {
                "deinterlace": self._settings.deinterlace,
                "volume": str(int(self._settings.volume)),
                "image-subs-hdr-peak": str(int(self._settings.subtitle_brightness)),
                "sub-hdr-peak": str(int(self._settings.subtitle_brightness)),
            }
        )

    def _subscribe(self) -> None:
        for name in _OBSERVED:
            try:
                self._m.observe_property(name, self._on_property)
            except Exception:
                log.warning("could not observe %s", name, exc_info=True)
        try:
            self._m.register_event_callback(self._on_event)
        except Exception:
            log.warning("could not register the event callback", exc_info=True)
        self._enable_file_events()

    def _enable_file_events(self) -> None:
        """Ask libmpv to deliver end-file and file-loaded events.

        python-mpv has no public non-blocking way to do this, so the call
        goes through the module's request function when it exists. Without
        it the player still works; it just will not see those events.
        """
        request = getattr(self._mpv_module, "_mpv_request_event", None)
        handle = getattr(self._m, "_event_handle", None)
        if request is None or handle is None:
            return
        for name in ("END_FILE", "FILE_LOADED"):
            event_id = getattr(self._mpv_module.MpvEventID, name, None)
            if event_id is None:
                continue
            try:
                request(handle, event_id, 1)
            except Exception:
                log.warning("could not enable %s events", name)

    def _on_log(self, level: str, prefix: str, text: str) -> None:
        """python-mpv log handler. Runs on the event thread."""
        line = f"[{prefix}] {text}".strip() if prefix else text.strip()
        if level in ("warn", "error", "fatal"):
            self._log_lines.append(line)
        self.log_line.emit(level, prefix, text)

    # -- property observers --------------------------------------------------

    def _on_property(self, name: str, value: Any) -> None:
        """One handler for every observed property. Runs on the event thread."""
        try:
            self._handle_property(name, value)
        except Exception:
            log.warning("property %s could not be handled", name, exc_info=True)

    def _handle_property(self, name: str, value: Any) -> None:
        if name == "time-pos":
            self._on_time_pos(value)
        elif name == "duration":
            if value is not None:
                duration = float(value)
                self._state["duration"] = duration
                self.duration_changed.emit(duration)
        elif name == "pause":
            if value is not None:
                paused = bool(value)
                self._state["paused"] = paused
                self.paused_changed.emit(paused)
        elif name == "track-list":
            if isinstance(value, list):
                self._state["tracks"] = value
                self.tracks_changed.emit(value)
        elif name == "chapter-list":
            if isinstance(value, list):
                self._state["chapter_count"] = len(value)
                self.chapters_changed.emit(value)
        elif name == "chapter":
            chapter = _as_int(value)
            if chapter is not None:
                self._state["chapter"] = chapter
        elif name == "edition-list":
            self._editions = parse_editions(value)
            self.editions_changed.emit(self._editions)
        elif name == "current-edition":
            edition = _as_int(value)
            if edition is not None:
                # FIXES B2: no cached playlist here; it is computed when read.
                self._state["edition"] = edition
        elif name == "disc-menu-active":
            if value is not None:
                active = bool(value)
                self._state["menu_active"] = active
                self.menu_active_changed.emit(active)
        elif name in (
            "video-params",
            "video-target-params",
            "hwdec-current",
            "frame-drop-count",
            "container-fps",
        ):
            self._update_video_info(name, value)
        elif name == "paused-for-cache":
            if value is not None:
                buffering = bool(value)
                self._state["buffering"] = buffering
                self.buffering_changed.emit(buffering)
        elif name == "volume":
            volume = _as_int(value)
            if volume is not None:
                self._state["volume"] = volume
                self.volume_changed.emit(volume)
        elif name == "mute":
            if value is not None:
                muted = bool(value)
                self._state["muted"] = muted
                self.muted_changed.emit(muted)

    def _on_time_pos(self, value: Any) -> None:
        if value is None:
            return
        position = float(value)
        self._state["position"] = position
        if self._loaded_at is not None and not self._first_position_logged:
            # UPDATE2 B2: file_loaded to the first position change, logged once.
            self._first_position_logged = True
            log.info("first position after load in %.1f s", time.monotonic() - self._loaded_at)
        now = time.monotonic()
        if now - self._last_position >= POSITION_INTERVAL:
            self._last_position = now
            self.position_changed.emit(position)

    def _update_video_info(self, name: str, value: Any) -> None:
        info = dict(self._state["video"])
        if name == "video-params":
            params = value if isinstance(value, dict) else {}
            width = _as_int(params.get("dw"))
            if width is None:
                width = _as_int(params.get("w"))
            height = _as_int(params.get("dh"))
            if height is None:
                height = _as_int(params.get("h"))
            info["width"] = width
            info["height"] = height
            gamma = params.get("gamma")
            info["gamma"] = gamma if isinstance(gamma, str) else None
        elif name == "video-target-params":
            params = value if isinstance(value, dict) else {}
            gamma = params.get("gamma")
            info["target_gamma"] = gamma if isinstance(gamma, str) else None
            width = _as_int(params.get("dw"))
            if width is None:
                width = _as_int(params.get("w"))
            height = _as_int(params.get("dh"))
            if height is None:
                height = _as_int(params.get("h"))
            info["target_width"] = width
            info["target_height"] = height
        elif name == "frame-drop-count":
            info["dropped_frames"] = _as_int(value)
        elif name == "container-fps":
            info["fps"] = float(value) if _as_number(value) is not None else None
        else:  # hwdec-current
            info["hwdec"] = value if isinstance(value, str) else None
        self._state["video"] = info
        self.video_info_changed.emit(info)

    def _playlist_for(self, edition: int) -> int | None:
        for item in self._editions:
            if item.index == edition:
                return item.playlist
        return None

    # -- playback commands ---------------------------------------------------

    def load_disc(self, device: str, target: str, start: float = 0.0) -> None:
        if self._m is None:
            log.warning("load_disc called before attach; ignoring")
            return
        self._log_lines.clear()
        # FIXES B1: drop the previous title's state before the new disc
        # loads, so the 5-second resume save cannot write the old position,
        # duration and playlist under the new disc's id.
        self._loaded = False
        self._start = start
        # UPDATE2 B2: time this opening from load_disc until the file loads.
        self._load_started = time.monotonic()
        self._loaded_at = None
        self._first_position_logged = False
        self._reset_playback_state()
        self._set_property("bluray-device", device)
        # FIXES B4: mpv keeps pause and the track choice between files, so
        # reset them before every loadfile. Mute is deliberately not reset:
        # mpv stays muted, and the icon must keep showing that.
        # UPDATE2 A1: for the target "menu", aid and sid must both stay
        # auto, or mpv stops following the audio and subtitle choices made
        # in the disc's own menu. The other targets keep the B4 behaviour.
        self._set_property("pause", "no")
        self._set_property("aid", "auto")
        if target == "menu":
            self._set_property("sid", "auto")
        else:
            self._set_property("sid", "auto" if self._settings.subtitles_on else "no")
        options = {"start": f"{start:.3f}"} if start > 0 else {}
        try:
            self._m.loadfile(f"bd://{target}", "replace", **options)
        except Exception:
            log.warning("could not load bd://%s", target, exc_info=True)

    def _reset_playback_state(self) -> None:
        """Clear everything that belongs to the title being replaced (B1).

        Volume and mute are deliberately kept: mpv carries them across
        titles (FIXES B4).
        """
        state = self._state
        state["position"] = 0.0
        state["duration"] = 0.0
        state["playlist"] = None
        state["edition"] = None
        state["chapter"] = None
        state["chapter_count"] = 0
        state["menu_active"] = False
        state["tracks"] = []
        state["video"] = {}
        self._editions = []

    def stop(self) -> None:
        self._command("stop")

    def set_paused(self, paused: bool) -> None:
        self._set_property("pause", "yes" if paused else "no")

    def toggle_pause(self) -> None:
        self.set_paused(not self._state["paused"])

    def seek_to(self, seconds: float) -> None:
        self._command("seek", seconds, "absolute")

    def seek_by(self, seconds: float) -> None:
        self._command("seek", seconds, "relative")

    def chapter_step(self, count: int) -> None:
        """Step chapters, but never past the last one (FIXES B6).

        With no chapters at all nothing happens in either direction, and a
        forward step from the last chapter would end the movie, so it does
        nothing either. Going back is always allowed.
        """
        chapter_count = self._state["chapter_count"]
        if chapter_count <= 0:
            return
        if count > 0:
            chapter = self._state["chapter"]
            if chapter is not None and chapter >= chapter_count - 1:
                return
        self._command("add", "chapter", count)

    def set_audio(self, track_id: int) -> None:
        self._set_property("aid", track_id)

    def set_subtitle(self, track_id: int | None) -> None:
        self._set_property("sid", "no" if track_id is None else track_id)

    def set_volume(self, volume: int) -> None:
        self._set_property("volume", volume)

    def set_muted(self, muted: bool) -> None:
        self._set_property("mute", "yes" if muted else "no")

    def set_deinterlace(self, mode: str) -> None:
        self._set_property("deinterlace", mode)

    def set_subtitle_brightness(self, nits: int) -> None:
        value = str(int(nits))
        self._set_property("image-subs-hdr-peak", value)
        self._set_property("sub-hdr-peak", value)

    def apply_quality(self, preset: str) -> None:
        try:
            preset_options = mpv_options.quality_options(preset)
        except ValueError:
            log.warning("unknown quality preset %r", preset)
            return
        # FIXES B7: keep the creation options up to date as well. A change
        # made before the first attach has no libmpv instance to apply to,
        # and without this the next MPV(...) would be built with the old
        # preset and the change would be lost.
        self._options.update(preset_options)
        self._apply_all(preset_options)

    def set_passthrough(self, enabled: bool) -> None:
        self._apply_all(mpv_options.passthrough_options(enabled))

    def menu_command(self, action: str, x: float | None = None, y: float | None = None) -> None:
        if action in ("mouse-move", "mouse-click"):
            if x is None or y is None:
                return
            self._command("discnav", action, f"{x:.6f}", f"{y:.6f}")
        else:
            self._command("discnav", action)

    def current_playlist(self) -> int | None:
        return self._playlist_now()

    def _playlist_now(self) -> int | None:
        """The playlist of the current edition, computed when read (FIXES B2).

        The edition list and the current edition can arrive in any order, so
        the playlist must not be cached from an event. While no file has
        loaded yet, there is no playlist at all (FIXES B1).
        """
        if not self._loaded:
            return None
        edition = self._state["edition"]
        if edition is None:
            return None
        return self._playlist_for(edition)

    def snapshot(self) -> dict:
        state = dict(self._state)
        state["playlist"] = self._playlist_now()
        return state

    def video_rect(self) -> tuple[int, int, int, int]:
        """The video rectangle in physical pixels (PLAN.md section 6.5)."""
        dimensions = self._get("osd-dimensions")
        if not isinstance(dimensions, dict):
            return (0, 0, 0, 0)
        left = _as_int(dimensions.get("ml")) or 0
        top = _as_int(dimensions.get("mt")) or 0
        width = _as_int(dimensions.get("w")) or 0
        height = _as_int(dimensions.get("h")) or 0
        right = _as_int(dimensions.get("mr")) or 0
        bottom = _as_int(dimensions.get("mb")) or 0
        return (left, top, max(0, width - left - right), max(0, height - top - bottom))

    def shutdown(self) -> None:
        """Stop libmpv. Call from the UI thread, at most once, never from a callback."""
        if self._shut_down:
            return
        self._shut_down = True
        if self._m is None:
            return
        try:
            self._m.terminate()
        except Exception:
            log.warning("mpv did not shut down cleanly", exc_info=True)
        finally:
            self._m = None

    # -- raw mpv events -------------------------------------------------------

    def _on_event(self, event: Any) -> None:
        """Handle raw mpv events on the event thread. Emits signals only."""
        event_id = getattr(event, "event_id", None)
        value = getattr(event_id, "value", event_id)
        event_ids = self._mpv_module.MpvEventID
        if value == event_ids.FILE_LOADED:
            # FIXES B1: the new title is open; its position starts where
            # load_disc asked for it.
            self._loaded = True
            self._state["position"] = self._start
            if self._load_started is not None:
                # UPDATE2 B2: load_disc to file_loaded, one decimal place.
                log.info("file loaded in %.1f s", time.monotonic() - self._load_started)
                self._load_started = None
                self._loaded_at = time.monotonic()
            self.file_loaded.emit()
            return
        if value != event_ids.END_FILE:
            return
        reason = getattr(getattr(event, "data", None), "reason", None)
        end_file = self._mpv_module.MpvEventEndFile
        if reason == end_file.EOF:
            self.ended.emit()
        elif reason == end_file.ERROR:
            self.failed.emit(self._failure_message())
        # QUIT, ABORTED and REDIRECT emit nothing (section 6.5).

    def _failure_message(self) -> str:
        explained = errors.explain(list(self._log_lines))
        return f"{explained.title}. {explained.detail}".strip(". ")

    # -- never-crash access to libmpv ---------------------------------------

    def _set_property(self, name: str, value: object) -> None:
        if self._m is None:
            return
        try:
            # Not ``self._m[name]``: python-mpv maps that to ``options/<name>``.
            # The public attribute form hides unknown names, so this uses the
            # method behind it.
            self._m._set_property(name, value)
        except Exception:
            log.warning("could not set %s", name, exc_info=True)

    def _apply_all(self, options: dict[str, str]) -> None:
        for name, value in options.items():
            self._set_property(name, value)

    def _command(self, name: str, *args: object) -> None:
        if self._m is None:
            return
        try:
            self._m.command(name, *args)
        except Exception:
            log.warning("command %s failed", name, exc_info=True)

    def _get(self, name: str) -> Any:
        if self._m is None:
            return None
        try:
            return getattr(self._m, name)  # the live property, not an option
        except Exception:
            return None
