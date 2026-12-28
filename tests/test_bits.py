"""Tests for the bounds-checked reader in ``disc/bits.py``.

The reader is the single guard that keeps ``IndexError`` and ``struct.error``
out of the disc parsers, so its boundary behaviour is tested directly.
"""

from __future__ import annotations

import pytest

from windowsbluray.disc.bits import BitReader, BitReaderError


def test_reads_big_endian_integers() -> None:
    reader = BitReader(b"\x01\x02\x03\x04\x05\x06\x07\x08")
    assert reader.u8() == 1
    assert reader.u16() == 0x0203
    assert reader.u32() == 0x04050607
    assert reader.remaining() == 1
    with pytest.raises(BitReaderError):
        reader.u64()  # only one byte is left


def test_u64_needs_eight_bytes() -> None:
    reader = BitReader(bytes(range(8)))
    assert reader.u64() == 0x0001020304050607
    assert reader.eof()
    assert reader.size == 8
    with pytest.raises(BitReaderError):
        reader.u8()


def test_take_returns_and_advances() -> None:
    reader = BitReader(b"abcdef")
    assert reader.take(3) == b"abc"
    assert reader.pos == 3
    assert reader.take(3) == b"def"
    assert reader.eof()


def test_take_past_end_raises() -> None:
    reader = BitReader(b"abc")
    with pytest.raises(BitReaderError):
        reader.take(4)
    assert reader.pos == 0  # a failed read changes nothing


def test_take_zero_and_negative() -> None:
    reader = BitReader(b"ab")
    assert reader.take(0) == b""
    with pytest.raises(BitReaderError):
        reader.take(-1)


def test_seek_within_and_outside() -> None:
    reader = BitReader(b"abcde")
    reader.seek(4)
    assert reader.pos == 4
    assert reader.remaining() == 1
    reader.seek(5)  # exactly the end is allowed
    assert reader.eof()
    with pytest.raises(BitReaderError):
        reader.seek(6)
    with pytest.raises(BitReaderError):
        reader.seek(-1)


def test_skip_moves_forward() -> None:
    reader = BitReader(b"abcdef")
    reader.skip(3)
    assert reader.pos == 3
    with pytest.raises(BitReaderError):
        reader.skip(4)


def test_empty_buffer() -> None:
    reader = BitReader(b"")
    assert reader.size == 0
    assert reader.remaining() == 0
    assert reader.eof()
    with pytest.raises(BitReaderError):
        reader.u8()
