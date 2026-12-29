"""Parse ``BDMV/index.bdmv`` to find the menu kind and UHD flag.

The layout follows PLAN.md section 5.3. A missing or bad file gives
``MenuKind.UNKNOWN``; this module never raises for bad content.
"""

from __future__ import annotations

from dataclasses import dataclass

from windowsbluray.disc.bits import BitReader, BitReaderError
from windowsbluray.disc.models import MenuKind


@dataclass(frozen=True)
class IndexInfo:
    menu: MenuKind
    is_uhd: bool


def _object_kind(data: bytes, offset: int) -> tuple[int, int] | None:
    """Return (type, id) of a 12-byte playback object, or None if it does
    not fit in the data.

    The top two bits of the first byte give the type: 1 is HDMV, 2 is BD-J.
    For HDMV the ``u16`` at offset +6 is the ID; ``0xFFFF`` means none.
    """
    if offset < 0 or offset + 12 > len(data):
        return None
    kind = data[offset] >> 6
    if kind == 1:
        return kind, int.from_bytes(data[offset + 6 : offset + 8], "big")
    return kind, -1


def parse_index(data: bytes) -> IndexInfo:
    """Parse index.bdmv bytes. Never raises for bad content."""
    unknown = IndexInfo(menu=MenuKind.UNKNOWN, is_uhd=False)
    try:
        if len(data) < 12:
            return unknown
        reader = BitReader(data)
        if reader.take(4) != b"INDX":
            return unknown
        is_uhd = reader.take(4) == b"0300"  # the version is ASCII text
        index_start = reader.u32()
        # The objects sit at index_start + 4 and index_start + 16.
        first_playback = _object_kind(data, index_start + 4)
        top_menu = _object_kind(data, index_start + 16)
    except (BitReaderError, IndexError, ValueError):
        return unknown
    if first_playback is None or top_menu is None:
        return unknown
    # Only types 1 (HDMV) and 2 (BD-J) are defined; anything else is a bad file.
    if first_playback[0] not in (1, 2) or top_menu[0] not in (1, 2):
        return unknown

    if first_playback[0] == 2 or top_menu[0] == 2:
        return IndexInfo(menu=MenuKind.BDJ, is_uhd=is_uhd)
    if top_menu[0] == 1 and top_menu[1] != 0xFFFF:
        return IndexInfo(menu=MenuKind.HDMV, is_uhd=is_uhd)
    return IndexInfo(menu=MenuKind.NONE, is_uhd=is_uhd)
