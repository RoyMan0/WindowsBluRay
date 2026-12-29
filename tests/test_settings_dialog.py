"""Tests for the settings dialog (PLAN.md section 8.8).

Every control writes the ``Settings`` object and, for the live ones, emits its
signal. File pickers and folder opening are tested by stubbing ``QFileDialog``
and ``QDesktopServices``; the Disc support rows come from a stubbed
``runtime.status``. No real file dialog, folder or key file is touched.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QPushButton,
    QTabWidget,
    QWidget,
)
from pytestqt.qtbot import QtBot

from windowsbluray import paths, runtime
from windowsbluray.settings import Settings
from windowsbluray.ui.settings_dialog import SettingsDialog


@pytest.fixture(autouse=True)
def hermetic_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``runtime.status`` looks in the data folder's ``libs``; keep it hermetic."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


@pytest.fixture
def dialog(qtbot: QtBot) -> SettingsDialog:
    d = SettingsDialog(Settings())
    qtbot.addWidget(d)
    return d


def tab_titles(dialog: SettingsDialog) -> list[str]:
    from PySide6.QtWidgets import QTabWidget

    tabs = dialog.findChild(QTabWidget)
    return [tabs.tabText(i) for i in range(tabs.count())]


# --- structure ----------------------------------------------------------------


def test_dialog_has_the_four_sections(dialog: SettingsDialog) -> None:
    assert tab_titles(dialog) == ["Playback", "Audio and subtitles", "Disc support", "About"]


def test_controls_have_accessible_names(dialog: SettingsDialog) -> None:
    for button in dialog.findChildren(QPushButton):
        assert button.accessibleName(), f"button {button.text()!r} has no accessible name"


def test_about_shows_the_version_and_notices(dialog: SettingsDialog) -> None:
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert any(text.startswith("WindowsBluRay ") for text in texts)
    assert any("GNU General Public License" in text for text in texts)
    assert any("PySide6" in text for text in texts)


# --- playback tab ------------------------------------------------------------


def test_quality_combo_writes_settings_and_emits(dialog: SettingsDialog, qtbot: QtBot) -> None:
    seen: list[str] = []
    dialog.quality_selected.connect(seen.append)
    dialog._quality_combo.setCurrentIndex(2)
    assert dialog._settings.quality == "performance"
    assert seen == ["performance"]


def test_deinterlace_combo_writes_settings_and_emits(dialog: SettingsDialog, qtbot: QtBot) -> None:
    seen: list[str] = []
    dialog.deinterlace_selected.connect(seen.append)
    dialog._deint_combo.setCurrentIndex(1)
    assert dialog._settings.deinterlace == "yes"
    assert seen == ["yes"]


def test_checkboxes_write_their_settings(dialog: SettingsDialog) -> None:
    dialog._hwdec_check.setChecked(False)
    dialog._resume_check.setChecked(False)
    dialog._start_menu_check.setChecked(True)
    assert dialog._settings.hardware_decoding is False
    assert dialog._settings.resume_enabled is False
    assert dialog._settings.start_with_menu is True


def test_combos_start_from_the_settings() -> None:
    settings = Settings(quality="performance", deinterlace="no")
    dialog = SettingsDialog(settings)
    assert dialog._quality_combo.currentData() == "performance"
    assert dialog._deint_combo.currentData() == "no"


def test_dialog_emits_only_on_real_change() -> None:
    fired: list[object] = []
    dialog = SettingsDialog(Settings())
    for name in (
        "quality_selected",
        "deinterlace_selected",
        "passthrough_changed",
        "brightness_changed",
    ):
        getattr(dialog, name).connect(fired.append)
    dialog._quality_combo.setCurrentIndex(dialog._quality_combo.count() - 1)
    assert fired == ["performance"]  # only the real change fires


# --- audio and subtitles tab --------------------------------------------------


def test_languages_write_the_settings(dialog: SettingsDialog) -> None:
    dialog._audio_language.setText("en")
    dialog._subtitle_language.setText(" de ")
    assert dialog._settings.audio_language == "en"
    assert dialog._settings.subtitle_language == "de"


def test_passthrough_writes_and_emits(dialog: SettingsDialog) -> None:
    seen: list[bool] = []
    dialog.passthrough_changed.connect(seen.append)
    dialog._passthrough_check.setChecked(True)
    assert dialog._settings.passthrough is True
    assert seen == [True]


def test_passthrough_has_a_one_sentence_explanation(dialog: SettingsDialog) -> None:
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert any("receiver" in text for text in texts)


def test_subtitles_on_by_default(dialog: SettingsDialog) -> None:
    dialog._subs_on_check.setChecked(True)
    assert dialog._settings.subtitles_on is True


def test_brightness_slider_writes_and_emits(dialog: SettingsDialog) -> None:
    seen: list[int] = []
    dialog.brightness_changed.connect(seen.append)
    dialog._brightness_slider.setValue(300)
    assert dialog._settings.subtitle_brightness == 300
    assert seen == [300]
    assert dialog._brightness_value.text() == "300"


def test_brightness_outside_the_range_is_clamped_for_display() -> None:
    settings = Settings(subtitle_brightness=5000)
    dialog = SettingsDialog(settings)
    assert dialog._brightness_slider.value() == 1000
    assert settings.subtitle_brightness == 5000  # untouched until the user moves it


# --- disc support tab ----------------------------------------------------------


def test_disc_support_text_and_restart_note(dialog: SettingsDialog) -> None:
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert any(
        "You are responsible for following the laws where you live." in text for text in texts
    )
    assert any(text == "Changes apply after a restart." for text in texts)


def test_status_rows_come_from_runtime_status(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runtime,
        "status",
        lambda settings: [
            runtime.ComponentStatus("libmpv", True, "/opt/libmpv-2.dll"),
            runtime.ComponentStatus("AACS library", False),
            runtime.ComponentStatus("Key file", True, "", "load failed"),
        ],
    )
    dialog._refresh_disc_support()
    labels = [widget.text() for widget in dialog.findChildren(QLabel)]
    assert "libmpv: Found" in labels
    assert "/opt/libmpv-2.dll" in labels
    assert "AACS library: Not found" in labels
    assert "load failed" in labels


def test_found_but_failed_to_load_shows_both(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C6: a component that was found but failed to load says so in its
    row, and the detail shows both its path and its error."""
    monkeypatch.setattr(
        runtime,
        "status",
        lambda settings: [
            runtime.ComponentStatus(
                "AACS library", True, "C:\\libs\\aacs.dll", "could not load the library"
            ),
        ],
    )
    dialog._refresh_disc_support()
    labels = [widget.text() for widget in dialog.findChildren(QLabel)]
    assert "AACS library: Found, but could not be loaded" in labels
    assert any("C:\\libs\\aacs.dll" in text and "could not load" in text for text in labels)


