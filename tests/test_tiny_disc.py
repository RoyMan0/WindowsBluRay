"""Tests for the tiny BD-J disc used by the self-test (UPDATE2 E1).

The disc proves that libbluray can start Java without a real disc: the self-
test writes it to a temporary folder and loads ``bd://menu`` from it. These
tests check the scanner side of it — the bytes must parse as a BD-J disc with
one title of 600 seconds.
"""

from __future__ import annotations

from pathlib import Path

from windowsbluray.disc import tiny_disc
from windowsbluray.disc.models import MenuKind, SourceKind
from windowsbluray.disc.scanner import open_source


def test_write_creates_the_disc_layout(tmp_path: Path) -> None:
    """E1: the disc is a folder with BDMV/index.bdmv and
    BDMV/PLAYLIST/00000.mpls."""
    root = tmp_path / "tiny"
    tiny_disc.write(root)
    assert (root / "BDMV" / "index.bdmv").is_file()
    assert (root / "BDMV" / "PLAYLIST" / "00000.mpls").is_file()


def test_open_source_reads_it_as_a_bd_j_disc(tmp_path: Path) -> None:
    """E1: the scanner reads the tiny disc as BD-J with one 600 s title."""
    root = tmp_path / "tiny"
    tiny_disc.write(root)
    disc = open_source(root)
    assert disc.kind is SourceKind.FOLDER
    assert disc.menu is MenuKind.BDJ
    assert disc.is_uhd is False
    assert len(disc.titles) == 1
    assert disc.titles[0].playlist == 0
    assert disc.titles[0].duration == 600.0
    assert disc.titles[0].chapters == (0.0,)
    assert disc.encrypted is False
