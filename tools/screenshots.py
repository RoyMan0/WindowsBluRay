#!/usr/bin/env python3
"""Render every interface state to PNG (PLAN.md section 12, Phase 7).

Every state is built with the FakePlayer, so this runs on Linux with no
libmpv, disc or display: the offscreen Qt platform renders the real widgets.
Each state is rendered at 100 and 125 percent scaling into
``screenshots/100`` and ``screenshots/125``.

The controls, popups and message panels are separate top-level overlay
windows (section 8.3), so one capture composites the main-window grab with
every visible overlay, placed by its global geometry.

Qt imports stay inside functions. ``QT_QPA_PLATFORM`` and ``QT_SCALE_FACTOR``
must be set before the QApplication exists, and ``tests/test_visual.py``
imports this module for its geometry checks without touching Qt at all.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

# The tool also runs where the package is not installed, such as in CI.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from windowsbluray import paths
from windowsbluray.disc.models import (
    AudioStream,
    DiscInfo,
    MenuKind,
    SourceKind,
    SubtitleStream,
    Title,
    VideoStream,
)
from windowsbluray.settings import Settings

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QWidget

    from windowsbluray.player.fake_player import FakePlayer
    from windowsbluray.ui.main_window import MainWindow
    from windowsbluray.ui.video_page import VideoPage

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOTS_DIR = ROOT / "screenshots"
SCALES = (1.0, 1.25)  # 100 and 125 percent scaling (section 12, Phase 7)

# Invented playback data, shaped like real mpv track and chapter entries.
POSITION = 3725.0
DURATION = 8040.0
TRACKS = [
    {"id": 1, "type": "video", "codec": "hevc", "lang": "en", "selected": True},
    {
        "id": 2,
        "type": "audio",
        "lang": "en",
        "codec": "truehd",
        "demux-channel-count": 8,
        "selected": True,
    },
    {"id": 3, "type": "audio", "lang": "de", "codec": "dts-hd-ma"},
    {"id": 4, "type": "sub", "lang": "en", "codec": "hdmv-pgs", "selected": True},
    {"id": 5, "type": "sub", "lang": "fr", "codec": "hdmv-pgs"},
]
CHAPTERS = [
    {"time": 0.0, "title": "Main titles"},
    {"time": 480.0, "title": "The long road home"},
    {"time": 1500.0, "title": ""},
    {"time": 3600.0, "title": "Act two"},
]
VIDEO_INFO = {
    "width": 3840,
    "height": 2160,
    "fps": 23.976,
    "gamma": "pq",
    "hwdec": "d3d11va",
    "dropped_frames": 12,
    "target_width": 3840,
    "target_height": 2160,
    "target_gamma": "pq",
}
ERROR_MESSAGE = (
    "This disc is encrypted. Playing it needs an AACS library, which is not "
    "included. See Settings > Disc support."
)
BDJ_LOG_LINE = "The disc uses BD-J menus but no Java runtime was found."


@dataclass(frozen=True)
class State:
    """One interface state: a name and a builder.

    The builder takes an optional window size and returns the shown root
    widget plus the overlay windows floating above it.
    """

    name: str
    build: Callable[[tuple[int, int] | None], tuple[QWidget, list[QWidget]]]


# --- invented data -----------------------------------------------------------


def _title(playlist: int, duration: float, chapters: tuple[float, ...]) -> Title:
    return Title(
        playlist=playlist,
        duration=duration,
        clips=((f"{playlist:05d}.m2ts", 0, 100),),
        chapters=chapters,
        angles=1,
        video=(
            VideoStream(codec="HEVC", resolution="3840x2160", fps="23.976", dynamic_range="HDR10"),
        ),
        audio=(AudioStream(codec="DTS-HD MA", channels="7.1", language="en"),),
        subtitles=(SubtitleStream(language="en"),),
    )


def _titles() -> tuple[Title, ...]:
    """A main movie plus two smaller titles, like a real disc."""
    return (
        _title(800, 8040.0, tuple(float(i * 300) for i in range(24))),
        _title(802, 600.0, (0.0,)),
        _title(801, 90.0, ()),
    )


def _disc(menu: MenuKind = MenuKind.HDMV) -> DiscInfo:
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device="demo",
        root=None,
        name="Demo Disc",
        disc_id="demo-disc",
        is_uhd=True,
        menu=menu,
        titles=_titles(),
        encrypted=False,
    )


# --- window helpers ---------------------------------------------------------


def _stub_monitor() -> QObject:
    """A DriveMonitor stand-in: the screenshots never poll real drives."""
    from PySide6.QtCore import QObject, Signal

    class StubMonitor(QObject):
        disc_inserted = Signal(str)
        disc_removed = Signal(str)
        disc_ready = Signal(object)
        scan_failed = Signal(str)

        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

        def request_scan(self, path: str) -> None:
            pass

        def set_playing(self, playing: bool) -> None:
            pass

    return StubMonitor()


def _make_window(settings: Settings | None = None) -> tuple[MainWindow, FakePlayer]:
    from windowsbluray.player.fake_player import FakePlayer
    from windowsbluray.resume import ResumeStore
    from windowsbluray.ui.main_window import MainWindow

    player = FakePlayer()
    window = MainWindow(
        player,
        settings if settings is not None else Settings(),
        resume_store=ResumeStore(),
        monitor=_stub_monitor(),
    )
    return window, player


def _process() -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    QApplication.processEvents()


# --- state builders ---------------------------------------------------------


def _home_state(
    size: tuple[int, int] | None,
    *,
    disc: DiscInfo | None = None,
    scanning: bool = False,
    resume: float | None = None,
    drives: tuple[str, ...] = (),
    titles_expanded: bool = False,
    show_short: bool = False,
    prepared: str | None = None,
) -> tuple[QWidget, list[QWidget]]:
    window, _player = _make_window()
    home = window._home
    if scanning:
        home.set_scanning(True)
    if disc is not None:
        window.show_disc(disc)
        if titles_expanded:
            home._all_titles_button.setChecked(True)
            if show_short:
                home._show_short.setChecked(True)
    if resume is not None:
        home.set_resume(resume)
    if len(drives) > 1:
        home.set_drives(list(drives))
    if prepared is not None:
        # UPDATE3 B8: the home page's secondary line, as the player's
        # prepared_changed signal sets it.
        home.set_prepared(prepared)
    if size is not None:
        window.resize(*size)
    window.show()
    _process()
    return window, []


def _video_state(
    size: tuple[int, int] | None,
    *,
    setup: Callable[..., None] | None = None,
    disc: DiscInfo | None = None,
) -> tuple[QWidget, list[QWidget]]:
    window, player = _make_window()
    window.show_disc(disc if disc is not None else _disc())
    if size is not None:
        window.resize(*size)
    window.show()
    _process()
    window._home.play_requested.emit()  # the real user path: play the longest title
    _process()
    player.state["duration"] = DURATION
    player.duration_changed.emit(DURATION)
    player.set_position(POSITION)
    player.tracks_changed.emit(list(TRACKS))
    player.chapters_changed.emit(list(CHAPTERS))
    video = window._video
    if setup is not None:
        setup(window, player, video)
    _process()
    return window, list(video._all_overlays())


def _settings_state(size: tuple[int, int] | None, *, tab: int = 0) -> tuple[QWidget, list[QWidget]]:
    from PySide6.QtWidgets import QTabWidget

    from windowsbluray.ui.settings_dialog import SettingsDialog

    dialog = SettingsDialog(Settings())
    if size is not None:
        dialog.resize(*size)
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    if tabs is not None:
        tabs.setCurrentIndex(tab)
    _process()
    return dialog, []


# Playback-state setups: the difference between the video states.


def _paused(_window: MainWindow, player: FakePlayer, _video: VideoPage) -> None:
    player.set_paused(True)


def _buffering(_window: MainWindow, player: FakePlayer, _video: VideoPage) -> None:
    player.buffering_changed.emit(True)


def _error(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video.show_error(ERROR_MESSAGE)


def _notice(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video.feed_log("warn", "", BDJ_LOG_LINE)


def _stats(_window: MainWindow, player: FakePlayer, video: VideoPage) -> None:
    player.state["video"] = dict(VIDEO_INFO)
    player.state["tracks"] = list(TRACKS)  # the fake player syncs no signals itself
    player.state["playlist"] = 800
    video.playback_info_requested.emit()


def _audio_popup(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video._on_audio_requested()


def _subtitle_popup(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video._on_subtitles_requested()


def _chapter_popup(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video._on_chapters_requested()


def _more_popup(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video._on_more_requested()


def _menu_active(_window: MainWindow, _player: FakePlayer, video: VideoPage) -> None:
    video.set_menu_active(True)


def build() -> list[State]:
    """Every interface state, in a stable order."""
    return [
        # Home page (section 8.4).
        State("home-empty", partial(_home_state)),
        State("home-scanning", partial(_home_state, scanning=True)),
        State("home-disc", partial(_home_state, disc=_disc())),
        State("home-resume", partial(_home_state, disc=_disc(), resume=POSITION)),
        State(
            "home-preparing",
            partial(_home_state, disc=_disc(), prepared="opening"),
        ),
        State("home-ready", partial(_home_state, disc=_disc(), prepared="ready")),
        State("home-no-menu", partial(_home_state, disc=_disc(MenuKind.NONE))),
        State("home-bdj", partial(_home_state, disc=_disc(MenuKind.BDJ))),
        State("home-drives", partial(_home_state, disc=_disc(), drives=("E:", "F:"))),
        State("home-titles", partial(_home_state, disc=_disc(), titles_expanded=True)),
        State(
            "home-titles-short",
            partial(_home_state, disc=_disc(), titles_expanded=True, show_short=True),
        ),
        # Playback screen (sections 8.3 and 8.5).
        State("video-controls", partial(_video_state)),
        State("video-paused", partial(_video_state, setup=_paused)),
        State("video-buffering", partial(_video_state, setup=_buffering)),
        State("video-error", partial(_video_state, setup=_error)),
        State("video-notice", partial(_video_state, setup=_notice)),
        State("video-stats", partial(_video_state, setup=_stats)),
        State("video-audio-popup", partial(_video_state, setup=_audio_popup)),
        State("video-subtitle-popup", partial(_video_state, setup=_subtitle_popup)),
        State("video-chapter-popup", partial(_video_state, setup=_chapter_popup)),
        State("video-more-popup", partial(_video_state, setup=_more_popup)),
        State("video-menu-active", partial(_video_state, setup=_menu_active)),
        # Settings dialog (section 8.8).
        State("settings-playback", partial(_settings_state, tab=0)),
        State("settings-audio", partial(_settings_state, tab=1)),
        State("settings-disc", partial(_settings_state, tab=2)),
        State("settings-about", partial(_settings_state, tab=3)),
    ]


# --- rendering --------------------------------------------------------------


def capture(root: QWidget, overlays: list[QWidget]) -> QImage:
    """Grab the window and composite its visible overlay windows on top.

    The overlays are separate top-level windows, so they are not part of the
    window grab; each one is pasted at its global position relative to the
    root. The positions stay in logical pixels: the painter works in the
    image's logical pixels and scales by the device pixel ratio itself, so
    multiplying them by the scale again would push every overlay but the
    top bar outside the image at 125 percent (Phase 27).
    """
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPainter

    image = root.grab().toImage()
    origin = root.mapToGlobal(QPoint(0, 0))
    painter = QPainter(image)
    for overlay in overlays:
        if not overlay.isVisible():
            continue
        position = overlay.mapToGlobal(QPoint(0, 0)) - origin
        painter.drawImage(position, overlay.grab().toImage())
    painter.end()
    return image


def render_scale(scale: float, out_dir: Path) -> int:
    """Render every state at one scale factor into ``out_dir/<percent>``."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    previous = os.environ.get("QT_SCALE_FACTOR")
    os.environ["QT_SCALE_FACTOR"] = str(scale)
    try:
        from PySide6.QtWidgets import QApplication

        from windowsbluray.ui import theme

        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(theme.stylesheet())
        target = out_dir / str(int(round(scale * 100)))
        target.mkdir(parents=True, exist_ok=True)
        count = 0
        for state in build():
            root, overlays = state.build(None)
            _process()
            image = capture(root, overlays)
            dpr = root.devicePixelRatioF()
            if (image.width(), image.height()) != (
                round(root.width() * dpr),
                round(root.height() * dpr),
            ):
                raise RuntimeError(
                    f"{state.name}: grab is {image.width()}x{image.height()}, "
                    f"expected {round(root.width() * dpr)}x{round(root.height() * dpr)}"
                )
            image.save(str(target / f"{state.name}.png"))
            count += 1
            root.close()
            root.deleteLater()
        return count
    finally:
        if previous is None:
            os.environ.pop("QT_SCALE_FACTOR", None)
        else:
            os.environ["QT_SCALE_FACTOR"] = previous


