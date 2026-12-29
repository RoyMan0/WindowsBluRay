"""A tiny BD-J disc for the self-test (UPDATE2 E1).

The bytes were tried against libbluray 1.5.2 with Java 17: the index names a
BD-J first playback and top menu, and the single playlist runs 600 seconds
with one chapter. Writing this disc to a folder and loading ``bd://menu``
from it makes libbluray start Java, which is how ``--self-test`` proves that
the disc menus can run without a real disc. The disc carries no program, so
the Java errors that follow the start line are expected.
"""

from __future__ import annotations

import struct
from pathlib import Path


def _bdj_object(name: bytes) -> bytes:
    """A 12-byte playback object of type 2 (BD-J) for ``name``."""
    return bytes([0x80, 0, 0, 0, 0xC0, 0]) + name + b"\0"


def _index() -> bytes:
    """A complete ``index.bdmv`` whose first playback and top menu are BD-J."""
    app = struct.pack(">I", 34) + bytes(34)
    body = _bdj_object(b"00000") + _bdj_object(b"00000") + struct.pack(">H", 0)
    start = 40 + len(app)
    header = b"INDX0200" + struct.pack(">II", start, 0) + bytes(24)
    return header + app + struct.pack(">I", len(body)) + body


def _playlist() -> bytes:
    """A complete ``00000.mpls``: one PlayItem of 600 seconds, one chapter."""
    app = struct.pack(">I", 14) + bytes([0, 1]) + bytes(12)
    stream = bytes([9, 1]) + struct.pack(">H", 0x1011) + bytes(6) + bytes([5, 0x1B, 0x61, 0, 0, 0])
    table = (
        struct.pack(">HH", 12 + len(stream), 0)
        + bytes([1, 0, 0, 0, 0, 0, 0, 0])
        + bytes(4)
        + stream
    )
    item = b"00000M2TS" + struct.pack(">HB", 1, 0) + struct.pack(">II", 45000, 45000 * 601)
    item += bytes(12) + table
    items = struct.pack(">HHH", 0, 1, 0) + struct.pack(">H", len(item)) + item
    items = struct.pack(">I", len(items)) + items
    mark = struct.pack(">H", 1) + bytes([0, 1]) + struct.pack(">HIHI", 0, 45000, 0xFFFF, 0)
    mark = struct.pack(">I", len(mark)) + mark
    start = 40 + len(app)
    header = b"MPLS0200" + struct.pack(">III", start, start + len(items), 0) + bytes(20)
    return header + app + items + mark


def write(root: Path) -> None:
    """Write the tiny disc under ``root``: ``BDMV/index.bdmv`` and
    ``BDMV/PLAYLIST/00000.mpls``."""
    playlist = root / "BDMV" / "PLAYLIST"
    playlist.mkdir(parents=True, exist_ok=True)
    (root / "BDMV" / "index.bdmv").write_bytes(_index())
    (playlist / "00000.mpls").write_bytes(_playlist())
