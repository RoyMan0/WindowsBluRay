"""Tests for the playback info panel (PLAN.md section 8.7).

The pure helpers are tested without widgets; the panel itself is tested with
a FakePlayer on the offscreen platform, including its once-per-second refresh
timer while it is visible.
"""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from windowsbluray.player.fake_player import FakePlayer
from windowsbluray.settings import Settings
from windowsbluray.ui import stats
from windowsbluray.ui.stats import (
    StatsPanel,
    format_stats,
    needs_hdr_hint,
    output_is_hdr,
    source_format,
)

VIDEO_TRACKS = [
    {"id": 1, "type": "video", "codec": "hevc", "selected": True},
    {
        "id": 2,
        "type": "audio",
        "lang": "en",
        "codec": "truehd",
        "demux-channel-count": 8,
        "selected": True,
    },
    {"id": 3, "type": "sub", "lang": "en"},
]

FULL_VIDEO = {
    "width": 3840,
    "height": 2160,
    "gamma": "pq",
    "target_gamma": "srgb",
    "target_width": 1920,
    "target_height": 1080,
    "hwdec": "d3d11va",
    "dropped_frames": 12,
    "fps": 23.976,
}


# --- pure helpers -------------------------------------------------------------


def test_source_format_dolby_vision_wins() -> None:
    tracks = [{"id": 1, "type": "video", "dolby-vision-profile": 5, "selected": True}]
    assert source_format({"gamma": "pq"}, tracks) == "Dolby Vision"


def test_source_format_from_gamma() -> None:
    assert source_format({"gamma": "pq"}, []) == "HDR10"
    assert source_format({"gamma": "hlg"}, []) == "HLG"
    assert source_format({"gamma": "srgb"}, []) == "SDR"
    assert source_format({}, []) == "SDR"


def test_source_format_uses_the_selected_track() -> None:
    tracks = [
        {"id": 1, "type": "video", "codec": "hevc"},
        {"id": 2, "type": "video", "codec": "av1", "selected": True},
    ]
    selected = [entry for entry in tracks if entry.get("selected")][0]
    assert stats.selected_track(tracks, "video") is selected


def test_output_is_hdr_only_for_pq() -> None:
    assert output_is_hdr({"target_gamma": "pq"}) is True
    assert output_is_hdr({"target_gamma": "srgb"}) is False
    assert output_is_hdr({}) is False


def test_needs_hdr_hint() -> None:
    hdr_to_sdr = {"gamma": "pq", "target_gamma": "srgb"}
    assert needs_hdr_hint(hdr_to_sdr, []) is True
    assert needs_hdr_hint({"gamma": "hlg", "target_gamma": "srgb"}, []) is True
    dv = [{"id": 1, "type": "video", "dolby-vision-profile": 5, "selected": True}]
    assert needs_hdr_hint({"target_gamma": "srgb"}, dv) is True
    # HDR output, unknown output or SDR source: no hint.
    assert needs_hdr_hint({"gamma": "pq", "target_gamma": "pq"}, []) is False
    assert needs_hdr_hint({"gamma": "pq"}, []) is False
    assert needs_hdr_hint({"gamma": "srgb", "target_gamma": "srgb"}, []) is False


def test_format_stats_empty_state_is_all_dashes() -> None:
    rows = dict(format_stats({}, Settings()))
    assert set(rows) == {
        "Source",
        "Output size",
        "Frame rate",
        "HDR format",
        "Output",
        "Decoder",
        "Dropped frames",
        "Audio",
        "Passthrough",
        "Playlist",
    }
    assert all(value == stats.DASH for key, value in rows.items() if key != "Passthrough")
    assert rows["Passthrough"] == "Off"


def test_format_stats_full_state() -> None:
    state = {"video": dict(FULL_VIDEO), "tracks": list(VIDEO_TRACKS), "playlist": 800}
    rows = dict(format_stats(state, Settings()))
    assert rows == {
        "Source": "3840x2160 · HEVC",
        "Output size": "1920x1080",
        "Frame rate": "23.976 fps",
        "HDR format": "HDR10",
        "Output": "SDR",
        "Decoder": "d3d11va",
        "Dropped frames": "12",
        "Audio": "Dolby TrueHD · 7.1",
        "Passthrough": "Off",
        "Playlist": "00800",
    }


