"""Open a disc source and describe it.

Accepts a drive root, a folder containing ``BDMV``, the ``BDMV`` folder
itself, any file directly inside ``BDMV``, or an ``.iso`` file. Names are
matched without case sensitivity. See PLAN.md section 5.4.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path

from windowsbluray import winapi
from windowsbluray.disc.index import IndexInfo, parse_index
from windowsbluray.disc.models import DiscInfo, MenuKind, SourceKind, Title
from windowsbluray.disc.mpls import MplsError, parse_mpls

log = logging.getLogger(__name__)

FALLBACK_NAME = "Blu-ray Disc"
MIN_VISIBLE_SECONDS = 120.0
ISO_ID_WINDOW = 4 * 1024 * 1024

_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/]*$")
_PLAYLIST_RE = re.compile(r"^(\d{5})\.mpls$", re.IGNORECASE)


class DiscError(Exception):
    """A friendly, user-facing failure message."""


def short_source(path: str | Path) -> str:
    """The drive letter, or the last folder or file name — never a full path.

    UPDATE2 B2: the app log must not carry the user's folder names, so every
    log line about a disc names it by its drive letter (``E:``) or by the
    last name in its path (``movie.iso``). Both separators are split on:
    the app runs on Windows, but its tests may feed either form.
    """
    text = str(path).strip().rstrip("/\\")
    match = _DRIVE_RE.match(text)
    if match is not None:
        return match.group(1).upper() + ":"
    return re.split(r"[\\/]", text)[-1] or text


def _find_child_dir(folder: Path, name: str) -> Path | None:
    target = name.lower()
    try:
        for child in folder.iterdir():
            if child.is_dir() and child.name.lower() == target:
                return child
    except OSError:
        return None
    return None


def _find_child_file(folder: Path, name: str) -> Path | None:
    target = name.lower()
    try:
        for child in folder.iterdir():
            if child.is_file() and child.name.lower() == target:
                return child
    except OSError:
        return None
    return None


def _mpls_files(folder: Path) -> list[Path]:
    try:
        return sorted(
            child
            for child in folder.iterdir()
            if child.is_file() and child.suffix.lower() == ".mpls"
        )
    except OSError:
        return []


def _clean_name(raw: str) -> str:
    text = raw.replace("_", " ").strip()
    if text and text == text.upper() and any(char.isalpha() for char in text):
        text = text.title()
    return text or FALLBACK_NAME


def _disc_name(root: Path | None, kind: SourceKind) -> str:
    if kind is SourceKind.DRIVE:
        label = winapi.volume_label(str(root)) if root is not None else ""
        if label.strip():
            return _clean_name(label.strip())
        return FALLBACK_NAME
    if root is not None and root.name:
        return _clean_name(root.name)
    return FALLBACK_NAME


def _read_playlists(bdmv: Path) -> tuple[list[tuple[str, bytes]], list[Title]]:
    """Read the playlist folder. Returns the raw (filename, content) pairs of
    every playlist file found and the titles that parsed. Bad playlists are
    skipped and logged."""
    folder = _find_child_dir(bdmv, "PLAYLIST")
    files = _mpls_files(folder) if folder is not None else []
    if not files:
        backup = _find_child_dir(bdmv, "BACKUP")
        inner = _find_child_dir(backup, "PLAYLIST") if backup is not None else None
        files = _mpls_files(inner) if inner is not None else []

    raw: list[tuple[str, bytes]] = []
    titles: list[Title] = []
    started = time.monotonic()  # UPDATE2 B2: how long the playlist reads take
    for position, path in enumerate(files, start=1):
        try:
            data = path.read_bytes()
        except OSError as exc:
            # UPDATE2 Finish: never the raw exception — an OSError carries
            # the full file name in its text, and B2 keeps full paths out
            # of the log. The file name alone (path.name) is fine.
            log.warning(
                "playlist %s could not be read: %s",
                path.name,
                exc.strerror or type(exc).__name__,
            )
            continue
        raw.append((path.name, data))
        match = _PLAYLIST_RE.match(path.name)
        playlist = int(match.group(1)) if match else position
        try:
            titles.append(parse_mpls(data, playlist))
        except MplsError as exc:
            log.warning("skipping bad playlist %s: %s", path.name, exc)
    log.info(
        "read %d playlist files in %.1f s",
        len(raw),
        time.monotonic() - started,
    )
    return raw, titles


def _read_index(bdmv: Path) -> bytes | None:
    """Read ``BDMV/index.bdmv`` exactly once per scan (UPDATE2 B3).

    The same bytes feed the menu/UHD parse and the disc ID hash, so the
    file is read a single time. ``None`` means no file or an unreadable
    one, which parses as UNKNOWN like a missing file.
    """
    index_file = _find_child_file(bdmv, "index.bdmv")
    if index_file is None:
        return None
    try:
        return index_file.read_bytes()
    except OSError as exc:
        # UPDATE2 Finish: the strerror, never the raw OSError text — it
        # carries the full path (UPDATE2 B2).
        log.warning("index.bdmv could not be read: %s", exc.strerror or type(exc).__name__)
        return None


def _folder_disc_id(index_data: bytes | None, raw: list[tuple[str, bytes]]) -> str:
    """The disc ID. Its hash inputs stay exactly what they were before B3 —
    the index bytes, then the sorted filename/content pairs of the playlists
    — so saved positions survive the single-read change."""
    digest = hashlib.sha256()
    if index_data is not None:
        digest.update(index_data)
    for name, data in sorted(raw):
        digest.update(name.encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()[:32]


def _open_folder(root: Path, kind: SourceKind, device: str) -> DiscInfo:
    bdmv = _find_child_dir(root, "BDMV")
    if bdmv is None:
        raise DiscError("That folder does not contain a Blu-ray disc (no BDMV folder).")
    raw, titles = _read_playlists(bdmv)
    if not titles:
        raise DiscError("This disc does not contain any playable Blu-ray titles.")
    index_data = _read_index(bdmv)
    index: IndexInfo = (
        parse_index(index_data)
        if index_data is not None
        else IndexInfo(menu=MenuKind.UNKNOWN, is_uhd=False)
    )
    encrypted = _find_child_dir(root, "AACS") is not None
    return DiscInfo(
        kind=kind,
        device=device,
        root=root,
        name=_disc_name(root, kind),
        disc_id=_folder_disc_id(index_data, raw),
        is_uhd=index.is_uhd,
        menu=index.menu,
        titles=tuple(titles),
        encrypted=encrypted,
    )


def _open_iso(iso: Path) -> DiscInfo:
    try:
        size = iso.stat().st_size
        digest = hashlib.sha256()
        digest.update(str(size).encode("utf-8"))
        with iso.open("rb") as handle:
            digest.update(handle.read(ISO_ID_WINDOW))
    except OSError as exc:
        raise DiscError(f"The ISO file could not be read: {exc}") from exc
    return DiscInfo(
        kind=SourceKind.ISO,
        device=str(iso.resolve()),
        root=None,
        name=_clean_name(iso.stem),
        disc_id=digest.hexdigest()[:32],
        is_uhd=False,
        menu=MenuKind.UNKNOWN,
        titles=(),
        encrypted=False,
    )


def open_source(path: str | Path) -> DiscInfo:
    """Open a disc source and return its :class:`DiscInfo`.

    Raises :class:`DiscError` with a friendly message when the source is
    not a playable Blu-ray.
    """
    text = str(path).strip()
    drive_match = _DRIVE_RE.match(text)
    if drive_match is not None:
        drive = drive_match.group(1).upper() + ":"
        try:
            root = Path(text)
            has_bdmv = _find_child_dir(root, "BDMV") is not None
        except OSError:
            has_bdmv = False
        if not has_bdmv:
            raise DiscError(f"The disc in drive {drive} could not be read.")
        return _open_folder(root, SourceKind.DRIVE, drive)

    candidate = Path(text)
    if candidate.is_file():
        if candidate.suffix.lower() == ".iso":
            return _open_iso(candidate)
        if candidate.parent.name.lower() == "bdmv":
            root = candidate.parent.parent.resolve()
            return _open_folder(root, SourceKind.FOLDER, str(root))
        raise DiscError("That file is not a Blu-ray disc.")
    if candidate.is_dir():
        if candidate.name.lower() == "bdmv":
            root = candidate.parent.resolve()
        elif _find_child_dir(candidate, "BDMV") is not None:
            root = candidate.resolve()
        else:
            raise DiscError("That folder does not contain a Blu-ray disc (no BDMV folder).")
        return _open_folder(root, SourceKind.FOLDER, str(root))
    raise DiscError("That path does not exist.")


def visible_titles(titles: tuple[Title, ...] | list[Title], show_all: bool = False) -> list[Title]:
    """Longest first, then by playlist number.

    Unless ``show_all``: hide titles under 120 seconds and drop duplicates
    with identical clips, keeping the lowest playlist number. If nothing is
    left, return everything. Titles without clips — the ones built from an
    ISO's editions (FIXES B8) — are never duplicates of each other.
    """
    ordered = sorted(titles, key=lambda title: (-title.duration, title.playlist))
    if show_all:
        return list(ordered)
    kept: list[Title] = []
    seen: set[tuple[tuple[str, int, int], ...]] = set()
    for title in ordered:
        if title.duration < MIN_VISIBLE_SECONDS:
            continue
        if title.clips:
            if title.clips in seen:
                continue
            seen.add(title.clips)
        kept.append(title)
    return kept or list(ordered)
