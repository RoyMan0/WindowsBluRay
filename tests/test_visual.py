"""Phase 7 visual check (PLAN.md section 12).

This model cannot view images, so the plan's fallback branch applies: every
state from ``tools/screenshots.py`` is built at the 800 x 500 minimum window
size with the real theme stylesheet, and checked for (1) overlapping siblings,
(2) label text wider than its label, and (3) overlays falling outside the
window. Layouts use logical pixels, identical at 100 and 125 percent scaling,
so one geometry pass covers both. A final test renders the whole set through
the tool itself, and checks that the capture composites the overlay windows
over the video.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel, QLayout, QWidget
from pytestqt.qtbot import QtBot

from windowsbluray import paths
from windowsbluray.ui import theme

_REPO = Path(__file__).resolve().parents[1]
MIN_SIZE = (800, 500)  # the window minimum (section 8.2)


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "screenshots_tool", _REPO / "tools" / "screenshots.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclass machinery looks the module up
    spec.loader.exec_module(module)
    return module


screenshots = _load_tool()


@pytest.fixture(autouse=True)
def hermetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep settings, resume and status files inside the temp folder."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


@pytest.fixture
def themed(qapp: QApplication) -> Iterator[None]:
    """The real application stylesheet, restored afterwards."""
    qapp.setStyleSheet(theme.stylesheet())
    yield
    qapp.setStyleSheet("")


def _build_all(qtbot: QtBot) -> list[tuple[str, QWidget, list[QWidget]]]:
    """Build every state and show it at the minimum window size."""
    prepared: list[tuple[str, QWidget, list[QWidget]]] = []
    for state in screenshots.build():
        root, overlays = state.build(MIN_SIZE)
        qtbot.addWidget(root)
        QApplication.processEvents()
        prepared.append((state.name, root, overlays))
    return prepared


# --- geometry ---------------------------------------------------------------


def _layout_siblings(widget: QWidget) -> list[QWidget]:
    """The visible widgets managed by ``widget``'s layout, nested layouts included.

    Nested layouts are flattened, so the two rows of the bottom bar are
    siblings of each other too. Widgets with no size (hidden or not laid out
    yet) are left out.
    """
    layout = widget.layout()
    if layout is None:
        return []
    siblings: list[QWidget] = []

    def walk(nested: QLayout) -> None:
        for index in range(nested.count()):
            item = nested.itemAt(index)
            if item is None:
                continue
            if item.widget() is not None:
                siblings.append(item.widget())
            elif item.layout() is not None:
                walk(item.layout())

    walk(layout)
    return [
        sibling
        for sibling in siblings
        if sibling.isVisible() and sibling.width() > 0 and sibling.height() > 0
    ]


def _overlaps(left: QRect, right: QRect) -> bool:
    """True when two rectangles share a positive area (touching edges do not)."""
    width = min(left.right(), right.right()) - max(left.left(), right.left())
    height = min(left.bottom(), right.bottom()) - max(left.top(), right.top())
    return width > 0 and height > 0


def test_no_overlapping_siblings(qtbot: QtBot, themed: None) -> None:
    """No two visible siblings in one layout may share area (section 12)."""
    problems: list[str] = []
    for name, root, overlays in _build_all(qtbot):
        for top in (root, *overlays):
            for widget in (top, *top.findChildren(QWidget)):
                if not widget.isVisible():
                    continue
                siblings = _layout_siblings(widget)
                for index, left in enumerate(siblings):
                    for right in siblings[index + 1 :]:
                        if _overlaps(left.geometry(), right.geometry()):
                            problems.append(
                                f"{name}: {type(left).__name__} and "
                                f"{type(right).__name__} overlap in {type(widget).__name__}"
                            )
    assert not problems, "\n".join(problems)


def _too_wide(label: QLabel) -> bool:
    """True when the label's text cannot fit its width.

    A wrapping label only fails on a word longer than the label (Qt never
    breaks words); a plain label fails on its widest line. Multi-line text
    must be split, because ``horizontalAdvance`` does not handle newlines.
    """
    text = label.text()
    if not text.strip():
        return False
    width = label.width()
    if width <= 0:
        return False
    metrics = label.fontMetrics()
    lines = text.split("\n")
    if label.wordWrap():
        words = [word for line in lines for word in line.split()]
        return any(metrics.horizontalAdvance(word) > width for word in words)
    return any(metrics.horizontalAdvance(line) > width for line in lines)


def test_no_text_wider_than_its_label(qtbot: QtBot, themed: None) -> None:
    """At the minimum window size no label may clip its text (section 12)."""
    problems: list[str] = []
    for name, root, overlays in _build_all(qtbot):
        seen: set[int] = set()
        for top in (root, *overlays):
            for label in top.findChildren(QLabel):
                if label.isVisible() and id(label) not in seen and _too_wide(label):
                    seen.add(id(label))
                    problems.append(
                        f"{name}: {label.text()!r} is wider than its {label.width()}px label"
                    )
    assert not problems, "\n".join(problems)


def test_overlays_stay_inside_the_window(qtbot: QtBot, themed: None) -> None:
    """No overlay may hang outside the window, where it would be clipped."""
    problems: list[str] = []
    for name, root, overlays in _build_all(qtbot):
        origin = root.mapToGlobal(QPoint(0, 0))
        right = origin.x() + root.width()
        bottom = origin.y() + root.height()
        for overlay in overlays:
            if not overlay.isVisible():
                continue
            position = overlay.mapToGlobal(QPoint(0, 0))
            if (
                position.x() < origin.x()
                or position.y() < origin.y()
                or position.x() + overlay.width() > right
                or position.y() + overlay.height() > bottom
            ):
                problems.append(f"{name}: {type(overlay).__name__} is outside the window")
    assert not problems, "\n".join(problems)


def test_more_popup_fits_and_scrolls_at_the_minimum_size(qtbot: QtBot, themed: None) -> None:
    """UPDATE2 Finish: the "more" popup must fit at 800 x 500, scrolling if
    needed. UPDATE2 A6 added the brightness header and row, and the popup's
    own ten rows plus three headers need more height than the minimum window
    leaves above the anchor button, so the popup caps to that space and its
    scroll area takes over instead of clipping rows or hanging outside the
    window."""
    from windowsbluray.ui.video_page import VideoPage

    state = next(s for s in screenshots.build() if s.name == "video-more-popup")
    root, _overlays = state.build(MIN_SIZE)
    qtbot.addWidget(root)
    QApplication.processEvents()
    QApplication.processEvents()
    page = root.findChild(VideoPage)
    assert page is not None
    popup = page.more_popup
    assert popup.isVisible()
    origin = root.mapToGlobal(QPoint(0, 0))
    position = popup.mapToGlobal(QPoint(0, 0))
    # The whole popup stays inside the 800 x 500 window.
    assert position.x() >= origin.x()
    assert position.y() >= origin.y()
    assert position.x() + popup.width() <= origin.x() + root.width()
    assert position.y() + popup.height() <= origin.y() + root.height()
    # It caps to the space the video leaves, never past it.
    assert popup.height() <= page.surface.height() - 2 * theme.SPACING
    # Its content is taller than the popup, so the scroll area really
    # scrolls rather than clipping the last rows.
    assert popup.content_height() > popup.height()
    assert popup._scroll.verticalScrollBar().maximum() > 0


# --- the tool itself ---------------------------------------------------------


def test_long_popup_rows_wrap_instead_of_clipping(qtbot: QtBot, themed: None) -> None:
    """A long chapter title must wrap inside the fixed-width popup.

    A non-wrapping label's minimum width is its whole text, so a long row
    would push its label outside the 320px popup and clip the text.
    """
    from windowsbluray.ui.track_menu import ChapterPopup

    popup = ChapterPopup()
    qtbot.addWidget(popup)
    popup.set_chapters([7200.0], ["The long road home part two with a very long title"])
    popup.show()
    QApplication.processEvents()
    assert popup.width() == 320  # the popup keeps its fixed width
    for label in popup.findChildren(QLabel):
        if label.text() and label.isVisible():
            assert label.width() <= popup.width(), f"row label overflows: {label.text()!r}"
            assert not _too_wide(label), f"row text clipped: {label.text()!r}"


def test_the_tool_renders_every_state(qtbot: QtBot, tmp_path: Path, themed: None) -> None:
    count = screenshots.render_scale(1.0, tmp_path / "shots")
    assert count == len(screenshots.build())
    files = sorted((tmp_path / "shots" / "100").glob("*.png"))
    assert len(files) == count
    for path in files:
        image = QImage(str(path))
        assert not image.isNull()
        assert image.width() > 0 and image.height() > 0
        assert path.stat().st_size > 1000  # a blank grab would compress to almost nothing


def test_the_capture_composites_overlays(qtbot: QtBot, themed: None) -> None:
    """The bars are separate windows: the capture must composite them (8.3)."""
    state = next(s for s in screenshots.build() if s.name == "video-controls")
    root, overlays = state.build(None)
    qtbot.addWidget(root)
    image = screenshots.capture(root, overlays)
    # The middle of the window is the black video surface; the top bar is the
    # overlay's surface colour. Both come from different windows.
    assert image.pixelColor(image.width() // 2, image.height() // 2).name() == "#000000"
    assert image.pixelColor(image.width() // 2, 28).name().lower() == theme.SURFACE.lower()


def test_the_tool_composites_overlays_at_125_percent(tmp_path: Path) -> None:
    """Phase 27: the capture composites every overlay at 125 percent too.

    The painter works in the image's logical pixels and scales by the device
    pixel ratio itself; multiplying the overlay positions by the scale a
    second time pushed the bottom bar below the image, where it was clipped
    away. QT_SCALE_FACTOR must be set before the QApplication exists, so the
    tool renders in a child process.
    """
    repo = Path(__file__).resolve().parents[1]
    command = [
        sys.executable,
        str(repo / "tools" / "screenshots.py"),
        "--scale",
        "1.25",
        "--out",
        str(tmp_path / "shots"),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    image = QImage(str(tmp_path / "shots" / "125" / "video-controls.png"))
    assert not image.isNull()
    # The middle of the window is the black video surface...
    assert image.pixelColor(image.width() // 2, image.height() // 2).name() == "#000000"
    # ...and the bottom bar is composited over it: the bottom fifth of the
    # image holds plenty of the surface colour, not black.
    surface = theme.SURFACE.lower()
    rows = range(int(image.height() * 0.80), image.height())
    hits = sum(
        1
        for y in rows
        for x in range(0, image.width(), 4)
        if image.pixelColor(x, y).name().lower() == surface
    )
    sampled = len(rows) * (image.width() // 4 + 1)
    assert hits / sampled > 0.01, "the bottom bar is missing from the 125 percent capture"


@pytest.mark.parametrize("size", [13, 26])
def test_time_labels_and_stats_grow_with_a_wide_font(qtbot: QtBot, themed: None, size: int) -> None:
    """A wider font than Segoe UI must not clip the times or the info panel."""
    from windowsbluray.ui.controls import BottomBar
    from windowsbluray.ui.stats import StatsPanel

    style = f"QLabel {{ font-size: {size}px; }}"
    bar = BottomBar()
    panel = StatsPanel()
    for widget in (bar, panel):
        qtbot.addWidget(widget)
        widget.setStyleSheet(style)
    bar.resize(800, bar.height())
    bar.show()
    bar.set_position(3725.0)
    bar.set_duration(8040.0)
    panel.show()
    panel.set_text("Audio: Dolby TrueHD 7.1 with a long description\nPlaylist: 00800")
    QApplication.processEvents()
    for widget in (bar, panel):
        for label in widget.findChildren(QLabel):
            assert not _too_wide(label), label.text()
