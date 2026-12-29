"""Tests for the MPLS playlist parser (PLAN.md section 5.2).

Required coverage: one item; many items; multi-angle; UHD HEVC with HDR10;
Dolby Vision; chapters across items; every coding type; and a truncation
sweep where every prefix of a valid file is a valid title or raises
``MplsError`` -- never ``IndexError`` or ``struct.error``.
"""

from __future__ import annotations

import random

import builders
import pytest

from windowsbluray.disc.models import Title
from windowsbluray.disc.mpls import MAX_SIZE, MplsError, parse_mpls

VIDEO_CODINGS = [
    (0x01, "MPEG-1"),
    (0x02, "MPEG-2"),
    (0x1B, "H.264"),
    (0xEA, "VC-1"),
    (0x24, "HEVC"),
]
AUDIO_CODINGS = [
    (0x03, "MPEG Audio"),
    (0x04, "MPEG Audio"),
    (0x80, "LPCM"),
    (0x81, "Dolby Digital"),
    (0x82, "DTS"),
    (0x83, "Dolby TrueHD"),
    (0x84, "Dolby Digital Plus"),
    (0x85, "DTS-HD HR"),
    (0x86, "DTS-HD MA"),
    (0xA1, "Dolby Digital Plus"),
    (0xA2, "DTS-HD"),
]


def single_title(seconds: float = 100.0, playlist: int = 800) -> Title:
    data = builders.mpls_file([builders.play_item(out_time=int(builders.TICKS * seconds))])
    return parse_mpls(data, playlist)


def test_one_item() -> None:
    title = single_title()
    assert title.playlist == 800
    assert title.duration == pytest.approx(100.0)
    assert title.clips == (("00001", 0, builders.TICKS * 100),)
    assert title.chapters == ()
    assert title.angles == 1
    assert title.video == ()
    assert title.audio == ()
    assert title.subtitles == ()


def test_many_items_durations_add_up() -> None:
    items = [
        builders.play_item(clip="00001", out_time=builders.TICKS * 60),
        builders.play_item(clip="00002", in_time=builders.TICKS * 10, out_time=builders.TICKS * 70),
        builders.play_item(clip="00003", in_time=builders.TICKS * 5, out_time=builders.TICKS * 35),
    ]
    title = parse_mpls(builders.mpls_file(items), 801)
    assert title.duration == pytest.approx(150.0)
    assert len(title.clips) == 3
    assert title.clips[1] == ("00002", builders.TICKS * 10, builders.TICKS * 70)


def test_streams_come_from_the_longest_item() -> None:
    short = builders.play_item(clip="00001", out_time=builders.TICKS * 30)
    long_item = builders.play_item(
        clip="00002",
        in_time=builders.TICKS * 5,
        out_time=builders.TICKS * 95,
        streams=builders.stream_table(
            video=[builders.video_entry(codec="H.264", resolution="1080p", fps="24")],
            audio=[builders.audio_entry(codec="DTS", channels="Stereo")],
            pg=[builders.pg_entry(language="fre")],
        ),
    )
    title = parse_mpls(builders.mpls_file([short, long_item]), 802)
    assert title.video[0].codec == "H.264"
    assert title.video[0].resolution == "1080p"
    assert title.video[0].fps == "24"
    assert title.audio[0].codec == "DTS"
    assert title.audio[0].channels == "Stereo"
    assert title.subtitles[0].language == "fre"
    assert title.duration == pytest.approx(120.0)  # the short item still counts


def test_multi_angle() -> None:
    items = [
        builders.play_item(clip="00001"),
        builders.play_item(clip="00002", multi_angle=True, angle_count=3),
    ]
    title = parse_mpls(builders.mpls_file(items), 803)
    assert title.angles == 3


def test_uhd_hevc_hdr10() -> None:
    item = builders.play_item(
        streams=builders.stream_table(
            video=[
                builders.video_entry(
                    codec="HEVC", resolution="2160p", fps="23.976", dynamic_range="HDR10"
                )
            ],
        ),
    )
    title = parse_mpls(builders.mpls_file([item], version=b"0300"), 804)
    video = title.video[0]
    assert video.codec == "HEVC"
    assert video.resolution == "2160p"
    assert video.fps == "23.976"
    assert video.dynamic_range == "HDR10"


