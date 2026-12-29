"""Tests for the track popups and their pure helpers (PLAN.md section 8.5).

The label helpers are checked against the plan's example row
``English · Dolby TrueHD · 7.1``; the popups for their rows, check marks,
"Off" row, the more popup's brightness slider and selection signals.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QMargins
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from windowsbluray.ui import theme
from windowsbluray.ui.overlay import OverlayWindow
from windowsbluray.ui.track_menu import (
    ChapterPopup,
    MenuRow,
    MorePopup,
    TrackPopup,
    channel_label,
    chapter_times,
    codec_name,
    language_name,
    next_track_id,
    track_label,
    track_labels,
)


@pytest.fixture
def themed(qapp: QApplication) -> Iterator[None]:
    """The real application stylesheet, restored afterwards."""
    qapp.setStyleSheet(theme.stylesheet())
    yield
    qapp.setStyleSheet("")


AUDIO_TRACKS = [
    {"id": 1, "type": "audio", "lang": "en", "codec": "truehd", "demux-channel-count": 8},
    {"id": 2, "type": "audio", "lang": "de", "codec": "dts-hd-ma"},
    {"id": 3, "type": "video", "lang": "", "codec": "hevc"},
    {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
]

SUB_TRACKS = [
    {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
    {"id": 5, "type": "sub", "lang": "fr", "codec": "hdmv-pgs"},
]

# UPDATE2 A5: a real disc listed "English" twice in the subtitle popup.
DUPE_SUBS = [
    {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
    {"id": 5, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
    {"id": 6, "type": "sub", "lang": "fr", "codec": "hdmv-pgs"},
    {"id": 7, "type": "sub", "lang": "en", "codec": "hdmv-pgs"},
]


def make_popup[PopupT: OverlayWindow](qtbot: QtBot, popup: PopupT) -> PopupT:
    qtbot.addWidget(popup)
    return popup


# --- pure helpers ------------------------------------------------------------


def test_language_names() -> None:
    assert language_name("eng") == "English"
    assert language_name("en") == "English"
    assert language_name("deu") == "German"
    assert language_name("ja") == "Japanese"
    assert language_name("xx") == "xx"  # unknown codes come back unchanged
    assert language_name("") == ""


def test_codec_names() -> None:
    assert codec_name("truehd") == "Dolby TrueHD"
    assert codec_name("dts-hd-ma") == "DTS-HD MA"
    assert codec_name("e-ac3") == "Dolby Digital+"
    assert codec_name("weird-codec") == "WEIRD CODEC"
    assert codec_name("") == ""


def test_channel_labels() -> None:
    assert channel_label("7.1") == "7.1"
    assert channel_label(8) == "7.1"
    assert channel_label(6) == "5.1"
    assert channel_label(2) == "2.0"
    assert channel_label(3) == ""  # an unusable count is left out
    assert channel_label(None) == ""
    assert channel_label(True) == ""


# --- Phase 12, FIXES B11: audio names and channels from real mpv entries ----


def test_dts_profile_names_the_hd_variant() -> None:
    """B11: mpv reports DTS-HD MA and DTS-HD HR as codec "dts" plus a
    "codec-profile"; a plain dts stays DTS."""
    ma = {"id": 1, "type": "audio", "lang": "en", "codec": "dts", "codec-profile": "DTS-HD MA"}
    hra = {"id": 2, "type": "audio", "lang": "en", "codec": "dts", "codec-profile": "DTS-HD HRA"}
    plain = {"id": 3, "type": "audio", "lang": "en", "codec": "dts"}
    assert track_label(ma, "audio") == "English · DTS-HD MA"
    assert track_label(hra, "audio") == "English · DTS-HD HR"
    assert track_label(plain, "audio") == "English · DTS"


def test_pcm_bluray_shows_as_pcm() -> None:
    """B11: Blu-ray PCM audio arrives as codec "pcm_bluray"."""
    entry = {"id": 1, "type": "audio", "lang": "en", "codec": "pcm_bluray"}
    assert track_label(entry, "audio") == "English · PCM"


def test_channels_come_from_demux_channel_count() -> None:
    """B11: mpv track entries carry "demux-channel-count", not "channels"."""
    five = {"id": 1, "type": "audio", "lang": "en", "codec": "ac3", "demux-channel-count": 6}
    stereo = {"id": 2, "type": "audio", "lang": "en", "codec": "aac", "demux-channel-count": 2}
    odd = {"id": 3, "type": "audio", "lang": "en", "codec": "aac", "demux-channel-count": 3}
    assert track_label(five, "audio") == "English · Dolby Digital · 5.1"
    assert track_label(stereo, "audio") == "English · AAC · 2.0"
    assert track_label(odd, "audio") == "English · AAC"  # an unusable count is left out


def test_audio_row_matches_the_plan_example() -> None:
    assert track_label(AUDIO_TRACKS[0], "audio") == "English · Dolby TrueHD · 7.1"


def test_row_leaves_out_what_is_unknown() -> None:
    assert track_label({"id": 2, "type": "audio", "lang": "de"}, "audio") == "German"
    assert track_label({"id": 2, "type": "audio", "codec": "aac"}, "audio") == "AAC"


def test_row_is_never_empty() -> None:
    assert track_label({"id": 7, "type": "audio"}, "audio") == "Audio 7"
    assert track_label({"id": 8, "type": "sub"}, "sub") == "Subtitle 8"
    assert track_label("not a dict", "audio") == ""


def test_subtitle_row() -> None:
    assert track_label({"id": 4, "type": "sub", "lang": "fr"}, "sub") == "French"


# --- UPDATE2 A5: telling equal tracks apart ----------------------------------


def test_duplicate_rows_are_numbered_from_the_second_on() -> None:
    """A5: a real disc listed "English" twice; the rows are numbered
    English, English (2), English (3), and the track ids come along."""
    labels = track_labels(DUPE_SUBS, "sub")
    assert [track_id for track_id, _label in labels] == [4, 5, 6, 7]
    assert [label for _track_id, label in labels] == [
        "English",
        "English (2)",
        "French",
        "English (3)",
    ]


def test_audio_duplicates_are_numbered_too() -> None:
    tracks = [
        {"id": 1, "type": "audio", "lang": "en", "codec": "ac3", "demux-channel-count": 2},
        {"id": 2, "type": "audio", "lang": "en", "codec": "ac3", "demux-channel-count": 2},
    ]
    assert [label for _track_id, label in track_labels(tracks, "audio")] == [
        "English · Dolby Digital · 2.0",
        "English · Dolby Digital · 2.0 (2)",
    ]


def test_single_tracks_keep_their_plain_label() -> None:
    assert [label for _track_id, label in track_labels(SUB_TRACKS, "sub")] == [
        "English",
        "French",
    ]
    # Entries of the other kind never enter the list.
    assert track_labels(DUPE_SUBS, "audio") == []


def test_next_track_id_cycles() -> None:
    assert next_track_id(AUDIO_TRACKS, "audio", 1) == 2
    assert next_track_id(AUDIO_TRACKS, "audio", 2) == 1  # wraps around
    assert next_track_id(AUDIO_TRACKS, "audio", None) == 1
    assert next_track_id(AUDIO_TRACKS, "audio", 99) == 1  # not in the list
    assert next_track_id([], "audio", None) is None
    assert next_track_id(AUDIO_TRACKS, "no-such-kind", None) is None
    assert next_track_id(AUDIO_TRACKS, "video", 3) == 3  # a single track cycles to itself


def test_chapter_times_are_read_defensively() -> None:
    entries = [
        {"time": 0.0, "title": "Scene 1"},
        {"time": 60, "title": None},
        "junk",
        {"nope": 1},
        {"time": True},
    ]
    assert chapter_times(entries) == ([0.0, 60.0], ["Scene 1", ""])


# --- the audio popup ---------------------------------------------------------


def make_audio_popup(qtbot: QtBot) -> TrackPopup:
    popup = make_popup(qtbot, TrackPopup())
    popup.set_audio(AUDIO_TRACKS, 1)
    return popup


def test_audio_rows_one_per_track(qtbot: QtBot) -> None:
    popup = make_audio_popup(qtbot)
    rows = popup.rows()
    assert [row.text for row in rows] == [
        "English · Dolby TrueHD · 7.1",
        "German · DTS-HD MA",
    ]


def test_audio_check_mark_on_the_current_track(qtbot: QtBot) -> None:
    popup = make_audio_popup(qtbot)
    assert [row.checked for row in popup.rows()] == [True, False]


def test_audio_selection_emits_the_track_id(qtbot: QtBot) -> None:
    popup = make_audio_popup(qtbot)
    with qtbot.waitSignal(popup.track_selected, timeout=1000) as blocker:
        popup.rows()[1].clicked.emit()
    assert blocker.args == [2]  # the second audio track


def test_audio_popup_has_no_brightness_slider(qtbot: QtBot) -> None:
    popup = make_audio_popup(qtbot)
    assert not hasattr(popup, "brightness_slider")


# --- the subtitle popup ------------------------------------------------------


def make_subtitle_popup(qtbot: QtBot, current: int | None = 4) -> TrackPopup:
    popup = make_popup(qtbot, TrackPopup())
    popup.set_subtitles(SUB_TRACKS, current)
    return popup


def test_subtitles_start_with_off(qtbot: QtBot) -> None:
    popup = make_subtitle_popup(qtbot, current=None)
    rows = popup.rows()
    assert rows[0].text == "Off"
    assert rows[0].checked is True
    assert [row.text for row in rows[1:]] == ["English", "French"]


def test_subtitle_selection_of_off_emits_none(qtbot: QtBot) -> None:
    popup = make_subtitle_popup(qtbot, current=4)
    selected: list[object] = []
    popup.track_selected.connect(selected.append)
    popup.rows()[0].clicked.emit()
    assert selected == [None]


def test_subtitle_popup_has_no_brightness_slider(qtbot: QtBot) -> None:
    """A6: the brightness slider moved to the More popup; the subtitle
    popup has none, and TrackPopup carries no brightness API at all."""
    popup = make_subtitle_popup(qtbot)
    assert not hasattr(popup, "brightness_slider")
    assert not hasattr(popup, "brightness_changed")
    assert [row.text for row in popup.rows()] == ["Off", "English", "French"]


# --- UPDATE2 A5 in the popup --------------------------------------------------


def test_subtitle_popup_numbers_duplicate_rows(qtbot: QtBot) -> None:
    """A5: the popup shows English, English (2), French, English (3), and
    the check mark still lands on the current track."""
    popup = make_popup(qtbot, TrackPopup())
    popup.set_subtitles(DUPE_SUBS, current=5)
    rows = popup.rows()
    assert [row.text for row in rows] == [
        "Off",
        "English",
        "English (2)",
        "French",
        "English (3)",
    ]
    assert [row.checked for row in rows] == [False, False, True, False, False]


def test_duplicate_row_selection_emits_its_own_id(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, TrackPopup())
    popup.set_subtitles(DUPE_SUBS, current=4)
    selected: list[object] = []
    popup.track_selected.connect(selected.append)
    popup.rows()[2].clicked.emit()  # the second "English"
    assert selected == [5]


# --- the chapter popup -------------------------------------------------------


def test_chapter_rows_show_time_and_title(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, ChapterPopup())
    popup.set_chapters([0.0, 60.0, 125.0], ["Scene 1", "", "Scene 3"])
    assert [row.text for row in popup.rows()] == [
        "1. 0:00 · Scene 1",
        "2. 1:00",
        "3. 2:05 · Scene 3",
    ]


def test_chapter_selection_emits_the_time(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, ChapterPopup())
    popup.set_chapters([0.0, 60.0], ["", ""])
    with qtbot.waitSignal(popup.chapter_selected, timeout=1000) as blocker:
        popup.rows()[1].clicked.emit()
    assert blocker.args == [60.0]


# --- the more popup ----------------------------------------------------------


def make_more_popup(qtbot: QtBot, brightness: int = 150) -> MorePopup:
    popup = make_popup(qtbot, MorePopup())
    popup.refresh("auto", "auto", brightness)
    return popup


def _widget_text(widget: object) -> str:
    """The text a popup widget contributes to the order test; the slider row
    has no label of its own."""
    if isinstance(widget, QLabel):
        return widget.text()
    if isinstance(widget, MenuRow):
        return widget.text
    return "<brightness row>"


def test_more_popup_lists_every_item_in_order(qtbot: QtBot) -> None:
    popup = make_more_popup(qtbot)
    assert [_widget_text(widget) for widget in popup.widgets()] == [
        "Disc menu",
        "All titles",
        "Deinterlace",
        "Auto",
        "On",
        "Off",
        "Quality",
        "Auto",
        "Quality",
        "Performance",
        "Subtitle brightness (HDR)",
        "<brightness row>",
        "Playback info",
        "Settings",
    ]


def test_more_popup_marks_the_current_values(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, MorePopup())
    popup.refresh("yes", "quality", 150)
    checked = {row.text for row in popup.rows() if row.checked}
    assert checked == {"On", "Quality"}


def test_more_popup_selections(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, MorePopup())
    popup.refresh("auto", "auto", 150)
    rows = {row.text: row for row in popup.rows()}
    with qtbot.waitSignal(popup.deinterlace_selected, timeout=1000) as blocker:
        rows["Off"].clicked.emit()
    assert blocker.args == ["no"]
    with qtbot.waitSignal(popup.quality_selected, timeout=1000) as blocker:
        rows["Performance"].clicked.emit()
    assert blocker.args == ["performance"]
    with qtbot.waitSignal(popup.menu_requested, timeout=1000):
        rows["Disc menu"].clicked.emit()
    with qtbot.waitSignal(popup.titles_requested, timeout=1000):
        rows["All titles"].clicked.emit()
    with qtbot.waitSignal(popup.playback_info_requested, timeout=1000):
        rows["Playback info"].clicked.emit()
    with qtbot.waitSignal(popup.settings_requested, timeout=1000):
        rows["Settings"].clicked.emit()


# --- UPDATE2 A6: the brightness slider lives here now -----------------------


def test_more_brightness_slider_range_and_value(qtbot: QtBot) -> None:
    """A6: the slider spans 50 to 1000 nits and shows the stored value,
    under the header "Subtitle brightness (HDR)" between the Quality rows
    and "Playback info"."""
    popup = make_more_popup(qtbot)
    slider = popup.brightness_slider
    assert slider is not None
    assert slider.minimum() == 50
    assert slider.maximum() == 1000
    assert slider.value() == 150
    widgets = popup.widgets()
    quality_at = next(
        index
        for index, widget in enumerate(widgets)
        if isinstance(widget, MenuRow) and widget.text == "Performance"
    )
    header_at = next(
        index
        for index, widget in enumerate(widgets)
        if isinstance(widget, QLabel) and widget.text() == "Subtitle brightness (HDR)"
    )
    row = slider.parentWidget()
    slider_at = next(index for index, widget in enumerate(widgets) if widget is row)
    info_at = next(
        index
        for index, widget in enumerate(widgets)
        if isinstance(widget, MenuRow) and widget.text == "Playback info"
    )
    assert quality_at < header_at == slider_at - 1 < info_at


def test_brightness_row_is_built_like_a_menu_row(qtbot: QtBot) -> None:
    """A6: the slider row must have the same background as the popup, so
    it is built exactly like a MenuRow — same role, margins and minimum
    height. The darker box on Windows came from a row that did not pick
    up the transparent-row rule."""
    popup = make_more_popup(qtbot)
    slider = popup.brightness_slider
    assert slider is not None
    row = slider.parentWidget()
    assert row is not None
    assert row.property("role") == "row"
    assert row.minimumHeight() == theme.CONTROL_MIN_HEIGHT
    layout = row.layout()
    assert layout is not None
    margins: QMargins = layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (12, 6, 12, 6)


def test_more_brightness_out_of_range_is_clamped(qtbot: QtBot) -> None:
    popup = make_more_popup(qtbot, brightness=5)
    assert popup.brightness_slider is not None
    assert popup.brightness_slider.value() == 50
    popup2 = make_more_popup(qtbot, brightness=5000)
    assert popup2.brightness_slider is not None
    assert popup2.brightness_slider.value() == 1000


def test_more_brightness_slider_emits(qtbot: QtBot) -> None:
    popup = make_more_popup(qtbot)
    values: list[int] = []
    popup.brightness_changed.connect(values.append)
    assert popup.brightness_slider is not None
    popup.brightness_slider.setValue(300)
    assert values == [300]


def test_rebuilding_the_more_popup_does_not_emit_brightness(qtbot: QtBot) -> None:
    """A6: the popup is rebuilt on every open; that must not fire a
    brightness change for the stored value."""
    popup = make_more_popup(qtbot)
    values: list[int] = []
    popup.brightness_changed.connect(values.append)
    popup.refresh("auto", "auto", 150)  # rebuilt with the same value
    assert values == []


def test_popup_content_height_grows_with_rows(qtbot: QtBot) -> None:
    popup = make_popup(qtbot, ChapterPopup())
    popup.set_chapters([0.0, 60.0], ["", ""])
    small = popup.content_height()
    popup.set_chapters([float(i) for i in range(20)], [""] * 20)
    assert popup.content_height() > small


# --- Phase 15, FIXES E7: popups size to their content ----------------------


def test_popup_sized_to_its_content_does_not_scroll(qtbot: QtBot) -> None:
    """E7: the subtitle popup scrolled although there was room — the
    content height summed the rows' size hints, and every row is at
    least 36 px tall. A popup sized to its content fits without
    scrolling."""
    popup = make_popup(qtbot, TrackPopup())
    popup.set_subtitles(SUB_TRACKS, current=4)
    popup.resize(popup.width(), popup.content_height())
    popup.show()
    QApplication.processEvents()
    QApplication.processEvents()
    # The content the rows really need fits inside the popup.
    needed = popup._container.sizeHint().height()
    assert needed <= popup.content_height() - 2 * theme.SPACING
    # And the scroll area does not scroll.
    assert not popup._scroll.verticalScrollBar().isVisible()


def test_popup_with_headers_sizes_to_its_content(qtbot: QtBot) -> None:
    """E7: the same must hold for the More popup, whose header labels
    carry stylesheet padding."""
    popup = make_popup(qtbot, MorePopup())
    popup.refresh("yes", "quality", 150)
    popup.resize(popup.width(), popup.content_height())
    popup.show()
    QApplication.processEvents()
    QApplication.processEvents()
    needed = popup._container.sizeHint().height()
    assert needed <= popup.content_height() - 2 * theme.SPACING
    assert not popup._scroll.verticalScrollBar().isVisible()


def test_scrollbar_is_a_thin_bar(qtbot: QtBot, themed: None) -> None:
    """E7: the popups used an old-style scrollbar. When the content
    really overflows, the scrollbar is a thin bar — a few pixels wide,
    not the native ~16 px one."""
    popup = make_popup(qtbot, ChapterPopup())
    popup.set_chapters([float(i * 60) for i in range(30)], [""] * 30)
    popup.resize(popup.width(), 200)  # far less than the content needs
    popup.show()
    QApplication.processEvents()
    scrollbar = popup._scroll.verticalScrollBar()
    assert scrollbar.isVisible()  # the content really overflows
    assert scrollbar.width() <= 8
