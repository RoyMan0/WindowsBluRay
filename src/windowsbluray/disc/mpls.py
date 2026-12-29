"""Parse ``BDMV/PLAYLIST/*.mpls`` files into :class:`Title` objects.

All integers are big-endian, times are 45 kHz ticks. The layout follows
PLAN.md section 5.2. Any truncated or invalid file raises
:class:`MplsError`; no other exception escapes this module.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from windowsbluray.disc.bits import BitReader, BitReaderError
from windowsbluray.disc.models import AudioStream, SubtitleStream, Title, VideoStream

TICKS = 45000.0
MAX_SIZE = 4 * 1024 * 1024  # reject playlists over 4 MiB

_VERSIONS = {b"0100", b"0200", b"0240", b"0300"}  # ASCII text, as in real files

VIDEO_FORMATS = {
    1: "480i",
    2: "576i",
    3: "480p",
    4: "1080i",
    5: "720p",
    6: "1080p",
    7: "576p",
    8: "2160p",
}
FRAME_RATES = {1: "23.976", 2: "24", 3: "25", 4: "29.97", 6: "50", 7: "59.94"}
CHANNELS = {1: "Mono", 3: "Stereo", 6: "Surround", 12: "Stereo + Surround"}
DYNAMIC_RANGES = {0: "SDR", 1: "HDR10", 2: "Dolby Vision"}

VIDEO_CODECS = {0x01: "MPEG-1", 0x02: "MPEG-2", 0x1B: "H.264", 0x24: "HEVC", 0xEA: "VC-1"}
AUDIO_CODECS = {
    0x03: "MPEG Audio",
    0x04: "MPEG Audio",
    0x80: "LPCM",
    0x81: "Dolby Digital",
    0x82: "DTS",
    0x83: "Dolby TrueHD",
    0x84: "Dolby Digital Plus",
    0x85: "DTS-HD HR",
    0x86: "DTS-HD MA",
    0xA1: "Dolby Digital Plus",
    0xA2: "DTS-HD",
}
MARK_CHAPTER = 1

_CLIP_ID_RE = re.compile(rb"^\d{5}$")


class MplsError(Exception):
    """Raised when a playlist file is missing, truncated, invalid or too large."""


@dataclass(frozen=True)
class _PlayItem:
    clip_id: str
    in_time: int
    out_time: int
    angle_count: int
    video: tuple[VideoStream, ...]
    audio: tuple[AudioStream, ...]
    subtitles: tuple[SubtitleStream, ...]


def _clean_language(raw: bytes) -> str:
    return raw.decode("ascii", errors="replace").replace("\x00", "").strip()


# UPDATE2 A2: where the PID sits in a stream entry's block 1, by stream type.
_PID_OFFSETS = {1: 1, 2: 3, 3: 2, 4: 2}


def _stream_pid(block1: bytes) -> int:
    """The PID from a stream entry's block 1 (UPDATE2 A2).

    The first byte is the stream type: type 1 carries the PID at offset 1,
    type 2 at offset 3 and types 3 and 4 at offset 2. Any other type, or a
    block too short for its type, has no PID.
    """
    if not block1:
        return 0
    offset = _PID_OFFSETS.get(block1[0])
    if offset is None or len(block1) < offset + 2:
        return 0
    return (block1[offset] << 8) | block1[offset + 1]


def _parse_stream_entry(reader: BitReader) -> VideoStream | AudioStream | SubtitleStream | None:
    """Parse one stream entry: two length-prefixed blocks, coding type first."""
    block1 = reader.take(reader.u8())  # block 1: the stream type and the PID (A2)
    block2 = reader.take(reader.u8())
    if not block2:
        return None
    coding = block2[0]
    if coding in VIDEO_CODECS:
        fmt = (block2[1] >> 4) if len(block2) > 1 else 0
        rate = (block2[1] & 0x0F) if len(block2) > 1 else 0
        dyn = ""
        if coding == 0x24 and len(block2) > 2:
            dyn = DYNAMIC_RANGES.get(block2[2] >> 4, "")
        return VideoStream(
            codec=VIDEO_CODECS[coding],
            resolution=VIDEO_FORMATS.get(fmt, ""),
            fps=FRAME_RATES.get(rate, ""),
            dynamic_range=dyn,
        )
    if coding in AUDIO_CODECS:
        channels = (block2[1] >> 4) if len(block2) > 1 else 0
        language = _clean_language(block2[2:5]) if len(block2) >= 5 else ""
        return AudioStream(
            codec=AUDIO_CODECS[coding],
            channels=CHANNELS.get(channels, ""),
            language=language,
            pid=_stream_pid(block1),
        )
    if coding in (0x90, 0x91):  # PG, IG: bytes 1-3 are the language
        language = _clean_language(block2[1:4]) if len(block2) >= 4 else ""
        return SubtitleStream(language=language)
    if coding == 0x92:  # text subtitles: byte 1 is the character code
        language = _clean_language(block2[2:5]) if len(block2) >= 5 else ""
        return SubtitleStream(language=language)
    return None


def _parse_streams(
    reader: BitReader,
) -> tuple[tuple[VideoStream, ...], tuple[AudioStream, ...], tuple[SubtitleStream, ...], bool]:
    """Parse the stream table after a PlayItem body. Read video, audio and PG
    entries, then stop. Also report whether a Dolby Vision stream is listed."""
    reader.skip(2)  # stream table length
    reader.skip(2)  # reserved
    counts = [reader.u8() for _ in range(8)]
    reader.skip(4)  # reserved
    video: list[VideoStream] = []
    audio: list[AudioStream] = []
    subtitles: list[SubtitleStream] = []
    for _ in range(sum(counts[:3])):  # video, audio and PG entries, in order
        entry = _parse_stream_entry(reader)
        if isinstance(entry, VideoStream):
            video.append(entry)
        elif isinstance(entry, AudioStream):
            audio.append(entry)
        elif isinstance(entry, SubtitleStream):
            subtitles.append(entry)
    return tuple(video), tuple(audio), tuple(subtitles), counts[7] > 0


def _parse_play_item(reader: BitReader, body_start: int, body_len: int) -> _PlayItem:
    reader.seek(body_start)
    clip_raw = reader.take(5)
    if not _CLIP_ID_RE.match(clip_raw):
        raise MplsError(f"invalid clip id {clip_raw!r}")
    clip_type = reader.take(4)
    if clip_type not in (b"M2TS", b"FMTS"):
        raise MplsError(f"invalid clip type {clip_type!r}")
    angle_flags = reader.u16()
    is_multi_angle = bool((angle_flags >> 4) & 1)
    reader.skip(1)  # STC sequence ID
    in_time = reader.u32()
    out_time = reader.u32()
    if out_time < in_time:
        raise MplsError("PlayItem out_time is before in_time")
    reader.skip(8)  # user operation mask
    reader.skip(1)  # flags
    reader.skip(1)  # still mode
    reader.skip(2)  # still time
    angle_count = 1
    if is_multi_angle:
        angle_count = reader.u8()
        if angle_count < 1:
            raise MplsError("multi-angle PlayItem with no angles")
        reader.skip(1)  # angle flags
        reader.skip((angle_count - 1) * 10)
    video, audio, subtitles, has_dv = _parse_streams(reader)
    if has_dv and video:
        first = video[0]
        video = (VideoStream(first.codec, first.resolution, first.fps, "Dolby Vision"), *video[1:])
    reader.seek(body_start + body_len)  # always jump past the item body
    return _PlayItem(
        clip_id=clip_raw.decode("ascii"),
        in_time=in_time,
        out_time=out_time,
        angle_count=angle_count,
        video=video,
        audio=audio,
        subtitles=subtitles,
    )


def _parse_play_list(reader: BitReader, start: int) -> list[_PlayItem]:
    reader.seek(start)
    reader.u32()  # PlayList length; the bounds-checked reader guards us
    reader.skip(2)  # reserved
    item_count = reader.u16()
    reader.skip(2)  # subpath count, ignored
    if item_count == 0:
        raise MplsError("playlist has no PlayItems")
    items: list[_PlayItem] = []
    for _ in range(item_count):
        body_start = reader.pos + 2
        body_len = reader.u16()
        items.append(_parse_play_item(reader, body_start, body_len))
    return items


def _parse_marks(reader: BitReader, start: int, items: list[_PlayItem]) -> tuple[float, ...]:
    reader.seek(start)
    reader.u32()  # PlayListMark length; the bounds-checked reader guards us
    count = reader.u16()
    durations = [item.out_time - item.in_time for item in items]
    total = sum(durations)
    chapters: list[float] = []
    for _ in range(count):
        reader.skip(1)  # reserved
        mark_type = reader.u8()
        play_item_ref = reader.u16()  # counts from 0: 0 is the first PlayItem
        time = reader.u32()
        reader.skip(2)  # reference stream PID
        reader.skip(4)  # duration
        if mark_type != MARK_CHAPTER:
            continue
        if not 0 <= play_item_ref < len(items):
            continue  # a mark pointing at a missing item is skipped
        before = sum(durations[:play_item_ref])
        seconds = (before + time - items[play_item_ref].in_time) / TICKS
        if seconds < 0 or seconds > total / TICKS + 1e-6:
            continue  # a mark outside the playlist is skipped; the title lives on
        chapters.append(seconds)
    return tuple(chapters)


def parse_mpls(data: bytes, playlist: int) -> Title:
    """Parse one MPLS file into a Title. Raises :class:`MplsError` on any
    problem; never ``IndexError`` or ``struct.error``."""
    if len(data) > MAX_SIZE:
        raise MplsError("playlist file is larger than 4 MiB")
    try:
        reader = BitReader(data)
        if reader.take(4) != b"MPLS":
            raise MplsError("not an MPLS file")
        version = reader.take(4)  # the version is ASCII text, not a number
        if version not in _VERSIONS:
            raise MplsError(f"unsupported MPLS version {version!r}")
        playlist_start = reader.u32()
        mark_start = reader.u32()
        reader.u32()  # extension data start, ignored
        items = _parse_play_list(reader, playlist_start)
        chapters: tuple[float, ...] = ()
        if mark_start:
            chapters = _parse_marks(reader, mark_start, items)
    except (BitReaderError, struct.error, ValueError) as exc:
        raise MplsError(f"invalid MPLS file: {exc}") from exc

    duration = sum(item.out_time - item.in_time for item in items) / TICKS
    longest = max(items, key=lambda item: item.out_time - item.in_time)
    return Title(
        playlist=playlist,
        duration=duration,
        clips=tuple((item.clip_id, item.in_time, item.out_time) for item in items),
        chapters=chapters,
        angles=max(item.angle_count for item in items),
        video=longest.video,
        audio=longest.audio,
        subtitles=longest.subtitles,
    )
