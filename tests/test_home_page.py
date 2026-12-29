"""Tests for the home screen (PLAN.md section 8.4).

The home page is a view: these tests drive its state methods and check the
rendered state and the intent signals it emits. No player, disc or libmpv is
needed.
"""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from windowsbluray.disc.models import (
    AudioStream,
    DiscInfo,
    MenuKind,
    SourceKind,
    SubtitleStream,
    Title,
    VideoStream,
)
from windowsbluray.ui.home_page import TITLES_PENDING_MESSAGE, HomePage


def make_title(
    playlist: int = 800,
    duration: float = 8040.0,
    resolution: str = "1920x1080",
    dynamic: str = "HDR10",
    codec: str = "DTS-HD MA",
    channels: str = "7.1",
    chapters: int = 24,
) -> Title:
    return Title(
        playlist=playlist,
        duration=duration,
        clips=((f"{playlist:05d}.m2ts", 0, 100),),
        chapters=tuple(float(i * 300) for i in range(chapters)),
        angles=1,
        video=(
            VideoStream(codec="HEVC", resolution=resolution, fps="23.976", dynamic_range=dynamic),
        ),
        audio=(AudioStream(codec=codec, channels=channels, language="en"),),
        subtitles=(SubtitleStream(language="en"),),
    )


def make_disc(
    menu: MenuKind = MenuKind.HDMV, is_uhd: bool = True, titles: tuple[Title, ...] = ()
) -> DiscInfo:
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device="/disc",
        root=None,
        name="Test Disc",
        disc_id="abc123",
        is_uhd=is_uhd,
        menu=menu,
        titles=titles,
        encrypted=False,
    )


def make_home(qtbot: QtBot) -> HomePage:
    home = HomePage()
    qtbot.addWidget(home)
    home.show()
    return home


# --- the three states ------------------------------------------------------


def test_initial_state_is_no_disc(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    assert home._stack.currentIndex() == 0
    assert home._empty_message.text() == "Insert a Blu-ray disc"
    assert home._open_folder_button.isVisible()
    assert home._open_iso_button.isVisible()


def test_scanning_shows_reading_message(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_scanning(True)
    assert home._stack.currentIndex() == 0
    assert home._empty_message.text() == "Reading disc..."
    assert not home._open_folder_button.isVisible()


def test_disc_present_shows_name_and_facts(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(is_uhd=True, titles=(make_title(duration=8040.0),)))
    assert home._stack.currentIndex() == 1
    assert home._disc_name.text() == "Test Disc"
    assert home._facts.text() == "4K UHD · HDR10 · 2 h 14 min"
    assert home._play_button.text() == "Play movie"
    assert not home._start_over_button.isVisible()


def test_facts_omit_unknown(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    title = make_title(dynamic="SDR", duration=0.0)
    home.set_disc(make_disc(is_uhd=False, titles=(title,)))
    assert home._facts.text() == ""
    assert not home._facts.isVisible()


def test_resume_changes_the_primary_button(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(),)))
    home.set_resume(3735.0)  # 1:02:15
    assert home._play_button.text() == "Resume at 1:02:15"
    assert home._start_over_button.isVisible()


def test_clearing_the_disc_clears_resume(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(),)))
    home.set_resume(3735.0)
    home.set_disc(None)
    assert home._stack.currentIndex() == 0


# --- the disc menu button --------------------------------------------------


def test_menu_none_hides_disc_menu(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(menu=MenuKind.NONE))
    assert not home._menu_button.isVisible()


def test_bdj_without_java_disables_menu(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.bdj_ready = False
    home.set_disc(make_disc(menu=MenuKind.BDJ))
    assert home._menu_button.isVisible()
    assert not home._menu_button.isEnabled()
    assert home._bdj_message.isVisible()


def test_bdj_with_java_enables_menu(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.bdj_ready = True
    home.set_disc(make_disc(menu=MenuKind.BDJ))
    assert home._menu_button.isEnabled()
    assert not home._bdj_message.isVisible()


def test_hdmv_menu_enabled(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(menu=MenuKind.HDMV))
    assert home._menu_button.isVisible()
    assert home._menu_button.isEnabled()
    assert not home._bdj_message.isVisible()


# --- the title list -------------------------------------------------------


def test_all_titles_expands_and_fills_the_list(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(
        make_disc(
            titles=(
                make_title(playlist=800, duration=8040.0),
                make_title(playlist=801, duration=6000.0),
            )
        )
    )
    assert not home._title_list.isVisible()
    home._all_titles_button.click()
    assert home._title_list.isVisible()
    assert home._show_short.isVisible()
    assert home._title_list.count() == 2


def test_title_line_shows_the_facts(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(playlist=800, duration=8040.0),)))
    home._all_titles_button.click()
    line = home._title_list.item(0).text()
    assert "2 h 14 min" in line
    assert "1920x1080" in line
    assert "DTS-HD MA 7.1" in line
    assert "24 chapters" in line
    assert "#00800" in line


def test_title_line_omits_unknown_chapters(qtbot: QtBot) -> None:
    """B8: the titles built from an ISO's editions carry no chapter
    information, and an unknown part is left out, never shown as 0."""
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(playlist=800, chapters=0),)))
    home._all_titles_button.click()
    line = home._title_list.item(0).text()
    assert "chapters" not in line
    assert "2 h 14 min" in line
    assert "#00800" in line


