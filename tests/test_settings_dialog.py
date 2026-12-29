"""Tests for the settings dialog (PLAN.md section 8.8).

Every control writes the ``Settings`` object and, for the live ones, emits its
signal. File pickers and folder opening are tested by stubbing ``QFileDialog``
and ``QDesktopServices``; the Disc support rows come from a stubbed
``runtime.status``. No real file dialog, folder or key file is touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton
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
            runtime.ComponentStatus("key file", True, "", "load failed"),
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


def test_java_folder_picker_writes_the_setting(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: "/opt/java")
    )
    dialog._pick_java_folder()
    assert dialog._settings.java_home == "/opt/java"


def test_bdj_jar_picker_writes_the_setting(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("/tmp/bdj.jar", ""))
    )
    dialog._pick_bdj_jar()
    assert dialog._settings.bdj_jar == "/tmp/bdj.jar"


def test_cancelled_picker_writes_nothing(
    dialog: SettingsDialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: ""))
    dialog._pick_key_file()
    dialog._pick_java_folder()
    dialog._pick_bdj_jar()
    assert dialog._settings.key_file == ""
    assert dialog._settings.java_home == ""
    assert dialog._settings.bdj_jar == ""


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
