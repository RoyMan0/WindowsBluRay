"""The single source of colour, type and spacing (PLAN.md section 8.1).

Everything the interface draws comes from here: one application stylesheet and
no scattered inline styles. Colours are plain hex strings and the RGB tuple for
the title bar, so this module is pure and testable without a running Qt
application. The calm, empty-space look is deliberate: no gradients, glow,
emoji or decorative text.
"""

from __future__ import annotations

# Colour tokens (section 8.1).
BG = "#101114"
SURFACE = "#1A1C20"
SURFACE_HOVER = "#24272C"
LINE = "#2E3238"
TEXT = "#F2F3F5"
TEXT_DIM = "#A0A6AF"
ACCENT = "#5B9DFF"
DANGER = "#FF6B6B"

COLORS: dict[str, str] = {
    "bg": BG,
    "surface": SURFACE,
    "surface_hover": SURFACE_HOVER,
    "line": LINE,
    "text": TEXT,
    "text_dim": TEXT_DIM,
    "accent": ACCENT,
    "danger": DANGER,
}

# The window and title bar background as an RGB tuple for winapi.style_title_bar.
BG_RGB = (0x10, 0x11, 0x14)

# Type scale. The family falls back to the system font when Segoe UI is absent.
FONT_FAMILY = '"Segoe UI Variable", "Segoe UI"'
DISC_NAME_SIZE = 28
SECTION_SIZE = 16
BODY_SIZE = 14
SECONDARY_SIZE = 12

# Layout. Spacing is a multiple of eight; the corner radius is eight.
SPACING = 8
RADIUS = 8
CONTROL_MIN_HEIGHT = 36
# The drawn size of a check box's indicator (FIXES E4). The stylesheet
# gives it a 1 px border on each side, so its content is two pixels
# smaller; the check box widget paints its check mark at this total size.
CHECK_INDICATOR = 18


def stylesheet() -> str:
    """The one application stylesheet (Qt Style Sheet).

    Colours, the font, the eight-pixel spacing, the eight-pixel radius and the
    thirty-six-pixel control minimum all come from the tokens above, so the
    theme changes in exactly one place.
    """
    return f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: {FONT_FAMILY};
    font-size: {BODY_SIZE}px;
}}
QLabel {{
    background: transparent;
    color: {TEXT};
}}
QLabel[role="discName"] {{
    font-size: {DISC_NAME_SIZE}px;
    font-weight: 600;
}}
QLabel[role="section"] {{
    font-size: {SECTION_SIZE}px;
    font-weight: 600;
}}
QLabel[role="secondary"], QLabel[role="facts"] {{
    color: {TEXT_DIM};
    font-size: {SECONDARY_SIZE}px;
}}
QLabel[role="error"] {{
    color: {DANGER};
    font-size: {BODY_SIZE}px;
}}
QPushButton {{
    background-color: {SURFACE};
    color: {TEXT};
    border: 1px solid {LINE};
    border-radius: {RADIUS}px;
    padding: {SPACING}px {SPACING * 2}px;
    min-height: {CONTROL_MIN_HEIGHT - SPACING * 2}px;
}}
QPushButton:hover {{
    background-color: {SURFACE_HOVER};
}}
QPushButton:focus {{
    border: 2px solid {ACCENT};
}}
QPushButton:disabled {{
    color: {TEXT_DIM};
    border: 1px solid {LINE};
}}
QPushButton[role="primary"] {{
    background-color: {ACCENT};
    color: {BG};
    border: none;
    font-weight: 600;
}}
QPushButton[role="primary"]:hover {{
    background-color: {ACCENT};
}}
QPushButton[role="primary"]:disabled {{
    background-color: {SURFACE};
    color: {TEXT_DIM};
}}
QToolButton {{
    background: transparent;
    border: none;
    border-radius: {RADIUS}px;
    padding: {SPACING}px;
    min-width: {CONTROL_MIN_HEIGHT - SPACING * 2}px;
    min-height: {CONTROL_MIN_HEIGHT - SPACING * 2}px;
}}
QToolButton:hover {{
    background-color: {SURFACE_HOVER};
}}
QToolButton:focus {{
    border: 2px solid {ACCENT};
}}
QCheckBox {{
    color: {TEXT_DIM};
    spacing: {SPACING}px;
}}
QCheckBox:focus {{
    color: {TEXT};
}}
QCheckBox::indicator {{
    width: {CHECK_INDICATOR - 2}px;
    height: {CHECK_INDICATOR - 2}px;
    border: 1px solid {LINE};
    border-radius: {RADIUS / 2}px;
    background: {SURFACE};
}}
QCheckBox::indicator:hover {{
    border: 1px solid {TEXT_DIM};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}
QListWidget, QComboBox {{
    background-color: {SURFACE};
    color: {TEXT};
    border: 1px solid {LINE};
    border-radius: {RADIUS}px;
    padding: {SPACING / 2}px;
    outline: none;
}}
QListWidget:focus, QComboBox:focus {{
    border: 2px solid {ACCENT};
}}
QListWidget::item {{
    padding-left: {SPACING + 4}px;
    padding-right: {SPACING + 4}px;
    min-height: {CONTROL_MIN_HEIGHT}px;
}}
QListWidget::item:hover, QComboBox:hover {{
    background-color: {SURFACE_HOVER};
}}
QListWidget::item:selected, QComboBox QAbstractItemView::item:selected {{
    background-color: {ACCENT};
    color: {BG};
}}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    border: 1px solid {LINE};
    selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QMessageBox {{
    background-color: {SURFACE};
}}
QWidget[role="overlay"] {{
    background-color: {SURFACE};
    border-radius: {RADIUS}px;
}}
QWidget[role="panel"] {{
    background-color: {SURFACE};
    border: 1px solid {LINE};
    border-radius: {RADIUS}px;
}}
QWidget[role="seekbar"], QWidget[role="row"], QWidget[role="row-sub"] {{
    background: transparent;
}}
QWidget[role="row"]:hover, QWidget[role="row-sub"]:hover {{
    background-color: {SURFACE_HOVER};
    border-radius: {RADIUS}px;
}}
QLabel[role="header"] {{
    color: {TEXT_DIM};
    font-size: {SECONDARY_SIZE}px;
    padding: {SPACING / 2}px {SPACING}px 0 {SPACING}px;
}}
QScrollArea[role="menu"] {{
    background: transparent;
    border: none;
}}
QScrollArea[role="menu"] > QWidget, QScrollArea[role="menu"] > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {LINE};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {TEXT_DIM};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
    width: 0;
    background: none;
    border: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {LINE};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
    background: {TEXT};
}}
QSlider::handle:horizontal:hover {{
    background: {ACCENT};
}}
QSlider::sub-page:disabled, QSlider::handle:disabled {{
    background: {TEXT_DIM};
}}
QLineEdit {{
    background-color: {SURFACE};
    color: {TEXT};
    border: 1px solid {LINE};
    border-radius: {RADIUS}px;
    padding: {SPACING / 2}px {SPACING}px;
    selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QLineEdit:focus {{
    border: 2px solid {ACCENT};
}}
QLineEdit:disabled {{
    color: {TEXT_DIM};
}}
QTabWidget::pane {{
    border: 1px solid {LINE};
    border-radius: {RADIUS}px;
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_DIM};
    border: none;
    padding: {SPACING}px {SPACING * 2}px;
    min-height: {CONTROL_MIN_HEIGHT - SPACING * 2}px;
}}
QTabBar::tab:hover {{
    color: {TEXT};
}}
QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}
"""