def test_format_stats_decoder_falls_back_to_software() -> None:
    state = {"video": {"hwdec": "no"}, "tracks": [], "playlist": None}
    assert dict(format_stats(state, Settings()))["Decoder"] == "Software"
    state["video"] = {}
    state["video"]["hwdec"] = None
    assert dict(format_stats(state, Settings()))["Decoder"] == "Software"


def test_format_stats_audio_reads_profiles_and_channel_counts() -> None:
    """B11: the playback info panel uses the same label helpers as the
    popup: the DTS-HD variant comes from the codec profile, the channels
    from "demux-channel-count", and "pcm_bluray" shows as PCM."""
    tracks = [
        {
            "id": 2,
            "type": "audio",
            "lang": "en",
            "codec": "dts",
            "codec-profile": "DTS-HD MA",
            "demux-channel-count": 6,
            "selected": True,
        },
        {"id": 3, "type": "audio", "lang": "de", "codec": "pcm_bluray", "demux-channel-count": 2},
    ]
    state = {"video": {}, "tracks": tracks, "playlist": None}
    assert dict(format_stats(state, Settings()))["Audio"] == "DTS-HD MA · 5.1"


def test_format_stats_output_hdr_and_passthrough() -> None:
    settings = Settings()
    settings.passthrough = True
    state = {"video": {"gamma": "pq", "target_gamma": "pq"}, "tracks": [], "playlist": None}
    rows = dict(format_stats(state, settings))
    assert rows["Output"] == "HDR"
    assert rows["Passthrough"] == "On"
    assert rows["HDR format"] == "HDR10"


def test_format_stats_unknown_parts_are_dashes() -> None:
    state = {"video": {"width": 1920, "height": 1080}, "tracks": [], "playlist": None}
    rows = dict(format_stats(state, Settings()))
    assert rows["Source"] == "1920x1080"
    assert rows["Output size"] == stats.DASH
    assert rows["Frame rate"] == stats.DASH
    assert rows["HDR format"] == "SDR"
    assert rows["Output"] == stats.DASH
    assert rows["Decoder"] == "Software"
    assert rows["Dropped frames"] == stats.DASH
    assert rows["Audio"] == stats.DASH
    assert rows["Playlist"] == stats.DASH


# --- the panel widget ---------------------------------------------------------


def make_panel(qtbot: QtBot) -> tuple[StatsPanel, FakePlayer]:
    player = FakePlayer()
    panel = StatsPanel()
    qtbot.addWidget(panel)
    panel.set_source(player, Settings())
    return panel, player


def test_panel_renders_the_player_state(qtbot: QtBot) -> None:
    panel, player = make_panel(qtbot)
    player.state["video"] = dict(FULL_VIDEO)
    player.state["tracks"] = list(VIDEO_TRACKS)
    player.state["playlist"] = 800
    panel.refresh()
    text = panel.text
    assert "Source: 3840x2160 · HEVC" in text
    assert "HDR format: HDR10" in text
    assert "Output: SDR" in text
    assert "Decoder: d3d11va" in text
    assert "Audio: Dolby TrueHD · 7.1" in text
    assert "Playlist: 00800" in text
    assert "Passthrough: Off" in text


def test_panel_without_a_source_renders_nothing(qtbot: QtBot) -> None:
    panel = StatsPanel()
    qtbot.addWidget(panel)
    panel.refresh()
    assert panel.text == ""


def test_panel_refreshes_once_per_second_while_visible(qtbot: QtBot) -> None:
    panel, player = make_panel(qtbot)
    assert panel._timer.interval() == 1000
    assert not panel._timer.isActive()
    player.state["video"] = {"width": 1920, "height": 1080}
    panel.show()
    qtbot.waitUntil(lambda: panel._timer.isActive())
    assert "1920x1080" in panel.text  # showEvent refreshed it
    panel.hide()
    assert not panel._timer.isActive()


def test_panel_timer_pickup_new_state(qtbot: QtBot) -> None:
    panel, player = make_panel(qtbot)
    panel.show()
    player.state["video"] = {"width": 3840, "height": 2160, "gamma": "pq", "target_gamma": "pq"}
    panel.refresh()
    assert "Output: HDR" in panel.text
