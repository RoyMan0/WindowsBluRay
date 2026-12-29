"""Tests for the theme tokens and the single application stylesheet."""

from __future__ import annotations

from windowsbluray.ui import theme


def test_colour_tokens_match_the_plan() -> None:
    assert theme.COLORS == {
        "bg": "#101114",
        "surface": "#1A1C20",
        "surface_hover": "#24272C",
        "line": "#2E3238",
        "text": "#F2F3F5",
        "text_dim": "#A0A6AF",
        "accent": "#5B9DFF",
        "danger": "#FF6B6B",
    }


def test_title_bar_rgb_matches_the_bg_token() -> None:
    assert theme.BG_RGB == (0x10, 0x11, 0x14)
    assert theme.BG == "#101114"


def test_type_scale_and_layout() -> None:
    assert theme.DISC_NAME_SIZE == 28
    assert theme.SECTION_SIZE == 16
    assert theme.BODY_SIZE == 14
    assert theme.SECONDARY_SIZE == 12
    assert theme.SPACING == 8
    assert theme.RADIUS == 8
    assert theme.CONTROL_MIN_HEIGHT == 36
    assert "Segoe UI Variable" in theme.FONT_FAMILY
    assert "Segoe UI" in theme.FONT_FAMILY


def test_stylesheet_contains_every_colour() -> None:
    qss = theme.stylesheet()
    for token in theme.COLORS.values():
        assert token in qss


def test_stylesheet_has_a_focus_ring_and_a_control_minimum() -> None:
    qss = theme.stylesheet()
    assert ":focus" in qss
    assert theme.ACCENT in qss  # the focus ring uses the accent colour
    assert "min-height" in qss  # controls are at least 36 px tall


def test_stylesheet_uses_the_font_and_radius() -> None:
    qss = theme.stylesheet()
    assert "Segoe UI Variable" in qss
    assert f"border-radius: {theme.RADIUS}px" in qss


def test_stylesheet_gives_the_check_box_indicator_a_border() -> None:
    """FIXES E4: the check box indicator has a clear border and an accent
    checked state, and list items get 12 px of side padding (the 36 px
    row height is checked by the rendered geometry in test_home_page.py)."""
    qss = theme.stylesheet()
    assert "QCheckBox::indicator" in qss
    assert f"border: 1px solid {theme.LINE}" in qss
    assert "QCheckBox::indicator:checked {" in qss
    assert f"background: {theme.ACCENT}" in qss
    assert f"padding-left: {theme.SPACING + 4}px" in qss  # 12 px, list items


def test_stylesheet_styles_a_thin_arrow_less_scrollbar() -> None:
    """FIXES E7: the popup scrollbar is a thin bar without arrows."""
    qss = theme.stylesheet()
    assert "QScrollBar:vertical" in qss
    assert "QScrollBar::handle:vertical" in qss
    # The arrow buttons and the page areas are removed.
    assert "QScrollBar::add-line:vertical" in qss
    assert "QScrollBar::sub-line:vertical" in qss
    assert "QScrollBar::add-page:vertical" in qss
    assert "QScrollBar::sub-page:vertical" in qss
