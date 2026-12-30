"""The player interface (PLAN.md section 6.1).

``PlayerBase`` declares every signal the UI connects to and every method the
UI calls. ``MpvPlayer`` and ``FakePlayer`` implement all of it. The default
bodies do nothing on purpose: an unimplemented piece degrades quietly instead
of crashing the interface. This is a plain ``QObject`` subclass because
``abc.ABC`` cannot be combined with it (metaclass conflict).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal


@dataclass(frozen=True)
class Edition:
    """One entry of mpv's ``edition-list``. Editions are Blu-ray titles.

    Labels look like ``title: 3 (01:52:10) (00800.mpls)``, sometimes with a
    name after. ``playlist`` and ``duration`` are None for entries such as
    ``Disc Menu`` that carry neither.
    """

    index: int  # position in the list, 0-based
    label: str  # the raw title string from mpv
    name: str  # the text after the (.mpls) part, or the whole label
    playlist: int | None
    duration: float | None


def is_disc_menu(edition: Edition) -> bool:
    """True for the trailing ``Disc Menu`` edition (section 6.5)."""
    return "disc menu" in edition.name.lower() or "disc menu" in edition.label.lower()


def initial_state() -> dict:
    """The state dict both players keep in sync with their signals."""
    return {
        "position": 0.0,
        "duration": 0.0,
        "paused": False,
        "volume": 100,
        "muted": False,
        "menu_active": False,
        "buffering": False,
        "edition": None,
        "playlist": None,
        "chapter": None,
        "chapter_count": 0,
        "tracks": [],
        "video": {},
    }


class PlayerBase(QObject):
    """Signals and methods every player implements."""

    position_changed = Signal(float)
    duration_changed = Signal(float)
    paused_changed = Signal(bool)
    tracks_changed = Signal(list)
    chapters_changed = Signal(list)
    editions_changed = Signal(list)
    menu_active_changed = Signal(bool)
    video_info_changed = Signal(dict)
    buffering_changed = Signal(bool)
    volume_changed = Signal(int)
    muted_changed = Signal(bool)
    file_loaded = Signal()
    ended = Signal()
    failed = Signal(str)
    log_line = Signal(str, str, str)
    # UPDATE3 B8: "opening", "ready" or "". The one signal that is still
    # sent while a prepared disc is quiet, so the home page can show its
    # secondary line without any other public signal leaking.
    prepared_changed = Signal(str)

    def attach(self, window_id: int) -> None:
        """Render into the native window with this handle.

        Called once, before the first ``load_disc``.
        """

    def load_disc(self, device: str, target: str, start: float = 0.0) -> None:
        """Open ``device`` and play ``target``.

        ``target`` is ``"menu"``, ``"longest"`` or ``"mpls/00800"``.
        """

    def prepare_disc(self, device: str, target: str) -> None:
        """Open ``device`` at ``target`` quietly in the background
        (UPDATE3 B1). Nothing the user sees moves; ``prepared_changed``
        says when the disc is ready. May raise ``PlayerError`` like
        ``load_disc`` does."""

    def park(self) -> None:
        """Put the player back to rest (UPDATE3 B6). For ``MpvPlayer``
        with a prepared disc that means paused and silent — the session
        is kept so the next press takes it over. Every other player
        simply stops."""

    def holds_menu_title(self, device: str, playlist: int) -> bool:
        """Whether ``park`` keeps this playlist open in a playback that was
        started with the disc menu. ``load_disc(device, "menu", start)``
        then continues it at ``start``."""
        return False

    def stop(self) -> None:
        """Stop playback and unload the disc."""

    def set_paused(self, paused: bool) -> None:
        """Pause or resume."""

    def toggle_pause(self) -> None:
        """Switch between paused and playing."""

    def seek_to(self, seconds: float) -> None:
        """Jump to an absolute position."""

    def seek_by(self, seconds: float) -> None:
        """Jump relative to the current position."""

    def chapter_step(self, count: int) -> None:
        """Go ``count`` chapters forward; negative goes back."""

    def set_audio(self, track_id: int) -> None:
        """Select an audio track by its mpv track id."""

    def set_subtitle(self, track_id: int | None) -> None:
        """Select a subtitle track; None turns subtitles off."""

    def set_volume(self, volume: int) -> None:
        """Set the volume, 0 to 100."""

    def set_muted(self, muted: bool) -> None:
        """Mute or unmute."""

    def set_deinterlace(self, mode: str) -> None:
        """One of ``"auto"``, ``"yes"``, ``"no"``."""

    def set_subtitle_brightness(self, nits: int) -> None:
        """Set the HDR subtitle peak brightness."""

    def apply_quality(self, preset: str) -> None:
        """Switch scaling presets during playback."""

    def set_passthrough(self, enabled: bool) -> None:
        """Send the original audio bitstream to a receiver."""

    def menu_command(self, action: str, x: float | None = None, y: float | None = None) -> None:
        """Run a disc-menu command.

        Actions: up, down, left, right, select, prev, menu, popup, or —
        while a Java menu is active — the remote's colour buttons red,
        green, yellow and blue (UPDATE2 D4); or ``"mouse-move"``/
        ``"mouse-click"`` with coordinates from 0 to 1 across the video
        picture.
        """

    def video_rect(self) -> tuple[int, int, int, int]:
        """The video picture in physical pixels: x, y, width, height."""
        return (0, 0, 0, 0)

    def current_playlist(self) -> int | None:
        """The playlist number of the edition that is playing, if known."""
        return None

    def snapshot(self) -> dict:
        """The current playback state, for the stats panel."""
        return {}

    def shutdown(self) -> None:
        """Release the player. Runs on the UI thread, at most once, and
        never inside a callback."""
