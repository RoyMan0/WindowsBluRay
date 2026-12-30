"""Tests for player/mpv_player.py with a stubbed mpv module (PLAN.md section 10).

No libmpv, disc or Windows is needed: ``mpv_stub.install`` puts a fake ``mpv``
module into ``sys.modules`` and ``runtime.prepare`` is a no-op, so ``MpvPlayer``
runs against the stub. The stub records everything the player asks libmpv to do.
UPDATE3 Part A: the player's file state machine runs waiting requests through a
queued signal, so the tests that need delivery take the ``qapp`` fixture and
pump the event loop with ``processEvents()``.
"""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path

import mpv_stub
import pytest
from PySide6.QtWidgets import QApplication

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


def test_load_disc_resets_the_previous_title(player: MpvPlayer, qapp: QApplication) -> None:
    """B1: the old position, duration and playlist must not survive into the
    next disc, or the 5-second save writes them under the new disc's id.
    UPDATE3 A2: the second load waits for the first file's END_FILE, so the
    test fires it and pumps the queued request before checking the reset."""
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
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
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


@pytest.mark.parametrize("method", ["load_disc", "prepare_disc"])
def test_only_a_menu_is_kept_open_at_its_end(player: MpvPlayer, method: str) -> None:
    """0.2.1: a Java menu may pause longer than mpv waits, and mpv would close
    it. A movie must still end by itself."""
    getattr(player, method)("E:", "menu")
    assert player._m.loaded[-1][-1] == {"keep_open": "yes", "keep_open_pause": "no"}


@pytest.mark.parametrize("method", ["load_disc", "prepare_disc"])
def test_a_movie_is_not_kept_open(player: MpvPlayer, method: str) -> None:
    getattr(player, method)("E:", "longest")
    assert player._m.loaded[-1][-1] == {}


def test_load_disc_other_targets_keep_the_b4_behaviour(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """UPDATE2 A1: only the menu target changes; the other targets keep the
    B4 resets (sid no unless subtitles are on by default). UPDATE3 A2: the
    second load waits behind the first file's opening, so its END_FILE is
    fired and the queued request pumped before the second load runs."""
    player.load_disc("E:", "longest")
    assert player._m.properties["aid"] == "auto"
    assert player._m.properties["sid"] == "no"
    player.load_disc("E:", "mpls/00800")  # waits behind the opening
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.properties["sid"] == "no"
    assert player._m.loaded[-1][0] == "bd://mpls/00800"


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
    player: MpvPlayer, qapp: QApplication, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: a second load_disc times the new opening, not the old one.
    UPDATE3 A2: the second load waits for the first file's END_FILE, so the
    test fires it and pumps the queued request before the second opening."""
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
        player.load_disc("F:", "longest")  # waits: the first file is stopped
        player._m.fire_event(
            mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
        )
        qapp.processEvents()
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


# --- UPDATE3 Part A: the player never blocks while a disc opens -----------


def test_first_load_runs_at_once_and_sets_opening(player: MpvPlayer) -> None:
    """A1: loadfile runs only in idle, and calling it sets opening."""
    player.load_disc("E:", "longest")
    assert player._file_state == "opening"
    assert player._m.loaded[-1][0] == "bd://longest"


def test_file_loaded_sets_open(player: MpvPlayer) -> None:
    """A1: FILE_LOADED sets open."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert player._file_state == "open"


def test_end_file_sets_idle_for_every_reason(player: MpvPlayer) -> None:
    """A1: END_FILE, for any reason, sets idle, so the next load runs at once
    and no event can belong to an older file."""
    for reason in (
        mpv_stub.MpvEventEndFile.EOF,
        mpv_stub.MpvEventEndFile.RESTARTED,
        mpv_stub.MpvEventEndFile.ABORTED,
        mpv_stub.MpvEventEndFile.QUIT,
        mpv_stub.MpvEventEndFile.ERROR,
        mpv_stub.MpvEventEndFile.REDIRECT,
    ):
        player.load_disc("E:", "longest")
        assert player._file_state == "opening"
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
        assert player._file_state == "open"
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, reason))
        assert player._file_state == "idle"


def test_stop_is_sent_only_in_open(player: MpvPlayer) -> None:
    """A1: stop is sent to mpv only in open; it then sets closing. In idle
    and in opening nothing goes out yet."""
    player.stop()  # idle: nothing to stop, no command
    assert player._m.commands == []
    player.load_disc("E:", "longest")  # opening
    player.stop()  # opening: the stop waits, no command yet
    assert player._m.commands == []
    assert player._file_state == "opening"
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.stop()  # open: the stop goes out
    assert player._m.commands == [("stop",)]
    assert player._file_state == "closing"


