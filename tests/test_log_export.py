"""Tests for the log export (UPDATE3 Part D).

D3's redaction is the foundation: everything that goes into the ZIP — the
log contents and ``info.txt`` — passes through it. The tests use invented
names only, and every Windows ``Users`` path is built from parts, because
``tools/check_public.py`` rejects such literals in any file (D3 says so).
"""

from __future__ import annotations

import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from windowsbluray import log_export, paths, runtime
from windowsbluray.settings import Settings

# --- D3: the pure redaction --------------------------------------------------

SEP = "\\"
USER = "zaphod"
COMPUTER = "hartnell"
# Built from parts on purpose: a literal "C:\Users\zaphod" in a file would
# trip tools/check_public.py, which bans Windows home directory paths.
USERS = "Users"
HOME = "C:" + SEP + USERS + SEP + USER


@pytest.fixture(autouse=True)
def hermetic_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the data folder — and ``paths.libs_dir()`` — inside the temp folder."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


def win_path(*parts: str, sep: str = SEP) -> str:
    return sep.join(parts)


def test_home_folder_is_replaced() -> None:
    text = f"opened {HOME}{SEP}Documents{SEP}movie.mkv"
    assert log_export.redact(text, USER, COMPUTER, HOME) == (
        f"opened [home]{SEP}Documents{SEP}movie.mkv"
    )


def test_home_folder_is_case_insensitive() -> None:
    text = "path " + win_path("c:", "users", "ZAPHOD", "x.txt")
    assert log_export.redact(text, USER, COMPUTER, HOME) == "path [home]" + SEP + "x.txt"


def test_home_with_forward_slashes_is_replaced() -> None:
    text = "opened " + HOME.replace(SEP, "/") + "/Documents/movie.mkv"
    assert log_export.redact(text, USER, COMPUTER, HOME) == "opened [home]/Documents/movie.mkv"


def test_home_with_doubled_backslashes_is_replaced() -> None:
    # A JSON-escaped log carries every separator doubled.
    text = "path " + HOME.replace(SEP, SEP + SEP) + SEP + "x.txt"
    assert log_export.redact(text, USER, COMPUTER, HOME) == "path [home]" + SEP + "x.txt"


def test_a_longer_home_folder_is_not_replaced_partly() -> None:
    # The home rule needs a boundary: "zaphoderson" is another folder, and
    # the Users-folder rule does not apply because this home is not under
    # Users, so the line stays untouched.
    home = win_path("D:", "Media", USER)
    text = win_path("D:", "Media", "zaphoderson", "x.txt")
    assert log_export.redact(text, USER, COMPUTER, home) == text


def test_user_name_is_replaced_as_a_whole_word() -> None:
    assert log_export.redact("login zaphod ok", USER, COMPUTER, HOME) == "login [user] ok"


def test_user_name_replacement_is_case_insensitive() -> None:
    assert log_export.redact("login ZAPHOD ok", USER, COMPUTER, HOME) == "login [user] ok"


def test_user_name_inside_a_bigger_word_is_kept() -> None:
    assert log_export.redact("zaphoderson xzaphod", USER, COMPUTER, HOME) == ("zaphoderson xzaphod")


def test_names_shorter_than_three_characters_are_kept() -> None:
    assert log_export.redact("user al on pc", "al", "pc", HOME) == "user al on pc"


def test_computer_name_is_replaced() -> None:
    assert log_export.redact("share on hartnell", USER, COMPUTER, HOME) == ("share on [computer]")


def test_any_users_folder_name_becomes_user() -> None:
    text = win_path("C:", "Users", "alice", "file.txt")
    assert log_export.redact(text, USER, COMPUTER, HOME) == win_path(
        "C:", "Users", "[user]", "file.txt"
    )


def test_users_folder_name_with_spaces_is_replaced() -> None:
    text = win_path("C:", "Users", "Jan Van Der Berg", "x")
    assert log_export.redact(text, USER, COMPUTER, HOME) == win_path("C:", "Users", "[user]", "x")


def test_users_folder_match_is_case_insensitive() -> None:
    text = win_path("d:", "USERS", "alice")
    assert log_export.redact(text, USER, COMPUTER, HOME) == win_path("d:", "USERS", "[user]")


def test_users_folder_with_forward_slashes_is_replaced() -> None:
    text = win_path("C:", "Users", "alice", "x", sep="/")
    assert log_export.redact(text, USER, COMPUTER, HOME) == win_path(
        "C:", "Users", "[user]", "x", sep="/"
    )


