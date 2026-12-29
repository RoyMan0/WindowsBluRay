"""Tests for player/mpv_player.py with a stubbed mpv module (PLAN.md section 10).

No libmpv, disc or Windows is needed: ``mpv_stub.install`` puts a fake ``mpv``
module into ``sys.modules`` and ``runtime.prepare`` is a no-op, so ``MpvPlayer``
runs against the stub. The stub records everything the player asks libmpv to do.
"""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path

import mpv_stub
import pytest

from windowsbluray import paths, runtime, winapi
from windowsbluray.player.base import Edition, is_disc_menu
from windowsbluray.player.mpv_player import MpvPlayer, parse_duration, parse_editions
from windowsbluray.settings import Settings


@pytest.fixture(autouse=True)
def hermetic_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the mpv log file inside the temp folder for every test.

    ``MpvPlayer`` builds its options with ``paths.mpv_log()``, which creates
    the real per-user data folder unless the override is set.
    """
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


@pytest.fixture
def player(monkeypatch: pytest.MonkeyPatch) -> MpvPlayer:
    """A MpvPlayer wired to the stub; the data dir is hermetic via autouse."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    p = MpvPlayer(Settings())
    p.attach(123)
    return p


# --- pure parsing, no mpv needed -------------------------------------------


def test_parse_duration_reads_hours_and_minutes() -> None:
    assert parse_duration("title (01:52:10)") == 6730.0
    assert parse_duration("title (52:10)") == 3130.0
    assert parse_duration("no time here") is None


def test_parse_editions_extracts_playlist_and_duration() -> None:
    editions = parse_editions(
        ["title: 1 (00:20:00) (00001.mpls)", "title: 3 (01:52:10) (00800.mpls)", "Disc Menu"]
    )
    assert [e.playlist for e in editions] == [1, 800, None]
    assert [e.duration for e in editions] == [1200.0, 6730.0, None]
    assert [e.index for e in editions] == [0, 1, 2]


def test_parse_editions_name_after_the_playlist() -> None:
    editions = parse_editions(["title: 3 (01:52:10) (00800.mpls) Harry Potter"])
    assert editions[0].name == "Harry Potter"
    assert editions[0].playlist == 800


def test_parse_editions_falls_back_to_the_whole_label() -> None:
    editions = parse_editions(["title: 3 (01:52:10) (00800.mpls)"])
    assert editions[0].name == "title: 3 (01:52:10) (00800.mpls)"


def test_parse_editions_reads_dict_entries() -> None:
    editions = parse_editions([{"title": "title: 2 (00:30:00) (00002.mpls)", "index": 5}])
    assert editions[0].index == 5
    assert editions[0].playlist == 2
    assert editions[0].duration == 1800.0


def test_parse_editions_non_list_is_empty() -> None:
    assert parse_editions(None) == []
    assert parse_editions("not a list") == []


def test_is_disc_menu() -> None:
    movie = Edition(
        index=0,
        label="title: 1 (00:20:00) (00001.mpls)",
        name="title: 1",
        playlist=1,
        duration=1200.0,
    )
    menu = Edition(index=1, label="Disc Menu", name="Disc Menu", playlist=None, duration=None)
    assert not is_disc_menu(movie)
    assert is_disc_menu(menu)


# --- option passing ---------------------------------------------------------


def test_attach_passes_the_creation_options(player: MpvPlayer) -> None:
    stub = player._m
    assert stub.creation_options["wid"] == "123"
    assert stub.creation_options["vo"] == "gpu-next"
    assert stub.creation_options["gpu-api"] == "d3d11"
    assert stub.creation_options["hwdec"] == "d3d11va"
    assert stub.creation_options["scale"] == "ewa_lanczossharp"  # auto resolves to quality
    assert stub.creation_options["config"] == "no"
    assert stub.loglevel == "warn"


def test_attach_applies_the_runtime_settings(player: MpvPlayer) -> None:
    stub = player._m
    assert stub.properties["deinterlace"] == "auto"
    assert stub.properties["volume"] == "100"
    assert stub.properties["image-subs-hdr-peak"] == "150"
    assert stub.properties["sub-hdr-peak"] == "150"
    assert stub.properties["audio-spdif"] == ""  # passthrough off by default
    assert stub.properties["audio-exclusive"] == "no"


