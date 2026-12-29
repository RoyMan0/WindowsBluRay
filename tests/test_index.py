"""Tests for the index.bdmv parser (PLAN.md section 5.3)."""

from __future__ import annotations

import builders
import pytest

from windowsbluray.disc.index import parse_index
from windowsbluray.disc.models import MenuKind


def test_hdmv_menu() -> None:
    info = parse_index(builders.index_file(first="HDMV", first_id=1, top="HDMV", top_id=1))
    assert info.menu is MenuKind.HDMV
    assert info.is_uhd is True  # the builder defaults to version b"0300"


def test_bdj_first_playback_wins() -> None:
    info = parse_index(builders.index_file(first="BDJ", top="HDMV", top_id=1))
    assert info.menu is MenuKind.BDJ


def test_bdj_top_menu_wins() -> None:
    info = parse_index(builders.index_file(first="HDMV", first_id=1, top="BDJ"))
    assert info.menu is MenuKind.BDJ


def test_none_menu() -> None:
    info = parse_index(builders.index_file(first="HDMV", first_id=1, top="HDMV", top_id=0xFFFF))
    assert info.menu is MenuKind.NONE


def test_first_playback_id_does_not_decide() -> None:
    # The First Playback object may be "none" while the Top Menu is HDMV.
    info = parse_index(builders.index_file(first="HDMV", first_id=0xFFFF, top="HDMV", top_id=7))
    assert info.menu is MenuKind.HDMV


def test_uhd_flag_from_version() -> None:
    assert parse_index(builders.index_file(version=b"0300")).is_uhd is True
    assert parse_index(builders.index_file(version=b"0240")).is_uhd is False
    assert parse_index(builders.index_file(version=b"0200")).is_uhd is False
    assert parse_index(builders.index_file(version=b"0100")).is_uhd is False


def test_numeric_version_is_not_uhd() -> None:
    # The version is ASCII text; the number 0x0300 must not count as UHD.
    data = (
        b"INDX"
        + b"\x00\x00\x03\x00"
        + builders._u32(12)
        + builders._u32(28)
        + builders._index_object("HDMV", 1)
        + builders._index_object("HDMV", 1)
    )
    info = parse_index(data)
    assert info.menu is not MenuKind.UNKNOWN  # the layout is otherwise valid
    assert info.is_uhd is False


@pytest.mark.parametrize(
    "blob",
    [
        b"",
        b"XXXX",
        b"INDX",
        b"INDX" + b"\x00" * 4,
        b"INDX" + b"\x00" * 20 + b"trailing junk that is far too short",
        b"mpls" + b"\x00" * 16,  # wrong magic
    ],
)
def test_corrupt_files_give_unknown(blob: bytes) -> None:
    info = parse_index(blob)
    assert info.menu is MenuKind.UNKNOWN
    assert info.is_uhd is False


def test_truncated_index_never_raises() -> None:
    data = builders.index_file(first="BDJ", top="HDMV", top_id=3)
    for cut in range(len(data)):
        info = parse_index(data[:cut])
        assert isinstance(info.menu, MenuKind)
    # Every truncation is either UNKNOWN or a valid guess, never a crash.


def test_object_pointing_past_end_gives_unknown() -> None:
    # index_start claims the objects live beyond the data.
    data = b"INDX" + b"0300" + builders._u32(9999)
    info = parse_index(data)
    assert info.menu is MenuKind.UNKNOWN


def test_index_start_offset_is_respected() -> None:
    # The objects sit at index_start + 4 and index_start + 16, so padding
    # between the header and index_start must shift the read positions.
    pad = b"\xab" * 8
    index_data = (
        builders._u32(28) + builders._index_object("HDMV", 4) + builders._index_object("HDMV", 9)
    )
    data = b"INDX" + b"0200" + builders._u32(12 + len(pad)) + pad + index_data
    info = parse_index(data)
    assert info.menu is MenuKind.HDMV
    assert info.is_uhd is False