def test_a_waiting_load_is_sent_when_the_file_finishes_opening(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """A2: a load that arrives while a file is opening waits in the one slot
    and runs on the UI thread once the state is idle again."""
    player.load_disc("E:", "longest")  # runs at once
    player.load_disc("F:", "mpls/00800", 5.0)  # waits
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()  # the request runs on the UI thread, not here
    assert player._m.commands == [("stop",)]  # the opened file is stopped
    assert player._file_state == "closing"
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest", "bd://mpls/00800"]
    assert player._file_state == "opening"


def test_two_quick_requests_run_only_the_last(player: MpvPlayer, qapp: QApplication) -> None:
    """A2: a newer request replaces the waiting one, so only the last runs."""
    player.load_disc("E:", "longest")
    player.load_disc("F:", "mpls/00800")
    player.load_disc("G:", "menu")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest", "bd://menu"]


def test_a_waiting_stop_is_sent_when_the_file_finishes_opening(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """A2: when a file finishes opening while a stop waits, the stop is sent
    and the file closes."""
    player.load_disc("E:", "longest")
    player.stop()  # the stop waits; the opening goes on
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    assert player._file_state == "closing"


def test_stop_while_opening_replaces_a_waiting_load(player: MpvPlayer, qapp: QApplication) -> None:
    """A2: stop() replaces a waiting load, so the requested file never runs."""
    player.load_disc("E:", "longest")
    player.load_disc("F:", "menu")  # waits
    player.stop()  # replaces the waiting load with a stop
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]


def test_stop_in_closing_empties_the_slot(player: MpvPlayer, qapp: QApplication) -> None:
    """A2: a stop in closing empties the slot, so nothing runs afterwards."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("F:", "menu")  # stored, stop sent: closing
    assert player._file_state == "closing"
    player.stop()  # empties the slot
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]


def test_a_replaced_file_is_silent(player: MpvPlayer) -> None:
    """A3: while a request replaced the file, no public signal is emitted at
    all, but the cached state keeps updating."""
    signals: list[str] = []
    player.file_loaded.connect(lambda: signals.append("file_loaded"))
    player.ended.connect(lambda: signals.append("ended"))
    player.failed.connect(lambda: signals.append("failed"))
    player.log_line.connect(lambda *_args: signals.append("log_line"))
    player.duration_changed.connect(lambda _value: signals.append("duration"))
    player.tracks_changed.connect(lambda _tracks: signals.append("tracks"))
    player.load_disc("E:", "longest")
    player.load_disc("F:", "menu")  # replaces the opening: quiet
    assert player._quiet
    player._m.emit_log("warn", "", "a warning of the replaced file")
    player._m.change("duration", 100.0)
    player._m.change("track-list", [{"id": 1, "type": "audio"}])
    assert signals == []
    assert player.snapshot()["duration"] == 100.0
    assert player.snapshot()["tracks"] == [{"id": 1, "type": "audio"}]


def test_quiet_ends_when_the_requested_load_starts(player: MpvPlayer, qapp: QApplication) -> None:
    """A3: quiet is cleared when the load the user asked for starts, so its
    events reach the interface again."""
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.load_disc("E:", "longest")
    player.load_disc("F:", "menu")  # quiet
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()  # the replaced file is stopped
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()  # the menu load starts: quiet cleared
    assert not player._quiet
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert loaded == [True]  # only the user's file reports loading


def test_an_error_in_a_quiet_file_is_a_warning_without_paths(
    player: MpvPlayer, qapp: QApplication, caplog: pytest.LogCaptureFixture
) -> None:
    """A3: an END_FILE with an error in a replaced file is logged as a
    warning without paths; nothing else happens."""
    failed: list[str] = []
    ended: list[bool] = []
    player.failed.connect(failed.append)
    player.ended.connect(lambda: ended.append(True))
    player.load_disc("E:", "longest")
    player.stop()  # Back: the stop waits, the file becomes quiet
    # The path is built from parts: check_public rejects a literal Windows
    # home directory path in any file, and the test must prove the warning
    # carries no path either (UPDATE3 A3).
    hidden = "hiddendiscuser"
    player._m.emit_log("error", "", f"AACS error at C:\\Users\\{hidden}\\discs\\movie")
    with caplog.at_level(logging.WARNING, logger="windowsbluray.player.mpv_player"):
        player._m.fire_event(
            mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.ERROR)
        )
    qapp.processEvents()
    assert failed == []
    assert ended == []
    warnings = [record.getMessage() for record in caplog.records]
    assert warnings, "the replaced file's error must be logged"
    assert hidden not in " ".join(warnings)
    assert "[path]" in " ".join(warnings)


def test_properties_set_in_closing_are_deferred(player: MpvPlayer, qapp: QApplication) -> None:
    """A4: in closing no mpv call happens; a property waits, the last value
    per name wins, and it is applied when the state becomes idle."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("F:", "menu")  # closing
    assert player._file_state == "closing"
    player.set_volume(50)
    player.set_volume(70)
    player.set_deinterlace("yes")
    assert player._m.properties["volume"] == "100"  # attach's value, unchanged
    assert player._m.properties["deinterlace"] == "auto"
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.properties["volume"] == 70
    assert player._m.properties["deinterlace"] == "yes"


def test_deferred_values_survive_an_immediate_load(player: MpvPlayer, qapp: QApplication) -> None:
    """A4: a property set during closing is not lost when the next load
    starts before the queued request of the idle transition was delivered."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("F:", "menu")  # closing
    player.set_volume(60)  # deferred
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    # The state is idle now, but the queued request is not delivered yet.
    player.load_disc("G:", "longest")  # runs at once, before any delivery
    assert player._m.loaded[-1][0] == "bd://longest"
    assert player._m.properties["volume"] == 60
    qapp.processEvents()  # the delivery now finds the state opening: nothing
    assert player._m.properties["volume"] == 60


def test_an_immediate_load_replaces_an_undelivered_request(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """A2: a load that runs at once in idle replaces the request still in
    the slot, so the older one cannot run after its delivery."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("F:", "menu")  # waits: the open file is stopped, closing
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    # The state is idle, but F's load is still in the slot: the queued
    # delivery has not happened yet.
    player.load_disc("G:", "longest")  # runs at once and replaces the slot
    assert player._file_state == "opening"
    qapp.processEvents()  # the deliveries find the state opening: nothing runs
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest", "bd://longest"]
    assert player._m.commands == [("stop",)]  # only F's stop, never another


def test_a_stop_in_idle_replaces_an_undelivered_request(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """A2: stop() in idle empties the slot, so a request that has not been
    delivered yet cannot run afterwards."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("F:", "menu")  # waits: the open file is stopped, closing
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    # The state is idle, but F's load is still in the slot.
    player.stop()  # the newest request: nothing may run after it
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]
    assert player._m.commands == [("stop",)]


def test_commands_and_gets_do_nothing_in_closing(player: MpvPlayer) -> None:
    """A4: in closing a command does nothing and a get returns None. The
    stop that started the closing went out before the state changed."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("chapter-list", [{"time": 0.0}, {"time": 60.0}])
    player._m.change("chapter", 0)
    player._m.properties["osd-dimensions"] = {"ml": 0, "mt": 0, "w": 1920, "h": 1080}
    assert player.video_rect() == (0, 0, 1920, 1080)  # open: the get works
    player.load_disc("F:", "menu")  # closing; the stop command went out before
    assert player._m.commands == [("stop",)]
    player.seek_to(10)
    player.chapter_step(1)
    player.menu_command("popup")
    assert player._m.commands == [("stop",)]
    assert player.video_rect() == (0, 0, 0, 0)  # closing: the get is None


def test_back_while_opening_then_play(player: MpvPlayer, qapp: QApplication) -> None:
    """UPDATE3 A2: Back during an opening stores a stop; the opening ends
    quietly; the next Play runs at once."""
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.load_disc("E:", "longest")  # the disc is opening
    player.stop()  # Back
    assert player._m.commands == []  # the stop waits for the opening
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._file_state == "idle"
    assert loaded == []  # the replaced opening is silent
    player.load_disc("E:", "longest")  # Play
    assert player._m.loaded[-1][0] == "bd://longest"
    assert player._file_state == "opening"
    assert not player._quiet
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert loaded == [True]


def test_disc_menu_while_opening(player: MpvPlayer, qapp: QApplication) -> None:
    """UPDATE3 A2: the Disc menu request replaces the opening; the menu is
    loaded after the replaced file is stopped, and only the menu reports."""
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.load_disc("E:", "longest")  # the disc is opening
    player.load_disc("E:", "menu")  # Disc menu: replaces the opening
    assert player._quiet
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    assert player._file_state == "closing"
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://menu"
    assert not player._quiet
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    assert loaded == [True]


# --- UPDATE3 Part B: open the disc in the background (phase 24) -------------


def all_signal_names() -> list[str]:
    """Every public signal of the player, for the "one signal while quiet"
    check of UPDATE3 B8."""
    return [
        "position_changed",
        "duration_changed",
        "paused_changed",
        "tracks_changed",
        "chapters_changed",
        "editions_changed",
        "menu_active_changed",
        "video_info_changed",
        "buffering_changed",
        "volume_changed",
        "muted_changed",
        "file_loaded",
        "ended",
        "failed",
        "log_line",
        "prepared_changed",
    ]


def spy_all(player: MpvPlayer) -> dict[str, list]:
    """Connect a list to every public signal and collect what arrives."""
    seen: dict[str, list] = {name: [] for name in all_signal_names()}
    for name in all_signal_names():
        getattr(player, name).connect(lambda *_args, _name=name: seen[_name].append(_args))
    return seen


def test_prepare_disc_opens_paused_and_quiet(player: MpvPlayer) -> None:
    """B1: the disc opens as load_disc does, but paused and quiet, and the
    session is remembered."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    loaded_files: list[bool] = []
    player.file_loaded.connect(lambda: loaded_files.append(True))
    player.prepare_disc("E:", "longest")
    assert player._file_state == "opening"
    assert player._m.loaded[-1][0] == "bd://longest"
    assert player._m.properties["pause"] == "yes"  # B1: paused
    assert player._quiet  # B1: quiet
    assert player._prepared
    assert player._session == ("E:", "longest", ("", "", True, ""))  # B1/B5
    assert states == ["opening"]  # B8: the home page learns
    assert loaded_files == []  # the user sees nothing yet


def test_prepare_disc_does_nothing_for_the_same_open_disc(player: MpvPlayer) -> None:
    """B1: a file open for the same device and target is not opened again."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    before = list(player._m.loaded)
    player.prepare_disc("E:", "longest")
    assert player._m.loaded == before
    player.prepare_disc("e:\\", "longest")  # the same drive, written differently
    assert player._m.loaded == before


def test_prepare_disc_never_replaces_a_waiting_load(player: MpvPlayer) -> None:
    """B1: the slot is used like A2's, but a waiting load_disc — the user's
    own request — is never replaced."""
    player.load_disc("E:", "longest")  # opening
    player.load_disc("F:", "mpls/00800")  # the user's request waits
    player.prepare_disc("G:", "longest")
    assert player._pending == ("load", "F:", "mpls/00800", 0.0)


def test_prepare_disc_in_opening_waits_and_runs_afterwards(player: MpvPlayer, qapp) -> None:
    """B1: in any other state than idle the request uses the slot; when the
    old file is gone the prepare runs."""
    player.load_disc("E:", "longest")  # a user load is opening
    player.prepare_disc("F:", "longest")  # waits in the slot
    assert player._pending[0] == "prepare"
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]  # the old file makes room
    assert player._file_state == "closing"
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://longest"  # the prepare of F ran
    assert player._m.properties["bluray-device"] == "F:"
    assert player._m.properties["pause"] == "yes"
    assert player._quiet
    assert player._file_state == "opening"


def test_prepare_disc_in_idle_runs_at_once(player: MpvPlayer) -> None:
    """B1: in idle the prepare runs at once, like a load in idle."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.EOF)
    )
    assert player._file_state == "idle"
    player.prepare_disc("F:", "menu")
    assert player._file_state == "opening"
    assert player._m.loaded[-1][0] == "bd://menu"
    assert player._quiet


def test_prepare_disc_menu_target_uses_auto_sid(player: MpvPlayer, qapp) -> None:
    """Phase 27: the prepared disc opens exactly as ``load_disc`` does —
    the menu target gets ``sid`` auto, like
    ``test_load_disc_menu_target_always_uses_auto_tracks`` pins for a load,
    so the prepared menu keeps the disc's own audio and subtitle choices."""
    stub = player._m
    stub.properties["sid"] = 5
    player.prepare_disc("E:", "menu")
    assert stub.properties["sid"] == "auto"  # not "no": the menu keeps its choices
    stub.properties["sid"] = 5
    player.load_disc("F:", "longest")  # waits in the slot behind the opening
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert stub.properties["sid"] == "no"  # the non-menu target keeps the B4 rule


def test_preparing_a_different_disc_replaces_the_prepared_one(player: MpvPlayer, qapp) -> None:
    """B1/B7 and the spec's disc-swap case: a second disc is prepared while
    the first one is open and prepared. The first is let go — it is stopped
    and no longer prepared — and the second opens in its place."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.prepare_disc("E:", "longest")  # the first disc is prepared
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._file_state == "open"
    assert player._prepared
    player.prepare_disc("F:", "longest")  # a disc swap: F replaces E
    assert not player._prepared  # the first disc is let go
    assert player._m.commands == [("stop",)]  # the first disc is stopped
    assert player._file_state == "closing"
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://longest"  # the second disc opened
    assert player._m.properties["bluray-device"] == "F:"
    assert player._m.properties["pause"] == "yes"  # prepared, so paused
    assert player._quiet
    assert player._prepared  # the second disc is now the prepared one
    assert states[-1] == "opening"  # the home page learns of the new opening


# --- B2: load_disc takes over a prepared disc -------------------------------


def test_load_disc_takes_over_a_prepared_disc(player: MpvPlayer, qapp) -> None:
    """B2/B3: the prepared disc of the same device, settings and target is
    taken over — no stop, no second loadfile — and the page is refilled."""
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._file_state == "open"
    assert player._quiet  # still the prepared, hidden disc
    player.load_disc("E:", "longest", 0.0)
    assert player._m.commands == []  # B2: no stop was sent
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]  # no reload
    assert not player._quiet  # B3 step 1: the file is the user's now
    assert player._m.properties["pause"] == "no"  # B3 step 4
    assert loaded == [True]  # B3: file_loaded, and only now
    assert player._file_state == "open"


def test_takeover_ignores_drive_letter_case_and_trailing_slash(player: MpvPlayer) -> None:
    """B2: ``E:`` and ``e:\\`` are the same drive."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("e:\\", "longest")
    assert player._m.commands == []
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]


