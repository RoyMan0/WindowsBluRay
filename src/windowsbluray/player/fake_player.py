"""An in-memory player for tests and ``--demo`` (PLAN.md section 6.1).

Every method records the call in ``self.calls`` as ``(name, args)`` and keeps
``self.state`` in sync, emitting the matching signals so the interface reacts
exactly as it would with the real player. Tests drive the remaining signals
themselves, or use the small helpers at the bottom.
"""

from __future__ import annotations

from windowsbluray.player.base import PlayerBase, initial_state


class FakePlayer(PlayerBase):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, tuple]] = []
        self.state: dict = initial_state()
        self.loaded: tuple[str, str, float] | None = None
        self.video_rect_value: tuple[int, int, int, int] = (0, 0, 1920, 1080)

    def _record(self, name: str, *args: object) -> None:
        self.calls.append((name, args))

    def called(self, name: str) -> bool:
        """True when any recorded call has this name."""
        return any(call[0] == name for call in self.calls)

    def attach(self, window_id: int) -> None:
        self._record("attach", window_id)

    def load_disc(self, device: str, target: str, start: float = 0.0) -> None:
        self._record("load_disc", device, target, start)
        self.loaded = (device, target, start)

    def prepare_disc(self, device: str, target: str) -> None:
        # UPDATE3 B1: the call is recorded like every other one.
        self._record("prepare_disc", device, target)

    def park(self) -> None:
        # UPDATE3 B6: recorded; the fake keeps no session to park.
        self._record("park")

    def stop(self) -> None:
        self._record("stop")
        self.state["position"] = 0.0
        self.state["paused"] = False
        self.paused_changed.emit(False)

    def set_paused(self, paused: bool) -> None:
        self._record("set_paused", paused)
        self.state["paused"] = paused
        self.paused_changed.emit(paused)

    def toggle_pause(self) -> None:
        self._record("toggle_pause")
        self.set_paused(not self.state["paused"])

    def seek_to(self, seconds: float) -> None:
        self._record("seek_to", seconds)
        self.set_position(seconds)

    def seek_by(self, seconds: float) -> None:
        self._record("seek_by", seconds)
        self.set_position(self.state["position"] + seconds)

    def chapter_step(self, count: int) -> None:
        self._record("chapter_step", count)

    def set_audio(self, track_id: int) -> None:
        self._record("set_audio", track_id)

    def set_subtitle(self, track_id: int | None) -> None:
        self._record("set_subtitle", track_id)

    def set_volume(self, volume: int) -> None:
        self._record("set_volume", volume)
        self.state["volume"] = volume
        self.volume_changed.emit(volume)

    def set_muted(self, muted: bool) -> None:
        self._record("set_muted", muted)
        self.state["muted"] = muted
        self.muted_changed.emit(muted)

    def set_deinterlace(self, mode: str) -> None:
        self._record("set_deinterlace", mode)

    def set_subtitle_brightness(self, nits: int) -> None:
        self._record("set_subtitle_brightness", nits)

    def apply_quality(self, preset: str) -> None:
        self._record("apply_quality", preset)

    def set_passthrough(self, enabled: bool) -> None:
        self._record("set_passthrough", enabled)

    def menu_command(self, action: str, x: float | None = None, y: float | None = None) -> None:
        self._record("menu_command", action, x, y)

    def video_rect(self) -> tuple[int, int, int, int]:
        self._record("video_rect")
        return self.video_rect_value

    def current_playlist(self) -> int | None:
        return self.state["playlist"]

    def snapshot(self) -> dict:
        return dict(self.state)

    def shutdown(self) -> None:
        self._record("shutdown")

    # Helpers tests use to drive the interface.

    def set_position(self, seconds: float) -> None:
        """Move the playhead and emit ``position_changed``."""
        position = max(0.0, float(seconds))
        self.state["position"] = position
        self.position_changed.emit(position)

    def mark_loaded(self) -> None:
        """Emit ``file_loaded`` as if the disc finished opening."""
        self.file_loaded.emit()

    def end_playback(self) -> None:
        """Emit ``ended`` as if the disc reached its last frame."""
        self.ended.emit()

    def fail(self, message: str) -> None:
        """Emit ``failed`` with a message."""
        self.failed.emit(message)
