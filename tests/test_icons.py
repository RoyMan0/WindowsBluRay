"""Tests for the SVG icons and their QtSvg rendering."""

from __future__ import annotations

import pytest
from pytestqt.qtbot import QtBot

from windowsbluray.ui import icons


def test_known_icons() -> None:
    # The home screen icons plus the playback controls added in Phase 5.
    assert set(icons.ICONS) == {
        "disc",
        "settings",
        "back",
        "prev",
        "rewind10",
        "play",
        "pause",
        "forward10",
        "next",
        "volume",
        "volume-off",
        "audio",
        "subtitles",
        "chapters",
        "more",
        "fullscreen",
        "check",
    }


def test_icons_are_single_colour_svgs() -> None:
    for template in icons.ICONS.values():
        assert template.startswith("<svg")
        assert 'viewBox="0 0 24 24"' in template
        assert "currentColor" in template
        assert "#" not in template  # no other colours: one tinting token only


def test_svg_tints_the_icon() -> None:
    tinted = icons.svg("disc", "#5B9DFF")
    assert "#5B9DFF" in tinted
    assert "currentColor" not in tinted


def test_svg_unknown_name_raises() -> None:
    with pytest.raises(KeyError):
        icons.svg("nope")


def test_pixmap_renders_at_the_right_size_and_ratio(qtbot: QtBot) -> None:
    pm = icons.pixmap("disc", 48, "#F2F3F5", dpr=2.0)
    assert not pm.isNull()
    assert pm.width() == 96  # 48 logical pixels at a 2.0 device pixel ratio
    assert pm.height() == 96
    assert pm.devicePixelRatio() == 2.0


def test_pixmap_bad_inputs_give_null(qtbot: QtBot) -> None:
    assert icons.pixmap("nope", 48, "#FFFFFF").isNull()
    assert icons.pixmap("disc", 0, "#FFFFFF").isNull()


def test_icon_returns_a_qicon(qtbot: QtBot) -> None:
    from PySide6.QtGui import QIcon

    ic = icons.icon("settings", 24, "#F2F3F5")
    assert isinstance(ic, QIcon)
    assert not ic.isNull()
