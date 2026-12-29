"""The settings dialog (PLAN.md section 8.8).

Four tabs: Playback, Audio and subtitles, Disc support and About. The dialog
edits the ``Settings`` object directly; the signals below let the main window
apply the live changes (quality, deinterlacing, passthrough, brightness) to
the player at once. Everything else — languages, hardware decoding, the
library paths — applies after a restart, and the dialog says so. The Disc
support tab shows one status row per component from ``runtime.status()`` and
never opens the key file's contents.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from windowsbluray import APP_NAME, __version__, log_export, paths, runtime
from windowsbluray.settings import Settings
from windowsbluray.ui import theme

# The brightness slider matches the popup's range (section 8.5); a stored
# value outside it is clamped for display, like Phase 5.
MIN_BRIGHTNESS_NITS = 50
MAX_BRIGHTNESS_NITS = 1000

PASSTOOLTIP = (
    "Sends the original audio bitstream to a receiver that decodes it. Atmos and DTS:X need this."
)
DISC_SUPPORT_TEXT = (
    "Some discs need extra libraries that this app does not include. "
    "You are responsible for following the laws where you live."
)
RESTART_TEXT = "Changes apply after a restart."
GPL_TEXT = (
    "This program is free software: you can redistribute it and/or modify it "
    "under the terms of the GNU General Public License as published by the "
    "Free Software Foundation, either version 3 of the License, or (at your "
    "option) any later version."
)
THIRD_PARTY_TEXT = (
    "Third-party components: mpv/libmpv (GPL build), FFmpeg, libbluray, "
    "libplacebo, Qt and PySide6 (LGPL), python-mpv, Python and PyInstaller. "
    "Full notices in THIRD_PARTY.md."
)


def _select_item(combo: QComboBox, value: str) -> None:
    """Pick ``value`` in a combo without firing its change signal."""
    combo.blockSignals(True)
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)


def _make_combo(items: tuple[tuple[str, str], ...], value: str) -> QComboBox:
    combo = QComboBox()
    for label, data in items:
        combo.addItem(label, data)
    _select_item(combo, value)
    return combo


def _grid_page() -> tuple[QWidget, QGridLayout]:
    """A tab page whose labels sit in column 0 and fields in column 1
    (FIXES E8), so the rows line up in columns instead of each starting
    at its own offset."""
    page = QWidget()
    grid = QGridLayout(page)
    grid.setHorizontalSpacing(theme.SPACING * 2)
    grid.setVerticalSpacing(theme.SPACING)
    grid.setColumnStretch(1, 1)
    return page, grid


class SettingsDialog(QDialog):
    """The four-tab settings dialog. It edits ``settings`` in place."""

    quality_selected = Signal(str)
    deinterlace_selected = Signal(str)
    passthrough_changed = Signal(bool)
    brightness_changed = Signal(int)
    # UPDATE3 B9/B7: turning the background preparation off lets a prepared
    # disc go at once.
    prepare_discs_changed = Signal(bool)

    QUALITY_ITEMS = (("Auto", "auto"), ("Quality", "quality"), ("Performance", "performance"))
    DEINTERLACE_ITEMS = (("Auto", "auto"), ("On", "yes"), ("Off", "no"))

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        tabs = QTabWidget()
        tabs.addTab(self._build_playback_page(), "Playback")
        tabs.addTab(self._build_audio_page(), "Audio and subtitles")
        tabs.addTab(self._build_disc_page(), "Disc support")
        tabs.addTab(self._build_about_page(), "About")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            theme.SPACING * 2, theme.SPACING * 2, theme.SPACING * 2, theme.SPACING * 2
        )
        layout.setSpacing(theme.SPACING)
        layout.addWidget(tabs)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_button is not None:
            close_button.setAccessibleName("Close")
        layout.addWidget(buttons)
        self._refresh_disc_support()

    # --- playback ---------------------------------------------------------

    def _build_playback_page(self) -> QWidget:
        page, grid = _grid_page()

        self._quality_combo = _make_combo(self.QUALITY_ITEMS, self._settings.quality)
        self._quality_combo.setAccessibleName("Quality")
        self._quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        grid.addWidget(QLabel("Quality"), 0, 0)
        grid.addWidget(self._quality_combo, 0, 1)

        self._hwdec_check = QCheckBox("Hardware decoding (applies after restart)")
        self._hwdec_check.setChecked(self._settings.hardware_decoding)
        self._hwdec_check.toggled.connect(self._on_hwdec_toggled)
        grid.addWidget(self._hwdec_check, 1, 0, 1, 2)

        self._deint_combo = _make_combo(self.DEINTERLACE_ITEMS, self._settings.deinterlace)
        self._deint_combo.setAccessibleName("Deinterlacing")
        self._deint_combo.currentIndexChanged.connect(self._on_deinterlace_changed)
        grid.addWidget(QLabel("Deinterlacing"), 2, 0)
        grid.addWidget(self._deint_combo, 2, 1)

        self._resume_check = QCheckBox("Remember playback position")
        self._resume_check.setChecked(self._settings.resume_enabled)
        self._resume_check.toggled.connect(self._on_resume_toggled)
        grid.addWidget(self._resume_check, 3, 0, 1, 2)

        self._start_menu_check = QCheckBox("Start with disc menu")
        self._start_menu_check.setChecked(self._settings.start_with_menu)
        self._start_menu_check.toggled.connect(self._on_start_menu_toggled)
        grid.addWidget(self._start_menu_check, 4, 0, 1, 2)

        # UPDATE3 B9: open the disc in the background when it appears.
        self._prepare_check = QCheckBox("Get discs ready in the background")
        self._prepare_check.setChecked(self._settings.prepare_discs)
        self._prepare_check.toggled.connect(self._on_prepare_toggled)
        grid.addWidget(self._prepare_check, 5, 0, 1, 2)

        grid.setRowStretch(6, 1)
        return page

    def _on_quality_changed(self, _index: int) -> None:
        value = str(self._quality_combo.currentData())
        self._settings.quality = value
        self.quality_selected.emit(value)

    def _on_hwdec_toggled(self, checked: bool) -> None:
        self._settings.hardware_decoding = checked

    def _on_deinterlace_changed(self, _index: int) -> None:
        value = str(self._deint_combo.currentData())
        self._settings.deinterlace = value
        self.deinterlace_selected.emit(value)

    def _on_resume_toggled(self, checked: bool) -> None:
        self._settings.resume_enabled = checked

    def _on_start_menu_toggled(self, checked: bool) -> None:
        self._settings.start_with_menu = checked

    def _on_prepare_toggled(self, checked: bool) -> None:
        self._settings.prepare_discs = checked
        self.prepare_discs_changed.emit(checked)

    # --- audio and subtitles ---------------------------------------------

    def _build_audio_page(self) -> QWidget:
        page, grid = _grid_page()

        self._audio_language = QLineEdit(self._settings.audio_language)
        self._audio_language.setAccessibleName("Preferred audio language")
        self._audio_language.textChanged.connect(self._on_audio_language)
        grid.addWidget(QLabel("Preferred audio language"), 0, 0)
        grid.addWidget(self._audio_language, 0, 1)

        self._subtitle_language = QLineEdit(self._settings.subtitle_language)
        self._subtitle_language.setAccessibleName("Preferred subtitle language")
        self._subtitle_language.textChanged.connect(self._on_subtitle_language)
        grid.addWidget(QLabel("Preferred subtitle language"), 1, 0)
        grid.addWidget(self._subtitle_language, 1, 1)

        self._passthrough_check = QCheckBox("Passthrough")
        self._passthrough_check.setChecked(self._settings.passthrough)
        self._passthrough_check.toggled.connect(self._on_passthrough_toggled)
        grid.addWidget(self._passthrough_check, 2, 0, 1, 2)
        passthrough_note = QLabel(PASSTOOLTIP)
        passthrough_note.setProperty("role", "secondary")
        passthrough_note.setWordWrap(True)
        grid.addWidget(passthrough_note, 3, 0, 1, 2)

        self._subs_on_check = QCheckBox("Subtitles on by default")
        self._subs_on_check.setChecked(self._settings.subtitles_on)
        self._subs_on_check.toggled.connect(self._on_subs_on_toggled)
        grid.addWidget(self._subs_on_check, 4, 0, 1, 2)

        self._brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self._brightness_slider.setRange(MIN_BRIGHTNESS_NITS, MAX_BRIGHTNESS_NITS)
        self._brightness_slider.setValue(
            max(MIN_BRIGHTNESS_NITS, min(MAX_BRIGHTNESS_NITS, self._settings.subtitle_brightness))
        )
        self._brightness_slider.setAccessibleName("Subtitle brightness")
        self._brightness_slider.valueChanged.connect(self._on_brightness_changed)
        self._brightness_value = QLabel()
        self._brightness_value.setProperty("role", "secondary")
        self._brightness_value.setFixedWidth(40)
        self._brightness_value.setText(str(self._brightness_slider.value()))
        grid.addWidget(QLabel("Subtitle brightness"), 5, 0)
        grid.addWidget(self._brightness_slider, 5, 1)
        grid.addWidget(self._brightness_value, 5, 2)

        grid.setRowStretch(6, 1)
        return page

    def _on_audio_language(self, text: str) -> None:
        self._settings.audio_language = text.strip()

    def _on_subtitle_language(self, text: str) -> None:
        self._settings.subtitle_language = text.strip()

    def _on_passthrough_toggled(self, checked: bool) -> None:
        self._settings.passthrough = checked
        self.passthrough_changed.emit(checked)

    def _on_subs_on_toggled(self, checked: bool) -> None:
        self._settings.subtitles_on = checked

    def _on_brightness_changed(self, nits: int) -> None:
        self._settings.subtitle_brightness = int(nits)
        self._brightness_value.setText(str(int(nits)))
        self.brightness_changed.emit(int(nits))

    # --- disc support ------------------------------------------------------

    def _build_disc_page(self) -> QWidget:
        page, grid = _grid_page()

        intro = QLabel(DISC_SUPPORT_TEXT)
        intro.setWordWrap(True)
        grid.addWidget(intro, 0, 0, 1, 3)
        note = QLabel(RESTART_TEXT)
        note.setProperty("role", "secondary")
        grid.addWidget(note, 1, 0, 1, 3)

        self._status_layout = QVBoxLayout()
        self._status_layout.setSpacing(theme.SPACING // 2)
        grid.addLayout(self._status_layout, 2, 0, 1, 3)

        self._key_file_edit = self._add_path_row(
            grid, 3, "Key file", self._settings.key_file, self._pick_key_file, self._on_key_file
        )

        open_libs = QPushButton("Open library folder")
        open_libs.setAccessibleName("Open library folder")
        open_libs.clicked.connect(lambda: self._open_path(paths.libs_dir()))
        grid.addWidget(open_libs, 4, 0, 1, 3)

        grid.setRowStretch(5, 1)
        return page

    def _add_path_row(
        self,
        grid: QGridLayout,
        row: int,
        label: str,
        value: str,
        pick: Callable[[], None],
        on_text: Callable[[str], None],
    ) -> QLineEdit:
        """One Disc support path row: the label in column 0, the edit in
        the stretched column 1 and the Browse button in column 2, so the
        rows line up (FIXES E8)."""
        grid.addWidget(QLabel(label), row, 0)
        edit = QLineEdit(value)
        edit.setAccessibleName(label)
        edit.textChanged.connect(on_text)
        grid.addWidget(edit, row, 1)
        button = QPushButton("Browse...")
        button.setAccessibleName(label)
        button.clicked.connect(pick)
        grid.addWidget(button, row, 2)
        return edit

    def _on_key_file(self, text: str) -> None:
        self._settings.key_file = text.strip()

    def _pick_key_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Key file")
        if path:
            self._key_file_edit.setText(path)

    def _refresh_disc_support(self) -> None:
        """One status row per component; the key file is never opened."""
        while self._status_layout.count():
            item = self._status_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for status in runtime.status(self._settings):
            if status.found and status.error:
                # FIXES C6: found, but loading it failed. The row says so,
                # and the detail shows both the path and the error — the
                # path alone would make a broken library look fine.
                row = QLabel(f"{status.name}: Found, but could not be loaded")
                detail = "\n".join(part for part in (status.path, status.error) if part)
            else:
                row = QLabel(f"{status.name}: {'Found' if status.found else 'Not found'}")
                detail = status.path or status.error
            self._status_layout.addWidget(row)
            if detail:
                secondary = QLabel(detail)
                secondary.setProperty("role", "secondary")
                secondary.setWordWrap(True)
                self._status_layout.addWidget(secondary)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._refresh_disc_support()

    # --- about -------------------------------------------------------------

    def _build_about_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(theme.SPACING)

        version = QLabel(f"{APP_NAME} {__version__}")
        version.setProperty("role", "section")
        layout.addWidget(version)

        gpl = QLabel(GPL_TEXT)
        gpl.setWordWrap(True)
        layout.addWidget(gpl)

        third_party = QLabel(THIRD_PARTY_TEXT)
        third_party.setProperty("role", "secondary")
        third_party.setWordWrap(True)
        layout.addWidget(third_party)

        open_logs = QPushButton("Open log folder")
        open_logs.setAccessibleName("Open log folder")
        open_logs.clicked.connect(lambda: self._open_path(paths.logs_dir()))
        # UPDATE3 D1: the tester saves a redacted ZIP of the logs for a report.
        save_logs = QPushButton("Save logs...")
        save_logs.setAccessibleName("Save logs...")
        save_logs.clicked.connect(self._on_save_logs)
        logs_row = QHBoxLayout()
        logs_row.addWidget(open_logs)
        logs_row.addWidget(save_logs)
        logs_row.addStretch(1)
        layout.addLayout(logs_row)

        layout.addStretch(1)
        return page

    def _on_save_logs(self) -> None:
        """UPDATE3 D1: ask where to save the report ZIP, then write it.

        The suggestion is ``WindowsBluRay-logs-YYYYMMDD-HHMM.zip`` on the
        desktop. A failure shows a plain message; the export never crashes.
        """
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        name = log_export.suggested_zip_name()
        suggestion = str(Path(desktop) / name) if desktop else name
        target, _ = QFileDialog.getSaveFileName(self, "Save logs", suggestion, "Zip files (*.zip)")
        if not target:
            return
        result = log_export.export_logs(Path(target), self._settings)
        if not result.ok:
            QMessageBox.warning(self, APP_NAME, result.message)

    @staticmethod
    def _open_path(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
