"""Tests for the in-memory FakePlayer (PLAN.md section 6.1).

FakePlayer is a plain ``QObject``; its signals are connected to lists here and
fire synchronously, so no event loop or libmpv is needed.
"""

from __future__ import annotations

import pytest

from windowsbluray.player.fake_player import FakePlayer


@pytest.fixture
def player() -> FakePlayer:
    return FakePlayer()


def test_load_disc_records_and_stores(player: FakePlayer) -> None:
    player.load_disc("E:", "mpls/00800", 12.5)
    assert ("load_disc", ("E:", "mpls/00800", 12.5)) in player.calls
    assert player.loaded == ("E:", "mpls/00800", 12.5)
    assert player.called("load_disc")


def test_attach_is_recorded(player: FakePlayer) -> None:
    player.attach(7)
    assert ("attach", (7,)) in player.calls


def test_set_paused_updates_state_and_emits(player: FakePlayer) -> None:
    seen: list[bool] = []
    player.paused_changed.connect(seen.append)
    player.set_paused(True)
    assert player.state["paused"] is True
    assert seen == [True]
    assert player.called("set_paused")


def test_toggle_pause_flips(player: FakePlayer) -> None:
    player.set_paused(False)
    player.toggle_pause()
    assert player.state["paused"] is True
    player.toggle_pause()
    assert player.state["paused"] is False


def test_seek_to_sets_position(player: FakePlayer) -> None:
    seen: list[float] = []
    player.position_changed.connect(seen.append)
    player.seek_to(42.0)
    assert player.state["position"] == 42.0
    assert seen == [42.0]


def test_seek_by_is_relative(player: FakePlayer) -> None:
    player.set_position(10.0)
    player.seek_by(5.0)
    assert player.state["position"] == 15.0
    player.seek_by(-3.0)
    assert player.state["position"] == 12.0


def test_seek_by_never_goes_negative(player: FakePlayer) -> None:
    player.set_position(2.0)
    player.seek_by(-10.0)
    assert player.state["position"] == 0.0


def test_set_volume_and_muted_emit(player: FakePlayer) -> None:
    volumes: list[int] = []
    mutes: list[bool] = []
    player.volume_changed.connect(volumes.append)
    player.muted_changed.connect(mutes.append)
    player.set_volume(50)
    player.set_muted(True)
    assert player.state["volume"] == 50
    assert player.state["muted"] is True
    assert volumes == [50]
    assert mutes == [True]


def test_stop_resets_playback(player: FakePlayer) -> None:
    player.set_position(30.0)
    player.set_paused(True)
    player.stop()
    assert player.state["position"] == 0.0
    assert player.state["paused"] is False


def test_video_rect_returns_the_configured_value(player: FakePlayer) -> None:
    assert player.video_rect() == (0, 0, 1920, 1080)
    player.video_rect_value = (10, 20, 300, 400)
    assert player.video_rect() == (10, 20, 300, 400)


def test_helpers_emit_the_right_signals(player: FakePlayer) -> None:
    loaded: list[bool] = []
    ended: list[bool] = []
    failed: list[str] = []
    positions: list[float] = []
    player.file_loaded.connect(lambda: loaded.append(True))
    player.ended.connect(lambda: ended.append(True))
    player.failed.connect(failed.append)
    player.position_changed.connect(positions.append)

    player.mark_loaded()
    player.end_playback()
    player.fail("boom")
    player.set_position(7.0)

    assert loaded == [True]
    assert ended == [True]
    assert failed == ["boom"]
    assert positions == [7.0]


def test_shutdown_is_recorded(player: FakePlayer) -> None:
    player.shutdown()
    assert player.called("shutdown")


def test_snapshot_is_a_copy(player: FakePlayer) -> None:
    snapshot = player.snapshot()
    snapshot["position"] = 999.0
    assert player.state["position"] == 0.0


def test_calls_record_name_and_args_in_order(player: FakePlayer) -> None:
    player.attach(7)
    player.seek_to(1.0)
    assert [call[0] for call in player.calls] == ["attach", "seek_to"]
    assert player.calls[0] == ("attach", (7,))
    assert player.calls[1] == ("seek_to", (1.0,))


# --- Phase 24, UPDATE3 Part B -----------------------------------------------


def test_prepare_disc_is_recorded(player: FakePlayer) -> None:
    """B1: FakePlayer records the call."""
    player.prepare_disc("E:", "longest")
    assert ("prepare_disc", ("E:", "longest")) in player.calls
    assert player.called("prepare_disc")


def test_park_is_recorded(player: FakePlayer) -> None:
    """B6: FakePlayer records the call."""
    player.park()
    assert ("park", ()) in player.calls
    assert player.called("park")
