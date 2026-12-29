"""Tests for the key map and disc-menu pointer mapping (PLAN.md section 8.6).

Every row of the section 8.6 table is checked in both the playback and the
disc-menu mode, and ``menu_point`` is checked for letterbox, pillarbox, 125
percent scaling and clicks outside the picture.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from windowsbluray.ui.keymap import Action, menu_point, resolve

NO_MOD = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier

# (key, menu_active, expected) for every row that does not depend on modifiers.
_TABLE = [
    (Qt.Key.Key_Space, False, Action.PLAY_PAUSE),
    (Qt.Key.Key_Space, True, Action.PLAY_PAUSE),
    (Qt.Key.Key_Left, False, Action.BACK_10),
    (Qt.Key.Key_Right, False, Action.FORWARD_10),
    (Qt.Key.Key_Up, False, Action.VOLUME_UP),
    (Qt.Key.Key_Down, False, Action.VOLUME_DOWN),
    (Qt.Key.Key_Left, True, Action.MENU_LEFT),
    (Qt.Key.Key_Right, True, Action.MENU_RIGHT),
    (Qt.Key.Key_Up, True, Action.MENU_UP),
    (Qt.Key.Key_Down, True, Action.MENU_DOWN),
    (Qt.Key.Key_Return, False, None),
    (Qt.Key.Key_Enter, False, None),
    (Qt.Key.Key_Return, True, Action.MENU_SELECT),
    (Qt.Key.Key_Enter, True, Action.MENU_SELECT),
    (Qt.Key.Key_Escape, False, None),  # not fullscreen: Escape does nothing
    (Qt.Key.Key_Backspace, False, Action.GO_HOME),
    (Qt.Key.Key_Escape, True, Action.MENU_PREV),
    (Qt.Key.Key_Backspace, True, Action.MENU_PREV),
    (Qt.Key.Key_PageUp, False, Action.PREV_CHAPTER),
    (Qt.Key.Key_PageDown, False, Action.NEXT_CHAPTER),
    (Qt.Key.Key_PageUp, True, Action.PREV_CHAPTER),
    (Qt.Key.Key_PageDown, True, Action.NEXT_CHAPTER),
    (Qt.Key.Key_F, False, Action.FULLSCREEN),
    (Qt.Key.Key_F11, False, Action.FULLSCREEN),
    (Qt.Key.Key_F, True, Action.FULLSCREEN),
    (Qt.Key.Key_F11, True, Action.FULLSCREEN),
    (Qt.Key.Key_M, False, Action.MUTE),
    (Qt.Key.Key_M, True, Action.MUTE),
    (Qt.Key.Key_A, False, Action.NEXT_AUDIO),
    (Qt.Key.Key_S, False, Action.NEXT_SUBTITLE),
    (Qt.Key.Key_D, False, Action.CYCLE_DEINTERLACE),
    (Qt.Key.Key_I, False, Action.PLAYBACK_INFO),
    (Qt.Key.Key_A, True, Action.NEXT_AUDIO),
    (Qt.Key.Key_S, True, Action.NEXT_SUBTITLE),
    (Qt.Key.Key_D, True, Action.CYCLE_DEINTERLACE),
    (Qt.Key.Key_I, True, Action.PLAYBACK_INFO),
    (Qt.Key.Key_P, False, Action.MENU_POPUP),
    (Qt.Key.Key_P, True, Action.MENU_POPUP),
    # UPDATE2 D4: the four colour buttons exist only while a menu is active.
    (Qt.Key.Key_F1, False, None),
    (Qt.Key.Key_F2, False, None),
    (Qt.Key.Key_F3, False, None),
    (Qt.Key.Key_F4, False, None),
    (Qt.Key.Key_F1, True, Action.MENU_RED),
    (Qt.Key.Key_F2, True, Action.MENU_GREEN),
    (Qt.Key.Key_F3, True, Action.MENU_YELLOW),
    (Qt.Key.Key_F4, True, Action.MENU_BLUE),
    (Qt.Key.Key_Q, False, None),
    (Qt.Key.Key_Q, True, None),
]


@pytest.mark.parametrize(("key", "menu", "expected"), _TABLE)
def test_resolve_table(key: Qt.Key, menu: bool, expected: Action | None) -> None:
    assert resolve(key, NO_MOD, menu, False) == expected


def test_escape_leaves_fullscreen() -> None:
    assert resolve(Qt.Key.Key_Escape, NO_MOD, False, True) == Action.EXIT_FULLSCREEN


def test_escape_in_a_menu_leaves_fullscreen_first() -> None:
    """UPDATE3 C1: with a menu active, Esc in full screen leaves full
    screen; otherwise it stays the menu ``prev``. Backspace does not
    change: it is always the menu ``prev`` while a menu is active."""
    assert resolve(Qt.Key.Key_Escape, NO_MOD, True, True) == Action.EXIT_FULLSCREEN
    assert resolve(Qt.Key.Key_Escape, NO_MOD, True, False) == Action.MENU_PREV
    assert resolve(Qt.Key.Key_Backspace, NO_MOD, True, True) == Action.MENU_PREV


def test_control_m_opens_the_disc_menu() -> None:
    assert resolve(Qt.Key.Key_M, CTRL, False, False) == Action.OPEN_DISC_MENU
    assert resolve(Qt.Key.Key_M, CTRL, True, False) == Action.MENU_MENU


def test_control_detected_among_other_modifiers() -> None:
    modifiers = CTRL | Qt.KeyboardModifier.ShiftModifier
    assert resolve(Qt.Key.Key_M, modifiers, False, False) == Action.OPEN_DISC_MENU
    assert resolve(Qt.Key.Key_M, modifiers, True, False) == Action.MENU_MENU


def test_plain_m_is_mute_even_with_shift() -> None:
    assert resolve(Qt.Key.Key_M, Qt.KeyboardModifier.ShiftModifier, False, False) == Action.MUTE


# --- menu_point ------------------------------------------------------------


def test_menu_point_centre() -> None:
    assert menu_point((960, 540), 1.0, (0, 0, 1920, 1080)) == pytest.approx((0.5, 0.5))


def test_menu_point_top_left_and_bottom_right() -> None:
    rect = (0, 0, 100, 100)
    assert menu_point((0, 0), 1.0, rect) == pytest.approx((0.0, 0.0))
    assert menu_point((99, 99), 1.0, rect) == pytest.approx((0.99, 0.99))


def test_menu_point_letterbox_bars_are_outside() -> None:
    # A 1920x1080 window with a 1920x804 picture leaves 138 px bars top and bottom.
    rect = (0, 138, 1920, 804)
    assert menu_point((960, 540), 1.0, rect) == pytest.approx((0.5, 0.5))
    assert menu_point((960, 100), 1.0, rect) is None  # inside the top bar
    assert menu_point((960, 1000), 1.0, rect) is None  # inside the bottom bar


def test_menu_point_pillarbox_bars_are_outside() -> None:
    # A 1920x1080 window with a 1440x1080 picture leaves 240 px bars left and right.
    rect = (240, 0, 1440, 1080)
    assert menu_point((960, 540), 1.0, rect) == pytest.approx((0.5, 0.5))
    assert menu_point((100, 540), 1.0, rect) is None  # inside the left bar
    assert menu_point((1800, 540), 1.0, rect) is None  # inside the right bar


def test_menu_point_scales_for_125_percent() -> None:
    # dpr 1.25: a logical click is scaled to physical pixels before comparing.
    rect = (0, 0, 1000, 750)  # the physical picture
    # logical (400, 300) becomes physical (500, 375), the centre of the picture.
    assert menu_point((400, 300), 1.25, rect) == pytest.approx((0.5, 0.5))


def test_menu_point_outside_the_picture_is_none() -> None:
    rect = (0, 0, 1920, 1080)
    assert menu_point((2000, 540), 1.0, rect) is None
    assert menu_point((-5, 540), 1.0, rect) is None
    assert menu_point((960, 1200), 1.0, rect) is None


def test_menu_point_degenerate_rect_is_none() -> None:
    assert menu_point((10, 10), 1.0, (0, 0, 0, 0)) is None
    assert menu_point((10, 10), 1.0, (0, 0, -5, 100)) is None
