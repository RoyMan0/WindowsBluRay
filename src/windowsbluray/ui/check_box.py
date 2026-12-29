"""A check box whose indicator is always clearly visible (FIXES E4).

Under the application stylesheet the native indicator of a ``QCheckBox``
is all but invisible — the home page's "Show short titles" box all but
disappeared. The stylesheet (``theme.py``) draws the indicator as a
bordered box that fills with the accent colour when checked; this widget
paints the check mark itself over that box, so the state can never be
missed again. The colours come from the theme tokens, never from inline
styles.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QCheckBox

from windowsbluray.ui import theme


class VisibleCheckBox(QCheckBox):
    """A ``QCheckBox`` with a bordered indicator and a drawn check mark."""

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        # The stylesheet gives the indicator a 1 px border on each side,
        # so its drawn size is theme.CHECK_INDICATOR; it sits at the left
        # edge of the widget, vertically centred.
        size = theme.CHECK_INDICATOR
        rect = QRect(0, (self.height() - size) // 2, size, size)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(theme.BG), 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            width, height = rect.width(), rect.height()
            painter.drawPolyline(
                [
                    QPointF(rect.x() + width * 0.25, rect.y() + height * 0.52),
                    QPointF(rect.x() + width * 0.43, rect.y() + height * 0.70),
                    QPointF(rect.x() + width * 0.75, rect.y() + height * 0.32),
                ]
            )