def test_takeover_of_a_playlist_that_is_the_playing_one(player: MpvPlayer, qapp) -> None:
    """B2: the session's target is not ``menu``, the request is
    ``mpls/NNNNN`` and that number is the session's ``current_playlist()``."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)", "Disc Menu"])
    player._m.change("current-edition", 0)
    assert player.current_playlist() == 800
    player.load_disc("E:", "mpls/00800", 0.0)
    assert player._m.commands == []  # taken over
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]


def test_load_disc_another_disc_reopens(player: MpvPlayer, qapp, caplog) -> None:
    """B2/B10: another disc does not fit; the prepared one is stopped and
    the new one loads the normal way."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("F:", "longest")
    assert player._m.commands == [("stop",)]
    assert player._file_state == "closing"
    assert "the prepared disc does not fit (another disc), opening again" in [
        record.getMessage() for record in caplog.records
    ]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://longest"
    assert not player._quiet  # the user's load is not quiet


def test_menu_request_needs_a_reopening(player: MpvPlayer, qapp, caplog) -> None:
    """B2 fact: a disc opened with ``bd://longest`` cannot switch to the
    menu later; the menu request reopens the disc."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "menu")
    assert "the prepared disc does not fit (menu requested), opening again" in [
        record.getMessage() for record in caplog.records
    ]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://menu"


def test_load_disc_during_the_opening_is_decided_at_file_loaded(player: MpvPlayer, qapp) -> None:
    """B2: a load that arrives while a session is being prepared is stored
    and decided when FILE_LOADED arrives — here it fits, so it takes over."""
    loaded: list[bool] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.prepare_disc("E:", "longest")  # opening
    player.load_disc("E:", "longest", 0.0)  # arrives during the opening
    assert player._pending == ("load", "E:", "longest", 0.0)
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == []  # taken over, not stopped
    assert [entry[0] for entry in player._m.loaded] == ["bd://longest"]
    assert not player._quiet
    assert loaded == [True]


def test_load_disc_that_does_not_fit_at_file_loaded_reopens(player: MpvPlayer, qapp) -> None:
    """B2: the request decided at FILE_LOADED does not fit; the normal
    stop-and-load runs."""
    player.prepare_disc("E:", "longest")
    player.load_disc("E:", "menu")  # does not fit: the menu needs a reopening
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://menu"


# --- B3: what taking over does ----------------------------------------------


def test_takeover_seeks_to_the_resume_position(player: MpvPlayer) -> None:
    """B3: for a target other than ``menu``, the position is seeked when it
    differs by more than a second."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("time-pos", 5000.0)
    positions: list[float] = []
    player.position_changed.connect(positions.append)
    player.load_disc("E:", "longest", 3730.0)
    assert ("seek", 3730.0, "absolute") in player._m.commands
    assert player.snapshot()["position"] == 3730.0
    assert positions == [3730.0]  # B3: the position is re-emitted