def _parse_args(args: list[str]) -> tuple[float | None, Path] | None:
    """Split ``[--scale X] [--out DIR]``; ``None`` means bad arguments."""
    scale: float | None = None
    out_dir = SCREENSHOTS_DIR
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--scale" and index + 1 < len(args):
            try:
                scale = float(args[index + 1])
            except ValueError:
                return None
            index += 1
        elif arg.startswith("--scale="):
            try:
                scale = float(arg.split("=", 1)[1])
            except ValueError:
                return None
        elif arg == "--out" and index + 1 < len(args):
            out_dir = Path(args[index + 1])
            index += 1
        else:
            return None
        index += 1
    return scale, out_dir


def main(argv: list[str] | None = None) -> int:
    """Render every state. Without ``--scale``, one child per scale factor."""
    args = list(sys.argv[1:] if argv is None else argv)
    parsed = _parse_args(args)
    if parsed is None:
        print("usage: screenshots.py [--scale 1.25] [--out DIR]")
        return 2
    scale, out_dir = parsed
    if scale is None:
        # QT_SCALE_FACTOR must be set before the QApplication exists, so each
        # scale renders in a fresh child process.
        failed = False
        for factor in SCALES:
            percent = int(round(factor * 100))
            print(f"rendering at {percent} percent into {out_dir / str(percent)}")
            command = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--scale",
                str(factor),
                "--out",
                str(out_dir),
            ]
            if subprocess.run(command).returncode != 0:
                failed = True
        return 1 if failed else 0
    with tempfile.TemporaryDirectory(
        prefix="windowsbluray-screenshots-", ignore_cleanup_errors=True
    ) as data_dir:
        os.environ[paths.DATA_DIR_ENV] = data_dir  # never touch the real data folder
        count = render_scale(scale, out_dir)
    print(f"{count} screenshots written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
