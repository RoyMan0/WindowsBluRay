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

ICONS: dict[str, str] = {"disc": DISC, "settings": SETTINGS}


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