def test_takeover_does_not_seek_within_a_second(player: MpvPlayer) -> None:
    """B3: a position within one second of the start is left alone."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("time-pos", 100.5)
    player.load_disc("E:", "longest", 100.0)
    assert not [command for command in player._m.commands if command[0] == "seek"]


def test_takeover_keeps_a_subtitle_track_the_user_chose(player: MpvPlayer) -> None:
    """B3: setting ``sid`` must not undo a track that is already right."""
    player.load_disc("E:", "longest")  # a user playback, parked later
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.set_subtitle(5)
    player.park()
    player.load_disc("E:", "longest", 0.0)
    assert player._m.properties["sid"] == 5  # the choice stayed


def test_takeover_sets_subtitles_as_load_disc_does(player: MpvPlayer) -> None:
    """B3: without a chosen track, ``sid`` follows the load_disc rule."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("E:", "longest", 0.0)
    assert player._m.properties["sid"] == "no"  # subtitles are off by default
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    player._settings.subtitles_on = True
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("E:", "longest", 0.0)
    assert player._m.properties["sid"] == "auto"


def test_takeover_menu_target_sets_sid_auto(player: MpvPlayer) -> None:
    """B3/UPDATE2 A1: a menu target keeps sid auto."""
    player.prepare_disc("E:", "menu")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player.load_disc("E:", "menu", 0.0)
    assert player._m.properties["sid"] == "auto"


