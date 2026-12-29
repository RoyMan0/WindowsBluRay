"""Tests for the check box with the always-visible indicator (FIXES E4).

Under the application stylesheet the native indicator of a ``QCheckBox``
is all but invisible. ``VisibleCheckBox`` draws its own: the stylesheet
(theme.py) gives it a bordered box that fills with the accent colour when
checked, and the widget paints the check mark over that box. These tests
check the rendered pixels — the box is there in both states, the check
mark only when checked, and always inside the box at the left edge.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from windowsbluray.ui import theme
from windowsbluray.ui.check_box import VisibleCheckBox


@pytest.fixture
def themed(qapp: QApplication) -> Iterator[None]:
    """The real application stylesheet, restored afterwards."""
    qapp.setStyleSheet(theme.stylesheet())
    yield
    qapp.setStyleSheet("")


def make_box(qtbot: QtBot, checked: bool) -> VisibleCheckBox:
    box = VisibleCheckBox("Show short titles")
    qtbot.addWidget(box)
    box.setChecked(checked)
    box.resize(200, 24)
    box.show()
    QApplication.processEvents()
    return box


def indicator_box(grab: QImage) -> tuple[int, int, int, int]:
    """The bounding box of the drawn indicator: the leftmost column group
    of non-background pixels, which is the check box's indicator box."""
    xs: list[int] = []
    for x in range(grab.width()):
        for y in range(grab.height()):
            rgb = grab.pixelColor(x, y).getRgb()[:3]
            if not all(
                abs(channel - base) <= 5 for channel, base in zip(rgb, theme.BG_RGB, strict=True)
            ):
                xs.append(x)
                break
    assert xs, "no indicator drawn at all"
    left = min(xs)
    # The indicator is the left-most drawn group; the text starts well
    # further right (indicator + spacing), so scan only near the left edge.
    ys: list[int] = []
    for y in range(grab.height()):
        for x in range(left, min(left + theme.CHECK_INDICATOR + 2, grab.width())):
            rgb = grab.pixelColor(x, y).getRgb()[:3]
            if not all(
                abs(channel - base) <= 5 for channel, base in zip(rgb, theme.BG_RGB, strict=True)
            ):
                ys.append(y)
                break
    return left, min(ys), max(ys), left + theme.CHECK_INDICATOR


def count_in(
    grab: QImage, x0: int, y0: int, x1: int, y1: int, match: Callable[[tuple[int, int, int]], bool]
) -> int:
    """How many pixels in the rectangle match ``match(rgb) -> bool``."""
    total = 0
    for x in range(x0, x1):
        for y in range(y0, y1):
            if match(grab.pixelColor(x, y).getRgb()[:3]):
                total += 1
    return total


def is_bg(rgb: tuple[int, int, int]) -> bool:
    return all(abs(channel - base) <= 5 for channel, base in zip(rgb, theme.BG_RGB, strict=True))


def is_accent(rgb: tuple[int, int, int]) -> bool:
    accent = (0x5B, 0x9D, 0xFF)
    return all(abs(channel - base) <= 25 for channel, base in zip(rgb, accent, strict=True))


def test_the_box_is_drawn_in_both_states(qtbot: QtBot, themed: None) -> None:
    """E4: the indicator used to be all but invisible. In both states a
    clearly visible box sits at the left edge, vertically centred."""
    for checked in (False, True):
        box = make_box(qtbot, checked)
        grab = box.grab().toImage()
        left, top, bottom, right = indicator_box(grab)
        assert left <= 1  # at the left edge
        assert right - left >= theme.CHECK_INDICATOR - 2  # the full box width
        centre = (top + bottom) / 2
        assert abs(centre - box.height() / 2) <= 2  # vertically centred
        # The box area is filled (not background): the border and fill show.
        filled = count_in(
            grab, left + 2, top + 2, right - 2, bottom - 2, lambda rgb: not is_bg(rgb)
        )
        assert filled > 0


def test_unchecked_box_has_no_check_mark(qtbot: QtBot, themed: None) -> None:
    """E4: unchecked, the box carries no check mark — only the border."""
    box = make_box(qtbot, checked=False)
    grab = box.grab().toImage()
    left, top, bottom, right = indicator_box(grab)
    # Inside the box (clear of the rounded corners): only the surface fill,
    # never a background-coloured stroke.
    strokes = count_in(grab, left + 3, top + 3, right - 3, bottom - 3, is_bg)
    assert strokes == 0
    # And the fill is the surface colour, not the accent.
    accents = count_in(grab, left + 3, top + 3, right - 3, bottom - 3, is_accent)
    assert accents == 0


def test_checked_box_draws_the_check_mark_inside_the_box(qtbot: QtBot, themed: None) -> None:
    """E4: checked, the box fills with the accent colour and carries a
    background-coloured check mark drawn inside it."""
    box = make_box(qtbot, checked=True)
    grab = box.grab().toImage()
    left, top, bottom, right = indicator_box(grab)
    x0, y0, x1, y1 = left + 3, top + 3, right - 3, bottom - 3
    strokes: list[tuple[int, int]] = [
        (x, y)
        for x in range(x0, x1)
        for y in range(y0, y1)
        if is_bg(grab.pixelColor(x, y).getRgb()[:3])
    ]
    accents = count_in(grab, x0, y0, x1, y1, is_accent)
    assert strokes, "no check mark drawn"
    assert accents > 0, "the box is not filled with the accent colour"
    # The mark spans a real check shape, not a stray dot: wide and tall
    # enough to read as a tick inside the box.
    xs = [x for x, _ in strokes]
    ys = [y for _, y in strokes]
    assert max(xs) - min(xs) >= 6
    assert max(ys) - min(ys) >= 4
