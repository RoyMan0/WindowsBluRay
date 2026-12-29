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

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from windowsbluray import APP_NAME, __version__, paths, runtime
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


class SettingsDialog(QDialog):
    """The four-tab settings dialog. It edits ``settings`` in place."""

    quality_selected = Signal(str)
    deinterlace_selected = Signal(str)
    passthrough_changed = Signal(bool)
    brightness_changed = Signal(int)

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
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(theme.SPACING)

        quality_row = QHBoxLayout()
        quality_label = QLabel("Quality")
        quality_row.addWidget(quality_label)
        self._quality_combo = _make_combo(self.QUALITY_ITEMS, self._settings.quality)
        self._quality_combo.setAccessibleName("Quality")
        self._quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        quality_row.addWidget(self._quality_combo)
        quality_row.addStretch(1)
        layout.addLayout(quality_row)

        self._hwdec_check = QCheckBox("Hardware decoding (applies after restart)")
        self._hwdec_check.setChecked(self._settings.hardware_decoding)
        self._hwdec_check.toggled.connect(self._on_hwdec_toggled)
        layout.addWidget(self._hwdec_check)

        deint_row = QHBoxLayout()
        deint_row.addWidget(QLabel("Deinterlacing"))
        self._deint_combo = _make_combo(self.DEINTERLACE_ITEMS, self._settings.deinterlace)
        self._deint_combo.setAccessibleName("Deinterlacing")
        self._deint_combo.currentIndexChanged.connect(self._on_deinterlace_changed)
        deint_row.addWidget(self._deint_combo)
        deint_row.addStretch(1)
        layout.addLayout(deint_row)

        self._resume_check = QCheckBox("Remember playback position")
        self._resume_check.setChecked(self._settings.resume_enabled)
        self._resume_check.toggled.connect(self._on_resume_toggled)
        layout.addWidget(self._resume_check)

        self._start_menu_check = QCheckBox("Start with disc menu")
        self._start_menu_check.setChecked(self._settings.start_with_menu)
        self._start_menu_check.toggled.connect(self._on_start_menu_toggled)
        layout.addWidget(self._start_menu_check)

        layout.addStretch(1)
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

    # --- audio and subtitles ---------------------------------------------

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(theme.SPACING)

        audio_row = QHBoxLayout()
        audio_row.addWidget(QLabel("Preferred audio language"))
        self._audio_language = QLineEdit(self._settings.audio_language)
        self._audio_language.setAccessibleName("Preferred audio language")
        self._audio_language.textChanged.connect(self._on_audio_language)
        audio_row.addWidget(self._audio_language)
        layout.addLayout(audio_row)

        sub_row = QHBoxLayout()
        sub_row.addWidget(QLabel("Preferred subtitle language"))
        self._subtitle_language = QLineEdit(self._settings.subtitle_language)
        self._subtitle_language.setAccessibleName("Preferred subtitle language")
        self._subtitle_language.textChanged.connect(self._on_subtitle_language)
        sub_row.addWidget(self._subtitle_language)
        layout.addLayout(sub_row)

        self._passthrough_check = QCheckBox("Passthrough")
        self._passthrough_check.setChecked(self._settings.passthrough)
        self._passthrough_check.toggled.connect(self._on_passthrough_toggled)
        layout.addWidget(self._passthrough_check)
        passthrough_note = QLabel(PASSTOOLTIP)
        passthrough_note.setProperty("role", "secondary")
        passthrough_note.setWordWrap(True)
        layout.addWidget(passthrough_note)

        self._subs_on_check = QCheckBox("Subtitles on by default")
        self._subs_on_check.setChecked(self._settings.subtitles_on)
        self._subs_on_check.toggled.connect(self._on_subs_on_toggled)
        layout.addWidget(self._subs_on_check)

        brightness_row = QHBoxLayout()
        brightness_row.addWidget(QLabel("Subtitle brightness"))
        self._brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self._brightness_slider.setRange(MIN_BRIGHTNESS_NITS, MAX_BRIGHTNESS_NITS)
        self._brightness_slider.setValue(
            max(MIN_BRIGHTNESS_NITS, min(MAX_BRIGHTNESS_NITS, self._settings.subtitle_brightness))
        )
        self._brightness_slider.setAccessibleName("Subtitle brightness")
        self._brightness_slider.valueChanged.connect(self._on_brightness_changed)
        brightness_row.addWidget(self._brightness_slider, 1)
        self._brightness_value = QLabel()
        self._brightness_value.setProperty("role", "secondary")
        self._brightness_value.setFixedWidth(40)
        self._brightness_value.setText(str(self._brightness_slider.value()))
        brightness_row.addWidget(self._brightness_value)
        layout.addLayout(brightness_row)

        layout.addStretch(1)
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
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(theme.SPACING)

        intro = QLabel(DISC_SUPPORT_TEXT)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        note = QLabel(RESTART_TEXT)
        note.setProperty("role", "secondary")
        layout.addWidget(note)

        self._status_layout = QVBoxLayout()
        self._status_layout.setSpacing(theme.SPACING // 2)
        layout.addLayout(self._status_layout)

        self._key_file_edit = self._add_path_row(
            layout, "Key file", self._settings.key_file, self._pick_key_file, self._on_key_file
        )
        self._java_home_edit = self._add_path_row(
            layout,
            "Java folder",
            self._settings.java_home,
            self._pick_java_folder,
            self._on_java_home,
        )
        self._bdj_jar_edit = self._add_path_row(
            layout, "BD-J jar", self._settings.bdj_jar, self._pick_bdj_jar, self._on_bdj_jar
        )

        open_libs = QPushButton("Open library folder")
        open_libs.setAccessibleName("Open library folder")
        open_libs.clicked.connect(lambda: self._open_path(paths.libs_dir()))
        libs_row = QHBoxLayout()
        libs_row.addWidget(open_libs)
        libs_row.addStretch(1)
        layout.addLayout(libs_row)

        layout.addStretch(1)
        return page

    def _add_path_row(
        self,
        layout: QVBoxLayout,
        label: str,
        value: str,
        pick: Callable[[], None],
        on_text: Callable[[str], None],
    ) -> QLineEdit:
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        edit = QLineEdit(value)
        edit.setAccessibleName(label)
        edit.textChanged.connect(on_text)
        row.addWidget(edit, 1)
        button = QPushButton("Browse...")
        button.setAccessibleName(label)
        button.clicked.connect(pick)
        row.addWidget(button)
        layout.addLayout(row)
        return edit

    def _on_key_file(self, text: str) -> None:
        self._settings.key_file = text.strip()

    def _on_java_home(self, text: str) -> None:
        self._settings.java_home = text.strip()

    def _on_bdj_jar(self, text: str) -> None:
        self._settings.bdj_jar = text.strip()

    def _pick_key_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Key file")
        if path:
            self._key_file_edit.setText(path)

    def _pick_java_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Java folder")
        if path:
            self._java_home_edit.setText(path)

    def _pick_bdj_jar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "BD-J jar", "", "JAR files (*.jar)")
        if path:
            self._bdj_jar_edit.setText(path)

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
        logs_row = QHBoxLayout()
        logs_row.addWidget(open_logs)
        logs_row.addStretch(1)
        layout.addLayout(logs_row)

        layout.addStretch(1)
        return page

    @staticmethod
    def _open_path(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
