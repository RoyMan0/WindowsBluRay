"""All ctypes calls into Windows, with safe fallbacks on other systems.

On non-Windows systems every function returns its fallback and does
nothing, so the rest of the app imports cleanly on the Linux development
machine. See PLAN.md section 7.3.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

_IS_WINDOWS = sys.platform == "win32"

DRIVE_CDROM = 5
_ERROR_MODE_FAIL_CRITICAL = 1
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
_EXECUTION_STATE_KEEP_AWAKE = 0x80000003
# ES_CONTINUOUS alone releases the previous request.
_EXECUTION_STATE_RELEASE = 0x80000000
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_CAPTION_COLOR = 35


class SystemPowerStatus(ctypes.Structure):
    """Mirrors Win32 SYSTEM_POWER_STATUS."""

    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("Reserved1", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


if _IS_WINDOWS:
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _kernel32.GetLogicalDrives.restype = wintypes.DWORD
    _kernel32.GetLogicalDrives.argtypes = []

    _kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetDriveTypeW.restype = wintypes.UINT

    _kernel32.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    _kernel32.GetVolumeInformationW.restype = wintypes.BOOL

    _kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SystemPowerStatus)]
    _kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

    _kernel32.SetErrorMode.argtypes = [wintypes.UINT]
    _kernel32.SetErrorMode.restype = wintypes.UINT

    _kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
    _kernel32.SetThreadExecutionState.restype = wintypes.DWORD

    _kernel32.GetShortPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    _kernel32.GetShortPathNameW.restype = wintypes.DWORD

    _dwmapi = ctypes.WinDLL("dwmapi.dll")
    _dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _dwmapi.DwmSetWindowAttribute.restype = ctypes.HRESULT
else:
    _kernel32 = None
    _dwmapi = None

_error_mode_applied = False
_keep_awake_active = False


def optical_drives() -> list[str]:
    """Roots of the optical drives, each like ``E:\\``. ``[]`` elsewhere."""
    if not _IS_WINDOWS or _kernel32 is None:
        return []
    mask = _kernel32.GetLogicalDrives()
    drives: list[str] = []
    for index in range(26):
        if mask & (1 << index):
            root = f"{chr(ord('A') + index)}:\\"
            if _kernel32.GetDriveTypeW(root) == DRIVE_CDROM:
                drives.append(root)
    return drives


def volume_label(root: str) -> str:
    """The volume label of a drive root, or ``""`` on failure or elsewhere."""
    if not _IS_WINDOWS or _kernel32 is None:
        return ""
    name = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD()
    max_component = wintypes.DWORD()
    fs_flags = wintypes.DWORD()
    fs_name = ctypes.create_unicode_buffer(261)
    ok = _kernel32.GetVolumeInformationW(
        root,
        name,
        len(name),
        ctypes.byref(serial),
        ctypes.byref(max_component),
        ctypes.byref(fs_flags),
        fs_name,
        len(fs_name),
    )
    return name.value if ok else ""


def on_battery() -> bool:
    """``True`` when the PC runs on battery. ``False`` elsewhere or unknown."""
    if not _IS_WINDOWS or _kernel32 is None:
        return False
    status = SystemPowerStatus()
    if not _kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return False
    return status.ACLineStatus == 0


def suppress_disk_dialogs() -> None:
    """Silence the Windows disk-error dialogs. Once at startup."""
    global _error_mode_applied
    if not _IS_WINDOWS or _kernel32 is None or _error_mode_applied:
        return
    _kernel32.SetErrorMode(_ERROR_MODE_FAIL_CRITICAL)
    _error_mode_applied = True


def keep_awake(active: bool) -> None:
    """Hold or release the "do not sleep" request. Nothing elsewhere."""
    global _keep_awake_active
    if not _IS_WINDOWS or _kernel32 is None:
        return
    if active == _keep_awake_active:
        return
    flags = _EXECUTION_STATE_KEEP_AWAKE if active else _EXECUTION_STATE_RELEASE
    _kernel32.SetThreadExecutionState(flags)
    _keep_awake_active = active


def colorref(rgb: tuple[int, int, int]) -> int:
    """Win32 COLORREF: ``0x00BBGGRR`` with red in the low byte."""
    r, g, b = rgb
    return (r & 0xFF) | ((g & 0xFF) << 8) | ((b & 0xFF) << 16)


def short_path(path: str) -> str:
    """The Windows 8.3 short form of a path. ``path`` elsewhere.

    UPDATE2 D1: libbluray reads its environment as UTF-8 while Windows
    hands the paths over in the system code page, so a folder name with
    accents breaks it. The short form is plain ASCII; when the volume has
    no 8.3 naming the call fails and ``path`` comes back unchanged.
    """
    if not _IS_WINDOWS or _kernel32 is None:
        return path
    size = 260
    for _attempt in range(2):
        buffer = ctypes.create_unicode_buffer(size)
        length = _kernel32.GetShortPathNameW(path, buffer, size)
        if length == 0:
            return path
        if length < size:
            return buffer.value
        size = length  # too small: Windows returned the length it needs
    return path


def style_title_bar(hwnd: int, rgb: tuple[int, int, int]) -> None:
    """Dark title bar with the given caption color. Nothing elsewhere.

    FIXES D2: each call is wrapped, because ``DwmSetWindowAttribute``
    raises ``OSError`` on Windows versions without caption colors; a
    failure is logged and never crashes the startup.
    """
    if not _IS_WINDOWS or _dwmapi is None or not hwnd:
        return
    use_dark = ctypes.c_int(1)
    try:
        _dwmapi.DwmSetWindowAttribute(
            hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(use_dark), ctypes.sizeof(use_dark)
        )
    except OSError:
        log.warning("the dark title bar mode was not accepted", exc_info=True)
    caption = ctypes.c_uint(colorref(rgb))
    try:
        _dwmapi.DwmSetWindowAttribute(
            hwnd, _DWMWA_CAPTION_COLOR, ctypes.byref(caption), ctypes.sizeof(caption)
        )
    except OSError:
        log.warning("the caption color was not accepted", exc_info=True)