def test_takeover_reemits_the_cached_state(player: MpvPlayer) -> None:
    """B3: the page was reset while the disc waited, so the cached state is
    emitted again — editions, tracks, chapters, duration, video information,
    menu active, paused (False) and position — and file_loaded last."""
    order: list[str] = []
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)", "Disc Menu"])
    player._m.change("track-list", [{"id": 1, "type": "video"}])
    player._m.change("chapter-list", [{"time": 0.0}, {"time": 60.0}])
    player._m.change("duration", 6730.0)
    player._m.change("disc-menu-active", False)
    for name in all_signal_names():
        getattr(player, name).connect(lambda *_args, _name=name: order.append(_name))
    player.load_disc("E:", "longest", 0.0)
    assert order == [
        "editions_changed",
        "tracks_changed",
        "chapters_changed",
        "duration_changed",
        "video_info_changed",
        "menu_active_changed",
        "paused_changed",
        "position_changed",
        "buffering_changed",
        "prepared_changed",
        "file_loaded",
    ]
    assert player._state["tracks"] == [{"id": 1, "type": "video"}]
    assert player._chapters == [{"time": 0.0}, {"time": 60.0}]


# --- B5: the settings ---------------------------------------------------------


def test_alang_and_slang_are_set_before_every_loadfile(player: MpvPlayer) -> None:
    """B5: the player is created before the first Play now, so a language
    changed on the home page must still count."""
    player._settings.audio_language = "eng"
    player._settings.subtitle_language = "ger"
    player.load_disc("E:", "longest")
    operations = player._m.operations
    load_at = operations.index("loadfile:bd://longest")
    assert "set:alang" in operations[:load_at]
    assert "set:slang" in operations[:load_at]
    assert player._m.properties["alang"] == "eng"
    assert player._m.properties["slang"] == "ger"


def test_alang_and_slang_are_set_before_a_prepared_loadfile(player: MpvPlayer) -> None:
    """B5: the prepared loadfile carries the languages too."""
    player._settings.audio_language = "fre"
    player.prepare_disc("E:", "longest")
    operations = player._m.operations
    load_at = operations.index("loadfile:bd://longest")
    assert "set:alang" in operations[:load_at]
    assert "set:slang" in operations[:load_at]
    assert player._m.properties["alang"] == "fre"