def test_apply_quality_before_attach_updates_the_creation_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B7: a quality change made before the first playback must survive the
    attach, or it is lost because there is no libmpv instance to apply it to."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    module = mpv_stub.install(monkeypatch)
    p = MpvPlayer(Settings())
    p.apply_quality("performance")  # before attach: there is no _m yet
    p.attach(123)
    stub = module.created[0]
    assert stub.creation_options["scale"] == "bilinear"
    assert stub.creation_options["cscale"] == "bilinear"
    assert stub.creation_options["hdr-compute-peak"] == "no"


def test_startup_preset_follows_the_battery(monkeypatch: pytest.MonkeyPatch) -> None:
    """B7: on battery at startup, "auto" resolves to performance from the
    first creation options, without waiting for the ten-second power check."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    monkeypatch.setattr(winapi, "on_battery", lambda: True)
    module = mpv_stub.install(monkeypatch)
    p = MpvPlayer(Settings())  # quality defaults to "auto"
    p.attach(123)
    assert module.created[0].creation_options["scale"] == "bilinear"


def test_attach_observes_every_property(player: MpvPlayer) -> None:
    stub = player._m
    for name in (
        "time-pos",
        "duration",
        "pause",
        "track-list",
        "edition-list",
        "current-edition",
        "disc-menu-active",
        "video-params",
        "volume",
        "mute",
    ):
        assert name in stub.observers


def test_safe_video_uses_the_performance_preset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    p = MpvPlayer(Settings(), safe_video=True)
    p.attach(1)
    stub = p._m
    assert stub.creation_options["vo"] == "gpu"
    assert stub.creation_options["hwdec"] == "no"
    assert stub.creation_options["scale"] == "bilinear"


def test_mpv_import_is_lazy() -> None:
    import windowsbluray.player.mpv_player as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    for node in tree.body:  # top level only; the lazy import lives inside __init__
        if isinstance(node, ast.Import):
            assert all(alias.name != "mpv" for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "mpv"


# --- load_disc --------------------------------------------------------------


def test_load_disc_passes_url_and_start(player: MpvPlayer) -> None:
    stub = player._m
    player.load_disc("E:", "mpls/00800", 12.5)
    assert stub.properties["bluray-device"] == "E:"
    filename, mode, _index, options = stub.loaded[-1]
    assert filename == "bd://mpls/00800"
    assert mode == "replace"
    assert options == {"start": "12.500"}


def test_load_disc_without_start_omits_the_option(player: MpvPlayer) -> None:
    stub = player._m
    player.load_disc("E:", "longest")
    filename, _mode, _index, options = stub.loaded[-1]
    assert filename == "bd://longest"
    assert options == {}


def test_load_disc_before_attach_is_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    MpvPlayer(Settings()).load_disc("E:", "longest")  # not attached; must not raise


# --- FIXES B1: the loaded flag and the state reset -------------------------


def test_load_disc_resets_the_previous_title(player: MpvPlayer) -> None:
    """B1: the old position, duration and playlist must not survive into the
    next disc, or the 5-second save writes them under the new disc's id."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("time-pos", 3735.0)
    player._m.change("duration", 8040.0)
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)"])
    player._m.change("current-edition", 0)
    player._m.change("chapter-list", [{"time": 0.0}, {"time": 60.0}])
    player._m.change("chapter", 1)
    player._m.change("disc-menu-active", True)
    player._m.change("track-list", [{"id": 1, "type": "audio"}])
    player._m.change("video-params", {"dw": 1920, "dh": 1080})
    assert player.current_playlist() == 800
    player.load_disc("F:", "longest", 12.5)
    state = player.snapshot()
    assert state["position"] == 0.0
    assert state["duration"] == 0.0
    assert state["playlist"] is None
    assert state["edition"] is None
    assert state["chapter"] is None
    assert state["chapter_count"] == 0
    assert state["menu_active"] is False
    assert state["tracks"] == []
    assert state["video"] == {}


