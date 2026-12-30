"""Save the logs for a report (UPDATE3 Part D).

The person who tests is not the person who reads the logs, and both logs
carry the Windows user name. This module gathers the log files, builds
``info.txt``, removes the personal details with :func:`redact` and writes
the ZIP. It is Qt-free on purpose: the export must work without a running
interface, and the pure pieces are testable on the development machine.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import platform
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from windowsbluray import APP_NAME, __version__, paths, runtime
from windowsbluray.settings import Settings

log = logging.getLogger(__name__)

# The fixed entry names in the ZIP and the suggested file name. They never
# carry a user name (UPDATE3 D3).
INFO_NAME = "info.txt"
ZIP_NAME_FORMAT = "WindowsBluRay-logs-{stamp}.zip"
STAMP_FORMAT = "%Y%m%d-%H%M"

# The log files the export reads, in the order they appear in the ZIP.
# ``mpv.previous.log`` is included only when it is there.
LOG_NAMES = ("app.log", "mpv.log")
PREVIOUS_LOG_NAME = "mpv.previous.log"

# The status of one log file in info.txt (UPDATE3 D2): a log read while the
# app or mpv still holds it open is saved, a missing or locked one is named.
STATUS_SAVED = "saved"
STATUS_MISSING = "missing"
STATUS_LOCKED = "locked"

# libbluray tries libmmbd64 by itself; the report says only whether it is
# beside the exe or in the libs folder, never a path (UPDATE3 D2,
# PLAN.md section 3 fact 9).
MMBD_LIBRARY = "libmmbd64.dll"

# The settings never written into info.txt: they point at the user's own
# files and window (UPDATE3 D2).
EXCLUDED_SETTINGS = ("key_file", "window_geometry")

# A name is only replaced when it is long enough to be a real one, and only
# as a whole word (UPDATE3 D3).
MIN_NAME_LENGTH = 3

# The home folder is matched case-insensitively with ``\``, ``\\`` and ``/``
# as separators; the boundary stops a longer folder name from being matched
# partly. A space is no boundary: logs often carry prose after a path.
_HOME_BOUNDARY = r"(?![A-Za-z0-9._-])"
_SEPARATORS = r"(?:[\\/]+)"

# The folder that follows ``Users`` in any Windows path — a drive-letter or
# a UNC path — becomes ``[user]``, whether it is the current user or has
# spaces (UPDATE3 D3). The head keeps the original separators and the
# original spelling of ``Users``.
_USERS_FOLDER_RE = re.compile(
    r"(?P<head>(?:[A-Za-z]:|[\\/]{2}[^\\/]+[\\/]+[^\\/]+)[\\/]+users[\\/]+)(?P<name>[^\\/\r\n]+)",
    re.IGNORECASE,
)

# The drive number in ``id=7F00AA11BB22`` — eight or more hex digits —
# becomes ``id=[drive]`` (UPDATE3 D3).
_DRIVE_ID_RE = re.compile(r"id=[0-9A-Fa-f]{8,}", re.IGNORECASE)


def _replace_home(text: str, home: str) -> str:
    """Replace the home folder with ``[home]``, whatever the separators."""
    home = home.strip()
    if not home:
        return text
    parts = [part for part in re.split(r"[\\/]+", home) if part]
    if not parts:
        return text
    leading = _SEPARATORS + "?" if home[0] in ("/" + "\\") else ""
    pattern = re.compile(
        leading + _SEPARATORS.join(re.escape(part) for part in parts) + _HOME_BOUNDARY,
        re.IGNORECASE,
    )
    return pattern.sub("[home]", text)


def _replace_word(text: str, word: str, replacement: str) -> str:
    """Replace ``word`` with ``replacement`` as a whole word, case-insensitively."""
    word = word.strip()
    if len(word) < MIN_NAME_LENGTH:
        return text
    pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
    return pattern.sub(replacement, text)


def _replace_users_folder(text: str) -> str:
    """The folder name after ``Users`` becomes ``[user]``, keeping the head."""
    return _USERS_FOLDER_RE.sub(lambda match: match.group("head") + "[user]", text)


def redact(text: str, user: str, computer: str, home: str) -> str:
    """Remove personal details from log text (UPDATE3 D3).

    The home folder becomes ``[home]`` whatever the separator spelling; the
    user and computer names become ``[user]`` and ``[computer]`` as whole
    words of at least three characters; the folder that follows ``Users``
    in any Windows path becomes ``[user]``; and a drive number of eight or
    more hex digits after ``id=`` becomes ``id=[drive]``. Pure, so the
    export and its tests never depend on the machine running them.
    """
    result = _replace_home(text, home)
    result = _replace_word(result, user, "[user]")
    result = _replace_word(result, computer, "[computer]")
    result = _replace_users_folder(result)
    return _DRIVE_ID_RE.sub("id=[drive]", result)


def machine_names() -> tuple[str, str, str]:
    """The ``(user, computer, home)`` triplet the redaction works with."""
    user = ""
    for name in ("USERNAME", "USER", "LOGNAME"):
        user = os.environ.get(name, "").strip()
        if user:
            break
    if not user:
        user = Path.home().name
    return user, platform.node().strip(), str(Path.home())


# --- D2: the contents of info.txt --------------------------------------------


@dataclass(frozen=True)
class LogFile:
    """One log file of the report: its name, its status and its content."""

    name: str
    status: str
    content: str = ""


def _read_text_file(path: Path) -> str:
    """Read a file even while another process holds it open (UPDATE3 D2).

    A separate function so the tests can fake a locked file without file
    modes, which behave differently on the Windows CI runner.
    """
    return path.read_text(encoding="utf-8", errors="replace")


def read_log(path: Path) -> LogFile:
    """Read one log file; a missing or locked one is named, never fatal."""
    try:
        content = _read_text_file(path)
    except FileNotFoundError:
        return LogFile(path.name, STATUS_MISSING)
    except OSError:
        return LogFile(path.name, STATUS_LOCKED)
    return LogFile(path.name, STATUS_SAVED, content)


def collect_logs(logs_dir: Path) -> list[LogFile]:
    """The logs of the report: ``app.log`` and ``mpv.log`` always get a
    line, ``mpv.previous.log`` only when it is there (UPDATE3 D2)."""
    entries = [read_log(logs_dir / name) for name in LOG_NAMES]
    previous = logs_dir / PREVIOUS_LOG_NAME
    if previous.exists():
        entries.append(read_log(previous))
    return entries


def mmbd_location() -> str:
    """Whether ``libmmbd64.dll`` is in a folder where it can be found.
    Its presence only, never a path (UPDATE3 D2)."""
    if (paths.app_dir() / MMBD_LIBRARY).is_file():
        return "beside the exe"
    if (paths.libs_dir() / MMBD_LIBRARY).is_file():
        return "in the libs folder"
    # libbluray looks in Windows' own system folder as well, and accepts the
    # library under two other names (0.2.2).
    system_root = os.environ.get("SystemRoot", "").strip()
    if system_root:
        for name in (MMBD_LIBRARY, "libmmbd.dll", "libaacs.dll"):
            if (Path(system_root) / "System32" / name).is_file():
                if name == MMBD_LIBRARY:
                    return "in the Windows system folder"
                return f"in the Windows system folder as {name}"
    return "not found"


def component_states(settings: Settings) -> list[tuple[str, str]]:
    """One ``(name, state)`` pair per runtime component. The state reads
    ``found``, ``not found`` or ``could not be loaded`` — without any path
    (UPDATE3 D2)."""
    states: list[tuple[str, str]] = []
    for status in runtime.status(settings):
        if status.error:
            state = "could not be loaded"
        elif status.found:
            state = "found"
        else:
            state = "not found"
        states.append((status.name, state))
    return states


def settings_lines(settings: Settings) -> list[str]:
    """The settings as ``name: value`` lines, except ``key_file`` and
    ``window_geometry`` (UPDATE3 D2)."""
    lines: list[str] = []
    for field in dataclasses.fields(Settings):
        if field.name in EXCLUDED_SETTINGS:
            continue
        lines.append(f"{field.name}: {getattr(settings, field.name)}")
    return lines


def build_info_text(
    app_version: str,
    windows_version: str,
    components: Iterable[tuple[str, str]],
    mmbd: str,
    settings: Settings,
    log_files: Iterable[LogFile],
) -> str:
    """The text of ``info.txt`` (UPDATE3 D2): the versions, the component
    states without paths, the ``libmmbd64.dll`` presence, the settings
    without the key file and the geometry, and the state of every log."""
    lines = [
        f"{APP_NAME} logs",
        "",
        f"App version: {app_version}",
        f"Windows version: {windows_version}",
        "",
        "Runtime components:",
    ]
    lines.extend(f"{name}: {state}" for name, state in components)
    lines.extend(["", f"{MMBD_LIBRARY}: {mmbd}", "", "Settings:"])
    lines.extend(settings_lines(settings))
    lines.extend(["", "Logs:"])
    lines.extend(f"{entry.name}: {entry.status}" for entry in log_files)
    return "\n".join(lines) + "\n"


# --- D1: writing the ZIP ------------------------------------------------------


@dataclass(frozen=True)
class ExportResult:
    """Whether the ZIP was written, with a plain message either way."""

    ok: bool
    message: str


SUCCESS_MESSAGE = "The logs were saved."
FAILURE_MESSAGE = "The logs could not be saved."


def suggested_zip_name(now: datetime | None = None) -> str:
    """``WindowsBluRay-logs-YYYYMMDD-HHMM.zip`` — no user name in it (D3)."""
    stamp = (now if now is not None else datetime.now()).strftime(STAMP_FORMAT)
    return ZIP_NAME_FORMAT.format(stamp=stamp)


def export_logs(
    target: Path,
    settings: Settings,
    names: tuple[str, str, str] | None = None,
) -> ExportResult:
    """Write the report ZIP: ``info.txt`` and every readable log, redacted
    (UPDATE3 D1, D2, D3). Never raises — a failure comes back as a plain
    message, and the message never carries a path either."""
    user, computer, home = names if names is not None else machine_names()
    try:
        log_files = collect_logs(paths.logs_dir())
        info = build_info_text(
            app_version=__version__,
            windows_version=platform.platform(),
            components=component_states(settings),
            mmbd=mmbd_location(),
            settings=settings,
            log_files=log_files,
        )
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(INFO_NAME, redact(info, user, computer, home))
            for entry in log_files:
                if entry.status == STATUS_SAVED:
                    archive.writestr(entry.name, redact(entry.content, user, computer, home))
    except OSError:
        # A target that cannot be written, a log that cannot be read: a
        # plain message, never a crash and never a path (UPDATE3 D1).
        log.warning("the logs could not be saved", exc_info=True)
        return ExportResult(False, FAILURE_MESSAGE)
    return ExportResult(True, SUCCESS_MESSAGE)