def test_changed_settings_prevent_the_takeover(player: MpvPlayer, qapp, caplog) -> None:
    """B5: if any of the four settings changed, the prepared disc is not
    taken over."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._settings.hardware_decoding = False
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "longest")
    assert "the prepared disc does not fit (changed settings), opening again" in [
        record.getMessage() for record in caplog.records
    ]
    assert player._m.commands == [("stop",)]


# --- B6: going back keeps the disc open --------------------------------------


def test_park_in_open_pauses_and_keeps_the_session(player: MpvPlayer, qapp: QApplication) -> None:
    """B6: in open the file pauses and goes quiet; the session stays."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert states == ["opening", "ready"]
    player.park()
    assert player._m.properties["pause"] == "yes"
    assert player._quiet
    assert player._session == ("E:", "longest", ("", "", True, ""))
    assert states == ["opening", "ready", "ready"]  # park says ready again
    # The next press takes the parked disc over.
    player.load_disc("E:", "longest", 0.0)
    assert player._m.commands == []
    assert player._m.properties["pause"] == "no"
    assert not player._quiet


def park_a_menu(player: MpvPlayer, active: bool) -> None:
    player.load_disc("E:", "menu")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)", "Disc Menu"])
    player._m.change("current-edition", 1 if active else 0)
    player._m.change("disc-menu-active", active)
    player._m.change("time-pos", 500.0)
    player.park()


def test_a_parked_menu_is_taken_over_without_a_second_opening(player: MpvPlayer) -> None:
    """0.2.1: Back and then Disc menu must not start the disc's Java again."""
    park_a_menu(player, active=True)
    player.load_disc("E:", "menu")
    assert len(player._m.loaded) == 1
    assert player._m.commands == []  # no stop and no seek
    assert player._m.properties["pause"] == "no"


def test_a_parked_menu_keeps_the_subtitle_choice(player: MpvPlayer) -> None:
    park_a_menu(player, active=False)
    player._m.properties["sid"] = False  # how python-mpv reads "no"
    player.load_disc("E:", "menu")
    assert player._m.properties["sid"] is False


def test_a_movie_kept_from_the_menu_resumes_at_the_position(player: MpvPlayer) -> None:
    park_a_menu(player, active=False)
    assert player.holds_menu_title("E:", 800)
    player.load_disc("E:", "menu", 495.0)
    assert player._m.commands == [("seek", 495.0, "absolute")]
    assert len(player._m.loaded) == 1


def test_holds_menu_title_only_for_that_parked_movie(player: MpvPlayer) -> None:
    assert not player.holds_menu_title("E:", 800)  # nothing is open
    park_a_menu(player, active=False)
    assert not player.holds_menu_title("F:", 800)
    assert not player.holds_menu_title("E:", 801)
    player._m.change("disc-menu-active", True)
    assert not player.holds_menu_title("E:", 800)  # the menu is on screen
    player._m.change("disc-menu-active", False)
    player.load_disc("E:", "menu")
    assert not player.holds_menu_title("E:", 800)  # playing, not parked


def test_holds_menu_title_under_the_disc_popup(player: MpvPlayer) -> None:
    """0.2.2: Back pauses the movie, and some discs then draw a popup. mpv
    reports an active menu, but the movie is still the one that is kept."""
    park_a_menu(player, active=False)
    player._m.change("duration", 6730.4)  # 01:52:10
    player._m.change("disc-menu-active", True)
    player._m.change("current-edition", 1)
    assert player.holds_menu_title("E:", 800)
    assert not player.holds_menu_title("E:", 801)
    player._m.change("duration", 41.8)  # the disc's own menu
    assert not player.holds_menu_title("E:", 800)


def test_a_fresh_menu_opening_never_gets_a_start(player: MpvPlayer) -> None:
    player.load_disc("E:", "menu", 495.0)
    assert "start" not in player._m.loaded[-1][-1]


def test_park_in_opening_lets_the_opening_go_on_as_prepared(
    player: MpvPlayer, qapp: QApplication
) -> None:
    """B6: in opening the slot is emptied, the file pauses and goes quiet,
    and the opening goes on as a prepared one."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.load_disc("E:", "longest")  # a user load is opening
    player.load_disc("E:", "menu")  # a waiting request...
    player.park()  # ...is dropped by the park
    assert player._pending is None
    assert player._m.properties["pause"] == "yes"
    assert player._quiet
    assert player._prepared
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._file_state == "open"
    assert states == ["opening", "ready"]  # B8: the prepared disc is ready


def test_park_after_the_movie_ended_stops_and_nothing_is_prepared(player: MpvPlayer, qapp) -> None:
    """B6: after the movie has ended, nothing is prepared again."""
    player.load_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    ended: list[bool] = []
    player.ended.connect(lambda: ended.append(True))
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.EOF)
    )
    assert ended == [True]
    assert player._file_state == "idle"
    assert player._session is None  # the session ended with the file
    player.park()  # falls back to stop, which does nothing in idle
    assert player._m.loaded[-1][0] == "bd://longest"  # no new loadfile
    player.load_disc("E:", "longest")  # a fresh load, not a takeover
    assert player._m.loaded[-1][0] == "bd://longest"
    assert player._file_state == "opening"
    assert not player._prepared


# --- B7: letting go -----------------------------------------------------------


def test_stop_clears_the_prepared_line(player: MpvPlayer, qapp: QApplication) -> None:
    """B7/B8: a prepared disc that is let go clears the home page's line."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    player.stop()
    assert states == ["opening", "ready", ""]


