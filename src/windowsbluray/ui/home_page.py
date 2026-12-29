"""The home screen (PLAN.md section 8.4).

Shows one of three states: no disc ("Insert a Blu-ray disc" with Open folder /
Open ISO), scanning ("Reading disc..."), or a disc that is present with its
name, a one-line fact summary, Play / Resume, Disc menu and an expandable list
of every title. The home page is a view: it renders state and emits intent
signals, and the main window decides what the player does.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpacerItem,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from windowsbluray import timefmt
from windowsbluray.disc.models import DiscInfo, MenuKind, Title
from windowsbluray.disc.scanner import visible_titles
from windowsbluray.ui import icons, theme
from windowsbluray.ui.check_box import VisibleCheckBox

NO_DISC_MESSAGE = "Insert a Blu-ray disc"
SCANNING_MESSAGE = "Reading disc..."
BDJ_NEEDS_JAVA = "This disc's menu needs Java, which could not be started. Use All titles instead."
# FIXES B8: an ISO disc has no titles until the player loads it and the
# editions arrive; until then the title list explains itself.
TITLES_PENDING_MESSAGE = "Titles appear after you start playback"
# UPDATE3 B8: the secondary line below the buttons tells the user when a
# disc is being opened in the background and when it is ready.
PREPARING_MESSAGE = "Getting the disc ready..."
PREPARED_MESSAGE = "Ready to play"


class _SteadyLine(QLabel):
    """A one-line label with the same height for every text, also when empty.

    Qt measures an empty label by the line spacing of the font and a filled
    one by its text; with some fonts these differ by a pixel (UPDATE3 B8).
    """

    def __init__(self, texts: tuple[str, ...]) -> None:
        super().__init__()
        self._texts = texts

    def _steady(self, hint: QSize) -> QSize:
        metrics = self.fontMetrics()
        heights = [metrics.lineSpacing(), metrics.height()]
        heights.extend(metrics.size(0, text).height() for text in self._texts)
        margins = self.contentsMargins()
        return QSize(hint.width(), max(heights) + margins.top() + margins.bottom())

    def sizeHint(self) -> QSize:
        return self._steady(super().sizeHint())

    def minimumSizeHint(self) -> QSize:
        return self._steady(super().minimumSizeHint())


class HomePage(QWidget):
    """The disc-picker home screen. Emits intent signals; holds no player."""

    open_folder_requested = Signal()
    open_iso_requested = Signal()
    play_requested = Signal()
    start_over_requested = Signal()
    menu_requested = Signal()
    title_activated = Signal(object)  # a Title
    drive_selected = Signal(str)
    settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._info: DiscInfo | None = None
        self._scanning = False
        self._resume_position: float | None = None
        self._drives: list[str] = []
        self._titles: list[Title] = []
        self.bdj_ready = False
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        margin = theme.SPACING * 3
        root.setContentsMargins(margin, theme.SPACING * 2, margin, theme.SPACING * 2)
        root.setSpacing(theme.SPACING * 2)

        top = QHBoxLayout()
        self._drive_picker = QComboBox()
        self._drive_picker.setVisible(False)
        self._drive_picker.currentIndexChanged.connect(self._on_drive_changed)
        top.addWidget(self._drive_picker)
        top.addStretch(1)
        self._settings_button = QToolButton()
        self._settings_button.setIcon(icons.icon("settings", 24, theme.TEXT_DIM))
        self._settings_button.setIconSize(QSize(24, 24))  # FIXES E5
        self._settings_button.setAccessibleName("Settings")
        self._settings_button.setToolTip("Settings")
        self._settings_button.clicked.connect(self.settings_requested)
        top.addWidget(self._settings_button)
        root.addLayout(top)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_empty_page())
        self._stack.addWidget(self._build_disc_page())
        root.addWidget(self._stack, 1)

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(theme.SPACING * 2)
        layout.addStretch(1)
        self._empty_icon = QLabel()
        self._empty_icon.setPixmap(icons.pixmap("disc", 96, theme.TEXT_DIM))
        self._empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty_icon)
        self._empty_message = QLabel(NO_DISC_MESSAGE)
        self._empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty_message)
        # FIXES C5: a failed scan shows why, above the Open buttons.
        self._scan_error = QLabel()
        self._scan_error.setProperty("role", "error")
        self._scan_error.setWordWrap(True)
        self._scan_error.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scan_error.setVisible(False)
        layout.addWidget(self._scan_error)
        # FIXES E1: the pair is centred under the icon, not at the left edge.
        self._open_row = QHBoxLayout()
        self._open_row.addStretch(1)
        self._open_folder_button = QPushButton("Open folder")
        self._open_folder_button.clicked.connect(self.open_folder_requested)
        self._open_iso_button = QPushButton("Open ISO")
        self._open_iso_button.clicked.connect(self.open_iso_requested)
        self._open_row.addWidget(self._open_folder_button)
        self._open_row.addWidget(self._open_iso_button)
        self._open_row.addStretch(1)
        layout.addLayout(self._open_row)
        layout.addStretch(1)
        return page

    def _build_disc_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.SPACING)
        # FIXES E2: the content is one compact group. Two stretch items
        # absorb the empty space — while the title list is closed they
        # centre the group vertically, and while it is open they are
        # removed, so the group sits at the top with the list below it.
        self._disc_layout = layout

        group = QWidget()
        self._disc_group = group
        glayout = QVBoxLayout(group)
        glayout.setContentsMargins(0, 0, 0, 0)
        glayout.setSpacing(theme.SPACING * 2)  # 16 px, inside the 8-16 range
        self._disc_name = QLabel()
        self._disc_name.setProperty("role", "discName")
        glayout.addWidget(self._disc_name)
        self._facts = QLabel()
        self._facts.setProperty("role", "facts")
        glayout.addWidget(self._facts)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SPACING)
        self._play_button = QPushButton("Play movie")
        self._play_button.setProperty("role", "primary")
        self._play_button.clicked.connect(self.play_requested)
        self._start_over_button = QPushButton("Start over")
        self._start_over_button.setVisible(False)
        self._start_over_button.clicked.connect(self.start_over_requested)
        actions.addWidget(self._play_button)
        actions.addWidget(self._start_over_button)
        actions.addStretch(1)
        glayout.addLayout(actions)

        # FIXES E3: "Disc menu" and "All titles" keep their natural width
        # and share one row below the main button's row, instead of
        # stretching across the whole window.
        secondary = QHBoxLayout()
        secondary.setSpacing(theme.SPACING)
        self._menu_button = QPushButton("Disc menu")
        self._menu_button.clicked.connect(self.menu_requested)
        secondary.addWidget(self._menu_button)
        self._all_titles_button = QPushButton("All titles")
        self._all_titles_button.setCheckable(True)
        self._all_titles_button.toggled.connect(self._on_all_titles_toggled)
        secondary.addWidget(self._all_titles_button)
        secondary.addStretch(1)
        glayout.addLayout(secondary)

        # UPDATE3 B8: the preparation line sits below the buttons. It is
        # never hidden, so it keeps its height when empty and nothing jumps.
        self._prepared_line = _SteadyLine((PREPARING_MESSAGE, PREPARED_MESSAGE))
        self._prepared_line.setProperty("role", "secondary")
        glayout.addWidget(self._prepared_line)

        self._bdj_message = QLabel(BDJ_NEEDS_JAVA)
        self._bdj_message.setProperty("role", "secondary")
        self._bdj_message.setWordWrap(True)
        self._bdj_message.setVisible(False)
        glayout.addWidget(self._bdj_message)

        # FIXES E4: the check box draws its own clearly visible indicator.
        self._show_short = VisibleCheckBox("Show short titles")
        self._show_short.setVisible(False)
        self._show_short.toggled.connect(self._on_show_short_toggled)
        glayout.addWidget(self._show_short)

        layout.addWidget(group)
        self._title_list = QListWidget()
        self._title_list.setVisible(False)
        self._title_list.itemActivated.connect(self._on_title_activated)
        layout.addWidget(self._title_list)
        # FIXES B8: shown instead of the list while a disc without titles
        # (an ISO before its first playback) has nothing to list yet.
        self._titles_pending = QLabel(TITLES_PENDING_MESSAGE)
        self._titles_pending.setProperty("role", "secondary")
        self._titles_pending.setWordWrap(True)
        self._titles_pending.setVisible(False)
        layout.addWidget(self._titles_pending)
        self._set_disc_stretches(closed=True)
        return page

    def _set_disc_stretches(self, closed: bool) -> None:
        """FIXES E2: put the two stretch items around the group while the
        title list is closed (they centre it), or remove them while it is
        open (the group then sits at the top, the list fills below)."""
        layout = self._disc_layout
        for index in reversed(range(layout.count())):
            if isinstance(layout.itemAt(index), QSpacerItem):
                layout.takeAt(index)
        if closed:
            layout.insertStretch(0, 1)
            layout.insertStretch(layout.indexOf(self._disc_group) + 1, 1)

    # --- public state -----------------------------------------------------

    def set_disc(self, info: DiscInfo | None) -> None:
        self._info = info
        if info is None:
            self._resume_position = None
        self._scan_error.setVisible(False)  # FIXES C5: a disc has no error
        self._all_titles_button.setChecked(False)
        self._refresh()

    def set_scanning(self, scanning: bool) -> None:
        self._scanning = scanning
        if scanning:
            self._scan_error.setVisible(False)  # FIXES C5: a new scan replaces
        self._refresh()

    def set_scan_error(self, message: str) -> None:
        """FIXES C5: show why a scan failed, above the Open buttons."""
        self._scan_error.setText(message)
        self._scan_error.setVisible(bool(message))

    def set_resume(self, position: float | None) -> None:
        self._resume_position = position
        self._refresh()

    def set_prepared(self, state: str) -> None:
        """UPDATE3 B8: the secondary line below the buttons. ``"opening"``
        and ``"ready"`` show their message; anything else shows nothing.
        The line is never hidden, so it keeps its height and nothing jumps.
        All buttons stay enabled in every state."""
        if state == "opening":
            text = PREPARING_MESSAGE
        elif state == "ready":
            text = PREPARED_MESSAGE
        else:
            text = ""
        self._prepared_line.setText(text)

    def set_drives(self, drives: list[str], selected: str | None = None) -> None:
        """Fill the drive picker and select ``selected`` when it is listed.

        FIXES C4: the picker lists the drives that hold a disc, and its
        selection follows the disc on screen. Signals stay blocked while it
        is rebuilt, so re-selecting never starts another scan.
        """
        self._drives = list(drives)
        self._drive_picker.blockSignals(True)
        self._drive_picker.clear()
        self._drive_picker.addItems(self._drives)
        index = -1
        if selected is not None and selected in self._drives:
            index = self._drives.index(selected)
        self._drive_picker.setCurrentIndex(index)
        self._drive_picker.blockSignals(False)
        self._drive_picker.setVisible(len(self._drives) > 1)

    # --- rendering --------------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # FIXES E6: the settings button is the first widget in the tab
        # order, so it would own the startup focus ring; the main button
        # of the shown page takes it instead.
        self._focus_main_button()

    def _focus_main_button(self) -> None:
        """FIXES E6: focus the main button of the shown page — "Open
        folder" on the empty page, "Play movie" on the disc page."""
        if self._stack.currentIndex() == 0:
            if self._open_folder_button.isVisible():
                self._open_folder_button.setFocus()
        elif self._stack.currentIndex() == 1:
            self._play_button.setFocus()

    def _refresh(self) -> None:
        if self._scanning:
            self._stack.setCurrentIndex(0)
            self._empty_message.setText(SCANNING_MESSAGE)
            self._open_folder_button.setVisible(False)
            self._open_iso_button.setVisible(False)
            return
        if self._info is None:
            self._stack.setCurrentIndex(0)
            self._empty_message.setText(NO_DISC_MESSAGE)
            self._open_folder_button.setVisible(True)
            self._open_iso_button.setVisible(True)
            self._focus_main_button()
            return
        info = self._info
        self._stack.setCurrentIndex(1)
        self._disc_name.setText(info.name)
        facts = self._facts_line(info)
        self._facts.setText(facts)
        self._facts.setVisible(bool(facts))
        if self._resume_position is not None and self._resume_position > 0:
            self._play_button.setText(f"Resume at {timefmt.format_time(self._resume_position)}")
            self._start_over_button.setVisible(True)
        else:
            self._play_button.setText("Play movie")
            self._start_over_button.setVisible(False)
        self._refresh_menu(info)
        self._focus_main_button()

    def _refresh_menu(self, info: DiscInfo) -> None:
        if info.menu is MenuKind.NONE:
            self._menu_button.setVisible(False)
            self._bdj_message.setVisible(False)
            return
        self._menu_button.setVisible(True)
        if info.menu is MenuKind.BDJ and not self.bdj_ready:
            self._menu_button.setEnabled(False)
            self._bdj_message.setVisible(True)
        else:
            self._menu_button.setEnabled(True)
            self._bdj_message.setVisible(False)

    def _main_title(self, info: DiscInfo) -> Title | None:
        if not info.titles:
            return None
        return max(info.titles, key=lambda title: title.duration)

    def _facts_line(self, info: DiscInfo) -> str:
        facts: list[str] = []
        if info.is_uhd:
            facts.append("4K UHD")
        main = self._main_title(info)
        if main is not None:
            if main.video:
                dynamic = main.video[0].dynamic_range
                if dynamic and dynamic != "SDR":
                    facts.append(dynamic)
            if main.duration > 0:
                facts.append(timefmt.format_duration(main.duration))
        return " · ".join(facts)

    def _title_line(self, title: Title) -> str:
        parts = [timefmt.format_duration(title.duration)]
        if title.video:
            parts.append(title.video[0].resolution)
        if title.audio:
            audio = title.audio[0]
            parts.append(f"{audio.codec} {audio.channels}".strip())
        if title.chapters:
            # FIXES B8: titles built from an ISO's editions carry no chapter
            # information; an unknown part is left out, never shown as 0.
            # FIXES E4: a single chapter is singular.
            count = len(title.chapters)
            parts.append(f"{count} chapter" if count == 1 else f"{count} chapters")
        parts.append(f"#{title.playlist:05d}")
        return " · ".join(parts)

    def _rebuild_list(self) -> None:
        self._title_list.clear()
        self._titles = []
        if self._info is None:
            return
        self._titles = visible_titles(self._info.titles, self._show_short.isChecked())
        for title in self._titles:
            # FIXES E4: the stylesheet (theme.py) keeps every row at least
            # 36 px high with 12 px of side padding.
            self._title_list.addItem(self._title_line(title))

    # --- handlers ---------------------------------------------------------

    def _on_drive_changed(self, index: int) -> None:
        if 0 <= index < len(self._drives):
            self.drive_selected.emit(self._drives[index])

    def _on_all_titles_toggled(self, checked: bool) -> None:
        if checked:
            self._rebuild_list()
        # FIXES B8: a disc without titles shows the pending message instead
        # of an empty list; the "Show short titles" box needs titles too.
        has_titles = bool(self._titles)
        self._title_list.setVisible(checked and has_titles)
        self._titles_pending.setVisible(checked and not has_titles)
        self._show_short.setVisible(checked and has_titles)
        # FIXES E2: the stretches centre the group while the list is closed
        # and are removed while it is open, so the group sits at the top.
        self._set_disc_stretches(closed=not checked)

    def _on_show_short_toggled(self, _checked: bool) -> None:
        self._rebuild_list()

    def _on_title_activated(self, item: QListWidgetItem) -> None:
        row = self._title_list.row(item)
        if 0 <= row < len(self._titles):
            self.title_activated.emit(self._titles[row])
