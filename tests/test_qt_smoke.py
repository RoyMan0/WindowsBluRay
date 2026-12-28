"""Phase 0 gate: prove that Qt Widgets works on the offscreen platform."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QPushButton
from pytestqt.qtbot import QtBot


def test_button_can_be_created(qtbot: QtBot) -> None:
    button = QPushButton("Play movie")
    qtbot.addWidget(button)
    assert button.text() == "Play movie"
    assert button.isEnabled()
    assert QApplication.instance() is not None
