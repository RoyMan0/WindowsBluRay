"""Tests for settings.py: round trip, corrupt file, bad values."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from windowsbluray.settings import Settings, load, save


def test_defaults_match_the_plan() -> None:
    settings = Settings()
    assert settings.quality == "auto"
    assert settings.hardware_decoding is True
    assert settings.passthrough is False
    assert settings.deinterlace == "auto"
    assert settings.subtitle_brightness == 150
    assert settings.volume == 100
    assert settings.audio_language == ""
    assert settings.subtitle_language == ""
    assert settings.subtitles_on is False
    assert settings.start_with_menu is False
    assert settings.resume_enabled is True
    assert settings.key_file == ""
    assert settings.hdr_hint_shown is False
    assert settings.window_geometry == ""


def test_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    settings = Settings()
    settings.quality = "performance"
    settings.volume = 42
    settings.audio_language = "eng"
    settings.window_geometry = "geo-blob"
    assert save(settings, target) is True
    loaded = load(target)
    assert loaded.quality == "performance"
    assert loaded.volume == 42
    assert loaded.audio_language == "eng"
    assert loaded.window_geometry == "geo-blob"
    # No temporary files are left behind.
    assert [p.name for p in target.parent.iterdir()] == ["settings.json"]


def test_save_creates_missing_parents(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "nested" / "settings.json"
    assert save(Settings(), target) is True
    assert target.is_file()


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"quality": "quality", "nonsense": 42, "extra": {}}))
    loaded = load(target)
    assert loaded.quality == "quality"
    assert not hasattr(loaded, "nonsense")


def test_old_java_keys_load_without_a_problem(tmp_path: Path) -> None:
    """UPDATE2 D2: Java is bundled now, so ``java_home`` and ``bdj_jar``
    are gone. An old settings.json that still carries them must load
    without a problem — the keys are simply ignored."""
    target = tmp_path / "settings.json"
    target.write_text(
        json.dumps({"java_home": "C:\\Java", "bdj_jar": "C:\\Java\\bdj.jar", "volume": 40})
    )
    loaded = load(target)
    assert loaded.volume == 40
    assert not hasattr(loaded, "java_home")
    assert not hasattr(loaded, "bdj_jar")


@pytest.mark.parametrize(
    ("key", "bad", "default"),
    [
        ("quality", "turbo", "auto"),
        ("quality", 3, "auto"),
        ("deinterlace", "force", "auto"),
        ("hardware_decoding", "yes", True),
        ("hardware_decoding", 1, True),
        ("passthrough", 0, False),
        ("volume", 200, 100),
        ("volume", -1, 100),
        ("volume", "loud", 100),
        ("subtitle_brightness", 5, 150),
        ("subtitle_brightness", 10001, 150),
        ("subtitle_brightness", 150.5, 150),
        ("resume_enabled", "true", True),
        ("audio_language", 7, ""),
        ("key_file", None, ""),
    ],
)
def test_invalid_values_are_replaced_field_by_field(
    tmp_path: Path, key: str, bad: object, default: object
) -> None:
    target = tmp_path / "settings.json"
    data = {key: bad}
    # Every other field keeps a value that differs from the default where possible.
    target.write_text(json.dumps(data))
    loaded = load(target)
    assert getattr(loaded, key) == default, key


def test_boundary_values_are_valid(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"volume": 0, "subtitle_brightness": 10}))
    loaded = load(target)
    assert loaded.volume == 0
    assert loaded.subtitle_brightness == 10
    target.write_text(json.dumps({"volume": 100, "subtitle_brightness": 10000}))
    loaded = load(target)
    assert loaded.volume == 100
    assert loaded.subtitle_brightness == 10000


def test_corrupt_file_is_quarantined(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    target.write_text("{ not json at all")
    loaded = load(target)
    assert loaded == Settings()  # defaults
    assert not target.exists()
    assert (tmp_path / "settings.json.broken").is_file()


def test_non_object_json_is_quarantined(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    target.write_text("[1, 2, 3]")
    loaded = load(target)
    assert loaded == Settings()
    assert (tmp_path / "settings.json.broken").is_file()


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    assert load(target) == Settings()
    assert not (tmp_path / "settings.json.broken").exists()


def test_partial_file_fills_the_rest(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"volume": 55, "quality": "performance"}))
    loaded = load(target)
    assert loaded.volume == 55
    assert loaded.quality == "performance"
    assert loaded.deinterlace == "auto"  # from the defaults


def test_default_path_uses_the_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from windowsbluray import paths

    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    settings = Settings()
    settings.volume = 33
    assert save(settings) is True
    assert load().volume == 33


# --- Phase 24, UPDATE3 B4/B9: the preparation fields ------------------------


def test_the_phase_24_fields_have_their_defaults() -> None:
    """B4/B9: the disc is prepared by default, and the movie is the
    expected press."""
    settings = Settings()
    assert settings.prepare_discs is True
    assert settings.last_start == "movie"


def test_prepare_discs_and_last_start_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "settings.json"
    settings = Settings()
    settings.prepare_discs = False
    settings.last_start = "menu"
    assert save(settings, target) is True
    loaded = load(target)
    assert loaded.prepare_discs is False
    assert loaded.last_start == "menu"


def test_last_start_accepts_the_two_presses(tmp_path: Path) -> None:
    """B4: the expected press is the movie or the disc menu."""
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"last_start": "menu"}))
    assert load(target).last_start == "menu"


@pytest.mark.parametrize(
    ("key", "bad", "default"),
    [
        ("prepare_discs", "yes", True),
        ("prepare_discs", 1, True),
        ("prepare_discs", None, True),
        ("last_start", "turbo", "movie"),
        ("last_start", 3, "movie"),
    ],
)
def test_invalid_phase_24_values_are_replaced(
    tmp_path: Path, key: str, bad: object, default: object
) -> None:
    """B4/B9: an invalid value is replaced with the default, field by
    field."""
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({key: bad}))
    loaded = load(target)
    assert getattr(loaded, key) == default, key
