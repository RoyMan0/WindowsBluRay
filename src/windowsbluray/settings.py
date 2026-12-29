"""User settings: a dataclass with JSON load and save (PLAN.md section 7.4).

Unknown keys are ignored, invalid values are replaced with defaults field by
field, and an unreadable file is renamed to ``*.broken``. Saving writes a
temporary file and then ``os.replace``. Nothing here ever crashes.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from windowsbluray import paths

log = logging.getLogger(__name__)

QUALITY_VALUES = ("auto", "quality", "performance")
DEINTERLACE_VALUES = ("auto", "yes", "no")
MIN_BRIGHTNESS = 10
MAX_BRIGHTNESS = 10000
MAX_VOLUME = 100


@dataclass
class Settings:
    quality: str = "auto"
    hardware_decoding: bool = True
    passthrough: bool = False
    deinterlace: str = "auto"
    subtitle_brightness: int = 150
    volume: int = 100
    audio_language: str = ""
    subtitle_language: str = ""
    subtitles_on: bool = False
    start_with_menu: bool = False
    # UPDATE3 B4/B9: the disc is opened in the background when it appears,
    # and ``last_start`` is what the user is expected to press next.
    prepare_discs: bool = True
    last_start: str = "movie"
    resume_enabled: bool = True
    key_file: str = ""
    hdr_hint_shown: bool = False
    window_geometry: str = ""


def _valid(field_name: str, value: object) -> bool:
    defaults = {f.name: f.default for f in dataclasses.fields(Settings)}
    default = defaults[field_name]
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        if not isinstance(value, int) or isinstance(value, bool):
            return False
        if field_name == "subtitle_brightness":
            return MIN_BRIGHTNESS <= value <= MAX_BRIGHTNESS
        if field_name == "volume":
            return 0 <= value <= MAX_VOLUME
        return True
    if not isinstance(value, str):
        return False
    if field_name == "quality":
        return value in QUALITY_VALUES
    if field_name == "deinterlace":
        return value in DEINTERLACE_VALUES
    if field_name == "last_start":
        # UPDATE3 B4: the expected press is the movie or the disc menu.
        return value in ("movie", "menu")
    return True


def _from_dict(data: dict) -> Settings:
    settings = Settings()
    for field in dataclasses.fields(Settings):
        if field.name in data and _valid(field.name, data[field.name]):
            setattr(settings, field.name, data[field.name])
    return settings


def _quarantine(path: Path) -> None:
    """Rename an unreadable file to ``*.broken``. Never crash."""
    try:
        os.replace(path, path.with_name(path.name + ".broken"))
    except OSError as exc:
        log.warning("could not quarantine %s: %s", path, exc)


def load(path: Path | None = None) -> Settings:
    """Read the settings file. A missing or broken file gives the defaults."""
    target = path if path is not None else paths.settings_file()
    data: dict = {}
    try:
        parsed = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(parsed, dict):
            data = parsed
        elif target.exists():
            _quarantine(target)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        _quarantine(target)
    return _from_dict(data)


def save(settings: Settings, path: Path | None = None) -> bool:
    """Write atomically. Returns whether the file was written."""
    target = path if path is not None else paths.settings_file()
    data = {f.name: getattr(settings, f.name) for f in dataclasses.fields(Settings)}
    payload = json.dumps(data, indent=2, sort_keys=True)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target.parent),
            prefix=target.name + ".",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                handle.write(payload)
            os.replace(handle.name, target)
        except OSError:
            try:
                os.unlink(handle.name)
            except OSError:
                pass
            raise
    except OSError as exc:
        log.warning("could not save settings: %s", exc)
        return False
    return True