def test_playlist_is_none_until_the_file_is_loaded(player: MpvPlayer) -> None:
    """B1: while the next disc is loading, the snapshot reports no playlist,
    so the resume save cannot write the old disc's values under it."""
    player.load_disc("E:", "longest")
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)"])
    player._m.change("current-edition", 0)
    assert player.current_playlist() is None
    assert player.snapshot()["playlist"] is None
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert player.current_playlist() == 800


def test_file_loaded_sets_the_position_to_the_requested_start(player: MpvPlayer) -> None:
    """B1: FILE_LOADED reports the file opened at the requested start."""
    player.load_disc("E:", "mpls/00800", 3730.0)
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert player.snapshot()["position"] == 3730.0


def test_playlist_is_computed_when_read_not_only_on_edition_change(
    player: MpvPlayer,
) -> None:
    """B2: the edition list can arrive after the current edition, so the
    playlist must be computed from the edition list whenever it is read."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("current-edition", 0)
    assert player.current_playlist() is None  # the edition list is not there yet
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)"])
    assert player.current_playlist() == 800
    assert player.snapshot()["playlist"] == 800
    # A later edition with no playlist of its own reports no playlist.
    player._m.change("edition-list", ["Disc Menu"])
    player._m.change("current-edition", 0)
    assert player.current_playlist() is None


# --- FIXES B4: no state leaks into the next title ---------------------------


def test_load_disc_resets_mpv_state_before_the_loadfile(player: MpvPlayer) -> None:
    """B4: mpv keeps pause and the track choice between files, so each
    loadfile must be preceded by reset properties."""
    stub = player._m
    stub.properties["pause"] = True  # pretend the last file was paused
    stub.properties["aid"] = 3
    stub.properties["sid"] = 5
    player.load_disc("E:", "longest")
    assert stub.properties["pause"] == "no"
    assert stub.properties["aid"] == "auto"
    assert stub.properties["sid"] == "no"  # subtitles are off by default
    load_at = stub.operations.index("loadfile:bd://longest")
    before = stub.operations[:load_at]
    for name in ("pause", "aid", "sid"):
        assert f"set:{name}" in before


def test_load_disc_uses_auto_subtitles_when_they_are_on_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B4: with "subtitles on by default", sid becomes auto, not no."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    settings = Settings()
    settings.subtitles_on = True
    p = MpvPlayer(settings)
    p.attach(1)
    p.load_disc("E:", "longest")
    assert p._m.properties["pause"] == "no"
    assert p._m.properties["aid"] == "auto"
    assert p._m.properties["sid"] == "auto"


def test_load_disc_menu_target_always_uses_auto_tracks(player: MpvPlayer) -> None:
    """UPDATE2 A1: when playback started with bd://menu, mpv follows the
    audio and subtitle choices made in the disc's own menu, but only while
    aid and sid are both auto. Setting either to a number or to no turns
    that off, so the menu target always gets auto — even though subtitles
    are off by default."""
    stub = player._m
    stub.properties["pause"] = True
    stub.properties["aid"] = 3
    stub.properties["sid"] = 5
    player.load_disc("E:", "menu")
    assert stub.properties["pause"] == "no"
    assert stub.properties["aid"] == "auto"
    assert stub.properties["sid"] == "auto"  # not "no": the menu keeps its choices


def test_load_disc_other_targets_keep_the_b4_behaviour(player: MpvPlayer) -> None:
    """UPDATE2 A1: only the menu target changes; the other targets keep the
    B4 resets (sid no unless subtitles are on by default)."""
    player.load_disc("E:", "longest")
    assert player._m.properties["aid"] == "auto"
    assert player._m.properties["sid"] == "no"
    player.load_disc("E:", "mpls/00800")
    assert player._m.properties["sid"] == "no"


# --- end-file and file-loaded events ---------------------------------------


def test_end_file_eof_emits_ended(player: MpvPlayer) -> None:
    ended: list[bool] = []
    player.ended.connect(lambda: ended.append(True))
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.EOF)
    )
    assert ended == [True]


def test_end_file_error_emits_failed(player: MpvPlayer) -> None:
    failed: list[str] = []
    player.failed.connect(failed.append)
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.ERROR)
    )
    assert len(failed) == 1
    assert isinstance(failed[0], str) and failed[0]


def test_end_file_other_reasons_emit_nothing(player: MpvPlayer) -> None:
    ended: list[bool] = []
    failed: list[str] = []
    player.ended.connect(lambda: ended.append(True))
    player.failed.connect(failed.append)
    for reason in (
        mpv_stub.MpvEventEndFile.RESTARTED,
        mpv_stub.MpvEventEndFile.ABORTED,
        mpv_stub.MpvEventEndFile.QUIT,
        mpv_stub.MpvEventEndFile.REDIRECT,
    ):
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, reason))
    assert ended == []
    assert failed == []


def test_file_loaded_emits(player: MpvPlayer) -> None:
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert loaded == [True]


# --- Phase 18, UPDATE2 B2: the opening timing ---------------------------------


def test_load_disc_to_file_loaded_is_logged(
    player: MpvPlayer, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: load_disc to file_loaded is logged at INFO, seconds to one
    decimal."""
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert any(
        "file loaded" in record.getMessage() and re.search(r"\d+\.\d s", record.getMessage())
        for record in caplog.records
    )


