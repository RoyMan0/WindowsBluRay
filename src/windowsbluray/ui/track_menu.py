"""The audio, subtitle, chapter and "more" popups (PLAN.md section 8.5).

Audio and subtitle popups show one row per track, such as
``English · Dolby TrueHD · 7.1``, with a check mark on the current one.
Subtitles start with "Off". The subtitle brightness slider lives in the
"more" popup (UPDATE2 A6). The label helpers are pure, so the row format
is tested without any widgets.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from windowsbluray import timefmt
from windowsbluray.ui import icons, theme
from windowsbluray.ui.overlay import OverlayWindow, no_focus

MIN_BRIGHTNESS_NITS = 50
MAX_BRIGHTNESS_NITS = 1000

# Language codes to display names. An unknown code is shown as it is.
_LANGUAGES = {
    "en": "English",
    "eng": "English",
    "de": "German",
    "deu": "German",
    "ger": "German",
    "fr": "French",
    "fra": "French",
    "fre": "French",
    "es": "Spanish",
    "spa": "Spanish",
    "it": "Italian",
    "ita": "Italian",
    "ja": "Japanese",
    "jpn": "Japanese",
    "ko": "Korean",
    "kor": "Korean",
    "zh": "Chinese",
    "chi": "Chinese",
    "zho": "Chinese",
    "ru": "Russian",
    "rus": "Russian",
    "pt": "Portuguese",
    "por": "Portuguese",
    "nl": "Dutch",
    "dut": "Dutch",
    "nld": "Dutch",
    "sv": "Swedish",
    "swe": "Swedish",
    "pl": "Polish",
    "pol": "Polish",
    "tr": "Turkish",
    "tur": "Turkish",
    "ar": "Arabic",
    "ara": "Arabic",
    "cs": "Czech",
    "ces": "Czech",
    "cze": "Czech",
    "da": "Danish",
    "dan": "Danish",
    "fi": "Finnish",
    "fin": "Finnish",
    "he": "Hebrew",
    "heb": "Hebrew",
    "hu": "Hungarian",
    "hun": "Hungarian",
    "no": "Norwegian",
    "nor": "Norwegian",
    "th": "Thai",
    "tha": "Thai",
    "bg": "Bulgarian",
    "bul": "Bulgarian",
    "el": "Greek",
    "ell": "Greek",
    "gre": "Greek",
    "et": "Estonian",
    "est": "Estonian",
    "hi": "Hindi",
    "hin": "Hindi",
    "hr": "Croatian",
    "hrv": "Croatian",
    "id": "Indonesian",
    "ind": "Indonesian",
    "is": "Icelandic",
    "ice": "Icelandic",
    "isl": "Icelandic",
    "lt": "Lithuanian",
    "lit": "Lithuanian",
    "lv": "Latvian",
    "lav": "Latvian",
    "ms": "Malay",
    "may": "Malay",
    "msa": "Malay",
    "ro": "Romanian",
    "ron": "Romanian",
    "rum": "Romanian",
    "sk": "Slovak",
    "slk": "Slovak",
    "slo": "Slovak",
    "sl": "Slovenian",
    "slv": "Slovenian",
    "uk": "Ukrainian",
    "ukr": "Ukrainian",
    "vi": "Vietnamese",
    "vie": "Vietnamese",
}

# mpv codec ids to display names. An unknown id is upper-cased and de-hyphenated.
# FIXES B11: "pcm_bluray" is the codec Blu-ray PCM audio arrives as.
_CODECS = {
    "truehd": "Dolby TrueHD",
    "dts-hd-ma": "DTS-HD MA",
    "dts-hd-hr": "DTS-HD HR",
    "dts": "DTS",
    "e-ac3": "Dolby Digital+",
    "eac3": "Dolby Digital+",
    "ac3": "Dolby Digital",
    "aac": "AAC",
    "mp3": "MP3",
    "mp2": "MP2",
    "opus": "Opus",
    "vorbis": "Vorbis",
    "flac": "FLAC",
    "alac": "ALAC",
    "pcm": "PCM",
    "pcm-s16": "PCM",
    "pcm-s16p": "PCM",
    "pcm-s32": "PCM",
    "pcm_bluray": "PCM",
}

# Channel counts to speaker layouts, for track entries that carry a number.
_CHANNEL_LAYOUTS = {2: "2.0", 4: "4.0", 6: "5.1", 8: "7.1"}


def language_name(code: str) -> str:
    """A display name for a language code; unknown codes come back unchanged."""
    if not code:
        return ""
    return _LANGUAGES.get(code.lower(), code)


def codec_name(codec: str) -> str:
    """A display name for an mpv codec id."""
    if not codec:
        return ""
    known = _CODECS.get(codec.lower())
    if known:
        return known
    return codec.replace("-", " ").upper()


def channel_label(value: object) -> str:
    """A channel label from a track entry, or "" when it is not usable."""
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return _CHANNEL_LAYOUTS.get(value, "")
    return ""


def audio_codec_name(entry: object) -> str:
    """Display name of an audio track's codec, reading ``codec-profile``.

    FIXES B11: mpv reports DTS-HD MA and DTS-HD HR both as codec ``dts``,
    with the variant in ``codec-profile``; Blu-ray PCM arrives as
    ``pcm_bluray``. A plain ``dts`` stays DTS.
    """
    if not isinstance(entry, dict):
        return ""
    codec = str(entry.get("codec") or "")
    if codec.lower() == "dts":
        profile = str(entry.get("codec-profile") or "").upper()
        if "DTS-HD MA" in profile:
            return "DTS-HD MA"
        if "DTS-HD HRA" in profile:
            return "DTS-HD HR"
    return codec_name(codec)


def audio_channels(entry: object) -> str:
    """Channel layout label of an audio track, or "" when unknown.

    FIXES B11: mpv track entries carry ``demux-channel-count``, not
    ``channels``.
    """
    if not isinstance(entry, dict):
        return ""
    return channel_label(entry.get("demux-channel-count"))


def track_label(entry: object, kind: str) -> str:
    """One popup row label, e.g. ``English · Dolby TrueHD · 7.1`` (section 8.5).

    ``entry`` is one mpv ``track-list`` record and ``kind`` is ``"audio"`` or
    ``"sub"``. Missing parts are left out, like the home page fact line; a row
    is never empty.
    """
    if not isinstance(entry, dict):
        return ""
    language = str(entry.get("lang") or entry.get("title") or "")
    if kind == "audio":
        parts: list[str] = []
        if language:
            parts.append(language_name(language))
        codec = audio_codec_name(entry)
        if codec:
            parts.append(codec)
        channels = audio_channels(entry)
        if channels:
            parts.append(channels)
        if not parts:
            parts.append(f"Audio {entry.get('id', '?')}")
        return " · ".join(parts)
    if language:
        return language_name(language)
    return f"Subtitle {entry.get('id', '?')}"


def next_track_id(tracks: list, kind: str, current: int | None) -> int | None:
    """The next track id of ``kind`` in a cycle; None when there is none."""
    ids = [
        entry["id"]
        for entry in tracks
        if isinstance(entry, dict)
        and entry.get("type") == kind
        and isinstance(entry.get("id"), int)
        and not isinstance(entry.get("id"), bool)
    ]
    if not ids:
        return None
    if current in ids:
        return ids[(ids.index(current) + 1) % len(ids)]
    return ids[0]


def track_labels(tracks: list, kind: str) -> list[tuple[int, str]]:
    """Row labels for the entries of one kind, with duplicates numbered.

    UPDATE2 A5: a real disc listed "English" twice in the subtitle popup.
    When several rows would have the same text, the second one on and later
    get a number: ``English``, ``English (2)``, ``English (3)``. Returns
    ``(track id, label)`` pairs in the list order; entries of the other
    kind and entries without a usable id are left out.
    """
    pairs: list[tuple[int, str]] = []
    counts: dict[str, int] = {}
    for entry in tracks:
        if not isinstance(entry, dict) or entry.get("type") != kind:
            continue
        track_id = entry.get("id")
        if not isinstance(track_id, int) or isinstance(track_id, bool):
            continue
        base = track_label(entry, kind)
        count = counts.get(base, 0) + 1
        counts[base] = count
        pairs.append((track_id, base if count == 1 else f"{base} ({count})"))
    return pairs


def chapter_times(entries: list) -> tuple[list[float], list[str]]:
    """Times and titles from mpv's ``chapter-list``, read defensively."""
    times: list[float] = []
    titles: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        value = entry.get("time")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        title = entry.get("title")
        times.append(float(value))
        titles.append(title if isinstance(title, str) else "")
    return times, titles


