"""Tests for the audio-track choice of UPDATE2 Part A3.

A pure function over mpv's ``track-list`` and the parsed audio streams of
the playing title. Blu-ray discs do not label descriptive or commentary
tracks, so the only signals are the languages and the channels: the selected
track must be multichannel (``Surround`` or ``Stereo + Surround``), or the
first multichannel track of the same language in disc order wins.
"""

from __future__ import annotations

from windowsbluray.disc.models import AudioStream
from windowsbluray.player.audio_choice import better_audio_track


def stream(codec: str, channels: str, language: str, pid: int) -> AudioStream:
    return AudioStream(codec=codec, channels=channels, language=language, pid=pid)


def track(
    track_id: int,
    src_id: int | None,
    lang: str = "eng",
    selected: bool = False,
) -> dict:
    entry: dict = {"id": track_id, "type": "audio", "lang": lang}
    if selected:
        entry["selected"] = True
    if src_id is not None:
        entry["src-id"] = src_id
    return entry


MONO = stream("Dolby Digital", "Mono", "eng", 0x1011)
STEREO = stream("Dolby Digital", "Stereo", "eng", 0x1012)
SURROUND = stream("Dolby TrueHD", "Surround", "eng", 0x1013)
SURROUND_DE = stream("Dolby TrueHD", "Surround", "deu", 0x1014)
STEREO_PLUS = stream("Dolby TrueHD", "Stereo + Surround", "eng", 0x1015)


def test_no_selected_track_returns_none() -> None:
    tracks = [track(1, 0x1011), track(2, 0x1013)]
    assert better_audio_track(tracks, (MONO, SURROUND)) is None


def test_a_track_without_a_src_id_never_matches() -> None:
    tracks = [track(1, None, selected=True), track(2, 0x1013)]
    assert better_audio_track(tracks, (MONO, SURROUND)) is None


def test_a_pid_of_zero_never_matches() -> None:
    # The streams with pid 0 are not matchable at all.
    zero = stream("Dolby Digital", "Mono", "eng", 0)
    tracks = [track(1, 0, selected=True), track(2, 0x1013)]
    assert better_audio_track(tracks, (zero, SURROUND)) is None


def test_a_current_track_with_no_match_returns_none() -> None:
    tracks = [track(1, 0x9999, selected=True), track(2, 0x1013)]
    assert better_audio_track(tracks, (MONO, SURROUND)) is None


def test_a_multichannel_current_track_is_left_alone() -> None:
    tracks = [track(1, 0x1013, selected=True), track(2, 0x1011)]
    assert better_audio_track(tracks, (MONO, SURROUND)) is None
    # "Stereo + Surround" counts as multichannel too.
    tracks = [track(1, 0x1015, selected=True)]
    assert better_audio_track(tracks, (STEREO_PLUS,)) is None


def test_a_mono_track_switches_to_the_first_multichannel_of_its_language() -> None:
    tracks = [
        track(1, 0x1011, selected=True),  # the mono main track
        track(2, 0x1012),  # a stereo commentary
        track(3, 0x1013),  # the 5.1 main track
    ]
    assert better_audio_track(tracks, (MONO, STEREO, SURROUND)) == 3


def test_a_stereo_track_switches_to_the_multichannel_one() -> None:
    tracks = [track(1, 0x1012, selected=True), track(2, 0x1013)]
    assert better_audio_track(tracks, (STEREO, SURROUND)) == 2


def test_an_old_mono_film_with_a_stereo_commentary_stays_on_mono() -> None:
    """The example of the item: a stereo commentary is not multichannel, so
    there is nothing to switch to and the mono track stays."""
    tracks = [track(1, 0x1011, selected=True), track(2, 0x1012)]
    assert better_audio_track(tracks, (MONO, STEREO)) is None


def test_the_language_must_match() -> None:
    tracks = [track(1, 0x1011, selected=True), track(2, 0x1014, lang="deu")]
    assert better_audio_track(tracks, (MONO, SURROUND_DE)) is None


def test_the_language_match_ignores_case() -> None:
    tracks = [track(1, 0x1011, selected=True, lang="ENG"), track(2, 0x1013, lang="eng")]
    assert better_audio_track(tracks, (MONO, SURROUND)) == 2


def test_tracks_without_a_language_never_match_each_other() -> None:
    """Two tracks without a language do not share "the" language, so the
    choice is not made on a guess."""
    no_lang = stream("Dolby TrueHD", "Surround", "", 0x1013)
    tracks = [
        track(1, 0x1011, lang="", selected=True),
        {"id": 2, "type": "audio", "src-id": 0x1013},  # no lang at all
    ]
    assert better_audio_track(tracks, (MONO, no_lang)) is None


def test_a_shared_src_id_uses_the_track_with_the_lower_id() -> None:
    """Two tracks share src-id 0x1012, whose stream is multichannel; the one
    with the lower id represents the stream, even though the other sits
    earlier in the list."""
    surround2 = stream("Dolby TrueHD", "Surround", "eng", 0x1012)
    tracks = [
        track(1, 0x1011, selected=True),
        track(4, 0x1012),  # earlier in the list, but the higher id
        track(3, 0x1012),  # the lower id represents the stream
    ]
    assert better_audio_track(tracks, (MONO, surround2)) == 3


def test_a_video_or_subtitle_entry_is_ignored() -> None:
    tracks = [
        track(1, 0x1011, selected=True),
        {"id": 2, "type": "video", "src-id": 0x1013},
        {"id": 3, "type": "sub", "src-id": 0x1013},
        track(4, 0x1013),
    ]
    assert better_audio_track(tracks, (MONO, SURROUND)) == 4


def test_garbage_entries_are_ignored() -> None:
    tracks = ["junk", None, {"id": True, "type": "audio"}, track(1, 0x1011, selected=True)]
    assert better_audio_track(tracks, (MONO,)) is None


def test_no_streams_at_all_returns_none() -> None:
    """An ISO title carries no parsed audio streams, so nothing is known."""
    tracks = [track(1, 0x1011, selected=True), track(2, 0x1013)]
    assert better_audio_track(tracks, ()) is None
