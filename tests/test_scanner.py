"""Tests for the disc scanner (PLAN.md section 5.4)."""

from __future__ import annotations

import hashlib
import logging
import re
import sys
from pathlib import Path

import builders
import pytest

from windowsbluray.disc.models import MenuKind, SourceKind, Title
from windowsbluray.disc.scanner import (
    DiscError,
    open_source,
    short_source,
    visible_titles,
)

FOUR_MIB = 4 * 1024 * 1024


def make_mpls(seconds: float, clip: str = "00001") -> bytes:
    return builders.mpls_file(
        [builders.play_item(clip=clip, out_time=int(builders.TICKS * seconds))]
    )


def write_disc(
    root: Path,
    *,
    playlists: dict[str, bytes] | None = None,
    index: bytes | None = None,
    index_name: str = "index.bdmv",
    aacs: bool = False,
    bdmv_name: str = "BDMV",
    playlist_name: str = "PLAYLIST",
    backup: dict[str, bytes] | None = None,
) -> Path:
    """Create a disc folder layout on disk and return the disc root."""
    if index is None:
        index = builders.index_file()
    bdmv = root / bdmv_name
    (bdmv / playlist_name).mkdir(parents=True)
    for name, data in (playlists or {}).items():
        (bdmv / playlist_name / name).write_bytes(data)
    (bdmv / index_name).write_bytes(index)
    if aacs:
        (root / "AACS").mkdir()
    if backup is not None:
        backup_dir = bdmv / "BACKUP" / "PLAYLIST"
        backup_dir.mkdir(parents=True)
        for name, data in backup.items():
            (backup_dir / name).write_bytes(data)
    return root


def test_folder_source(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "MY_DISC",
        playlists={
            "00800.mpls": make_mpls(7200, "00001"),
            "00801.mpls": make_mpls(60, "00002"),
        },
        index=builders.index_file(version=b"0300", top="HDMV", top_id=1),
        aacs=True,
    )
    info = open_source(root)
    assert info.kind is SourceKind.FOLDER
    assert info.device == str(root.resolve())
    assert info.root == root.resolve()
    assert info.name == "My Disc"
    assert info.is_uhd is True
    assert info.menu is MenuKind.HDMV
    assert info.encrypted is True
    assert len(info.titles) == 2
    assert [title.playlist for title in info.titles] == [800, 801]
    assert len(info.disc_id) == 32
    assert all(char in "0123456789abcdef" for char in info.disc_id)


def test_bdmv_folder_itself_is_accepted(tmp_path: Path) -> None:
    root = write_disc(tmp_path / "DISC", playlists={"00800.mpls": make_mpls(300)})
    info = open_source(root / "BDMV")
    assert info.kind is SourceKind.FOLDER
    assert info.root == root.resolve()
    assert len(info.titles) == 1


def test_file_directly_inside_bdmv_is_accepted(tmp_path: Path) -> None:
    root = write_disc(tmp_path / "DISC", playlists={"00800.mpls": make_mpls(300)})
    anchor = root / "BDMV" / "00000.m2ts"
    anchor.write_bytes(b"not really a clip")
    info = open_source(anchor)
    assert info.kind is SourceKind.FOLDER
    assert info.root == root.resolve()
    assert len(info.titles) == 1


def test_iso_source(tmp_path: Path) -> None:
    iso = tmp_path / "MY_MOVIE.iso"
    iso.write_bytes(b"iso-bytes")
    info = open_source(iso)
    assert info.kind is SourceKind.ISO
    assert info.device == str(iso.resolve())
    assert info.root is None
    assert info.name == "My Movie"
    assert info.titles == ()
    assert info.menu is MenuKind.UNKNOWN
    assert info.is_uhd is False
    assert info.encrypted is False
    assert len(info.disc_id) == 32


def test_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(DiscError, match="does not exist"):
        open_source(tmp_path / "nope")