def test_users_folder_in_a_unc_path_is_replaced() -> None:
    text = SEP * 2 + win_path("server", "share", USERS, "alice")
    assert log_export.redact(text, USER, COMPUTER, HOME) == (
        SEP * 2 + win_path("server", "share", USERS, "[user]")
    )


def test_drive_id_is_replaced() -> None:
    text = "opened (id=0123ABCDEF456789)"
    assert log_export.redact(text, USER, COMPUTER, HOME) == "opened (id=[drive])"


def test_drive_id_needs_eight_hex_digits() -> None:
    assert log_export.redact("id=0123AB", USER, COMPUTER, HOME) == "id=0123AB"
    assert log_export.redact("id=0123ABCD", USER, COMPUTER, HOME) == "id=[drive]"


def test_drive_id_is_case_insensitive() -> None:
    assert log_export.redact("id=0123abcdef456789", USER, COMPUTER, HOME) == "id=[drive]"


def test_one_line_with_everything_redacted() -> None:
    text = (
        f"cannot open {HOME}{SEP}Videos{SEP}movie.mkv for zaphod on hartnell (id=0123ABCDEF456789)"
    )
    expected = (
        "cannot open [home]" + SEP + "Videos" + SEP + "movie.mkv "
        "for [user] on [computer] (id=[drive])"
    )
    assert log_export.redact(text, USER, COMPUTER, HOME) == expected


def test_unrelated_text_is_untouched() -> None:
    text = "2026-12-29 10:00 playback started"
    assert log_export.redact(text, USER, COMPUTER, HOME) == text


# --- D2: the contents of info.txt -------------------------------------------


def make_log_files() -> list[log_export.LogFile]:
    return [
        log_export.LogFile("app.log", "saved", "a log line"),
        log_export.LogFile("mpv.log", "missing"),
    ]


def test_info_text_holds_every_required_part() -> None:
    text = log_export.build_info_text(
        app_version="0.1.0",
        windows_version="Windows-11-10.0.26100-SP0",
        components=[
            ("libmpv", "found"),
            ("AACS library", "not found"),
            ("Java menus", "could not be loaded"),
        ],
        mmbd="in the libs folder",
        settings=Settings(audio_language="en", quality="performance"),
        log_files=make_log_files(),
    )
    assert "App version: 0.1.0" in text
    assert "Windows version: Windows-11-10.0.26100-SP0" in text
    assert "libmpv: found" in text
    assert "AACS library: not found" in text
    assert "Java menus: could not be loaded" in text
    assert "libmmbd64.dll: in the libs folder" in text
    assert "quality: performance" in text
    assert "audio_language: en" in text
    assert "app.log: saved" in text
    assert "mpv.log: missing" in text


def test_component_states_have_no_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    """D2: the rows say found, not found or "could not be loaded" — never a path."""
    monkeypatch.setattr(
        runtime,
        "status",
        lambda settings: [
            runtime.ComponentStatus("libmpv", True, "/opt/libmpv-2.dll"),
            runtime.ComponentStatus("AACS library", False),
            runtime.ComponentStatus("Key file", True, "", "load failed"),
        ],
    )
    states = log_export.component_states(Settings())
    assert states == [
        ("libmpv", "found"),
        ("AACS library", "not found"),
        ("Key file", "could not be loaded"),
    ]


def test_settings_lines_leave_out_the_key_file_and_the_geometry() -> None:
    settings = Settings(key_file="somewhere", window_geometry="geometry", volume=80)
    lines = log_export.settings_lines(settings)
    assert "volume: 80" in lines
    assert not any(line.startswith("key_file") for line in lines)
    assert not any(line.startswith("window_geometry") for line in lines)


