"""Tests for resume.py: round trip, corrupt file, bad values, every rule."""

from __future__ import annotations

import json
from pathlib import Path

from windowsbluray.resume import MAX_ENTRIES, ResumeStore

DISC = "abc123discid"


def make_store(tmp_path: Path) -> ResumeStore:
    return ResumeStore(tmp_path / "resume.json")


def record(store: ResumeStore, **overrides: object) -> bool:
    arguments = {
        "disc_id": DISC,
        "playlist": 800,
        "position": 3600.0,
        "duration": 7200.0,
        "name": "My Disc",
    }
    arguments.update(overrides)
    return store.record(**arguments)


def test_round_trip(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store) is True
    # A fresh store on the same file sees the entry.
    fresh = make_store(tmp_path)
    entry = fresh.get(DISC)
    assert entry is not None
    assert entry.playlist == 800
    assert entry.position == 3600.0
    assert entry.duration == 7200.0
    assert entry.name == "My Disc"


def test_resume_target_and_backoff(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    record(store, position=3600.0)
    assert store.resume(DISC) == ("mpls/00800", 3595.0)


def test_resume_start_is_clamped_to_zero(tmp_path: Path) -> None:
    # A hand-written file may hold a position smaller than the backoff.
    path = tmp_path / "resume.json"
    path.write_text(
        json.dumps(
            {DISC: {"playlist": 3, "position": 2.0, "duration": 900.0, "name": "x", "updated": 1.0}}
        )
    )
    assert ResumeStore(path).resume(DISC) == ("mpls/00003", 0.0)


def test_resume_unknown_disc(tmp_path: Path) -> None:
    assert make_store(tmp_path).resume("nope") is None


def test_menu_active_is_not_saved(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, menu_active=True) is False
    assert store.get(DISC) is None


def test_unknown_playlist_is_not_saved(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, playlist=None) is False
    assert record(store, playlist=-1) is False
    assert store.get(DISC) is None


def test_playlist_zero_is_saved_and_resumed(tmp_path: Path) -> None:
    """B3: 00000.mpls is a valid, common playlist; only None is unknown."""
    store = make_store(tmp_path)
    assert record(store, playlist=0, position=3600.0) is True
    entry = store.get(DISC)
    assert entry is not None
    assert entry.playlist == 0
    assert store.resume(DISC) == ("mpls/00000", 3595.0)


def test_saved_entries_keep_playlist_zero_and_drop_negative(tmp_path: Path) -> None:
    """B3: a stored entry with playlist 0 loads; a negative one does not."""
    path = tmp_path / "resume.json"
    path.write_text(
        json.dumps(
            {
                "zero": {
                    "playlist": 0,
                    "position": 100.0,
                    "duration": 7200.0,
                    "name": "x",
                    "updated": 1.0,
                },
                "negative": {
                    "playlist": -1,
                    "position": 100.0,
                    "duration": 7200.0,
                    "name": "x",
                    "updated": 1.0,
                },
            }
        )
    )
    store = ResumeStore(path)
    assert list(store.entries()) == ["zero"]
    assert store.get("zero").playlist == 0


def test_short_title_is_not_saved(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, duration=599.0) is False
    assert store.get(DISC) is None


def test_first_sixty_seconds_are_not_saved(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, position=59.0) is False
    assert store.get(DISC) is None


def test_saving_boundary_values(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, playlist=1, position=60.0, duration=600.0) is True
    assert store.get(DISC).playlist == 1


def test_past_ninety_five_percent_deletes_the_entry(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    record(store, position=3600.0)
    # 96 percent of the title: the entry is deleted, not saved.
    assert record(store, position=0.96 * 7200) is True
    assert store.get(DISC) is None
    # The file on disk agrees.
    assert DISC not in json.loads((tmp_path / "resume.json").read_text())


def test_exactly_ninety_five_percent_is_kept(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert record(store, position=0.95 * 7200) is True
    assert store.get(DISC) is not None


def test_delete(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    record(store)
    assert store.delete(DISC) is True
    assert store.delete(DISC) is False


def test_only_the_most_recent_200_are_kept(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    for index in range(MAX_ENTRIES + 50):
        record(store, disc_id=f"disc-{index:04d}", position=100.0 + index)
    assert len(store.entries()) == MAX_ENTRIES


def test_corrupt_file_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "resume.json"
    path.write_text("{{{ not json")
    store = ResumeStore(path)
    assert store.entries() == {}
    assert not path.exists()
    assert (tmp_path / "resume.json.broken").is_file()


def test_bad_entries_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "resume.json"
    path.write_text(
        json.dumps(
            {
                "good": {
                    "playlist": 800,
                    "position": 100.0,
                    "duration": 7200.0,
                    "name": "ok",
                    "updated": 1.0,
                },
                "bad-type": {
                    "playlist": "800",
                    "position": 1,
                    "duration": 2,
                    "name": "x",
                    "updated": 1,
                },
                "bad-negative": {
                    "playlist": 800,
                    "position": -5,
                    "duration": 7200,
                    "name": "x",
                    "updated": 1,
                },
                "not-an-object": 42,
            }
        )
    )
    store = ResumeStore(path)
    assert list(store.entries()) == ["good"]


def test_non_object_file_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "resume.json"
    path.write_text("[1, 2]")
    store = ResumeStore(path)
    assert store.entries() == {}
    assert (tmp_path / "resume.json.broken").is_file()


def test_missing_file_is_empty(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert store.entries() == {}
    assert store.get(DISC) is None
