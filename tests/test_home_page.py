"""Tests for the home screen (PLAN.md section 8.4).

The home page is a view: these tests drive its state methods and check the
rendered state and the intent signals it emits. No player, disc or libmpv is
needed.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QSize
from PySide6.QtWidgets import QApplication, QLabel, QWidget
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
from windowsbluray.ui import theme
from windowsbluray.ui.check_box import VisibleCheckBox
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
    # UPDATE2 D3: the text says Java could not be started, and points at
    # "All titles" — the same wording the BD-J notice in errors.py uses.
    assert home._bdj_message.text() == (
        "This disc's menu needs Java, which could not be started. Use All titles instead."
    )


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


def test_title_line_uses_the_singular_for_one_chapter(qtbot: QtBot) -> None:
    """E4: a title with a single chapter says "1 chapter", not "1 chapters"."""
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(playlist=800, chapters=1),)))
    home._all_titles_button.click()
    line = home._title_list.item(0).text()
    assert "1 chapter" in line
    assert "1 chapters" not in line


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


# --- Phase 15, FIXES E1: the empty page is centred -------------------------


def test_open_buttons_are_centred(qtbot: QtBot) -> None:
    """E1: "Open folder" and "Open ISO" sat at the far left under the
    centred icon; the pair must be centred on the empty page."""
    home = make_home(qtbot)
    home.resize(1100, 700)  # the stretch only shows at a realistic width
    qtbot.waitExposed(home)
    page = home._stack.widget(0)
    folder = home._open_folder_button
    iso = home._open_iso_button
    left_gap = folder.x()
    right_gap = page.width() - (iso.x() + iso.width())
    assert left_gap > 4 * theme.SPACING  # not hugging the left edge any more
    assert abs(left_gap - right_gap) <= 2  # equal gaps: the pair is centred
    centre = (folder.x() + iso.x() + iso.width()) / 2
    assert abs(centre - page.width() / 2) <= 2


# --- Phase 15, FIXES E2 and E3: the disc page is a grouped, compact column --


def _pos(widget: QWidget, reference: QWidget, bottom: bool = False) -> int:
    """The widget's top (or bottom) edge in ``reference`` coordinates."""
    point = widget.mapTo(reference, QPoint(0, widget.height() if bottom else 0))
    return point.y()


def test_disc_page_content_is_a_compact_centred_group(qtbot: QtBot) -> None:
    """E2: the name, facts and buttons were stretched over the full height
    with large gaps. They form one compact group, 8 to 16 px apart, and the
    group is vertically centred while the title list is closed."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    qtbot.waitExposed(home)
    page = home._stack.widget(1)
    name = home._disc_name
    facts = home._facts
    play = home._play_button
    titles = home._all_titles_button
    top = _pos(name, page)
    bottom = _pos(titles, page, bottom=True)
    # Grouped: the whole column is compact, not spread over the page.
    assert bottom - top < page.height() // 2
    # The members sit 8 to 16 px apart.
    for gap in (
        _pos(facts, page) - _pos(name, page, bottom=True),
        _pos(play, page) - _pos(facts, page, bottom=True),
        _pos(titles, page) - _pos(play, page, bottom=True),
    ):
        assert theme.SPACING <= gap <= 2 * theme.SPACING
    # Centred while the title list is closed.
    assert abs((top + bottom) / 2 - page.height() / 2) <= 2 * theme.SPACING


def test_disc_page_group_sits_at_the_top_when_the_titles_open(qtbot: QtBot) -> None:
    """E2: with the title list open, the group moves to the top and the
    list follows it, instead of everything staying centred."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    qtbot.waitExposed(home)
    home._all_titles_button.click()
    QApplication.processEvents()  # the layout runs on the next event-loop pass
    page = home._stack.widget(1)
    name = home._disc_name
    assert home._title_list.isVisible()
    assert _pos(name, page) <= 2 * theme.SPACING  # at the top, not centred
    assert _pos(home._title_list, page) >= _pos(name, page, bottom=True)


def test_disc_menu_and_all_titles_share_one_row_at_natural_width(qtbot: QtBot) -> None:
    """E3: "Disc menu" and "All titles" stretched across the window. They
    get their natural width and sit together in one row, below the main
    button's row."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    qtbot.waitExposed(home)
    page = home._stack.widget(1)
    menu = home._menu_button
    titles = home._all_titles_button
    play = home._play_button
    assert menu.y() == titles.y()  # one row
    assert menu.height() == titles.height()
    assert menu.y() > play.y() + play.height()  # below the main button's row
    assert menu.width() < page.width() // 2  # natural width, not stretched
    assert titles.width() < page.width() // 2


# --- Phase 15, FIXES E4: the title list and its check box ------------------


@pytest.fixture
def themed(qapp: QApplication) -> Iterator[None]:
    """The real application stylesheet, restored afterwards (as in
    tests/test_visual.py)."""
    qapp.setStyleSheet(theme.stylesheet())
    yield
    qapp.setStyleSheet("")


def _is_bg(rgb: tuple[int, int, int]) -> bool:
    """True for a pixel of the window background colour."""
    return all(abs(channel - base) <= 5 for channel, base in zip(rgb, theme.BG_RGB, strict=True))


def test_title_rows_are_at_least_36_px_high(qtbot: QtBot, themed: None) -> None:
    """E4: the title rows were cramped. Each rendered row is at least
    36 px high."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    home._all_titles_button.click()
    QApplication.processEvents()
    item = home._title_list.item(0)
    rect = home._title_list.visualItemRect(item)
    assert rect.height() >= theme.CONTROL_MIN_HEIGHT