def test_first_position_after_load_is_logged_once(
    player: MpvPlayer, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: file_loaded to the first position change is logged once, with
    seconds to one decimal."""
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
        player._m.change("time-pos", 1.0)
        player._m.change("time-pos", 1.2)
    firsts = [
        record.getMessage() for record in caplog.records if "first position" in record.getMessage()
    ]
    assert len(firsts) == 1
    assert re.search(r"\d+\.\d s", firsts[0])


def test_the_opening_timing_is_rearmed_by_every_load_disc(
    player: MpvPlayer, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: a second load_disc times the new opening, not the old one."""
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
        player.load_disc("F:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert sum(1 for record in caplog.records if "file loaded" in record.getMessage()) == 2


# --- None properties and state ---------------------------------------------


def test_none_properties_are_handled(player: MpvPlayer) -> None:
    positions: list[float] = []
    player.position_changed.connect(positions.append)
    for name in ("time-pos", "duration", "pause", "track-list", "chapter-list", "volume", "mute"):
        player._m.change(name, None)
    assert positions == []  # time-pos None emits nothing
    assert player.snapshot()["tracks"] == []  # unchanged from the initial state


def test_duration_pause_volume_mute_signals(player: MpvPlayer) -> None:
    durations: list[float] = []
    pauses: list[bool] = []
    volumes: list[int] = []
    mutes: list[bool] = []
    player.duration_changed.connect(durations.append)
    player.paused_changed.connect(pauses.append)
    player.volume_changed.connect(volumes.append)
    player.muted_changed.connect(mutes.append)
    player._m.change("duration", 6730.0)
    player._m.change("pause", True)
    player._m.change("volume", 80)
    player._m.change("mute", True)
    assert durations == [6730.0]
    assert pauses == [True]
    assert volumes == [80]
    assert mutes == [True]
    assert player.snapshot()["paused"] is True


def test_position_is_tracked_but_emits_are_throttled(player: MpvPlayer) -> None:
    positions: list[float] = []
    player.position_changed.connect(positions.append)
    for value in (1.0, 1.1, 1.2):
        player._m.change("time-pos", value)
    assert player.snapshot()["position"] == 1.2  # the state always tracks
    assert positions == [1.0]  # but only the first emits within the interval


def test_editions_and_current_playlist(player: MpvPlayer) -> None:
    changed: list[list[Edition]] = []
    player.editions_changed.connect(changed.append)
    # The playlist only exists once a file has loaded (FIXES B1).
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)", "Disc Menu"])
    assert len(changed) == 1
    assert changed[0][0].playlist == 800
    player._m.change("current-edition", 0)  # the edition picks the playlist
    assert player.current_playlist() == 800


def test_menu_active_signal(player: MpvPlayer) -> None:
    actives: list[bool] = []
    player.menu_active_changed.connect(actives.append)
    player._m.change("disc-menu-active", True)
    assert actives == [True]
    assert player.snapshot()["menu_active"] is True


def test_video_info_from_params(player: MpvPlayer) -> None:
    player._m.change("video-params", {"dw": 3840, "dh": 2160, "gamma": "auto"})
    video = player.snapshot()["video"]
    assert video["width"] == 3840
    assert video["height"] == 2160
    assert video["gamma"] == "auto"


def test_video_info_target_params_carry_the_output_size(player: MpvPlayer) -> None:
    player._m.change("video-target-params", {"dw": 1920, "dh": 1080, "gamma": "pq"})
    video = player.snapshot()["video"]
    assert video["target_width"] == 1920
    assert video["target_height"] == 1080
    assert video["target_gamma"] == "pq"


def test_video_info_dropped_frames_and_frame_rate(player: MpvPlayer) -> None:
    player._m.change("frame-drop-count", 12)
    player._m.change("container-fps", 23.976)
    video = player.snapshot()["video"]
    assert video["dropped_frames"] == 12
    assert video["fps"] == 23.976


def test_video_info_none_dropped_frames_and_fps_are_handled(player: MpvPlayer) -> None:
    player._m.change("frame-drop-count", None)
    player._m.change("container-fps", None)
    video = player.snapshot()["video"]
    assert video["dropped_frames"] is None
    assert video["fps"] is None


# --- log lines and failure messages ----------------------------------------


def test_log_lines_are_collected_for_failure(player: MpvPlayer) -> None:
    player._m.emit_log("info", "", "just info")  # not kept
    player._m.emit_log("warn", "", "a warning")  # kept
    player._m.emit_log("error", "", "an error")  # kept
    assert len(player._log_lines) == 2


def test_load_disc_clears_the_log_lines(player: MpvPlayer) -> None:
    player._m.emit_log("error", "", "an error")
    assert len(player._log_lines) == 1
    player.load_disc("E:", "longest")
    assert len(player._log_lines) == 0


# --- FIXES B6: chapter stepping stays inside the playlist -------------------


def test_chapter_step_without_chapters_does_nothing(player: MpvPlayer) -> None:
    """B6: with no chapters at all, neither direction sends a command."""
    assert player._state["chapter_count"] == 0
    player.chapter_step(1)
    player.chapter_step(-1)
    assert player._m.commands == []


def test_next_chapter_on_the_last_chapter_does_nothing(player: MpvPlayer) -> None:
    """B6: stepping past the last chapter would end the movie, so the
    command is not sent; going back is always allowed."""
    player._m.change("chapter-list", [{"time": 0.0}, {"time": 60.0}, {"time": 120.0}])
    player._m.change("chapter", 2)  # 0-based: the last of three chapters
    player.chapter_step(1)
    assert player._m.commands == []
    player.chapter_step(-1)
    assert player._m.commands == [("add", "chapter", -1)]
    player._m.change("chapter", 1)  # not the last any more
    player.chapter_step(1)
    assert player._m.commands[-1] == ("add", "chapter", 1)


# --- shutdown and never-crash guarantees -----------------------------------


def test_shutdown_happens_once(player: MpvPlayer) -> None:
    stub = player._m
    player.shutdown()
    player.shutdown()
    assert stub.terminate_calls == 1
    assert player._m is None


def test_failed_mpv_operations_do_not_crash(player: MpvPlayer) -> None:
    player._m.set_errors.add("volume")
    player._m.set_errors.add("pause")
    player.set_volume(50)  # _set_property swallows the error and logs it
    player.set_paused(True)


def test_video_rect_survives_a_get_failure(player: MpvPlayer) -> None:
    player._m.get_errors.add("osd-dimensions")
    assert player.video_rect() == (0, 0, 0, 0)


def test_video_rect_from_osd_dimensions(player: MpvPlayer) -> None:
    player._m.properties["osd-dimensions"] = {
        "ml": 0,
        "mt": 100,
        "mr": 0,
        "mb": 100,
        "w": 1920,
        "h": 1080,
    }
    assert player.video_rect() == (0, 100, 1920, 880)
