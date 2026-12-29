"""Disc model: what the scanner finds and the parsers produce."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class SourceKind(Enum):
    DRIVE = "drive"
    FOLDER = "folder"
    ISO = "iso"


class MenuKind(Enum):
    NONE = "none"
    HDMV = "hdmv"
    BDJ = "bdj"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class VideoStream:
    codec: str
    resolution: str
    fps: str
    dynamic_range: str  # "SDR", "HDR10", "Dolby Vision", or "" when unknown


@dataclass(frozen=True)
class AudioStream:
    codec: str
    channels: str
    language: str
    pid: int = 0  # the stream PID from block 1 (UPDATE2 A2); 0 when unknown


@dataclass(frozen=True)
class SubtitleStream:
    language: str


@dataclass(frozen=True)
class Title:
    playlist: int
    duration: float
    clips: tuple[tuple[str, int, int], ...]  # (clip id, in ticks, out ticks)
    chapters: tuple[float, ...]  # seconds
    angles: int
    video: tuple[VideoStream, ...]
    audio: tuple[AudioStream, ...]
    subtitles: tuple[SubtitleStream, ...]


@dataclass(frozen=True)
class DiscInfo:
    kind: SourceKind
    device: str  # exact string for mpv's bluray-device
    root: Path | None
    name: str
    disc_id: str
    is_uhd: bool
    menu: MenuKind
    titles: tuple[Title, ...]
    encrypted: bool