def test_folder_without_bdmv_raises(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(DiscError, match="no BDMV"):
        open_source(empty)


def test_plain_file_raises(tmp_path: Path) -> None:
    plain = tmp_path / "notes.txt"
    plain.write_text("hello")
    with pytest.raises(DiscError, match="not a Blu-ray disc"):
        open_source(plain)


def test_disc_without_playlists_raises(tmp_path: Path) -> None:
    root = write_disc(tmp_path / "EMPTY_DISC")
    with pytest.raises(DiscError, match="playable"):
        open_source(root)


def test_unreadable_drive_raises() -> None:
    # No such drive on the test machine, on any platform.
    with pytest.raises(DiscError, match="could not be read"):
        open_source("Z:")


def test_mixed_case_names(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "lower_disc",
        playlists={"00800.MPLS": make_mpls(300)},
        index=builders.index_file(version=b"0200"),
        index_name="INDEX.BDMV",
        bdmv_name="bdmv",
        playlist_name="playlist",
        aacs=False,
    )
    (root / "aacs").mkdir()
    info = open_source(root)
    assert len(info.titles) == 1
    assert info.titles[0].playlist == 800
    assert info.menu is not MenuKind.UNKNOWN  # the mixed-case index was read
    assert info.encrypted is True


def test_backup_fallback(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "BACKUP_DISC",
        playlists={},
        backup={"00800.mpls": make_mpls(4200)},
    )
    info = open_source(root)
    assert len(info.titles) == 1
    assert info.titles[0].duration == pytest.approx(4200.0)


def test_primary_playlist_wins_over_backup(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "BOTH_DISC",
        playlists={"00800.mpls": make_mpls(500)},
        backup={"00800.mpls": make_mpls(9000)},
    )
    info = open_source(root)
    assert len(info.titles) == 1
    assert info.titles[0].duration == pytest.approx(500.0)


def test_one_bad_playlist_among_good_ones(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = write_disc(
        tmp_path / "MIXED_DISC",
        playlists={
            "00800.mpls": make_mpls(7200),
            "00801.mpls": b"this is not a playlist at all",
            "00802.mpls": make_mpls(3600),
        },
    )
    with caplog.at_level(logging.WARNING):
        info = open_source(root)
    assert len(info.titles) == 2
    assert [title.playlist for title in info.titles] == [800, 802]
    assert "00801.mpls" in caplog.text


def test_all_playlists_bad_raises(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "BAD_DISC", playlists={"00800.mpls": b"junk", "00801.mpls": b"junk"}
    )
    with pytest.raises(DiscError, match="playable"):
        open_source(root)


def test_odd_playlist_filename_uses_position(tmp_path: Path) -> None:
    root = write_disc(tmp_path / "ODD_DISC", playlists={"movie.mpls": make_mpls(300)})
    info = open_source(root)
    assert info.titles[0].playlist == 1


def test_name_cleaning(tmp_path: Path) -> None:
    cases = {
        "STAR_WARS": "Star Wars",
        "my_movie": "my movie",
        "Movie_2024": "Movie 2024",
        "THE_MATRIX": "The Matrix",
    }
    for folder_name, expected in cases.items():
        root = write_disc(tmp_path / folder_name, playlists={"00800.mpls": make_mpls(300)})
        assert open_source(root).name == expected, folder_name


def test_missing_index_gives_unknown_menu(tmp_path: Path) -> None:
    root = tmp_path / "NO_INDEX"
    bdmv = root / "BDMV" / "PLAYLIST"
    bdmv.mkdir(parents=True)
    (bdmv / "00800.mpls").write_bytes(make_mpls(300))
    info = open_source(root)
    assert info.menu is MenuKind.UNKNOWN
    assert info.is_uhd is False
    assert len(info.titles) == 1


def test_disc_id_is_stable(tmp_path: Path) -> None:
    root = write_disc(
        tmp_path / "STABLE",
        playlists={"00800.mpls": make_mpls(7200), "00801.mpls": make_mpls(60, "00002")},
    )
    first = open_source(root).disc_id
    second = open_source(root).disc_id
    via_bdmv = open_source(root / "BDMV").disc_id
    assert first == second == via_bdmv


def test_disc_id_differs_between_discs(tmp_path: Path) -> None:
    root_a = write_disc(tmp_path / "DISC_A", playlists={"00800.mpls": make_mpls(7200, "00001")})
    root_b = write_disc(tmp_path / "DISC_B", playlists={"00800.mpls": make_mpls(7200, "00002")})
    assert open_source(root_a).disc_id != open_source(root_b).disc_id


def test_disc_id_ignores_folder_name(tmp_path: Path) -> None:
    # The same disc copied under a different folder name keeps its ID.
    playlists = {"00800.mpls": make_mpls(7200)}
    index = builders.index_file()
    root_a = write_disc(tmp_path / "COPY_ONE", playlists=dict(playlists), index=index)
    root_b = write_disc(tmp_path / "COPY_TWO", playlists=dict(playlists), index=index)
    assert open_source(root_a).disc_id == open_source(root_b).disc_id


def test_iso_disc_id_uses_size_and_first_window(tmp_path: Path) -> None:
    iso_a = tmp_path / "a.iso"
    iso_b = tmp_path / "b.iso"
    iso_c = tmp_path / "c.iso"
    iso_a.write_bytes(b"A" * FOUR_MIB + b"tail-one")
    iso_b.write_bytes(b"A" * FOUR_MIB + b"tail-two")
    iso_c.write_bytes(b"A" * FOUR_MIB)  # same window, different size
    id_a = open_source(iso_a).disc_id
    id_b = open_source(iso_b).disc_id
    id_c = open_source(iso_c).disc_id
    assert id_a == id_b  # the tail past 4 MiB is ignored
    assert id_a != id_c  # the file size is part of the hash


def test_encrypted_flag_follows_aacs_folder(tmp_path: Path) -> None:
    plain = write_disc(tmp_path / "PLAIN", playlists={"00800.mpls": make_mpls(300)}, aacs=False)
    locked = write_disc(tmp_path / "LOCKED", playlists={"00800.mpls": make_mpls(300)}, aacs=True)
    assert open_source(plain).encrypted is False
    assert open_source(locked).encrypted is True


@pytest.mark.skipif(sys.platform == "win32", reason="the fake drive-folder trick is Linux-only")
def test_drive_source_on_a_fake_drive_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On Linux a folder literally named "E:" behaves like a drive root, which
    # exercises the whole DRIVE branch. A real optical drive needs Windows.
    monkeypatch.chdir(tmp_path)
    write_disc(
        tmp_path / "E:",
        playlists={"00800.mpls": make_mpls(7200)},
        index=builders.index_file(version=b"0300", top="BDJ"),
    )
    info = open_source("E:")
    assert info.kind is SourceKind.DRIVE
    assert info.device == "E:"
    assert info.name == "Blu-ray Disc"  # no volume label on this system
    assert info.menu is MenuKind.BDJ
    assert info.is_uhd is True
    assert len(info.titles) == 1


def make_title(playlist: int, duration: float, clips: tuple | None = None) -> Title:
    if clips is None:
        clips = ((f"{playlist:05d}", 0, int(duration * 45000)),)
    return Title(
        playlist=playlist,
        duration=duration,
        clips=clips,
        chapters=(),
        angles=1,
        video=(),
        audio=(),
        subtitles=(),
    )


def test_visible_titles_ordering() -> None:
    titles = (
        make_title(801, 100.0),
        make_title(800, 7200.0),
        make_title(802, 3600.0),
        make_title(803, 60.0),
    )
    assert [t.playlist for t in visible_titles(titles, show_all=True)] == [800, 802, 801, 803]
    # Under 120 seconds is hidden by default.
    assert [t.playlist for t in visible_titles(titles)] == [800, 802]


def test_visible_titles_tie_breaks_by_playlist() -> None:
    titles = (make_title(805, 600.0), make_title(800, 600.0), make_title(802, 600.0))
    assert [t.playlist for t in visible_titles(titles, show_all=True)] == [800, 802, 805]


def test_visible_titles_drops_duplicates_keeping_lowest_playlist() -> None:
    shared = (("00001", 0, 450000), ("00002", 0, 900000))
    titles = (
        make_title(801, 7200.0, shared),
        make_title(800, 7200.0, shared),
    )
    kept = visible_titles(titles)
    assert [t.playlist for t in kept] == [800]


def test_visible_titles_keeps_titles_with_unknown_clips() -> None:
    """B8: the titles built from an ISO's editions carry no clips, and two
    of them are not duplicates of each other."""
    titles = (make_title(1, 1200.0, ()), make_title(800, 6730.0, ()))
    assert [t.playlist for t in visible_titles(titles)] == [800, 1]


def test_visible_titles_boundary_at_120_seconds() -> None:
    titles = (make_title(800, 120.0), make_title(801, 119.9))
    assert [t.playlist for t in visible_titles(titles)] == [800]


def test_visible_titles_returns_everything_when_all_filtered() -> None:
    titles = (make_title(800, 60.0), make_title(801, 30.0), make_title(802, 90.0))
    # Nothing survives the 120 s rule, so everything comes back, longest first.
    assert [t.playlist for t in visible_titles(titles)] == [802, 800, 801]


def test_visible_titles_show_all_keeps_duplicates_and_short_titles() -> None:
    shared = (("00001", 0, 450000),)
    titles = (
        make_title(801, 7200.0, shared),
        make_title(800, 7200.0, shared),
        make_title(802, 60.0),
    )
    assert [t.playlist for t in visible_titles(titles, show_all=True)] == [800, 801, 802]


# --- Phase 18, UPDATE2 B2: the scan timing ------------------------------------


def test_short_source_never_carries_a_full_path(tmp_path: Path) -> None:
    """B2: the app log carries the drive letter or the last folder or file
    name, never a full path."""
    assert short_source("E:\\") == "E:"
    assert short_source("e:") == "E:"
    assert short_source("E:/") == "E:"
    assert short_source(str(tmp_path / "MY_MOVIE")) == "MY_MOVIE"
    assert short_source(str(tmp_path / "MY_MOVIE.iso")) == "MY_MOVIE.iso"
    assert short_source(tmp_path / "BDMV" / "index.bdmv") == "index.bdmv"


def test_scan_logs_the_playlist_read_time(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """B2: the time spent reading playlist files is logged at INFO, with
    seconds to one decimal."""
    root = write_disc(
        tmp_path / "TIMED",
        playlists={"00800.mpls": make_mpls(7200), "00801.mpls": make_mpls(600)},
    )
    with caplog.at_level(logging.INFO, logger="windowsbluray.disc.scanner"):
        info = open_source(root)
    assert len(info.titles) == 2
    assert any(
        "playlist files" in record.getMessage() and re.search(r"\d+\.\d s", record.getMessage())
        for record in caplog.records
    )


def test_an_unreadable_file_does_not_log_its_full_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """B2: no log line carries a full path — not even in a rare failure
    branch. An ``OSError`` from ``read_bytes()`` carries the file name in
    its own text, so the scanner must not interpolate the raw exception
    into its warnings."""
    root = write_disc(
        tmp_path / "SECRET",
        playlists={"00800.mpls": make_mpls(7200), "00801.mpls": make_mpls(600)},
    )
    real_read_bytes = Path.read_bytes

    def unreadable(self: Path) -> bytes:
        if self.name in ("00800.mpls", "index.bdmv"):
            raise OSError(13, "Permission denied", str(self))
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    with caplog.at_level(logging.WARNING, logger="windowsbluray.disc.scanner"):
        info = open_source(root)
    assert len(info.titles) == 1  # the readable playlist still parses
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "playlist 00800.mpls could not be read" in text
    assert "index.bdmv could not be read" in text
    assert str(root) not in text  # the full path never reaches the log


# --- Phase 18, UPDATE2 B3: read each file once --------------------------------


def test_a_scan_reads_each_file_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3: every playlist file and index.bdmv is read exactly once per scan.
    The index used to be read twice — once for the disc ID hash, once for
    parsing — which is what this test counts."""
    root = write_disc(
        tmp_path / "COUNTED",
        playlists={"00800.mpls": make_mpls(7200), "00801.mpls": make_mpls(600)},
    )
    counts: dict[str, int] = {}
    original = Path.read_bytes

    def counting_read(self: Path) -> bytes:
        counts[self.name] = counts.get(self.name, 0) + 1
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read)
    info = open_source(root)
    assert len(info.titles) == 2
    assert counts["00800.mpls"] == 1
    assert counts["00801.mpls"] == 1
    assert counts["index.bdmv"] == 1


def test_disc_id_keeps_its_hash_inputs(tmp_path: Path) -> None:
    """B3: reading each file once must not change the disc ID — the hash
    inputs stay the index bytes, then the sorted filename/content pairs of
    the playlists — or saved positions are lost. This test passes against
    the old code too; its job is to fail if the refactor changes the ID."""
    index_bytes = builders.index_file(version=b"0300", top="HDMV", top_id=1)
    playlist_a = make_mpls(7200, "00001")
    playlist_b = make_mpls(600, "00002")
    root = write_disc(
        tmp_path / "HASHED",
        playlists={"00800.mpls": playlist_a, "00801.mpls": playlist_b},
        index=index_bytes,
    )
    info = open_source(root)
    digest = hashlib.sha256()
    digest.update(index_bytes)
    for name, data in sorted([("00800.mpls", playlist_a), ("00801.mpls", playlist_b)]):
        digest.update(name.encode("utf-8"))
        digest.update(data)
    assert info.disc_id == digest.hexdigest()[:32]