def test_status_rows_refresh_on_show(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    calls: list[int] = []
    real = runtime.status

    def counting_status(settings: Settings) -> list[runtime.ComponentStatus]:
        calls.append(1)
        return real(settings)

    monkeypatch.setattr(runtime, "status", counting_status)
    before = len(calls)
    dialog.show()
    qtbot.waitExposed(dialog)
    assert len(calls) > before  # showEvent refreshed the rows


def test_key_file_picker_writes_the_setting(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("/tmp/keys/KEYDB.cfg", ""))
    )
    dialog._pick_key_file()
    assert dialog._settings.key_file == "/tmp/keys/KEYDB.cfg"
    assert dialog._key_file_edit.text() == "/tmp/keys/KEYDB.cfg"


def test_cancelled_picker_writes_nothing(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    dialog._pick_key_file()
    assert dialog._settings.key_file == ""


def test_open_path_uses_the_desktop_services(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtGui import QDesktopServices

    opened: list[str] = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()))
    )
    dialog._open_path(Path("/tmp/logs"))
    assert opened and opened[0].endswith("/tmp/logs")


def test_open_log_folder_and_library_folder_buttons_exist(dialog: SettingsDialog) -> None:
    labels = [button.text() for button in dialog.findChildren(QPushButton)]
    assert "Open log folder" in labels
    assert "Open library folder" in labels


# --- Phase 26, UPDATE3 D1: the "Save logs..." button -------------------------


def _save_logs_button(dialog: SettingsDialog) -> QPushButton:
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == "Save logs...")


def test_about_tab_has_a_save_logs_button_next_to_open_log_folder(
    dialog: SettingsDialog, qtbot: QtBot
) -> None:
    page = _shown_page(dialog, 3)
    buttons = {button.text(): button for button in page.findChildren(QPushButton)}
    assert "Save logs..." in buttons
    open_button = buttons["Open log folder"]
    save_button = buttons["Save logs..."]
    # Next to it: the same row, to its right.
    assert save_button.y() == open_button.y()
    assert save_button.x() > open_button.x()


