"""A bounds-checked big-endian byte reader for the disc parsers.

Every read past the end of the data raises :class:`BitReaderError`. The
callers turn that into their own error types, so no caller ever sees an
``IndexError`` or ``struct.error``.
"""

from __future__ import annotations

import struct


class BitReaderError(Exception):
    """Raised when a read would go past the end of the data."""


class BitReader:
    """Reads big-endian integers and byte blocks from an immutable buffer."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    @property
    def pos(self) -> int:
        return self._pos

    @property
    def size(self) -> int:
        return len(self._data)

    def remaining(self) -> int:
        return len(self._data) - self._pos

    def eof(self) -> bool:
        return self._pos >= len(self._data)

    def seek(self, pos: int) -> None:
        if pos < 0 or pos > len(self._data):
            raise BitReaderError(f"cannot seek to {pos} in {len(self._data)} bytes")
        self._pos = pos

    def skip(self, count: int) -> None:
        self.seek(self._pos + count)

    def take(self, count: int) -> bytes:
        if count < 0:
            raise BitReaderError(f"negative read of {count} bytes")
        if self._pos + count > len(self._data):
            raise BitReaderError(f"read of {count} bytes at {self._pos} exceeds end")
        chunk = self._data[self._pos : self._pos + count]
        self._pos += count
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack(">Q", self.take(8))[0]