def test_show_short_includes_short_titles(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(
        make_disc(
            titles=(
                make_title(playlist=800, duration=8040.0),
                make_title(playlist=801, duration=60.0),  # under 120 s
            )
        )
    )
    home._all_titles_button.click()
    assert home._title_list.count() == 1  # the short title is hidden
    home._show_short.click()
    assert home._title_list.count() == 2


def test_title_activated_emits_the_title(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    title = make_title(playlist=800)
    home.set_disc(make_disc(titles=(title,)))
    home._all_titles_button.click()
    emitted: list[Title] = []
    home.title_activated.connect(emitted.append)
    home._title_list.itemActivated.emit(home._title_list.item(0))
    assert emitted == [title]


# --- Phase 12, FIXES B8: discs the scanner cannot list (ISO) ---------------


def test_titles_pending_for_a_disc_without_titles(qtbot: QtBot) -> None:
    """B8: an ISO shows why its title list is empty until playback starts."""
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=()))
    home._all_titles_button.click()
    assert not home._title_list.isVisible()
    assert home._titles_pending.isVisible()
    assert home._titles_pending.text() == TITLES_PENDING_MESSAGE
    assert not home._show_short.isVisible()


def test_titles_pending_hides_when_there_are_titles(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(),)))
    home._all_titles_button.click()
    assert not home._titles_pending.isVisible()
    assert home._title_list.isVisible()
    home._all_titles_button.click()  # collapsing hides both again
    assert not home._titles_pending.isVisible()
    assert not home._title_list.isVisible()


# --- the drive picker -----------------------------------------------------


def test_drive_picker_shown_for_several_drives(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_drives(["E:\\", "F:\\"])
    assert home._drive_picker.isVisible()
    assert home._drive_picker.count() == 2


def test_drive_picker_hidden_for_one_drive(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_drives(["E:\\"])
    assert not home._drive_picker.isVisible()


def test_drive_selected_emits_the_drive(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_drives(["E:\\", "F:\\"])
    emitted: list[str] = []
    home.drive_selected.connect(emitted.append)
    home._drive_picker.setCurrentIndex(1)
    assert emitted == ["F:\\"]


def test_set_drives_selects_the_named_drive(qtbot: QtBot) -> None:
    """C4: set_drives selects ``selected`` when it is listed, and selects
    nothing when it is missing or not given — and never emits while it
    rebuilds, so a re-selection cannot start another scan."""
    home = make_home(qtbot)
    emitted: list[str] = []
    home.drive_selected.connect(emitted.append)
    home.set_drives(["E:\\", "F:\\"], selected="F:\\")
    assert home._drive_picker.currentText() == "F:\\"
    home.set_drives(["E:\\", "F:\\"], selected="D:\\")  # not among them
    assert home._drive_picker.currentIndex() == -1
    home.set_drives(["E:\\", "F:\\"])  # nothing asked for: nothing selected
    assert home._drive_picker.currentIndex() == -1
    assert emitted == []


# --- scan errors (FIXES C5) --------------------------------------------------


def test_scan_error_shows_and_clears(qtbot: QtBot) -> None:
    """C5: the home page shows why a scan failed, and the next scan or a
    disc on screen clears it."""
    home = make_home(qtbot)
    assert home._scan_error.isHidden()
    home.set_scan_error("The disc could not be read.")
    assert home._scan_error.text() == "The disc could not be read."
    assert not home._scan_error.isHidden()
    home.set_scanning(True)  # a new scan starts: the old error is gone
    assert home._scan_error.isHidden()
    home.set_scan_error("again")
    home.set_disc(make_disc())  # a disc on screen: no error page
    assert home._scan_error.isHidden()


# --- intent signals -------------------------------------------------------


def test_open_buttons_emit(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    folder: list[bool] = []
    iso: list[bool] = []
    home.open_folder_requested.connect(lambda: folder.append(True))
    home.open_iso_requested.connect(lambda: iso.append(True))
    home._open_folder_button.click()
    home._open_iso_button.click()
    assert folder == [True]
    assert iso == [True]


def test_play_start_over_and_menu_emit(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    home.set_disc(make_disc(menu=MenuKind.HDMV, titles=(make_title(),)))
    home.set_resume(3735.0)  # shows the Start over button
    play: list[bool] = []
    over: list[bool] = []
    menu: list[bool] = []
    home.play_requested.connect(lambda: play.append(True))
    home.start_over_requested.connect(lambda: over.append(True))
    home.menu_requested.connect(lambda: menu.append(True))
    home._play_button.click()
    home._start_over_button.click()
    home._menu_button.click()
    assert play == [True]
    assert over == [True]
    assert menu == [True]


def test_settings_button_emits(qtbot: QtBot) -> None:
    home = make_home(qtbot)
    fired: list[bool] = []
    home.settings_requested.connect(lambda: fired.append(True))
    home._settings_button.click()
    assert fired == [True]
