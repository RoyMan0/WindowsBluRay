"""Find libmpv and preload the user's decryption libraries (PLAN.md 7.2).

Environment variables for libbluray are set before libmpv loads. Loaded DLL
references are kept for the life of the process. On systems other than
Windows the user-library step does nothing, so the module imports cleanly on
the Linux development machine.
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from windowsbluray import paths

if TYPE_CHECKING:
    from windowsbluray.settings import Settings

# The load flags the plan requires for the user libraries.
_WINMODE = 0x1100

AACS_LIBRARY = "libaacs.dll"
BDPLUS_LIBRARY = "libbdplus.dll"

_loaded_dlls: list[object] = []  # keep the references alive
_load_errors: dict[str, str] = {}


class RuntimeMissing(Exception):
    """Raised when libmpv cannot be found."""


@dataclass(frozen=True)
class ComponentStatus:
    name: str
    found: bool
    path: str = ""
    error: str = ""


def _libmpv_names() -> tuple[str, ...]:
    if sys.platform == "win32":
        return ("libmpv-2.dll",)
    if sys.platform == "darwin":
        return ("libmpv.dylib", "libmpv.2.dylib")
    return ("libmpv.so.2", "libmpv.so")


def _find_in(folder: Path, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


def _find_libmpv() -> Path | None:
    base = paths.app_dir()
    for folder in (base, base / "vendor"):
        found = _find_in(folder, _libmpv_names())
        if found is not None:
            return found
    return None


def _find_user_library(name: str) -> Path | None:
    """The first existing file: ``app_dir()``, then ``data_dir()/libs``."""
    for folder in (paths.app_dir(), paths.libs_dir()):
        found = _find_in(folder, (name,))
        if found is not None:
            return found
    return None


def prepare(settings: Settings) -> Path:
    """Set up the environment so python-mpv and libbluray find what they need.

    Raises :class:`RuntimeMissing` when libmpv is not installed. Returns the
    path of the libmpv file that was found.
    """
    # 1. Java environment, before libmpv loads.
    java_home = (settings.java_home or "").strip()
    if java_home:
        os.environ["JAVA_HOME"] = java_home
    bdj_jar = (settings.bdj_jar or "").strip()
    if bdj_jar:
        os.environ["LIBBLURAY_CP"] = bdj_jar

    # 2. Find libmpv in app_dir(), then app_dir()/vendor.
    libmpv = _find_libmpv()
    if libmpv is None:
        raise RuntimeMissing(
            "libmpv was not found. Use the release build, or run "
            "tools/fetch_libmpv.py when working from source."
        )

    # 3. Put that folder first in PATH; python-mpv searches there.
    os.environ["PATH"] = str(libmpv.parent) + os.pathsep + os.environ.get("PATH", "")

    # 4. Preload the user's decryption libraries on Windows.
    if sys.platform == "win32":
        _preload_user_libraries()
    return libmpv


def _preload_user_libraries() -> None:
    for name in (AACS_LIBRARY, BDPLUS_LIBRARY):
        found = _find_user_library(name)
        if found is None:
            continue
        try:
            # FIXES D5: ``winmode`` has existed since Python 3.8 and the
            # app needs ``>=3.12``, so there is no fallback: loading
            # without the flag would hide missing dependencies.
            _loaded_dlls.append(ctypes.WinDLL(str(found), winmode=_WINMODE))
        except OSError as exc:
            _load_errors[name] = str(exc)


def _key_file_status(settings: Settings) -> ComponentStatus:
    """Where the key file is, without ever opening it."""
    chosen = (settings.key_file or "").strip()
    if chosen and Path(chosen).is_file():
        return ComponentStatus("key file", True, chosen)
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        default = Path(appdata) / "aacs" / "KEYDB.cfg"
        if default.is_file():
            return ComponentStatus("key file", True, str(default))
    return ComponentStatus("key file", False)


def status(settings: Settings) -> list[ComponentStatus]:
    """One row per runtime component: found, where, and any load error."""
    results: list[ComponentStatus] = []

    libmpv = _find_libmpv()
    results.append(ComponentStatus("libmpv", libmpv is not None, str(libmpv) if libmpv else ""))

    for name, label in ((AACS_LIBRARY, "AACS library"), (BDPLUS_LIBRARY, "BD+ library")):
        found = _find_user_library(name)
        results.append(
            ComponentStatus(
                label, found is not None, str(found) if found else "", _load_errors.get(name, "")
            )
        )

    results.append(_key_file_status(settings))

    java_home = (settings.java_home or "").strip()
    java_ok = bool(java_home) and Path(java_home).is_dir()
    results.append(ComponentStatus("Java", java_ok, java_home if java_ok else ""))

    bdj_jar = (settings.bdj_jar or "").strip()
    jar_ok = bool(bdj_jar) and Path(bdj_jar).is_file()
    results.append(ComponentStatus("BD-J jar", jar_ok, bdj_jar if jar_ok else ""))

    return results