class MenuRow(QWidget):
    """One popup row: check-mark space, text, and a full-width hover."""

    clicked = Signal()

    CHECK_WIDTH = 20

    def __init__(self, text: str, checked: bool = False, level: int = 0) -> None:
        super().__init__()
        self.setProperty("role", "row" if level == 0 else "row-sub")
        self.setMouseTracking(True)
        self._text = text
        self._checked = checked
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12 + level * 16, 6, 12, 6)
        layout.setSpacing(theme.SPACING)
        check = QLabel()
        check.setFixedWidth(self.CHECK_WIDTH)
        if checked:
            check.setPixmap(icons.pixmap("check", 16, theme.ACCENT))
        layout.addWidget(check)
        label = QLabel(text)
        # Rows sit in a fixed-width popup: a long chapter or track label must
        # wrap, or the layout minimum would push it outside the popup and
        # clip the text.
        label.setWordWrap(True)
        layout.addWidget(label)
        layout.addStretch(1)
        self.setMinimumHeight(theme.CONTROL_MIN_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def text(self) -> str:
        return self._text

    @property
    def checked(self) -> bool:
        return self._checked

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _PopupBase(OverlayWindow):
    """Shared popup chrome: a scrollable column of rows, fixed width."""

    WIDTH = 320

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.setFixedWidth(self.WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(theme.SPACING, theme.SPACING, theme.SPACING, theme.SPACING)
        self._scroll = QScrollArea()
        self._scroll.setProperty("role", "menu")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(2)
        self._scroll.setWidget(self._container)
        outer.addWidget(self._scroll)

    def clear_rows(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def add_row(
        self, text: str, on_click: Callable[[], None], checked: bool = False, level: int = 0
    ) -> MenuRow:
        row = MenuRow(text, checked=checked, level=level)
        no_focus(row)
        row.clicked.connect(on_click)
        self._layout.addWidget(row)
        return row

    def add_header(self, text: str) -> None:
        label = QLabel(text)
        label.setProperty("role", "header")
        self._layout.addWidget(label)

    def content_height(self) -> int:
        """The height the popup wants, before any capping.

        FIXES E7: every row counts at the larger of its size hint and its
        minimum height — a MenuRow is at least 36 px tall while its size
        hint is smaller, and summing the hints alone made the popup
        scroll although there was room.
        """
        height = 2 * theme.SPACING  # the outer margins
        count = self._layout.count()
        for index in range(count):
            item = self._layout.itemAt(index)
            if item is not None and item.widget() is not None:
                widget = item.widget()
                height += max(widget.sizeHint().height(), widget.minimumHeight())
        height += max(0, count - 1) * self._layout.spacing()
        return height

    def widgets(self) -> list[QWidget]:
        """Every row widget currently in the popup, in order."""
        result: list[QWidget] = []
        for index in range(self._layout.count()):
            item = self._layout.itemAt(index)
            if item is not None and item.widget() is not None:
                result.append(item.widget())
        return result

    def rows(self) -> list[MenuRow]:
        """The clickable rows currently in the popup, in order."""
        return [widget for widget in self.widgets() if isinstance(widget, MenuRow)]


class TrackPopup(_PopupBase):
    """Audio or subtitle track rows (section 8.5).

    ``track_selected`` carries the mpv track id, or ``None`` for the
    subtitle "Off" row. UPDATE2 A6 moved the brightness slider to the
    ``MorePopup``; this popup has no brightness API at all.
    """

    track_selected = Signal(object)

    def set_audio(self, tracks: list, current: int | None) -> None:
        self._build(tracks, current, kind="audio", with_off=False)

    def set_subtitles(self, tracks: list, current: int | None) -> None:
        self._build(tracks, current, kind="sub", with_off=True)

    def _build(self, tracks: list, current: int | None, kind: str, with_off: bool) -> None:
        self.clear_rows()
        if with_off:
            self.add_row("Off", lambda: self.track_selected.emit(None), checked=current is None)
        # UPDATE2 A5: the labels come from track_labels, so equal rows are
        # numbered (English, English (2)) and the ids still match.
        for track_id, label in track_labels(tracks, kind):
            self.add_row(
                label,
                lambda tid=track_id: self.track_selected.emit(tid),
                checked=track_id == current,
            )


class ChapterPopup(_PopupBase):
    """The chapter list behind the "chapters" button (section 8.5)."""

    chapter_selected = Signal(float)

    def set_chapters(self, times: list[float], titles: list[str]) -> None:
        self.clear_rows()
        for index, (moment, title) in enumerate(zip(times, titles, strict=True), start=1):
            text = f"{index}. {timefmt.format_time(moment)}"
            if title:
                text += f" · {title}"
            self.add_row(text, lambda moment=moment: self.chapter_selected.emit(moment))


class MorePopup(_PopupBase):
    """The "more" popup (section 8.5): disc menu, titles, deinterlace, quality,
    subtitle brightness, playback info and settings."""

    menu_requested = Signal()
    titles_requested = Signal()
    deinterlace_selected = Signal(str)
    quality_selected = Signal(str)
    playback_info_requested = Signal()
    settings_requested = Signal()
    brightness_changed = Signal(int)  # UPDATE2 A6: from the subtitle popup

    DEINTERLACE = (("auto", "Auto"), ("yes", "On"), ("no", "Off"))
    QUALITY = (("auto", "Auto"), ("quality", "Quality"), ("performance", "Performance"))

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._brightness_slider: QSlider | None = None

    @property
    def brightness_slider(self) -> QSlider | None:
        """The subtitle brightness slider, or None before the first refresh."""
        return self._brightness_slider

    def refresh(self, deinterlace: str, quality: str, brightness: int) -> None:
        """Rebuild the rows, with check marks on the current values."""
        self.clear_rows()
        self._brightness_slider = None
        self.add_row("Disc menu", self.menu_requested.emit)
        self.add_row("All titles", self.titles_requested.emit)
        self.add_header("Deinterlace")
        for value, label in self.DEINTERLACE:
            self.add_row(
                label,
                lambda v=value: self.deinterlace_selected.emit(v),
                checked=value == deinterlace,
                level=1,
            )
        self.add_header("Quality")
        for value, label in self.QUALITY:
            self.add_row(
                label,
                lambda v=value: self.quality_selected.emit(v),
                checked=value == quality,
                level=1,
            )
        # UPDATE2 A6: the brightness slider moved here from the subtitle
        # popup, under a header that says what it really changes.
        self.add_header("Subtitle brightness (HDR)")
        self._add_brightness(brightness)
        self.add_row("Playback info", self.playback_info_requested.emit)
        self.add_row("Settings", self.settings_requested.emit)

    def _add_brightness(self, nits: int) -> None:
        """The slider row, built exactly like a ``MenuRow`` — same role,
        margins and minimum height — so it keeps the popup's background
        instead of showing a darker box around the slider."""
        row = QWidget()
        row.setProperty("role", "row")
        row.setMouseTracking(True)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(theme.SPACING)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(MIN_BRIGHTNESS_NITS, MAX_BRIGHTNESS_NITS)
        # The value is set before the connections: rebuilding the popup must
        # not fire a brightness change for the stored value.
        slider.setValue(max(MIN_BRIGHTNESS_NITS, min(MAX_BRIGHTNESS_NITS, int(nits))))
        no_focus(slider)
        self._brightness_slider = slider
        value_label = QLabel()
        value_label.setProperty("role", "secondary")
        value_label.setFixedWidth(40)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value_label.setText(str(slider.value()))
        slider.valueChanged.connect(self.brightness_changed.emit)
        slider.valueChanged.connect(lambda value: value_label.setText(str(int(value))))
        row.setMinimumHeight(theme.CONTROL_MIN_HEIGHT)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        self._layout.addWidget(row)