def test_dolby_vision_from_count() -> None:
    # The entry itself says SDR, but the Dolby Vision count is above zero.
    item = builders.play_item(
        streams=builders.stream_table(
            video=[builders.video_entry(codec="HEVC", resolution="2160p")],
            dv_count=1,
        ),
    )
    title = parse_mpls(builders.mpls_file([item]), 805)
    assert title.video[0].dynamic_range == "Dolby Vision"


def test_chapters_across_items() -> None:
    items = [
        builders.play_item(clip="00001", out_time=builders.TICKS * 60),
        builders.play_item(clip="00002", in_time=builders.TICKS * 10, out_time=builders.TICKS * 70),
    ]
    # play_item_ref counts from 0: 0 is the first PlayItem.
    marks = [
        (1, 0, 0),  # chapter at the very start
        (1, 1, builders.TICKS * 30),  # 30 s into the second item -> 60 + 30 - 10 = 80 s
        (2, 1, 0),  # a non-chapter mark, ignored
    ]
    title = parse_mpls(builders.mpls_file(items, marks), 806)
    assert title.chapters == (0.0, 80.0)


def test_every_video_coding() -> None:
    for coding, name in VIDEO_CODINGS:
        rest = bytes([(6 << 4) | 1])  # 1080p, 23.976
        if coding == 0x24:
            rest += bytes([1 << 4])  # HDR10
        item = builders.play_item(
            streams=builders.stream_table(video=[builders.coding_entry(coding, rest)])
        )
        title = parse_mpls(builders.mpls_file([item]), 810)
        assert title.video[0].codec == name, hex(coding)
        assert title.video[0].resolution == "1080p"
        assert title.video[0].fps == "23.976"


def test_every_audio_coding() -> None:
    for coding, name in AUDIO_CODINGS:
        item = builders.play_item(
            streams=builders.stream_table(
                audio=[builders.coding_entry(coding, bytes([3 << 4]) + builders.lang_bytes("eng"))]
            )
        )
        title = parse_mpls(builders.mpls_file([item]), 820)
        assert title.audio[0].codec == name, hex(coding)
        assert title.audio[0].channels == "Stereo"
        assert title.audio[0].language == "eng"


def test_pg_ig_and_text_subtitles() -> None:
    # Only the first three counts are read, so each entry sits in the PG slot;
    # the parser classifies by coding type.
    for coding in (0x90, 0x91, 0x92):
        rest = builders.lang_bytes("spa")
        if coding == 0x92:
            rest = bytes([0]) + rest  # text subtitles carry a character code first
        item = builders.play_item(
            streams=builders.stream_table(pg=[builders.coding_entry(coding, rest)])
        )
        title = parse_mpls(builders.mpls_file([item]), 830)
        assert len(title.subtitles) == 1, hex(coding)
        assert title.subtitles[0].language == "spa"


def test_language_is_cleaned() -> None:
    item = builders.play_item(
        streams=builders.stream_table(audio=[builders.audio_entry(language="de")])
    )
    title = parse_mpls(builders.mpls_file([item]), 831)
    assert title.audio[0].language == "de"  # the NUL padding is stripped


def test_fm_ts_clip_type_is_accepted() -> None:
    item = builders.play_item(clip_type="FMTS")
    title = parse_mpls(builders.mpls_file([item]), 832)
    assert title.clips[0][0] == "00001"


def test_header_version_is_ascii_text() -> None:
    # The version field is the ASCII text "0200", so the whole header is the
    # literal bytes 4D 50 4C 53 30 32 30 30 — not the number 0x0200.
    header = bytes.fromhex("4D504C5330323030")
    item = builders.play_item(out_time=int(builders.TICKS * 10))
    body = builders.mpls_file([item])
    assert body[:8] == header  # the builder writes the same literal bytes
    title = parse_mpls(header + body[8:], 800)
    assert title.duration == pytest.approx(10.0)


def test_numeric_version_is_rejected() -> None:
    # The old wrong assumption: the version as a big-endian number. Real
    # files carry the ASCII text, so the numeric form must not parse.
    item = builders.play_item(out_time=int(builders.TICKS * 10))
    data = builders.mpls_file([item])
    numeric = b"MPLS" + b"\x00\x00\x02\x00" + data[8:]
    with pytest.raises(MplsError):
        parse_mpls(numeric, 800)


