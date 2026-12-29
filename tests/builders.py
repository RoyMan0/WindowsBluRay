"""Build valid MPLS and index.bdmv files in memory for tests.

Written from the tables in PLAN.md section 5, separately from the parser
code, so that one mistake does not hide another. Nothing here imports the
parsers.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable

TICKS = 45000

VIDEO_FORMATS = {
    "480i": 1,
    "576i": 2,
    "480p": 3,
    "1080i": 4,
    "720p": 5,
    "1080p": 6,
    "576p": 7,
    "2160p": 8,
}
FRAME_RATES = {"23.976": 1, "24": 2, "25": 3, "29.97": 4, "50": 6, "59.94": 7}
CHANNELS = {"Mono": 1, "Stereo": 3, "Surround": 6, "Stereo + Surround": 12}
DYNAMIC_RANGES = {"SDR": 0, "HDR10": 1, "Dolby Vision": 2}
VIDEO_CODINGS = {"MPEG-1": 0x01, "MPEG-2": 0x02, "H.264": 0x1B, "HEVC": 0x24, "VC-1": 0xEA}
AUDIO_CODINGS = {
    "MPEG Audio": 0x03,
    "LPCM": 0x80,
    "Dolby Digital": 0x81,
    "DTS": 0x82,
    "Dolby TrueHD": 0x83,
    "Dolby Digital Plus": 0x84,
    "DTS-HD HR": 0x85,
    "DTS-HD MA": 0x86,
    "DTS-HD": 0xA2,
}


def _u8(value: int) -> bytes:
    return struct.pack(">B", value)


def _u16(value: int) -> bytes:
    return struct.pack(">H", value)


def _u32(value: int) -> bytes:
    return struct.pack(">I", value)


def _lang(language: str) -> bytes:
    return language.encode("ascii")[:3].ljust(3, b"\x00")


def _stream_entry(payload: bytes, block1: bytes = b"\x00") -> bytes:
    """Two length-prefixed blocks; block 1 carries the stream type and PID."""
    return _u8(len(block1)) + block1 + _u8(len(payload)) + payload


def _pid_block(stream_type: int, pid: int) -> bytes:
    """Stream-entry block 1 for UPDATE2 A2: the first byte is the stream type,
    and the PID is the big-endian ``u16`` at offset 1 (type 1), offset 3
    (type 2) or offset 2 (types 3 and 4). Any other type carries no PID."""
    if stream_type == 1:
        return bytes([1, (pid >> 8) & 0xFF, pid & 0xFF])
    if stream_type == 2:
        return bytes([2, 0, 0, (pid >> 8) & 0xFF, pid & 0xFF])
    if stream_type in (3, 4):
        return bytes([stream_type, 0, (pid >> 8) & 0xFF, pid & 0xFF])
    return bytes([stream_type])


def video_entry(
    codec: str = "HEVC", resolution: str = "1080p", fps: str = "23.976", dynamic_range: str = "SDR"
) -> bytes:
    payload = bytes([VIDEO_CODINGS[codec], (VIDEO_FORMATS[resolution] << 4) | FRAME_RATES[fps]])
    if codec == "HEVC":
        payload += bytes([DYNAMIC_RANGES[dynamic_range] << 4])
    return _stream_entry(payload)


def audio_entry(
    codec: str = "Dolby TrueHD",
    channels: str = "Stereo + Surround",
    language: str = "eng",
    stream_type: int = 0,
    pid: int = 0,
) -> bytes:
    """One audio stream entry.

    UPDATE2 A2: ``stream_type`` and ``pid`` place the PID in block 1 the way
    the spec says; the default type 0 carries no PID, like the old filler.
    """
    payload = bytes([AUDIO_CODINGS[codec], CHANNELS[channels] << 4]) + _lang(language)
    return _stream_entry(payload, block1=_pid_block(stream_type, pid))


def pg_entry(language: str = "eng") -> bytes:
    return _stream_entry(bytes([0x90]) + _lang(language))


def ig_entry(language: str = "eng") -> bytes:
    return _stream_entry(bytes([0x91]) + _lang(language))


def text_sub_entry(language: str = "eng", character: int = 0) -> bytes:
    return _stream_entry(bytes([0x92, character]) + _lang(language))


def coding_entry(coding: int, rest: bytes = b"") -> bytes:
    """A stream entry with an arbitrary coding byte and payload remainder.

    For testing every coding type from the table in PLAN.md section 5.2.
    """
    return _stream_entry(bytes([coding]) + rest)


def lang_bytes(language: str = "eng") -> bytes:
    """Three language bytes, NUL padded."""
    return _lang(language)


def stream_table(
    video: Iterable[bytes] = (),
    audio: Iterable[bytes] = (),
    pg: Iterable[bytes] = (),
    ig: Iterable[bytes] = (),
    dv_count: int = 0,
) -> bytes:
    entries = b"".join(video) + b"".join(audio) + b"".join(pg) + b"".join(ig)
    counts = bytes([len(video), len(audio), len(pg), len(ig), 0, 0, 0, dv_count])
    return _u16(len(entries)) + _u16(0) + counts + b"\x00" * 4 + entries


def play_item(
    clip: str = "00001",
    clip_type: str = "M2TS",
    in_time: int = 0,
    out_time: int | None = None,
    multi_angle: bool = False,
    angle_count: int = 1,
    streams: bytes | None = None,
) -> bytes:
    if out_time is None:
        out_time = in_time + TICKS * 60
    if streams is None:
        streams = stream_table()  # the table is always present, even when empty
    body = clip.encode("ascii").ljust(5, b"0")[:5]
    body += clip_type.encode("ascii")[:4]
    body += _u16(1 << 4 if multi_angle else 0)  # bit 4: is_multi_angle
    body += _u8(1)  # STC sequence ID
    body += _u32(in_time)
    body += _u32(out_time)
    body += b"\x00" * 8  # user operation mask
    body += _u8(0)  # flags
    body += _u8(0)  # still mode
    body += _u16(0)  # still time
    if multi_angle:
        body += _u8(angle_count)
        body += _u8(0)  # angle flags
        body += b"\x00" * ((angle_count - 1) * 10)
    body += streams
    return _u16(len(body)) + body


def play_list(items: Iterable[bytes]) -> bytes:
    body = b"".join(items)
    return _u32(len(body) + 10) + _u16(0) + _u16(len(items)) + _u16(0) + body


def playlist_mark(marks: Iterable[tuple[int, int, int]] = ()) -> bytes:
    """marks: iterable of (type, play_item_ref, time_ticks)."""
    mark_list = list(marks)
    body = b""
    for mark_type, ref, time in mark_list:
        body += _u8(0) + _u8(mark_type) + _u16(ref) + _u32(time) + _u16(0) + _u32(0)
    return _u32(len(body) + 4) + _u16(len(mark_list)) + body


def mpls_file(
    items: Iterable[bytes],
    marks: Iterable[tuple[int, int, int]] = (),
    version: bytes = b"0200",
) -> bytes:
    playlist = play_list(items)
    mark_section = playlist_mark(marks)  # always present, even when empty
    header_size = 20
    playlist_start = header_size
    mark_start = header_size + len(playlist)
    ext_start = mark_start + len(mark_section)
    return (
        b"MPLS"
        + version
        + _u32(playlist_start)
        + _u32(mark_start)
        + _u32(ext_start)
        + playlist
        + mark_section
    )


def _index_object(kind: str, object_id: int = 1) -> bytes:
    """A 12-byte playback object. Top 2 bits of byte 0: 1 HDMV, 2 BD-J."""
    type_bits = {"HDMV": 1, "BDJ": 2, "NONE": 0}[kind]
    obj = bytearray(12)
    obj[0] = type_bits << 6
    if kind == "HDMV":
        obj[6:8] = _u16(object_id)
    return bytes(obj)


def index_file(
    version: bytes = b"0300",
    first: str = "HDMV",
    first_id: int = 1,
    top: str = "HDMV",
    top_id: int = 1,
) -> bytes:
    index_data = _u32(28) + _index_object(first, first_id) + _index_object(top, top_id)
    return b"INDX" + version + _u32(12) + index_data
