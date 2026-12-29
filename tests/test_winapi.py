"""Tests for winapi.py.

On a non-Windows machine every call must return its fallback and do nothing,
so the rest of the app runs on the Linux development machine. ``colorref`` is
pure arithmetic and is tested everywhere.
"""

from __future__ import annotations

import sys

import pytest

from windowsbluray import winapi


@pytest.mark.skipif(sys.platform == "win32", reason="tests the non-Windows fallbacks")
def test_fallbacks_do_nothing() -> None:
    assert winapi.optical_drives() == []
    assert winapi.volume_label("E:" + "\\") == ""
    assert winapi.on_battery() is False
    winapi.suppress_disk_dialogs()  # must not raise
    winapi.keep_awake(True)  # must not raise
    winapi.keep_awake(False)  # must not raise
    winapi.style_title_bar(0, (255, 0, 0))  # must not raise
    winapi.style_title_bar(12345, (1, 2, 3))  # must not raise either
    assert winapi.short_path("C:\\Program Files\\app") == "C:\\Program Files\\app"


def test_colorref_is_little_endian_rgb() -> None:
    assert winapi.colorref((0x12, 0x34, 0x56)) == 0x563412
    assert winapi.colorref((255, 255, 255)) == 0xFFFFFF
    assert winapi.colorref((0, 0, 0)) == 0
    # Values outside 0..255 are masked.
    assert winapi.colorref((256, 1, 2)) == 0x020100


def test_style_title_bar_survives_a_dwm_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """D2: a DwmSetWindowAttribute failure is logged, never raised.

    Windows versions without caption colors make the HRESULT call raise
    OSError; one failure must not stop the other attribute, and startup
    must not crash because of it.
    """
    calls: list[tuple] = []

    class FailingDwm:
        def DwmSetWindowAttribute(self, *args: object) -> None:
            calls.append(args)
            raise OSError("caption colors are not supported on this version")

    monkeypatch.setattr(winapi, "_IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "_dwmapi", FailingDwm())
    winapi.style_title_bar(12345, (1, 2, 3))  # must not raise
    assert len(calls) == 2  # both attributes were attempted


def test_module_imports_everywhere() -> None:
    # The point of the fallbacks: importing winapi never fails.
    assert winapi._IS_WINDOWS is (sys.platform == "win32")


class _FakeKernel32:
    """GetShortPathNameW returns the needed length when the buffer is small."""

    def __init__(self, result: str) -> None:
        self._result = result

    def GetShortPathNameW(self, _path: str, buffer: object, size: int) -> int:  # noqa: N802
        if len(self._result) + 1 > size:
            return len(self._result) + 1
        buffer.value = self._result  # type: ignore[attr-defined]
        return len(self._result)


@pytest.mark.parametrize("length", [20, 900])
def test_short_path_handles_long_results(monkeypatch: pytest.MonkeyPatch, length: int) -> None:
    result = "C:\\" + "A" * length
    monkeypatch.setattr(winapi, "_IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "_kernel32", _FakeKernel32(result), raising=False)
    assert winapi.short_path("C:\\Müller") == result