def test_stop_while_the_prepared_disc_is_still_opening(player: MpvPlayer, qapp) -> None:
    """B7: an eject while the prepared disc is still opening (before the
    file loads) lets it go — the line clears, the stop waits for the opening
    to end, and the disc is never left prepared."""
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.prepare_disc("E:", "longest")  # opening
    assert player._prepared
    player.stop()  # still opening
    assert states == ["opening", ""]  # the line cleared
    assert not player._prepared
    assert player._pending == ("stop",)
    # the opening ends first, then the queued stop runs
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert not player._prepared
    assert player._session is None


def test_a_prepared_file_that_fails_after_an_eject_is_not_an_error(
    player: MpvPlayer, caplog
) -> None:
    """B7: an ejected disc can make a prepared file fail; that is not an
    error for the user — one quiet warning, the line clears, no error
    screen."""
    failed: list[str] = []
    player.failed.connect(failed.append)
    states: list[str] = []
    player.prepared_changed.connect(states.append)
    player.prepare_disc("E:", "longest")
    player._m.emit_log("error", "bdav://", "the disc is gone")
    with caplog.at_level(logging.WARNING, logger="windowsbluray.player.mpv_player"):
        player._m.fire_event(
            mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.ERROR)
        )
    assert failed == []  # no error screen
    assert states == ["opening", ""]  # the line cleared
    assert player._file_state == "idle"
    assert player._session is None


def test_a_disc_inserted_while_the_old_one_opens_is_prepared_afterwards(
    player: MpvPlayer, qapp
) -> None:
    """B7: a disc inserted while the old one is still opening is prepared
    afterwards."""
    player.load_disc("E:", "longest")  # the old disc is opening
    player.stop()  # it was removed
    player.prepare_disc("F:", "longest")  # the new disc is prepared afterwards
    assert player._pending == ("prepare", "F:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    player._m.fire_event(
        mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.QUIT)
    )
    qapp.processEvents()
    assert player._m.loaded[-1][0] == "bd://longest"
    assert player._m.properties["bluray-device"] == "F:"
    assert player._quiet
    assert player._prepared


# --- B8: tell the user --------------------------------------------------------


def test_prepared_changed_is_the_only_signal_while_quiet(player: MpvPlayer, qapp) -> None:
    """B8: while a prepared disc is quiet, prepared_changed is the one
    signal that is sent."""
    seen = spy_all(player)
    player.prepare_disc("E:", "longest")
    assert seen["prepared_changed"] == [(("opening"),)]
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    qapp.processEvents()
    assert seen["prepared_changed"] == [("opening",), ("ready",)]
    for name, emissions in seen.items():
        if name != "prepared_changed":
            assert emissions == [], name


# --- B10: log it --------------------------------------------------------------


def test_the_four_log_lines(player: MpvPlayer, qapp, caplog) -> None:
    """B10: the four INFO lines, seconds to one decimal."""
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.prepare_disc("E:", "longest")
        player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
        qapp.processEvents()
        player.load_disc("E:", "longest", 0.0)
    messages = [record.getMessage() for record in caplog.records]
    assert "preparing E: (longest)" in messages
    assert any(re.fullmatch(r"disc prepared in \d+\.\d s", message) for message in messages)
    assert "using the prepared disc" in messages
    assert not any("does not fit" in message for message in messages)


def test_the_does_not_fit_log_line(player: MpvPlayer, caplog) -> None:
    """B10: the reason in brackets names why the prepared disc does not
    fit."""
    player.prepare_disc("E:", "longest")
    player._m.fire_event(mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED))
    player._m.change("edition-list", ["title: 3 (01:52:10) (00800.mpls)", "Disc Menu"])
    player._m.change("current-edition", 0)
    with caplog.at_level(logging.INFO, logger="windowsbluray.player.mpv_player"):
        player.load_disc("E:", "mpls/00271")  # the playing one is 00800
    assert "the prepared disc does not fit (a different target), opening again" in [
        record.getMessage() for record in caplog.records
    ]


# --- Phase 27 (UPDATE3 Finish): the opening invariant ------------------------


def test_nothing_calls_loadfile_stop_or_terminate_while_opening(player: MpvPlayer, qapp) -> None:
    """UPDATE3 Finish: while a disc is opening, no path may call
    ``loadfile``, ``stop`` or ``terminate`` — only ``shutdown`` may call
    ``terminate``. Every public method the interface can reach is called
    while the state is ``opening``; the stub records what reached libmpv."""
    stub = player._m
    player.load_disc("E:", "longest")  # the one loadfile, sent in idle
    assert player._file_state == "opening"
    assert stub.operations.count("loadfile:bd://longest") == 1
    before = len(stub.operations)

    # Every public method the interface can reach while the disc opens.
    player.load_disc("F:", "menu")  # A2: waits in the slot
    player.prepare_disc("E:", "longest")  # B1: never replaces the waiting load
    player.stop()  # A2: replaces the waiting request, sends nothing
    player.park()  # B6: pauses the opening, sends nothing forbidden
    player.menu_command("menu")  # discnav may go out; stop may not
    player.menu_command("mouse-move", 0.5, 0.5)
    player.seek_to(10.0)
    player.seek_by(-5.0)
    player.chapter_step(1)
    player.set_volume(50)
    player.set_muted(True)
    player.set_paused(True)
    player.toggle_pause()
    player.set_audio(2)
    player.set_subtitle(4)
    player.set_deinterlace("yes")
    player.set_subtitle_brightness(200)
    player.apply_quality("performance")
    player.set_passthrough(True)
    player.current_playlist()
    player.video_rect()
    player.snapshot()
    qapp.processEvents()  # even a delivered queued request runs nothing

    assert player._file_state == "opening"
    new_operations = stub.operations[before:]
    assert not any(op.startswith("loadfile:") for op in new_operations)
    assert "command:stop" not in new_operations
    assert stub.terminate_calls == 0

    # shutdown is the one exception: it terminates libmpv, once.
    player.shutdown()
    assert stub.terminate_calls == 1


