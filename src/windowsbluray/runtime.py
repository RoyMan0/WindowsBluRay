"""Find libmpv and preload the user's decryption libraries (PLAN.md 7.2).

UPDATE2 D1 added the bundled Java for disc menus: ``java/`` and ``bdj/``
beside the app (then in ``vendor/``) are found, their folders go into
``JAVA_HOME`` and ``LIBBLURAY_CP`` — with a trailing backslash — and on
Windows ``jvm.dll`` is loaded before libmpv so libbluray reuses it.
Environment variables for libbluray are set before libmpv loads. Loaded
DLL references are kept for the life of the process. On systems other
than Windows the user-library step does nothing, so the module imports
cleanly on the Linux development machine.
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from windowsbluray import paths, winapi

if TYPE_CHECKING:
    from windowsbluray.settings import Settings

# The load flags the plan requires for the user libraries.
_WINMODE = 0x1100

AACS_LIBRARY = "libaacs.dll"
BDPLUS_LIBRARY = "libbdplus.dll"

# UPDATE2 D1: the bundled Java for disc menus. The JAR names must match
# the libbluray version inside the pinned libmpv-2.dll exactly (Part C).
_JVM_RELATIVE = Path("bin") / "server" / "jvm.dll"
_JAR_NAMES = ("libbluray-j2se-1.5.2.jar", "libbluray-awt-j2se-1.5.2.jar")
_JAVA_NON_ASCII = "Move the app to a folder whose name has only English letters."

_loaded_dlls: list[object] = []  # keep the references alive
_load_errors: dict[str, str] = {}
_jvm_dll: object | None = None  # UPDATE2 D1: keep jvm.dll alive
_dll_directories: list[object] = []  # UPDATE2 D1: keep the directory handles
_java_ready: bool = False  # UPDATE2 D1: the result of the last prepare()
_java_error: str = ""  # why Java is not usable, when the files are there
# UPDATE3 D5: loading jvm.dll failed — the recorded error can carry a path,
# so the session line uses this flag and names the reason instead.
_java_load_failed: bool = False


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


def _find_java() -> tuple[Path, Path] | None:
    """The bundled ``java/`` and ``bdj/`` folders (UPDATE2 D1).

    They are looked for beside the app first, then in ``app_dir()/vendor``.
    Both must be complete — ``jvm.dll`` plus the two JAR files — to count.
    """
    base = paths.app_dir()
    for folder in (base, base / "vendor"):
        java = folder / "java"
        bdj = folder / "bdj"
        if (java / _JVM_RELATIVE).is_file() and all((bdj / name).is_file() for name in _JAR_NAMES):
            return java, bdj
    return None


def _java_env_items(java: Path, bdj: Path) -> list[tuple[str, str]]:
    """The environment variables libbluray reads for disc menus."""
    roots = paths.data_dir() / "bdj"
    return [
        ("JAVA_HOME", str(java)),
        ("LIBBLURAY_CP", str(bdj)),
        ("LIBBLURAY_PERSISTENT_ROOT", str(roots / "persistent")),
        ("LIBBLURAY_CACHE_ROOT", str(roots / "cache")),
    ]


def _ascii_value(text: str) -> str | None:
    """A path as libbluray can read it: itself when plain ASCII, else its
    Windows short form. ``None`` when neither is ASCII."""
    if text.isascii():
        return text
    short = winapi.short_path(text)
    return short if short.isascii() else None


def _load_jvm(java: Path) -> bool:
    """Load ``jvm.dll`` before libmpv, on Windows only (UPDATE2 D1).

    libbluray looks for the DLLs ``jvm.dll`` needs beside the exe and in
    System32 only, but they are in ``java/bin``; loading ``jvm.dll`` first
    makes Windows reuse the loaded one. The directory handle and the DLL
    reference are kept for the life of the process. ``False`` when the
    load fails: Java is then not usable, but playback without Java menus
    still works.
    """
    global _jvm_dll, _java_error, _java_load_failed
    try:
        _dll_directories.append(os.add_dll_directory(str(java / "bin")))
        _jvm_dll = ctypes.WinDLL(str(java / _JVM_RELATIVE), winmode=_WINMODE)
    except OSError as exc:
        _java_error = str(exc)
        _java_load_failed = True
        return False
    return True


def _setup_java() -> None:
    """Point libbluray at the bundled Java, before libmpv loads (D1).

    The app's own values replace anything the user's system has. Java
    stays unusable — with the reason recorded — when the files are
    missing, when a path cannot be made ASCII, or when loading ``jvm.dll``
    fails on Windows; playback without Java menus still works then.
    """
    global _java_ready, _java_error, _java_load_failed
    _java_ready = False
    _java_error = ""
    _java_load_failed = False
    found = _find_java()
    if found is None:
        return
    java, bdj = found
    # The data folders must exist first: Windows only knows a short form for
    # a folder that is there.
    roots = paths.data_dir() / "bdj"
    try:
        for folder in (roots / "persistent", roots / "cache"):
            folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _java_error = f"The disc data folder could not be created: {exc.strerror}"
        return
    resolved: dict[str, str] = {}
    for name, text in _java_env_items(java, bdj):
        value = _ascii_value(text)
        if value is None:
            _java_error = _JAVA_NON_ASCII
            return
        if name == "LIBBLURAY_CP":
            value += "\\"  # libbluray treats a folder without it as a file
        resolved[name] = value
    os.environ.update(resolved)
    if sys.platform == "win32" and not _load_jvm(java):
        return
    _java_ready = True


def java_ready() -> bool:
    """True when the bundled Java for disc menus is usable (UPDATE2 D1).

    False until :func:`prepare` has run and found a complete, loadable
    ``java/`` and ``bdj/`` pair.
    """
    return _java_ready


def java_not_ready_reason() -> str:
    """Why the bundled Java for disc menus is not usable — without paths.

    UPDATE3 D5: the session line "Java menus not ready: <reason>" needs a
    reason that never carries a path. Empty when Java is ready. The
    recorded load error can name a DLL path, so a ``jvm.dll`` load failure
    is reported by the flag, not by the error text.
    """
    if _java_ready:
        return ""
    if _find_java() is None:
        return "the bundled Java files are missing"
    if _java_load_failed:
        return "jvm.dll could not be loaded"
    if _java_error:
        return _java_error
    return "Java could not start"


def java_files_found() -> bool:
    """True when the bundled ``java/`` and ``bdj/`` folders are complete.

    UPDATE2 E2: the self-test's Java step needs to tell "the files are not
    here" — a SKIP when running from source, a FAIL in a frozen build —
    apart from "Java could not start", which is the probe's job.
    """
    return _find_java() is not None


def prepare(settings: Settings) -> Path:
    """Set up the environment so python-mpv and libbluray find what they need.

    Raises :class:`RuntimeMissing` when libmpv is not installed. Returns the
    path of the libmpv file that was found. ``settings`` carries no Java
    paths any more (UPDATE2 D2): the bundled folders beside the app are used.
    """
    # 1. The bundled Java for disc menus, before libmpv loads (UPDATE2 D1).
    _setup_java()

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
        return ComponentStatus("Key file", True, chosen)
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        default = Path(appdata) / "aacs" / "KEYDB.cfg"
        if default.is_file():
            return ComponentStatus("Key file", True, str(default))
    return ComponentStatus("Key file", False)


def _java_status() -> ComponentStatus:
    """One "Java menus" row (UPDATE2 D1 replaces "Java" and "BD-J jar")."""
    found = _find_java()
    if found is None:
        return ComponentStatus("Java menus", False)
    java, bdj = found
    for _name, text in _java_env_items(java, bdj):
        if _ascii_value(text) is None:
            return ComponentStatus("Java menus", False, "", _JAVA_NON_ASCII)
    if _java_error:
        # The files are there, but loading jvm.dll failed (UPDATE2 D1).
        return ComponentStatus("Java menus", True, str(java), _java_error)
    return ComponentStatus("Java menus", True, str(java))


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
    results.append(_java_status())

    return results