@pytest.mark.parametrize("version", [b"0100", b"0200", b"0240", b"0300"])
def test_every_version_in_the_plan_is_accepted(version: bytes) -> None:
    item = builders.play_item(out_time=int(builders.TICKS * 10))
    title = parse_mpls(builders.mpls_file([item], version=version), 800)
    assert title.duration == pytest.approx(10.0)


def test_truncation_sweep() -> None:
    """Every prefix of a valid file must be a valid title or MplsError."""
    items = [
        builders.play_item(
            clip="00001",
            out_time=builders.TICKS * 100,
            streams=builders.stream_table(
                video=[
                    builders.video_entry(codec="HEVC", resolution="2160p", dynamic_range="HDR10")
                ],
                audio=[builders.audio_entry()],
                pg=[builders.pg_entry()],
            ),
        ),
        builders.play_item(
            clip="00002", in_time=builders.TICKS * 10, multi_angle=True, angle_count=2
        ),
    ]
    marks = [(1, 0, 0), (1, 1, builders.TICKS * 20)]
    data = builders.mpls_file(items, marks, version=b"0300")
    for cut in range(len(data)):
        try:
            parse_mpls(data[:cut], 840)
        except MplsError:
            continue
        # A prefix that parsed must only be the full file.
        assert cut == len(data), f"prefix of {cut} bytes parsed unexpectedly"


def test_random_bytes_never_leak_other_exceptions() -> None:
    rng = random.Random(1234)
    for _ in range(2000):
        blob = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 300)))
        try:
            parse_mpls(blob, 1)
        except MplsError:
            pass


@pytest.mark.parametrize(
    "blob",
    [
        b"",
        b"XXXX" + b"\x00" * 32,  # wrong magic
        b"MPLS" + b"\x00" * 3 + b"\x01" + b"\x00" * 12 + b"junk",  # unknown version
        b"MPLS" + b"\x00" * 16,  # header only
        b"MPLS" + b"\x00" * 40,  # pointers into the void
    ],
)
def test_bad_files_raise_mpls_error(blob: bytes) -> None:
    with pytest.raises(MplsError):
        parse_mpls(blob, 1)


def test_too_large_is_rejected() -> None:
    with pytest.raises(MplsError, match="4 MiB"):
        parse_mpls(b"MPLS" + b"\x00" * MAX_SIZE, 1)


def test_out_time_before_in_time_is_rejected() -> None:
    item = builders.play_item(in_time=builders.TICKS * 100, out_time=builders.TICKS * 50)
    with pytest.raises(MplsError):
        parse_mpls(builders.mpls_file([item]), 1)


def test_no_items_is_rejected() -> None:
    with pytest.raises(MplsError):
        parse_mpls(builders.mpls_file([]), 1)


def test_invalid_clip_id_is_rejected() -> None:
    item = builders.play_item(clip="abcde")
    with pytest.raises(MplsError):
        parse_mpls(builders.mpls_file([item]), 1)


def test_invalid_clip_type_is_rejected() -> None:
    item = builders.play_item(clip_type="AVCH")
    with pytest.raises(MplsError):
        parse_mpls(builders.mpls_file([item]), 1)


def test_chapter_referencing_missing_item_is_skipped() -> None:
    items = [builders.play_item(clip="00001")]
    marks = [(1, 5, 0)]  # five items are referenced, only one exists
    title = parse_mpls(builders.mpls_file(items, marks), 1)
    assert title.chapters == ()  # the bad mark is skipped, the title survives


def test_chapter_outside_the_playlist_is_skipped() -> None:
    items = [builders.play_item(clip="00001", out_time=builders.TICKS * 10)]
    marks = [(1, 0, builders.TICKS * 500)]  # far beyond the 10 s title
    title = parse_mpls(builders.mpls_file(items, marks), 1)
    assert title.chapters == ()  # the bad mark is skipped, the title survives


def test_a_bad_mark_does_not_kill_the_good_ones() -> None:
    items = [builders.play_item(clip="00001", out_time=builders.TICKS * 10)]
    marks = [(1, 0, 0), (1, 9, builders.TICKS * 5)]  # one good, one pointing nowhere
    title = parse_mpls(builders.mpls_file(items, marks), 1)
    assert title.chapters == (0.0,)