# --- review of the third update ----------------------------------------------


def _loaded_event() -> mpv_stub.StubEvent:
    return mpv_stub.StubEvent(mpv_stub.MpvEventID.FILE_LOADED)


def _end_event() -> mpv_stub.StubEvent:
    return mpv_stub.StubEvent(mpv_stub.MpvEventID.END_FILE, mpv_stub.MpvEventEndFile.ABORTED)


@pytest.mark.parametrize("how", ["stop", "load", "prepare", "waiting"])
def test_an_end_file_during_the_stop_call_does_not_get_lost(
    player: MpvPlayer, qapp, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """mpv answers on another thread, so END_FILE can arrive before the stop
    call returns. The player must not wait for a second one for ever."""
    stub = player._m
    record = stub.command

    def command(name: str, *args: object) -> None:
        record(name, *args)
        if name == "stop":
            stub.fire_event(_end_event())

    monkeypatch.setattr(stub, "command", command, raising=False)
    player.load_disc("E:", "longest")
    if how == "waiting":
        player.load_disc("F:", "longest")
        stub.fire_event(_loaded_event())
    else:
        stub.fire_event(_loaded_event())
        if how == "stop":
            player.stop()
        elif how == "load":
            player.load_disc("F:", "longest")
        else:
            player.prepare_disc("F:", "longest")
    qapp.processEvents()
    qapp.processEvents()  # the first round can queue a second one
    if how == "stop":
        assert player._file_state == "idle"
    else:
        assert player._file_state == "opening"
        assert stub.properties["bluray-device"] == "F:"
    assert len(stub.loaded) == (1 if how == "stop" else 2)


@pytest.mark.parametrize("prepared_first", [True, False])
@pytest.mark.parametrize("again", ["load", "prepare"])
def test_a_swapped_disc_is_not_mistaken_for_the_old_one(
    player: MpvPlayer, qapp, prepared_first: bool, again: str
) -> None:
    """The old disc is removed while it opens and another one is inserted in
    the same drive. The opening that finishes belongs to the old disc."""
    if prepared_first:
        player.prepare_disc("E:", "longest")
    else:
        player.load_disc("E:", "longest")
    player.stop()  # the disc was removed
    if again == "load":
        player.load_disc("E:", "longest")
    else:
        player.prepare_disc("E:", "longest")
    player._m.fire_event(_loaded_event())
    qapp.processEvents()
    assert player._m.commands == [("stop",)]
    player._m.fire_event(_end_event())
    qapp.processEvents()
    assert len(player._m.loaded) == 2
    assert player._quiet is (again == "prepare")


def test_loading_the_same_target_again_while_it_plays_reopens_it(player: MpvPlayer, qapp) -> None:
    """Only a prepared or parked file is taken over. The disc menu fallback
    loads ``menu`` while ``menu`` is playing and needs a real opening."""
    player.load_disc("E:", "menu")
    player._m.fire_event(_loaded_event())
    player.load_disc("E:", "menu")
    assert player._m.commands == [("stop",)]
    player._m.fire_event(_end_event())
    qapp.processEvents()
    assert [entry[0] for entry in player._m.loaded] == ["bd://menu", "bd://menu"]


def test_a_title_picked_while_opening_fits_before_the_titles_arrive(
    player: MpvPlayer, qapp
) -> None:
    """mpv sends FILE_LOADED before the property changes, so the playing
    title has to be asked for."""
    player.prepare_disc("E:", "longest")
    player.load_disc("E:", "mpls/00800")
    player._m.properties["edition-list"] = ["title: 3 (01:52:10) (00800.mpls)"]
    player._m.properties["current-edition"] = 0
    player._m.fire_event(_loaded_event())
    qapp.processEvents()
    assert player._m.commands == []
    assert len(player._m.loaded) == 1
    assert not player._quiet


def test_subtitles_turned_off_after_preparing_stay_off(player: MpvPlayer) -> None:
    """mpv picked a subtitle itself while the disc was prepared; that is not
    a choice of the user."""
    player._settings.subtitles_on = True
    player.prepare_disc("E:", "longest")
    player._m.fire_event(_loaded_event())
    player._m.properties["sid"] = 2
    player._settings.subtitles_on = False
    player.load_disc("E:", "longest")
    assert player._m.properties["sid"] == "no"


def test_takeover_reports_buffering_again(player: MpvPlayer) -> None:
    """Buffering that ended while the disc was parked must not stay on screen."""
    player.load_disc("E:", "longest")
    player._m.fire_event(_loaded_event())
    player._m.change("paused-for-cache", True)
    player.park()
    player._m.change("paused-for-cache", False)
    seen: list[bool] = []
    player.buffering_changed.connect(seen.append)
    player.load_disc("E:", "longest")
    assert seen == [False]
