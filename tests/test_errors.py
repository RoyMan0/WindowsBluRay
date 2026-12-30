"""Tests for errors.py: every row of the table, the notice, and the fallback."""

from __future__ import annotations

import pytest

from windowsbluray.errors import (
    FALLBACK_DETAIL,
    FALLBACK_TITLE,
    MAX_DETAIL_LENGTH,
    ErrorKind,
    explain,
)

TABLE_ROWS = [
    ("[bd] cannot find libaacs", "This disc is encrypted"),
    ("libaacs: missing config file", "No disc keys found"),
    ("no matching processing key for disc", "No key for this disc"),
    ("no matching device key for disc", "No key for this disc"),
    ("the certificate has been revoked", "The drive refused access"),
    ("no valid certificate found", "The drive refused access"),
    ("MMC open failed", "Could not talk to the drive"),
    ("MMC failed with status 2", "Could not talk to the drive"),
    ("cannot find libbdplus", "This disc uses BD+ protection"),
    ("Cannot decrypt BD+ protected disc", "This disc uses BD+ protection"),
    ("clip is encrypted and cannot be decrypted", "This disc could not be decrypted"),
    ("not a Blu-ray disc", "Not a playable Blu-ray"),
    ("could not find any Blu-ray-compatible title", "Not a playable Blu-ray"),
    ("Couldn't open Blu-ray device", "Could not open the disc"),
    ("AACS error in blwGetVTable", "Could not unlock this disc"),
]


@pytest.mark.parametrize(("line", "title"), TABLE_ROWS)
def test_every_row_of_the_table(line: str, title: str) -> None:
    result = explain([line])
    assert result.title == title, line
    assert result.kind is ErrorKind.ERROR
    assert result.detail


def test_matching_is_case_insensitive() -> None:
    assert explain(["CANNOT FIND LIBAACS"]).title == "This disc is encrypted"
    assert explain(["Cannot Find LibAacs"]).title == "This disc is encrypted"
    assert explain(["couldn't OPEN BLU-RAY DEVICE"]).title == "Could not open the disc"


def test_first_match_wins() -> None:
    # Two rules match; the earlier row of the table wins.
    result = explain(["mmc failed, and also cannot find libaacs"])
    assert result.title == "This disc is encrypted"


def test_aacs_error_shows_the_matching_line() -> None:
    result = explain(["[bd] some warning", "AACS error: blwKeyDB get failed"])
    assert result.title == "Could not unlock this disc"
    assert result.detail == "AACS error: blwKeyDB get failed"


def test_bd_j_notice_is_not_an_error() -> None:
    result = explain(["bd uses BD-J menus, falling back to the main title"])
    assert result.kind is ErrorKind.NOTICE
    # UPDATE2 D3: the notice matches the home page's disabled-menu text.
    assert result.detail == (
        "This disc's menu needs Java, which could not be started. Use All titles instead."
    )


def test_error_beats_the_notice() -> None:
    result = explain(["uses BD-J menus", "cannot find libaacs"])
    assert result.kind is ErrorKind.ERROR
    assert result.title == "This disc is encrypted"


def test_fallback_uses_the_last_line() -> None:
    result = explain(["[warning] something odd", "[error] disk read failed at sector 9"])
    assert result.title == FALLBACK_TITLE
    assert result.detail == "[error] disk read failed at sector 9"
    assert result.kind is ErrorKind.ERROR


def test_fallback_without_lines() -> None:
    result = explain([])
    assert result.title == FALLBACK_TITLE
    assert result.detail == FALLBACK_DETAIL


def test_blank_lines_are_ignored() -> None:
    result = explain(["", "   ", "\t"])
    assert result.detail == FALLBACK_DETAIL
    assert explain(["", "cannot find libaacs", ""]).title == "This disc is encrypted"


def test_details_are_truncated() -> None:
    long_line = "AACS error: " + "x" * 1000
    result = explain([long_line])
    assert len(result.detail) <= MAX_DETAIL_LENGTH


def test_lines_are_stripped_before_matching() -> None:
    result = explain(["   MMC open failed   "])
    assert result.title == "Could not talk to the drive"


def test_a_disc_menu_that_cannot_start_says_what_to_do() -> None:
    result = explain(["[bd] Couldn't start Blu-ray HDMV playback."])
    assert result.title == "The disc menu could not start"
    assert "open it again" in result.detail
