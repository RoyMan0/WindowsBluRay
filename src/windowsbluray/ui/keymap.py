"""Key and disc-menu pointer mapping (PLAN.md section 8.6).

``resolve`` is a pure function: given a key, its modifiers, whether a disc menu
is active and whether the window is fullscreen, it returns the ``Action`` to
perform, or ``None`` when the key does nothing. Every overlay control uses
``NoFocus``, so keys always reach ``MainWindow.keyPressEvent`` and this table is
the single place that decides what a key means. ``menu_point`` maps a pointer
position onto the video picture so disc-menu clicks can be forwarded. Both are
free of widget state and can be tested directly.
"""

from __future__ import annotations

from enum import Enum, auto

from PySide6.QtCore import Qt


class Action(Enum):
    """Every distinct thing a key press or menu click can ask for."""

    PLAY_PAUSE = auto()
    BACK_10 = auto()
    FORWARD_10 = auto()
    PREV_CHAPTER = auto()
    NEXT_CHAPTER = auto()
    VOLUME_UP = auto()
    VOLUME_DOWN = auto()
    FULLSCREEN = auto()
    MUTE = auto()
    NEXT_AUDIO = auto()
    NEXT_SUBTITLE = auto()
    CYCLE_DEINTERLACE = auto()
    PLAYBACK_INFO = auto()
    OPEN_DISC_MENU = auto()
    GO_HOME = auto()
    EXIT_FULLSCREEN = auto()
    MENU_LEFT = auto()
    MENU_RIGHT = auto()
    MENU_UP = auto()
    MENU_DOWN = auto()
    MENU_SELECT = auto()
    MENU_PREV = auto()
    MENU_POPUP = auto()
    MENU_MENU = auto()
    # UPDATE2 D4: the four colour buttons of a remote, used by Java menus.
    MENU_RED = auto()
    MENU_GREEN = auto()
    MENU_YELLOW = auto()
    MENU_BLUE = auto()


_CONTROL = Qt.KeyboardModifier.ControlModifier


def _has_control(modifiers: Qt.KeyboardModifiers) -> bool:
    """True when the Control modifier is held."""
    return bool(modifiers & _CONTROL)


def resolve(
    key: Qt.Key,
    modifiers: Qt.KeyboardModifiers,
    menu_active: bool,
    fullscreen: bool,
) -> Action | None:
    """Map a key event to the ``Action`` it should trigger.

    ``menu_active`` selects the disc-menu rows of the table in section 8.6;
    ``fullscreen`` matters for Escape: with a menu active it leaves full
    screen first (UPDATE3 C1), otherwise Escape leaves full screen and does
    nothing when the window is not full screen. Control changes only the
    meaning of M (Ctrl+M opens the disc menu). An unbound key gives
    ``None``.
    """
    control = _has_control(modifiers)
    if key == Qt.Key.Key_Space:
        return Action.PLAY_PAUSE
    if key == Qt.Key.Key_PageUp:
        return Action.PREV_CHAPTER
    if key == Qt.Key.Key_PageDown:
        return Action.NEXT_CHAPTER
    if key in (Qt.Key.Key_F, Qt.Key.Key_F11):
        return Action.FULLSCREEN
    if key == Qt.Key.Key_A:
        return Action.NEXT_AUDIO
    if key == Qt.Key.Key_S:
        return Action.NEXT_SUBTITLE
    if key == Qt.Key.Key_D:
        return Action.CYCLE_DEINTERLACE
    if key == Qt.Key.Key_I:
        return Action.PLAYBACK_INFO
    if key == Qt.Key.Key_P:
        return Action.MENU_POPUP
    if key == Qt.Key.Key_M:
        if control:
            return Action.MENU_MENU if menu_active else Action.OPEN_DISC_MENU
        return Action.MUTE
    if menu_active:
        if key == Qt.Key.Key_Left:
            return Action.MENU_LEFT
        if key == Qt.Key.Key_Right:
            return Action.MENU_RIGHT
        if key == Qt.Key.Key_Up:
            return Action.MENU_UP
        if key == Qt.Key.Key_Down:
            return Action.MENU_DOWN
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return Action.MENU_SELECT
        if key == Qt.Key.Key_Escape and fullscreen:
            # UPDATE3 C1: in full screen, Esc leaves full screen first;
            # many menus ignore discnav prev, so the user could not get
            # out of full screen with it.
            return Action.EXIT_FULLSCREEN
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace):
            return Action.MENU_PREV
        # UPDATE2 D4: F1 to F4 press the remote's colour buttons; the names
        # were checked in the manual of the pinned mpv.
        if key == Qt.Key.Key_F1:
            return Action.MENU_RED
        if key == Qt.Key.Key_F2:
            return Action.MENU_GREEN
        if key == Qt.Key.Key_F3:
            return Action.MENU_YELLOW
        if key == Qt.Key.Key_F4:
            return Action.MENU_BLUE
        return None
    if key == Qt.Key.Key_Left:
        return Action.BACK_10
    if key == Qt.Key.Key_Right:
        return Action.FORWARD_10
    if key == Qt.Key.Key_Up:
        return Action.VOLUME_UP
    if key == Qt.Key.Key_Down:
        return Action.VOLUME_DOWN
    if key == Qt.Key.Key_Escape:
        return Action.EXIT_FULLSCREEN if fullscreen else None
    if key == Qt.Key.Key_Backspace:
        return Action.GO_HOME
    return None


def menu_point(
    pos: tuple[float, float],
    dpr: float,
    video_rect: tuple[int, int, int, int],
) -> tuple[float, float] | None:
    """Map a click on the video widget to normalised menu coordinates.

    Returns ``(x, y)`` with each value in ``0.0`` to ``1.0`` measured across the
    picture, or ``None`` when the click lands outside it (on a letterbox or
    pillarbox bar). ``pos`` is the pointer in widget pixels, ``dpr`` the device
    pixel ratio and ``video_rect`` the picture rectangle in physical pixels as
    mpv reports it (``x, y, width, height``).
    """
    x, y = pos
    left, top, width, height = video_rect
    if width <= 0 or height <= 0:
        return None
    px, py = x * dpr, y * dpr
    if px < left or px >= left + width or py < top or py >= top + height:
        return None
    return ((px - left) / width, (py - top) / height)
