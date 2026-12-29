"""The audio-track choice that avoids descriptive and commentary tracks.

UPDATE2 Part A3. Blu-ray discs do not label descriptive or commentary
tracks; nothing on the disc says which track is which, so the app can only
compare languages and channels. A track matches a parsed audio stream when
its ``src-id`` equals the stream's ``pid`` (not 0); when two tracks share a
``src-id``, the one with the lower ``id`` represents the stream.

The rule: the current track is the one mpv marks ``selected``. When it is
multichannel — its matched stream's channels are ``Surround`` or
``Stereo + Surround`` — nothing happens. Otherwise the first multichannel
track in disc order with the same language wins. An old mono film with a
stereo commentary stays on its mono track, because a stereo commentary is
not multichannel either. A track without a language never matches, so the
choice is never made on a guess.
"""

from __future__ import annotations

from windowsbluray.disc.models import AudioStream

# The channel layouts that count as multichannel (UPDATE2 A3).
MULTICHANNEL = ("Surround", "Stereo + Surround")


def _track_id(entry: object) -> int | None:
    if not isinstance(entry, dict):
        return None
    value = entry.get("id")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _src_id(entry: object) -> int | None:
    if not isinstance(entry, dict):
        return None
    value = entry.get("src-id")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _language(entry: object) -> str:
    if not isinstance(entry, dict):
        return ""
    lang = entry.get("lang")
    return lang.strip().lower() if isinstance(lang, str) else ""


def _representatives(tracks: list) -> dict[int, int]:
    """Map each src-id to the lowest audio track id carrying it (UPDATE2 A3)."""
    best: dict[int, int] = {}
    for entry in tracks:
        if not isinstance(entry, dict) or entry.get("type") != "audio":
            continue
        track_id = _track_id(entry)
        src = _src_id(entry)
        if track_id is None or src is None:
            continue
        if src not in best or track_id < best[src]:
            best[src] = track_id
    return best


def better_audio_track(tracks: list, streams: tuple[AudioStream, ...]) -> int | None:
    """The audio track id to switch to, or ``None`` when there is none.

    ``tracks`` is mpv's ``track-list`` and ``streams`` the ``audio`` tuple of
    the playing title. Returns ``None`` when no audio track is selected, when
    the selected track matches no stream, when it is already multichannel, or
    when no multichannel track of its language exists.
    """
    # Only streams with a PID can match a track.
    by_pid: dict[int, AudioStream] = {}
    for stream in streams:
        if stream.pid:
            by_pid.setdefault(stream.pid, stream)
    audio = [entry for entry in tracks if isinstance(entry, dict) and entry.get("type") == "audio"]
    # The current track is the one with selected true.
    current = next((entry for entry in audio if entry.get("selected")), None)
    if current is None:
        return None
    src = _src_id(current)
    stream = by_pid.get(src) if src is not None else None
    if stream is None:
        return None  # no match: nothing is known about the current track
    if stream.channels in MULTICHANNEL:
        return None  # already multichannel: the main track, left alone
    current_lang = _language(current)
    if not current_lang:
        return None  # a language cannot be matched, so nothing is chosen
    representatives = _representatives(tracks)
    for entry in audio:  # disc order
        track_id = _track_id(entry)
        src = _src_id(entry)
        if track_id is None or src is None:
            continue
        if representatives.get(src) != track_id:
            continue  # a shared src-id: only the lower id represents it
        candidate = by_pid.get(src)
        if candidate is None or candidate.channels not in MULTICHANNEL:
            continue
        if _language(entry) != current_lang:
            continue
        return track_id
    return None
