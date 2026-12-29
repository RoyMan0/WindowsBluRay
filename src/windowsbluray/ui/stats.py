"""The playback info panel (PLAN.md section 8.7).

The pure helpers below compute the source format, the output range and the
one-time HDR hint from the player's video info and track list, so they are
tested without any widgets. :class:`StatsPanel` is the overlay itself: it
refreshes once per second while it is visible and reads ``player.snapshot()``,
showing "—" for anything unknown.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from windowsbluray.player.base import PlayerBase
from windowsbluray.settings import Settings
from windowsbluray.ui import theme
from windowsbluray.ui.overlay import OverlayWindow, no_focus
from windowsbluray.ui.track_menu import audio_channels, audio_codec_name, codec_name

DASH = "—"

# Sources that count as HDR for the one-time hint (section 8.7).
HDR_SOURCES = ("HDR10", "Dolby Vision", "HLG")

HDR_HINT_TITLE = "HDR display"
HDR_HINT = "This is an HDR movie. To see it in HDR, turn on HDR in Windows (Win+Alt+B)."


def selected_track(tracks: list, kind: str) -> dict | None:
    """The track entry marked selected, else the first one of that kind."""
    entries = [entry for entry in tracks if isinstance(entry, dict) and entry.get("type") == kind]
    for entry in entries:
        if entry.get("selected"):
            return entry
    return entries[0] if entries else None


def source_format(video: dict, tracks: list) -> str:
    """``Dolby Vision``, ``HDR10``, ``HLG`` or ``SDR`` (section 8.7).

    A selected video track carrying ``dolby-vision-profile`` is Dolby Vision;
    otherwise ``video-params/gamma`` of ``pq`` is HDR10, ``hlg`` is HLG and
    anything else is SDR.
    """
    track = selected_track(tracks, "video")
    if track is not None and track.get("dolby-vision-profile"):
        return "Dolby Vision"
    gamma = video.get("gamma")
    if gamma == "pq":
        return "HDR10"
    if gamma == "hlg":
        return "HLG"
    return "SDR"


def output_is_hdr(video: dict) -> bool:
    """True when the output range is HDR: ``video-target-params/gamma`` is pq."""
    return video.get("target_gamma") == "pq"


def needs_hdr_hint(video: dict, tracks: list) -> bool:
    """True when an HDR source is tone-mapped to a known SDR output."""
    if video.get("target_gamma") is None or output_is_hdr(video):
        return False
    return source_format(video, tracks) in HDR_SOURCES


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _resolution(width: object, height: object) -> str:
    if _is_number(width) and _is_number(height) and width > 0 and height > 0:
        return f"{int(width)}x{int(height)}"
    return ""


def format_stats(state: dict, settings: Settings) -> list[tuple[str, str]]:
    """One ``(label, value)`` row per line of the panel (section 8.7).

    ``state`` is ``player.snapshot()``; unknown parts become "—".
    """
    video = state.get("video") if isinstance(state.get("video"), dict) else {}
    tracks = state.get("tracks") if isinstance(state.get("tracks"), list) else []
    if not video:
        video_rows = [
            (label, DASH)
            for label in (
                "Source",
                "Output size",
                "Frame rate",
                "HDR format",
                "Output",
                "Decoder",
                "Dropped frames",
            )
        ]
    else:
        resolution = _resolution(video.get("width"), video.get("height"))
        track = selected_track(tracks, "video")
        codec = codec_name(str(track.get("codec") or "")) if track is not None else ""
        source = " · ".join(part for part in (resolution, codec) if part) or DASH
        fps = video.get("fps")
        hwdec = video.get("hwdec")
        dropped = video.get("dropped_frames")
        video_rows = [
            ("Source", source),
            (
                "Output size",
                _resolution(video.get("target_width"), video.get("target_height")) or DASH,
            ),
            ("Frame rate", f"{fps:g} fps" if _is_number(fps) else DASH),
            ("HDR format", source_format(video, tracks)),
            (
                "Output",
                "HDR" if output_is_hdr(video) else ("SDR" if video.get("target_gamma") else DASH),
            ),
            (
                "Decoder",
                hwdec if isinstance(hwdec, str) and hwdec not in ("", "no") else "Software",
            ),
            ("Dropped frames", str(int(dropped)) if _is_number(dropped) else DASH),
        ]
    audio = selected_track(tracks, "audio")
    if audio is None:
        audio_value = DASH
    else:
        # FIXES B11: the same label helpers as the track popups, so the
        # panel and the popup never disagree about an audio track.
        parts = [
            part
            for part in (
                audio_codec_name(audio),
                audio_channels(audio),
            )
            if part
        ]
        audio_value = " · ".join(parts) or DASH
    playlist = state.get("playlist")
    return video_rows + [
        ("Audio", audio_value),
        ("Passthrough", "On" if settings.passthrough else "Off"),
        ("Playlist", f"{int(playlist):05d}" if _is_number(playlist) else DASH),
    ]


class StatsPanel(OverlayWindow):
    """The playback info overlay, refreshed once per second while visible."""

    REFRESH_INTERVAL_MS = 1000
    WIDTH = 280  # the usual width; a wide font may need more

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.setFixedWidth(self.WIDTH)
        self.setAccessibleName("Playback info")
        no_focus(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            theme.SPACING * 2, theme.SPACING * 2, theme.SPACING * 2, theme.SPACING * 2
        )
        self._rows = QLabel()
        self._rows.setProperty("role", "secondary")
        layout.addWidget(self._rows)
        self._player = None
        self._settings = None
        self._timer = QTimer(self)
        self._timer.setInterval(self.REFRESH_INTERVAL_MS)
        self._timer.timeout.connect(self.refresh)

    def set_source(self, player: PlayerBase, settings: Settings) -> None:
        """Where the panel reads its data from; called on first playback."""
        self._player = player
        self._settings = settings
        self.refresh()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        if self._player is None or self._settings is None:
            self.set_text("")
            return
        rows = format_stats(self._player.snapshot(), self._settings)
        self.set_text("\n".join(f"{label}: {value}" for label, value in rows))

    def set_text(self, text: str) -> None:
        """Show ``text``, widening the panel when a line needs more room."""
        self._rows.setText(text)
        self._rows.ensurePolished()  # the stylesheet decides the font size
        metrics = self._rows.fontMetrics()
        widest = max(metrics.horizontalAdvance(line) for line in text.split("\n"))
        margins = self.layout().contentsMargins()
        width = max(self.WIDTH, widest + margins.left() + margins.right())
        if width != self.width():
            right = self.x() + self.width()
            self.setFixedWidth(width)
            self.move(right - width, self.y())  # stay against the right edge

    @property
    def text(self) -> str:
        """The rendered text, one ``label: value`` line per row."""
        return self._rows.text()
