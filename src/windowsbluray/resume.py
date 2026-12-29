"""Resume positions per disc, stored in resume.json (PLAN.md section 7.4).

Entries are keyed by disc id: ``{playlist, position, duration, name,
updated}``. Progress is not saved while a menu is active, while the playlist
is unknown, for titles under 10 minutes, or in the first 60 seconds. Past 95
percent the entry is deleted. The 200 most recent entries are kept.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from windowsbluray import paths

log = logging.getLogger(__name__)

MIN_DURATION = 600.0  # titles under 10 minutes are not saved
MIN_POSITION = 60.0  # the first 60 seconds are not saved
NEAR_END = 0.95  # past this fraction the entry is deleted
MAX_ENTRIES = 200  # keep the 200 most recent
RESUME_BACKOFF = 5.0  # resuming starts 5 seconds before the saved position


@dataclass
class ResumeEntry:
    playlist: int
    position: float
    duration: float
    name: str
    updated: float


def _quarantine(path: Path) -> None:
    """Rename an unreadable file to ``*.broken``. Never crash."""
    try:
        os.replace(path, path.with_name(path.name + ".broken"))
    except OSError as exc:
        log.warning("could not quarantine %s: %s", path, exc)


def _entry_from_dict(value: object) -> ResumeEntry | None:
    if not isinstance(value, dict):
        return None
    playlist = value.get("playlist")
    position = value.get("position")
    duration = value.get("duration")
    name = value.get("name")
    updated = value.get("updated")
    if not isinstance(playlist, int) or isinstance(playlist, bool) or playlist < 0:
        return None
    for number in (position, duration, updated):
        if not isinstance(number, (int, float)) or isinstance(number, bool):
            return None
    if not isinstance(name, str):
        return None
    if position < 0 or duration < 0:
        return None
    return ResumeEntry(
        playlist=playlist,
        position=float(position),
        duration=float(duration),
        name=name,
        updated=float(updated),
    )


class ResumeStore:
    """Reads and writes resume.json. Corrupt files are replaced by defaults."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path if path is not None else paths.resume_file()
        self._entries: dict[str, ResumeEntry] | None = None

    def entries(self) -> dict[str, ResumeEntry]:
        if self._entries is None:
            self._entries = self._load()
        return self._entries

    def get(self, disc_id: str) -> ResumeEntry | None:
        return self.entries().get(disc_id)

    def delete(self, disc_id: str) -> bool:
        entries = self.entries()
        if disc_id not in entries:
            return False
        del entries[disc_id]
        self._write()
        return True

    @staticmethod
    def should_save(
        playlist: int | None, position: float, duration: float, menu_active: bool = False
    ) -> bool:
        if menu_active:
            return False
        # FIXES B3: playlist 0 (00000.mpls) is valid and common; only None
        # or a negative number means unknown.
        if playlist is None or playlist < 0:
            return False
        if duration < MIN_DURATION:
            return False
        if position < MIN_POSITION:
            return False
        return True

    def record(
        self,
        disc_id: str,
        playlist: int | None,
        position: float,
        duration: float,
        name: str,
        menu_active: bool = False,
    ) -> bool:
        """Store progress. Returns whether the store changed."""
        if not self.should_save(playlist, position, duration, menu_active):
            return False
        entries = self.entries()
        if duration > 0 and position / duration > NEAR_END:
            return self.delete(disc_id)
        entries[disc_id] = ResumeEntry(
            playlist=playlist if playlist is not None else 0,
            position=position,
            duration=duration,
            name=name,
            updated=time.time(),
        )
        self._prune(entries)
        self._write()
        return True

    def resume(self, disc_id: str) -> tuple[str, float] | None:
        """``(target, start)`` for playback, or None when there is nothing."""
        entry = self.get(disc_id)
        if entry is None:
            return None
        target = f"mpls/{entry.playlist:05d}"
        start = max(0.0, entry.position - RESUME_BACKOFF)
        return target, start

    def _prune(self, entries: dict[str, ResumeEntry]) -> None:
        if len(entries) <= MAX_ENTRIES:
            return
        newest = sorted(entries.items(), key=lambda item: item[1].updated, reverse=True)[
            :MAX_ENTRIES
        ]
        entries.clear()
        entries.update(newest)

    def _load(self) -> dict[str, ResumeEntry]:
        entries: dict[str, ResumeEntry] = {}
        try:
            parsed = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return entries
        except (OSError, ValueError):
            _quarantine(self._path)
            return entries
        if not isinstance(parsed, dict):
            _quarantine(self._path)
            return entries
        for key, value in parsed.items():
            entry = _entry_from_dict(value)
            if entry is not None:
                entries[str(key)] = entry
        return entries

    def _write(self) -> bool:
        data = {key: asdict(entry) for key, entry in self.entries().items()}
        payload = json.dumps(data, indent=2, sort_keys=True)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self._path.parent),
                prefix=self._path.name + ".",
                suffix=".tmp",
                delete=False,
            )
            try:
                with handle:
                    handle.write(payload)
                os.replace(handle.name, self._path)
            except OSError:
                try:
                    os.unlink(handle.name)
                except OSError:
                    pass
                raise
        except OSError as exc:
            log.warning("could not save resume data: %s", exc)
            return False
        return True