def test_title_text_keeps_12_px_side_padding(qtbot: QtBot, themed: None) -> None:
    """E4: the row text hugged the list edge. It keeps 12 px of side
    padding, measured on the rendered row."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    home._all_titles_button.click()
    QApplication.processEvents()
    grab = home._title_list.grab().toImage()
    text_xs = [
        x
        for x in range(grab.width())
        for y in range(grab.height())
        if not _is_bg(grab.pixelColor(x, y).getRgb()[:3])
        and all(channel > 180 for channel in grab.pixelColor(x, y).getRgb()[:3])
    ]
    assert text_xs  # the row is rendered at all
    assert min(text_xs) >= 12


def test_show_short_is_the_visible_check_box(qtbot: QtBot) -> None:
    """E4: the "Show short titles" box was almost invisible. The home
    page uses the check box with the drawn indicator (its pixels are
    tested in tests/test_check_box.py)."""
    home = make_home(qtbot)
    assert isinstance(home._show_short, VisibleCheckBox)


def test_settings_button_draws_a_24px_icon(qtbot: QtBot) -> None:
    """E5: the settings icon drew at about 12 px; the button sets a
    24 px icon size like the playback controls."""
    home = make_home(qtbot)
    assert home._settings_button.iconSize() == QSize(24, 24)


# --- Phase 15, FIXES E6: the startup focus ----------------------------------


def test_startup_focus_is_on_the_main_button(qtbot: QtBot) -> None:
    """E6: the settings button held the focus ring at startup because it
    is the first widget in the tab order. The main button holds it
    instead: "Open folder" with no disc, "Play movie" with one."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.show()
    QApplication.processEvents()
    assert home.focusWidget() is home._open_folder_button
    home.set_disc(make_disc(titles=(make_title(),)))
    QApplication.processEvents()
    assert home.focusWidget() is home._play_button


# --- Phase 24, UPDATE3 B8: the preparation line ----------------------------


def test_the_prepared_line_shows_its_three_states(qtbot: QtBot) -> None:
    """B8: the secondary line below the buttons shows "Getting the disc
    ready...", "Ready to play", or nothing. All buttons stay enabled."""
    home = make_home(qtbot)
    home.set_disc(make_disc(titles=(make_title(),)))
    home.set_prepared("opening")
    assert home._prepared_line.text() == "Getting the disc ready..."
    home.set_prepared("ready")
    assert home._prepared_line.text() == "Ready to play"
    home.set_prepared("")
    assert home._prepared_line.text() == ""
    for state in ("opening", "ready", ""):
        home.set_prepared(state)
        assert home._play_button.isEnabled()
        assert home._menu_button.isEnabled()
        assert home._all_titles_button.isEnabled()


def test_the_prepared_line_sits_below_the_buttons(qtbot: QtBot) -> None:
    """B8: the line is below the buttons."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    qtbot.waitExposed(home)
    menu = home._menu_button
    line = home._prepared_line
    assert line.y() >= menu.y() + menu.height()


def test_the_prepared_line_keeps_its_height_when_empty(qtbot: QtBot, themed: None) -> None:
    """B8: the line keeps its height when empty, so that nothing jumps,
    and it is never hidden."""
    home = make_home(qtbot)
    home.resize(1100, 700)
    home.set_disc(make_disc(titles=(make_title(),)))
    qtbot.waitExposed(home)
    QApplication.processEvents()
    home.set_prepared("ready")
    QApplication.processEvents()
    assert home._prepared_line.isVisible()
    height = home._prepared_line.height()
    assert height > 0
    home.set_prepared("")
    QApplication.processEvents()
    assert home._prepared_line.isVisible()
    assert home._prepared_line.height() == height  # nothing jumps


@pytest.mark.parametrize("shift", [-2, 0, 3])
def test_the_prepared_line_height_does_not_depend_on_the_font(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, shift: int
) -> None:
    """Qt measures an empty label by the line spacing and a filled one by its
    text. With Windows fonts these differ by a pixel, so force a difference."""
    original = QLabel.sizeHint

    def size_hint(self: QLabel) -> QSize:
        hint = original(self)
        return hint if self.text() else QSize(hint.width(), hint.height() + shift)

    monkeypatch.setattr(QLabel, "sizeHint", size_hint)
    home = make_home(qtbot)
    heights = set()
    for state in ("", "opening", "ready", ""):
        home.set_prepared(state)
        heights.add(home._prepared_line.sizeHint().height())
        heights.add(home._prepared_line.minimumSizeHint().height())
    assert len(heights) == 1
