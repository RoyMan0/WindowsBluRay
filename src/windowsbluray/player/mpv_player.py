"""The real player: python-mpv behind the PlayerBase interface.

PLAN.md section 6.5. ``import mpv`` happens only inside ``__init__`` because
it fails when libmpv is missing. python-mpv callbacks run on another thread;
they may only emit Qt signals and update plain state, never touch widgets or
call back into mpv.

UPDATE3 Part A: mpv opens a disc on its own thread and ``stop``, a second
``loadfile`` and ``terminate`` cancel the opening — after which mpv waits for
that thread, which cannot be interrupted. python-mpv calls are synchronous,
so the player keeps a file state (idle, opening, open, closing), queues one
waiting request at a time, runs waiting requests on the UI thread through a
queued signal, and stays silent about a file the user replaced.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Any

from PySide6.QtCore import Qt, Signal

from windowsbluray import errors, runtime, winapi
from windowsbluray.player import options as mpv_options
from windowsbluray.player.base import Edition, PlayerBase, initial_state
from windowsbluray.resume import MIN_DURATION
from windowsbluray.settings import Settings

log = logging.getLogger(__name__)

POSITION_INTERVAL = 0.2  # at most five position_changed signals per second
MAX_LOG_LINES = 50  # warning and error lines kept for a failed message

# UPDATE3 A1: the four values of the file's state in mpv. ``loadfile`` runs
# only in idle and sets opening; FILE_LOADED sets open; END_FILE, for any
# reason, sets idle; stop is sent to mpv only in open and sets closing.
_FILE_IDLE = "idle"
_FILE_OPENING = "opening"
_FILE_OPEN = "open"
_FILE_CLOSING = "closing"

# UPDATE3 A3: the warning about a replaced file's error must never carry a
# path, because the log lines behind the failure message do. Tokens that hold
# a separator become ``[path]``.
_PATH_IN_TEXT = re.compile(r"\S*[\\/]\S*")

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
# UPDATE3 B2: a requested target that names one playlist.
_MPLS_TARGET_RE = re.compile(r"mpls/(\d{5})")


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


def _redact_paths(text: str) -> str:
    """Remove anything that looks like a folder path from a log line."""
    return _PATH_IN_TEXT.sub("[path]", text)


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

    # UPDATE3 A2: mpv events arrive on another thread. A waiting request must
    # run on the UI thread, so the event handlers emit this private signal,
    # connected with QueuedConnection in __init__.
    _pending_ready = Signal()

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
        # UPDATE3 A1: the file's state in mpv. loadfile runs only in idle,
        # stop is sent only in open; the events drive the transitions.
        self._file_state = _FILE_IDLE
        # Both threads change the state; the lock makes "open, so close it" one
        # step. It is never held during a call into mpv.
        self._state_lock = threading.Lock()
        # Whether the user has played the open file. If not, its subtitle
        # track is mpv's own choice.
        self._played = False
        # UPDATE3 A2: the one waiting request — ``("stop",)`` or
        # ``("load", device, target, start)``. A newer one replaces it.
        self._pending: tuple[str, ...] | None = None
        # UPDATE3 A3: while set, the player updates its cached state but
        # emits no public signal at all.
        self._quiet = False
        # UPDATE3 A4: property values that wait for the closing to end.
        self._deferred: dict[str, object] = {}
        # UPDATE3 B1/B2: the session of the file that is open or opening —
        # device, target and the four settings B5 compares. Every loadfile
        # remembers one, because B6 parks any file and B2 decides whether a
        # request fits the session. Cleared when the file ends.
        self._session: tuple[str, str, tuple] | None = None
        # UPDATE3 B8: whether the open or opening file is a prepared one,
        # so a quiet event knows whether the home page's line is about it.
        self._prepared = False
        # UPDATE3 B3: the last chapter list, kept for the takeover re-emit.
        self._chapters: list = []
        # UPDATE3 B10: when the preparing started, for "disc prepared in".
        self._prepared_started: float | None = None
        # UPDATE3 A2: waiting requests run on the UI thread, never on the
        # mpv event thread the handlers run on.
        self._pending_ready.connect(self._run_pending, Qt.ConnectionType.QueuedConnection)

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
        if not self._quiet:
            # UPDATE3 A3: log_line is a public signal like any other.
            self.log_line.emit(level, prefix, text)

    # -- property observers --------------------------------------------------

    def _on_property(self, name: str, value: Any) -> None:
        """One handler for every observed property. Runs on the event thread."""
        try:
            self._handle_property(name, value)
        except Exception:
            log.warning("property %s could not be handled", name, exc_info=True)

    def _handle_property(self, name: str, value: Any) -> None:
        # UPDATE3 A3: while the replaced file is quiet, the cached state
        # still updates, but no public signal is emitted at all.
        if name == "time-pos":
            self._on_time_pos(value)
        elif name == "duration":
            if value is not None:
                duration = float(value)
                self._state["duration"] = duration
                if not self._quiet:
                    self.duration_changed.emit(duration)
        elif name == "pause":
            if value is not None:
                paused = bool(value)
                self._state["paused"] = paused
                if not self._quiet:
                    self.paused_changed.emit(paused)
        elif name == "track-list":
            if isinstance(value, list):
                self._state["tracks"] = value
                if not self._quiet:
                    self.tracks_changed.emit(value)
        elif name == "chapter-list":
            if isinstance(value, list):
                self._state["chapter_count"] = len(value)
                # UPDATE3 B3: the list itself is kept for the takeover.
                self._chapters = value
                if not self._quiet:
                    self.chapters_changed.emit(value)
        elif name == "chapter":
            chapter = _as_int(value)
            if chapter is not None:
                self._state["chapter"] = chapter
        elif name == "edition-list":
            self._editions = parse_editions(value)
            if not self._quiet:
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
                if not self._quiet:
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
                if not self._quiet:
                    self.buffering_changed.emit(buffering)
        elif name == "volume":
            volume = _as_int(value)
            if volume is not None:
                self._state["volume"] = volume
                if not self._quiet:
                    self.volume_changed.emit(volume)
        elif name == "mute":
            if value is not None:
                muted = bool(value)
                self._state["muted"] = muted
                if not self._quiet:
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
        if now - self._last_position >= POSITION_INTERVAL and not self._quiet:
            # UPDATE3 A3: position_changed is a public signal like any other.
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
        if not self._quiet:
            self.video_info_changed.emit(info)

    def _playlist_for(self, edition: int) -> int | None:
        for item in self._editions:
            if item.index == edition:
                return item.playlist
        return None

    # -- playback commands ---------------------------------------------------

    def load_disc(self, device: str, target: str, start: float = 0.0) -> None:
        """Start a new disc or title (UPDATE3 A2).

        A request that cannot run now waits in the one slot; a newer one
        replaces it. In ``open`` the request is stored and ``stop`` is sent,
        so a new file is always preceded by the old one's ``END_FILE`` and no
        event can belong to an older file — unless UPDATE3 B2 applies and
        the open disc is taken over instead.
        """
        if self._m is None:
            log.warning("load_disc called before attach; ignoring")
            return
        state = self._file_state
        if state == _FILE_OPEN:
            # UPDATE3 B2: a disc kept open for the button the user is
            # expected to press is taken over instead of replaced.
            # Only a file that waits in the background counts: loading the
            # target that is playing right now means "open it again".
            if self._prepared and self._session is not None:
                reason = self._take_over_reason(device, target)
                if reason is None:
                    self._pending = None
                    self._take_over(start)
                    return
                # UPDATE3 B10: the kept disc does not fit the request.
                log.info("the prepared disc does not fit (%s), opening again", reason)
                self._prepared = False
                self.prepared_changed.emit("")
            # UPDATE3 A3: the request replaces an open file, so that file
            # becomes quiet. The stop goes out while the state is still open.
            self._quiet = True
            self._pending = ("load", device, target, start)
            self._close_file()
        elif state in (_FILE_OPENING, _FILE_CLOSING):
            # UPDATE3 A2: the request waits; a newer one replaces it. A file
            # on its way out is already quiet (UPDATE3 A3).
            self._quiet = True
            self._pending = ("load", device, target, start)
        else:
            # UPDATE3 A2: the request runs at once. Any request still in the
            # slot — its queued delivery has not happened yet — is replaced.
            self._pending = None
            self._begin_load(device, target, start)

    def prepare_disc(self, device: str, target: str) -> None:
        """Open the disc quietly in the background (UPDATE3 B1).

        A request that cannot run now waits in the one slot — but a
        waiting ``load_disc``, the user's own request, is never replaced.
        """
        if self._m is None:
            log.warning("prepare_disc called before attach; ignoring")
            return
        if self._pending is not None and self._pending[0] == "load":
            return  # UPDATE3 B1: a waiting load_disc is never replaced
        state = self._file_state
        if state == _FILE_OPEN:
            session = self._session
            if session is not None and self._same_device(device, session[0]):
                if target == session[1]:
                    return  # B1: the same disc and target are already prepared
            # UPDATE3 A2: in open the request is stored and stop is sent,
            # so the old file's END_FILE comes before the new prepare.
            self._prepared = False  # the old prepared file is replaced
            self._quiet = True
            self._pending = ("prepare", device, target)
            self._close_file()
            return
        if state == _FILE_IDLE:
            self._pending = None
            self._begin_prepare(device, target)
            return
        # UPDATE3 B1: in opening or closing the request waits in the slot;
        # a newer prepare replaces it. The file being opened or closed
        # becomes quiet, exactly as for a waiting load_disc (UPDATE3 A3).
        self._quiet = True
        self._pending = ("prepare", device, target)

    def _begin_load(self, device: str, target: str, start: float) -> None:
        """Send the loadfile to mpv. Only called when the state is idle
        (UPDATE3 A1); calling it sets ``opening``.

        FIXES B1: the previous title's state is dropped here, so the 5-second
        resume save cannot write the old position, duration and playlist
        under the new disc's id.
        """
        if self._m is None:
            return
        # UPDATE3 A3: the load the user asked for is no longer quiet.
        self._quiet = False
        # UPDATE3 A4: any property value that waited for the closing to end
        # is applied here too, so it cannot be lost when a load starts before
        # the queued request was delivered. The load's own values below are
        # set after it, so they still win for their names.
        self._apply_deferred()
        self._log_lines.clear()
        self._loaded = False
        self._start = start
        # UPDATE2 B2: time this opening from the loadfile until the file
        # loads. A request that waited in the slot is timed from when it
        # actually starts, so the line is the opening's own duration.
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
        # UPDATE3 B5: the player is created before the first Play now, so a
        # language changed on the home page must still count: alang and
        # slang are set before every loadfile, here and in _begin_prepare.
        self._set_property("alang", self._settings.audio_language)
        self._set_property("slang", self._settings.subtitle_language)
        # A menu has no start position; only a takeover can carry one (0.2.1).
        options: dict[str, str] = {}
        if target == "menu":
            options = dict(mpv_options.MENU_FILE_OPTIONS)
        elif start > 0:
            options = {"start": f"{start:.3f}"}
        self._played = True
        # UPDATE3 B1: every file remembers its session — device, target and
        # the settings B5 compares — so B2 and B6 can use it. It is set before
        # the loadfile, because the events arrive on another thread.
        self._session = (device, target, self._settings_signature())
        self._file_state = _FILE_OPENING
        try:
            self._m.loadfile(f"bd://{target}", "replace", **options)
        except Exception:
            # The file never opens. The state goes back to idle so the next
            # request runs instead of waiting for an event that never comes.
            log.warning("could not load bd://%s", target, exc_info=True)
            self._file_state = _FILE_IDLE
            self._session = None

    def _begin_prepare(self, device: str, target: str) -> None:
        """Send the quiet loadfile of a prepared disc (UPDATE3 B1).

        Only called when the state is idle (UPDATE3 A1); calling it sets
        ``opening``. The disc opens exactly as ``load_disc`` opens it, but
        paused and quiet: the home page's line (``prepared_changed``) is
        the only thing the user sees.
        """
        if self._m is None:
            return
        # UPDATE3 B1/B8: the prepared disc is quiet from the start; only
        # prepared_changed reaches the user while it opens.
        self._quiet = True
        # UPDATE3 A4: any property value that waited for the closing to end
        # is applied here too, exactly as in _begin_load.
        self._apply_deferred()
        self._log_lines.clear()
        self._loaded = False
        self._start = 0.0
        # UPDATE3 B10: time the preparing until the file loads.
        self._load_started = time.monotonic()
        self._loaded_at = None
        self._first_position_logged = False
        self._reset_playback_state()
        # UPDATE3 B1/B8: this opening is a prepared one. Set after the
        # reset, which clears the flag of the replaced title.
        self._prepared = True
        self._prepared_started = self._load_started
        self._set_property("bluray-device", device)
        # UPDATE3 B1: the prepared disc opens paused; the track resets and
        # the B5 languages follow the same rules as every loadfile. The
        # menu target keeps sid auto, exactly as _begin_load does — the
        # prepared disc opens as load_disc does (Phase 27).
        self._set_property("pause", "yes")
        self._set_property("aid", "auto")
        if target == "menu":
            self._set_property("sid", "auto")
        else:
            self._set_property("sid", "auto" if self._settings.subtitles_on else "no")
        self._set_property("alang", self._settings.audio_language)
        self._set_property("slang", self._settings.subtitle_language)
        self._played = False
        # UPDATE3 B1: the session of this prepared disc.
        self._session = (device, target, self._settings_signature())
        options = dict(mpv_options.MENU_FILE_OPTIONS) if target == "menu" else {}
        self._file_state = _FILE_OPENING
        try:
            self._m.loadfile(f"bd://{target}", "replace", **options)
        except Exception:
            # The file never opens; the preparing simply did not happen.
            log.warning("could not prepare bd://%s", target, exc_info=True)
            self._file_state = _FILE_IDLE
            self._prepared = False
            self._session = None
            return
        # UPDATE3 B8/B10: the home page learns the disc is opening.
        log.info("preparing %s (%s)", device, target)
        self.prepared_changed.emit("opening")

    def _same_device(self, left: str, right: str) -> bool:
        """UPDATE3 B2: ``E:`` and ``e:\\`` are the same drive."""
        return left.rstrip("\\/").casefold() == right.rstrip("\\/").casefold()

    def _settings_signature(self) -> tuple:
        """UPDATE3 B5: the four settings compared between preparing and
        taking over."""
        settings = self._settings
        return (
            settings.audio_language,
            settings.subtitle_language,
            settings.hardware_decoding,
            settings.key_file,
        )

    def _take_over_reason(self, device: str, target: str) -> str | None:
        """UPDATE3 B2: None when the open session fits this request, else
        the reason it does not — the text B10 logs."""
        session = self._session
        if session is None:  # pragma: no cover — callers check first
            return "another disc"
        session_device, session_target, session_settings = session
        if not self._same_device(device, session_device):
            return "another disc"
        if session_settings != self._settings_signature():
            return "changed settings"
        if target == session_target:
            return None
        if session_target != "menu":
            match = _MPLS_TARGET_RE.fullmatch(target)
            if match is not None:
                playlist = self._ask_playlist()
                if playlist is not None and int(match.group(1)) == playlist:
                    return None
        if target == "menu":
            return "menu requested"
        return "a different target"

    def _ask_playlist(self) -> int | None:
        """The playing playlist, also right after ``FILE_LOADED``.

        mpv sends the property changes after that event, so the cached title
        list can still be empty when a waiting request is decided. UI thread
        only, with an open file.
        """
        playlist = self.current_playlist()
        if playlist is not None:
            return playlist
        editions = parse_editions(self._get("edition-list"))
        edition = _as_int(self._get("current-edition"))
        return next((item.playlist for item in editions if item.index == edition), None)

    def _close_file(self) -> None:
        """Send ``stop`` for the open file (UPDATE3 A1).

        The state changes first: ``END_FILE`` arrives on another thread, and
        can come before the call returns. A file that has just ended by itself
        needs no stop; its ``END_FILE`` runs the waiting request.
        """
        with self._state_lock:
            if self._file_state != _FILE_OPEN:
                return
            self._file_state = _FILE_CLOSING
        try:
            self._m.command("stop")
        except Exception:
            log.warning("command stop failed", exc_info=True)

    def _take_over(self, start: float) -> None:
        """UPDATE3 B3: the user pressed the button the open file was kept
        for; it becomes the played file at once, without a second opening.

        Only called when the state is ``open`` and the session fits.
        """
        prepared = self._prepared
        # 1. The file is the user's now; every signal may flow again.
        self._quiet = False
        self._prepared = False
        if prepared:
            # UPDATE3 B10.
            log.info("using the prepared disc")
        target = self._session[1] if self._session is not None else ""
        # 2. A resume position: seek when the position differs by more than
        #    a second. A menu carries a start only when the movie that was
        #    started from it is resumed (0.2.1, holds_menu_title).
        if target != "menu" or start > 0:
            if abs(float(self._state["position"]) - start) > 1.0:
                self.seek_to(start)
            self._state["position"] = start
        # 3. Subtitles as load_disc sets them — but a track the user already
        #    chose stays (B3: it must not be undone).
        sid = self._get("sid")
        if target != "menu" and not self._played and not self._settings.subtitles_on:
            # mpv chose this track while the setting was still on.
            self._set_property("sid", "no")
        elif not isinstance(sid, int) or isinstance(sid, bool):
            if target == "menu":
                if not self._played:  # 0.2.1: a parked menu keeps the choice
                    self._set_property("sid", "auto")
            else:
                self._set_property("sid", "auto" if self._settings.subtitles_on else "no")
        self._played = True
        # 4. Play.
        self._set_property("pause", "no")
        self._state["paused"] = False
        # 5. The page was reset while the disc waited, so the cached state
        #    is emitted again, in the B3 order.
        self.editions_changed.emit(self._editions)
        self.tracks_changed.emit(self._state["tracks"])
        self.chapters_changed.emit(self._chapters)
        self.duration_changed.emit(self._state["duration"])
        self.video_info_changed.emit(self._state["video"])
        self.menu_active_changed.emit(self._state["menu_active"])
        self.paused_changed.emit(False)
        self.position_changed.emit(self._state["position"])
        # Buffering may have ended while nobody was told.
        self.buffering_changed.emit(self._state["buffering"])
        # UPDATE3 B8: nothing is prepared any more.
        self.prepared_changed.emit("")
        # 6. file_loaded last.
        self.file_loaded.emit()

    def _reset_playback_state(self) -> None:
        """Clear everything that belongs to the title being replaced (B1).

        Volume and mute are deliberately kept: mpv carries them across
        titles (FIXES B4). The session, the prepared flag and the chapter
        cache belong to the replaced title too (UPDATE3 B1/B3).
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
        self._session = None
        self._prepared = False
        self._chapters = []
        self._prepared_started = None

    def stop(self) -> None:
        """Stop playback (UPDATE3 A2).

        The stop is a request like any other: in ``open`` it goes out and the
        file closes; in ``opening`` it replaces any waiting request and waits
        for the opening to end; in ``closing`` it empties the slot; in
        ``idle`` it does nothing. A prepared disc that is let go (UPDATE3
        B7) clears the home page's line.
        """
        state = self._file_state
        if state == _FILE_OPEN:
            # UPDATE3 A3: the file the user stops becomes quiet, so its
            # END_FILE reaches nobody. The stop goes out while open.
            self._quiet = True
            self._pending = None
            self._close_file()
        elif state == _FILE_OPENING:
            self._quiet = True
            self._pending = ("stop",)
            # Nothing may take over this opening any more. The next request can
            # be for another disc in the same drive.
            self._session = None
        elif state == _FILE_CLOSING:
            self._pending = None
        else:
            # idle: nothing to stop. A request still in the slot has not been
            # delivered yet; the stop is the newest request, so it replaces
            # it (UPDATE3 A2).
            self._pending = None
        if self._prepared:
            # UPDATE3 B7/B8: the prepared disc is let go; the home page's
            # line clears, and the quiet END_FILE that follows will not
            # repeat it.
            self._prepared = False
            self.prepared_changed.emit("")

    def park(self) -> None:
        """UPDATE3 B6: leave the playback screen with the disc open.

        In ``open`` the file pauses and goes quiet; the session stays, so
        the next press takes it over. In ``opening`` a waiting request is
        dropped, the file pauses and goes quiet, and the opening goes on as
        a prepared one. Every other state stops as before.
        """
        state = self._file_state
        if state == _FILE_OPEN:
            self._set_property("pause", "yes")
            self._quiet = True
            self._prepared = True
            # UPDATE3 B8: the disc is ready to be taken over.
            self.prepared_changed.emit("ready")
        elif state == _FILE_OPENING:
            self._pending = None
            self._set_property("pause", "yes")
            self._quiet = True
            self._prepared = True
            # UPDATE3 B8: the opening goes on as a prepared one.
            self.prepared_changed.emit("opening")
        else:
            self.stop()

    def holds_menu_title(self, device: str, playlist: int) -> bool:
        """0.2.1: see ``PlayerBase``. UI thread only."""
        session = self._session
        if (
            self._file_state != _FILE_OPEN
            or not self._prepared
            or session is None
            or session[1] != "menu"
            or self._take_over_reason(device, "menu") is not None
        ):
            return False
        if not self._state["menu_active"]:
            return self._ask_playlist() == playlist
        # 0.2.2: some discs draw a popup over a paused movie. mpv then reports
        # an active menu and no playlist, but the length is still the movie's.
        length = float(self._state["duration"])
        return length >= MIN_DURATION and any(
            item.playlist == playlist
            and item.duration is not None
            and abs(item.duration - length) < 1.5
            for item in self._editions
        )

    def _run_pending(self) -> None:
        """Run a waiting request. UI thread only (UPDATE3 A2).

        Connected to the private ``_pending_ready`` signal with
        ``QueuedConnection``: mpv events arrive on another thread, and a
        python-mpv call made while a disc opens would block the UI thread.
        """
        if self._shut_down or self._m is None:
            return
        if self._file_state == _FILE_OPEN:
            pending = self._pending
            if pending is None:
                if self._quiet and self._session is not None and self._prepared:
                    # UPDATE3 B8: the prepared disc finished opening and
                    # nothing else wants it — it is ready.
                    self.prepared_changed.emit("ready")
                return
            if pending[0] == "load" and self._session is not None:
                # UPDATE3 B2: a load that arrived during an opening is
                # decided here: the kept disc is taken over when it fits,
                # and the normal stop-and-load runs when it does not.
                reason = self._take_over_reason(pending[1], pending[2])
                if reason is None:
                    self._pending = None
                    self._take_over(pending[3])
                    return
                if self._prepared:
                    # UPDATE3 B10.
                    log.info("the prepared disc does not fit (%s), opening again", reason)
                    self._prepared = False
                    self.prepared_changed.emit("")
            elif pending[0] == "prepare" and self._session is not None:
                # UPDATE3 B1: the file that just finished opening is
                # exactly what the waiting prepare asked for.
                session = self._session
                if self._same_device(pending[1], session[0]) and pending[2] == session[1]:
                    self._pending = None
                    return
            # UPDATE3 A2: a file that finished opening while a stop, a load
            # or a prepare waits is stopped; a waiting load or prepare stays
            # for the idle.
            if pending[0] == "stop":
                self._pending = None
            self._close_file()
        elif self._file_state == _FILE_IDLE:
            # UPDATE3 A4: the values that waited for the closing end apply.
            self._apply_deferred()
            pending = self._pending
            self._pending = None
            if pending is not None and pending[0] == "load":
                self._begin_load(pending[1], pending[2], pending[3])
            elif pending is not None and pending[0] == "prepare":
                # UPDATE3 B1: the waiting prepare runs now.
                self._begin_prepare(pending[1], pending[2])
            # A waiting "stop" in idle does nothing (UPDATE3 A2).

    def _apply_deferred(self) -> None:
        """Apply the property values that waited for the closing to end
        (UPDATE3 A4). Runs on the UI thread when the state is idle."""
        if not self._deferred:
            return
        deferred = self._deferred
        self._deferred = {}
        for name, value in deferred.items():
            self._set_property(name, value)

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
            # UPDATE3 A1: the file finished opening. FIXES B1: its position
            # starts where load_disc asked for it.
            self._file_state = _FILE_OPEN
            self._loaded = True
            self._state["position"] = self._start
            if self._load_started is not None:
                if self._quiet:
                    # UPDATE3 B10: a prepared disc's opening is timed on its
                    # own line; a park-turned-prepared one has no timing.
                    if self._prepared_started is not None:
                        log.info(
                            "disc prepared in %.1f s", time.monotonic() - self._prepared_started
                        )
                    self._prepared_started = None
                else:
                    # UPDATE2 B2: load_disc to file_loaded, one decimal place.
                    log.info("file loaded in %.1f s", time.monotonic() - self._load_started)
                self._load_started = None
                self._loaded_at = time.monotonic()
            if not self._quiet:
                # UPDATE3 A3: a file the user replaced is silent.
                self.file_loaded.emit()
            # UPDATE3 A2: a waiting request runs on the UI thread.
            self._pending_ready.emit()
            return
        if value != event_ids.END_FILE:
            return
        reason = getattr(getattr(event, "data", None), "reason", None)
        end_file = self._mpv_module.MpvEventEndFile
        # UPDATE3 B1: the file is gone; its session and prepared flag end
        # with it, so after the movie ended nothing is prepared again (B6).
        was_prepared = self._prepared
        was_quiet = self._quiet
        self._session = None
        self._prepared = False
        self._prepared_started = None
        # UPDATE3 A1: END_FILE, for any reason, sets idle, so the next load
        # runs at once and no event can belong to an older file. It comes
        # last: from here on, the UI thread may start the next file.
        with self._state_lock:
            self._file_state = _FILE_IDLE
        if was_quiet:
            if reason == end_file.ERROR:
                # UPDATE3 A3: an error in a replaced file is logged as a
                # warning without paths, and nothing else happens.
                log.warning(
                    "the replaced file could not be opened: %s",
                    _redact_paths(self._failure_message()),
                )
            if was_prepared:
                # UPDATE3 B7/B8: a prepared file that ended — failed after
                # an eject, or was stopped — clears the home page's line.
                self.prepared_changed.emit("")
            self._pending_ready.emit()
            return
        if reason == end_file.EOF:
            self.ended.emit()
        elif reason == end_file.ERROR:
            self.failed.emit(self._failure_message())
        # QUIT, ABORTED and REDIRECT emit nothing (section 6.5).
        self._pending_ready.emit()

    def _failure_message(self) -> str:
        explained = errors.explain(list(self._log_lines))
        return f"{explained.title}. {explained.detail}".strip(". ")

    # -- never-crash access to libmpv ---------------------------------------

    def _set_property(self, name: str, value: object) -> None:
        if self._m is None:
            return
        if self._file_state == _FILE_CLOSING:
            # UPDATE3 A4: no mpv call in closing; the value waits and the
            # last one per name wins. It is applied when idle.
            self._deferred[name] = value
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
        if self._m is None or self._file_state == _FILE_CLOSING:
            return  # UPDATE3 A4: no commands in closing
        try:
            self._m.command(name, *args)
        except Exception:
            log.warning("command %s failed", name, exc_info=True)

    def _get(self, name: str) -> Any:
        if self._m is None or self._file_state == _FILE_CLOSING:
            return None  # UPDATE3 A4: no gets in closing
        try:
            return getattr(self._m, name)  # the live property, not an option
        except Exception:
            return None
