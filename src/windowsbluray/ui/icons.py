"""Small single-colour SVG icons stored as strings (PLAN.md section 8.1).

Each icon is drawn on a 24x24 grid in one colour via ``currentColor``, so the
same paths tint to any theme colour. ``svg`` substitutes the colour; ``pixmap``
renders one with QtSvg at the requested device pixel ratio so it stays crisp on
high-DPI screens. Only the icons the interface actually shows live here.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_VIEWBOX = 'viewBox="0 0 24 24"'

# A Blu-ray disc: an outer ring, a hub and a centre hole.
DISC = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="1.6"/>'
    '<circle cx="12" cy="12" r="4.5" fill="none" stroke="currentColor" stroke-width="1.6"/>'
    '<circle cx="12" cy="12" r="1.6" fill="currentColor"/>'
    "</svg>"
)

# A settings gear: eight teeth around a ring with a hollow centre.
SETTINGS = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<g stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none">'
    '<line x1="12" y1="2.6" x2="12" y2="5.4"/>'
    '<line x1="12" y1="18.6" x2="12" y2="21.4"/>'
    '<line x1="2.6" y1="12" x2="5.4" y2="12"/>'
    '<line x1="18.6" y1="12" x2="21.4" y2="12"/>'
    '<line x1="5.6" y1="5.6" x2="7.6" y2="7.6"/>'
    '<line x1="16.4" y1="16.4" x2="18.4" y2="18.4"/>'
    '<line x1="5.6" y1="18.4" x2="7.6" y2="16.4"/>'
    '<line x1="16.4" y1="7.6" x2="18.4" y2="5.6"/>'
    '<circle cx="12" cy="12" r="6.4"/>'
    '<circle cx="12" cy="12" r="2.6"/>'
    "</g>"
    "</svg>"
)

# --- playback controls (added in Phase 5) ----------------------------------

# A left chevron: the top bar "Back" button.
BACK = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M14.5 5.5 L8 12 L14.5 18.5" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg>"
)

# A bar with a left triangle: previous chapter.
PREV = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M7 5.5 V18.5" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round"/>'
    '<path d="M18 5.5 L9.5 12 L18 18.5 Z" fill="currentColor"/>'
    "</svg>"
)

# A counter-clockwise circle with "10": back 10 seconds.
REWIND_10 = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M12 4.5 a7.5 7.5 0 1 0 7.5 7.5" fill="none" stroke="currentColor" '
    'stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="M12.8 1.6 L12.8 7.4 L8.2 4.5 Z" fill="currentColor"/>'
    '<text x="12" y="15.8" text-anchor="middle" font-size="8.5" '
    'font-family="sans-serif" fill="currentColor" stroke="none">10</text>'
    "</svg>"
)

# A filled triangle: play.
PLAY = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M8 5.2 L18.6 12 L8 18.8 Z" fill="currentColor"/>'
    "</svg>"
)

# Two filled bars: pause.
PAUSE = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<rect x="7" y="5.5" width="3.4" height="13" rx="1.2" fill="currentColor"/>'
    '<rect x="13.6" y="5.5" width="3.4" height="13" rx="1.2" fill="currentColor"/>'
    "</svg>"
)

# A clockwise circle with "10": forward 10 seconds.
FORWARD_10 = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M12 4.5 a7.5 7.5 0 1 1 -7.5 7.5" fill="none" stroke="currentColor" '
    'stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="M11.2 1.6 L11.2 7.4 L15.8 4.5 Z" fill="currentColor"/>'
    '<text x="12" y="15.8" text-anchor="middle" font-size="8.5" '
    'font-family="sans-serif" fill="currentColor" stroke="none">10</text>'
    "</svg>"
)

# A right triangle with a bar: next chapter.
NEXT = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M17 5.5 V18.5" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round"/>'
    '<path d="M6 5.5 L14.5 12 L6 18.5 Z" fill="currentColor"/>'
    "</svg>"
)

# A speaker with one wave: volume.
VOLUME = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M4 9.5 H7.5 L12 5.5 V18.5 L7.5 14.5 H4 Z" fill="currentColor"/>'
    '<path d="M15 9 Q17.5 12 15 15" fill="none" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round"/>'
    '<path d="M17.5 6.5 Q21.5 12 17.5 17.5" fill="none" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round"/>'
    "</svg>"
)

# A speaker with a cross: volume muted.
VOLUME_OFF = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M4 9.5 H7.5 L12 5.5 V18.5 L7.5 14.5 H4 Z" fill="currentColor"/>'
    '<path d="M15.5 9.5 L20.5 14.5 M20.5 9.5 L15.5 14.5" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
    "</svg>"
)

# An eighth note: the audio popup button.
AUDIO = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<circle cx="9" cy="17.2" r="2.8" fill="currentColor"/>'
    '<path d="M11.8 17.2 V5.8" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round"/>'
    '<path d="M11.8 5.8 Q16.8 6.8 16.2 11" fill="none" stroke="currentColor" '
    'stroke-width="1.8" stroke-linecap="round"/>'
    "</svg>"
)

# A caption box with two lines: the subtitle popup button.
SUBTITLES = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<rect x="3" y="5.5" width="18" height="13" rx="2.5" fill="none" '
    'stroke="currentColor" stroke-width="1.6"/>'
    '<path d="M6.8 10.5 H17.2 M6.8 14.5 H12.8" fill="none" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round"/>'
    "</svg>"
)

# A bullet list: the chapter popup button.
CHAPTERS = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<g fill="currentColor">'
    '<circle cx="5.6" cy="7" r="1.3"/><circle cx="5.6" cy="12" r="1.3"/>'
    '<circle cx="5.6" cy="17" r="1.3"/>'
    "</g>"
    '<path d="M9.5 7 H19.5 M9.5 12 H19.5 M9.5 17 H19.5" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
    "</svg>"
)

# Three vertical dots: the "more" popup button.
MORE = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<g fill="currentColor">'
    '<circle cx="12" cy="5.4" r="1.7"/><circle cx="12" cy="12" r="1.7"/>'
    '<circle cx="12" cy="18.6" r="1.7"/>'
    "</g>"
    "</svg>"
)

# Four corner brackets: fullscreen.
FULLSCREEN = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M4 9 V4 H9 M15 4 H20 V9 M20 15 V20 H15 M9 20 H4 V15" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round"/>'
    "</svg>"
)

# A tick: the check mark on the current track.
CHECK = (
    f'<svg xmlns="http://www.w3.org/2000/svg" {_VIEWBOX}>'
    '<path d="M5 12.5 L9.8 17.3 L19 7.5" fill="none" stroke="currentColor" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg>"
)

ICONS: dict[str, str] = {
    "disc": DISC,
    "settings": SETTINGS,
    "back": BACK,
    "prev": PREV,
    "rewind10": REWIND_10,
    "play": PLAY,
    "pause": PAUSE,
    "forward10": FORWARD_10,
    "next": NEXT,
    "volume": VOLUME,
    "volume-off": VOLUME_OFF,
    "audio": AUDIO,
    "subtitles": SUBTITLES,
    "chapters": CHAPTERS,
    "more": MORE,
    "fullscreen": FULLSCREEN,
    "check": CHECK,
}


def svg(name: str, color: str = "#000000") -> str:
    """The icon ``name`` as an SVG string tinted to ``color``."""
    template = ICONS[name]
    return template.replace("currentColor", color)


def pixmap(name: str, size: int, color: str, dpr: float = 1.0) -> QPixmap:
    """Render ``name`` at ``size`` logical pixels and ``dpr`` device pixels.

    The pixmap carries ``dpr`` as its device pixel ratio, so Qt draws it at
    ``size`` logical pixels while the backing store holds ``size * dpr`` real
    pixels. An unknown name or a zero size gives a null pixmap, never a crash.
    """
    if name not in ICONS or size <= 0:
        return QPixmap()
    data = svg(name, color).encode("utf-8")
    renderer = QSvgRenderer(data)
    if not renderer.isValid():
        return QPixmap()
    device_size = max(1, int(round(size * dpr)))
    image = QPixmap(device_size, device_size)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def icon(name: str, size: int, color: str, dpr: float = 1.0) -> QIcon:
    """The icon ``name`` as a ``QIcon``."""
    return QIcon(pixmap(name, size, color, dpr))
