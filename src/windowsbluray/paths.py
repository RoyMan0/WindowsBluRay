"""Every filesystem location the app uses (PLAN.md section 7.1).

The data folder holds settings.json, resume.json, logs/ and libs/. The
``WINDOWSBLURAY_DATA_DIR`` environment variable overrides it; tests always
point it at a temporary folder.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "WindowsBluRay"
DATA_DIR_ENV = "WINDOWSBLURAY_DATA_DIR"
MAX_LOG_BYTES = 5 * 1024 * 1024  # a bigger log is deleted at startup
LOG_NAMES = ("app.log", "mpv.log")


def app_dir() -> Path:
    """The folder of ``sys.executable`` when frozen, otherwise the repo root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """The per-user data folder, created when first used.

    On Windows ``%LOCALAPPDATA%\\WindowsBluRay``; elsewhere
    ``$XDG_DATA_HOME/WindowsBluRay`` falling back to ``~/.local/share``.
    ``WINDOWSBLURAY_DATA_DIR`` wins over everything.
    """
    override = os.environ.get(DATA_DIR_ENV, "").strip()
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local).expanduser() if local else Path.home() / "AppData" / "Local"
        path = base / APP_NAME
    else:
        xdg = os.environ.get("XDG_DATA_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
        path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    return data_dir() / "settings.json"


def resume_file() -> Path:
    return data_dir() / "resume.json"


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def app_log() -> Path:
    return logs_dir() / "app.log"


def mpv_log() -> Path:
    return logs_dir() / "mpv.log"


def mpv_previous_log() -> Path:
    """The log of the last run, kept by UPDATE3 D4: mpv empties ``mpv.log``
    at every start, so it is renamed here before a new run empties it."""
    return logs_dir() / "mpv.previous.log"


def libs_dir() -> Path:
    path = data_dir() / "libs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def trim_logs() -> None:
    """Delete a log larger than 5 MB. Call once at startup."""
    for name in LOG_NAMES:
        path = logs_dir() / name
        try:
            if path.stat().st_size > MAX_LOG_BYTES:
                path.unlink()
        except OSError:
            pass