def test_read_log_returns_the_content(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_text("hello", encoding="utf-8")
    entry = log_export.read_log(path)
    assert (entry.name, entry.status, entry.content) == ("app.log", "saved", "hello")


def test_a_missing_log_is_named_missing(tmp_path: Path) -> None:
    entry = log_export.read_log(tmp_path / "mpv.log")
    assert entry.status == "missing"
    assert entry.content == ""


def test_a_locked_log_is_named_locked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D2: a log the app or mpv still holds open is named in info.txt.
    The lock is faked, because Windows CI must not depend on file modes."""
    path = tmp_path / "app.log"
    path.write_text("hello", encoding="utf-8")

    def locked(_path: Path) -> str:
        raise PermissionError("the process cannot access the file")

    monkeypatch.setattr(log_export, "_read_text_file", locked)
    entry = log_export.read_log(path)
    assert entry.status == "locked"
    assert entry.content == ""


def test_collect_logs_adds_the_previous_log_only_when_present(tmp_path: Path) -> None:
    (tmp_path / "app.log").write_text("a", encoding="utf-8")
    assert [entry.name for entry in log_export.collect_logs(tmp_path)] == [
        "app.log",
        "mpv.log",
    ]
    (tmp_path / "mpv.previous.log").write_text("p", encoding="utf-8")
    assert [entry.name for entry in log_export.collect_logs(tmp_path)] == [
        "app.log",
        "mpv.log",
        "mpv.previous.log",
    ]


def test_mmbd_location_reports_presence_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "app_dir", lambda: tmp_path)
    monkeypatch.delenv("SystemRoot", raising=False)
    assert log_export.mmbd_location() == "not found"
    beside = tmp_path / "libmmbd64.dll"
    beside.write_bytes(b"x")
    assert log_export.mmbd_location() == "beside the exe"
    beside.unlink()
    in_libs = paths.libs_dir() / "libmmbd64.dll"
    in_libs.parent.mkdir(parents=True, exist_ok=True)
    in_libs.write_bytes(b"x")
    assert log_export.mmbd_location() == "in the libs folder"
    in_libs.unlink()
    system = tmp_path / "windows"
    (system / "System32").mkdir(parents=True)
    (system / "System32" / "libmmbd64.dll").write_bytes(b"x")
    monkeypatch.setenv("SystemRoot", str(system))
    assert log_export.mmbd_location() == "in the Windows system folder"
    (system / "System32" / "libmmbd64.dll").rename(system / "System32" / "libaacs.dll")
    assert log_export.mmbd_location() == "in the Windows system folder as libaacs.dll"


# --- D1: writing the ZIP ------------------------------------------------------


def test_suggested_zip_name_has_the_fixed_shape() -> None:
    assert log_export.suggested_zip_name(datetime(2026, 12, 29, 15, 30)) == (
        "WindowsBluRay-logs-20261229-1530.zip"
    )
    # The name itself never carries a user name (D3).
    assert USER not in log_export.suggested_zip_name()


def test_export_writes_a_zip_with_redacted_logs_and_info() -> None:
    logs = paths.logs_dir()
    (logs / "app.log").write_text(
        f"opened {HOME}{SEP}x.txt for zaphod (id=0123ABCDEF456789)", encoding="utf-8"
    )
    (logs / "mpv.log").write_text("mpv line", encoding="utf-8")
    (logs / "mpv.previous.log").write_text("previous line", encoding="utf-8")
    target = paths.data_dir().parent / "out.zip"
    result = log_export.export_logs(target, Settings(), names=(USER, COMPUTER, HOME))
    assert result.ok
    assert HOME not in result.message and USER not in result.message
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert names == ["info.txt", "app.log", "mpv.log", "mpv.previous.log"]
        # D3: the file names in the ZIP carry no user name either.
        assert not any(USER in name or COMPUTER in name for name in names)
        app = archive.read("app.log").decode("utf-8")
        assert HOME not in app
        assert "[home]" in app
        assert "[user]" in app
        assert "id=[drive]" in app
        assert archive.read("mpv.log").decode("utf-8") == "mpv line"
        info = archive.read("info.txt").decode("utf-8")
        assert "App version:" in info
        assert "app.log: saved" in info
        assert "mpv.previous.log: saved" in info


def test_a_missing_log_is_named_in_info_txt() -> None:
    logs = paths.logs_dir()
    (logs / "app.log").write_text("x", encoding="utf-8")  # mpv.log stays missing
    target = paths.data_dir().parent / "out.zip"
    result = log_export.export_logs(target, Settings(), names=(USER, COMPUTER, HOME))
    assert result.ok
    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["info.txt", "app.log"]
        assert "mpv.log: missing" in archive.read("info.txt").decode("utf-8")


def test_a_failed_export_returns_a_plain_message_and_never_crashes(
    tmp_path: Path,
) -> None:
    # The target's folder does not exist, so the write cannot happen.
    target = tmp_path / "missing" / "out.zip"
    result = log_export.export_logs(target, Settings(), names=(USER, COMPUTER, HOME))
    assert result.ok is False
    assert result.message
    assert HOME not in result.message
    assert USER not in result.message
    assert COMPUTER not in result.message
    assert not target.exists()


def test_redact_a_users_path_at_the_end_of_a_line_keeps_the_next_line() -> None:
    path = "\\".join(["D:", "Users", "sample"])
    text = f"{path}\nsecond line\nthird E:/x"
    assert log_export.redact(text, "", "", "").endswith("[user]\nsecond line\nthird E:/x")