def test_save_logs_suggests_a_desktop_zip_and_writes_it(
    dialog: SettingsDialog,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QStandardPaths

    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    monkeypatch.setattr(QStandardPaths, "writableLocation", staticmethod(lambda _loc: str(desktop)))
    target = tmp_path / "report.zip"
    suggestions: list[str] = []

    def fake_save(_parent, _title, suggestion, _filter):
        suggestions.append(suggestion)
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(fake_save))
    _save_logs_button(dialog).click()
    assert len(suggestions) == 1
    suggested = Path(suggestions[0])
    assert suggested.parent == desktop
    assert re.fullmatch(r"WindowsBluRay-logs-\d{8}-\d{4}\.zip", suggested.name)
    assert target.exists()  # the ZIP was written
    with zipfile.ZipFile(target) as archive:
        assert "info.txt" in archive.namelist()


def test_a_cancelled_save_writes_nothing(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    _save_logs_button(dialog).click()  # no exception, no dialog


def test_a_failed_save_shows_a_plain_message(
    dialog: SettingsDialog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QMessageBox

    def fake_save(_parent, _title, _suggestion, _filter):
        return str(tmp_path / "missing" / "out.zip"), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(fake_save))
    shown: list[tuple] = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *args: shown.append(args)))
    _save_logs_button(dialog).click()
    assert len(shown) == 1
    message = shown[0][2]
    assert message  # a plain message, and it never carries the target path
    assert str(tmp_path) not in message


# --- Phase 15, FIXES E8: column alignment and the key file row -------------


def _shown_page(dialog: SettingsDialog, index: int) -> QWidget:
    """Show the dialog, switch to tab ``index`` and let the layout run."""
    tabs = dialog.findChild(QTabWidget)
    assert tabs is not None
    dialog.resize(680, 520)
    dialog.show()
    QApplication.processEvents()
    tabs.setCurrentIndex(index)
    QApplication.processEvents()
    return tabs.widget(index)


def _labels_by_text(page: QWidget) -> dict[str, QLabel]:
    return {label.text(): label for label in page.findChildren(QLabel) if label.text()}


def test_playback_tab_aligns_labels_and_fields(dialog: SettingsDialog) -> None:
    """E8: the Playback tab's rows did not line up — each combo started at
    its own offset after its label. The labels now share one column and
    the combos the next."""
    page = _shown_page(dialog, 0)
    labels = _labels_by_text(page)
    assert labels["Quality"].x() == labels["Deinterlacing"].x()
    assert dialog._quality_combo.x() == dialog._deint_combo.x()
    assert dialog._quality_combo.x() > labels["Quality"].x()


def test_audio_tab_aligns_labels_and_fields(dialog: SettingsDialog) -> None:
    """E8: the Audio tab's three labelled rows now share their columns."""
    page = _shown_page(dialog, 1)
    labels = _labels_by_text(page)
    assert (
        labels["Preferred audio language"].x()
        == labels["Preferred subtitle language"].x()
        == labels["Subtitle brightness"].x()
    )
    assert (
        dialog._audio_language.x() == dialog._subtitle_language.x() == dialog._brightness_slider.x()
    )


def test_disc_tab_aligns_labels_and_fields(dialog: SettingsDialog) -> None:
    """E8: the Disc support tab's path row lines up: one label column,
    one field column. UPDATE2 D2 removed the Java folder and BD-J jar
    rows — Java is bundled now — so only the Key file row remains."""
    page = _shown_page(dialog, 2)
    labels = _labels_by_text(page)
    assert "Java folder" not in labels
    assert "BD-J jar" not in labels
    assert dialog._key_file_edit.x() > labels["Key file"].x()
    browse = [button for button in page.findChildren(QPushButton) if button.text() == "Browse..."]
    assert len(browse) == 1
    assert browse[0].x() > dialog._key_file_edit.x()


def test_disc_support_capitalises_the_key_file_row(dialog: SettingsDialog) -> None:
    """E8: the Disc support status row read a lowercase "key file"; it is
    capitalised to match the dialog's own "Key file" label."""
    texts = [widget.text() for widget in dialog.findChildren(QLabel)]
    assert any(text.startswith("Key file:") for text in texts)
    assert not any(text.startswith("key file:") for text in texts)


# --- Phase 24, UPDATE3 B9: the background preparation setting ---------------


def test_the_prepare_checkbox_writes_the_setting_and_emits(dialog: SettingsDialog) -> None:
    """B9: "Get discs ready in the background" is on the Playback tab,
    writes the setting and fires its signal, so the main window can let a
    prepared disc go at once."""
    seen: list[bool] = []
    dialog.prepare_discs_changed.connect(seen.append)
    assert dialog._settings.prepare_discs is True  # the default is on
    assert dialog._prepare_check.isChecked()
    assert dialog._prepare_check.text() == "Get discs ready in the background"
    dialog._prepare_check.setChecked(False)
    assert dialog._settings.prepare_discs is False
    assert seen == [False]
    dialog._prepare_check.setChecked(True)
    assert dialog._settings.prepare_discs is True
    assert seen == [False, True]
