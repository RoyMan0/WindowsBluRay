"""Tests for player/options.py (PLAN.md sections 6.2 to 6.4).

Pure functions, so no Qt and no libmpv are involved. The data directory is
pointed at a temp folder because ``base_options`` asks ``paths`` for the log
file, and ``paths`` creates the folder it lives in.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from windowsbluray import paths
from windowsbluray.player import options
from windowsbluray.settings import Settings


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every filesystem side effect inside the temp folder."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


def test_base_options_fixed_values() -> None:
    opts = options.base_options(Settings())
    expected = {
        "target-colorspace-hint": "auto",
        "tone-mapping": "auto",
        "config": "no",
        "osc": "no",
        "osd-level": "0",
        "input-default-bindings": "no",
        "input-vo-keyboard": "no",
        "idle": "yes",
        "keep-open": "no",
        "force-window": "yes",
        "save-position-on-quit": "no",
        "sub-auto": "no",
    }
    for key, value in expected.items():
        assert opts[key] == value


def test_base_options_video_defaults() -> None:
    opts = options.base_options(Settings())
    assert opts["vo"] == "gpu-next"
    assert opts["gpu-api"] == "d3d11"
    assert opts["hwdec"] == "d3d11va"  # hardware_decoding defaults to True


def test_base_options_hardware_decoding_off() -> None:
    settings = Settings()
    settings.hardware_decoding = False
    assert options.base_options(settings)["hwdec"] == "no"


def test_base_options_safe_video() -> None:
    opts = options.base_options(Settings(), safe_video=True)
    assert opts["vo"] == "gpu"
    assert opts["hwdec"] == "no"
    assert "gpu-api" not in opts  # d3d11 is exactly what --safe-video works around


def test_base_options_omits_empty_optional_settings() -> None:
    opts = options.base_options(Settings())
    assert "alang" not in opts
    assert "slang" not in opts
    assert "bluray-key-file" not in opts


def test_base_options_includes_languages_when_set() -> None:
    settings = Settings()
    settings.audio_language = "en"
    settings.subtitle_language = "fr"
    opts = options.base_options(settings)
    assert opts["alang"] == "en"
    assert opts["slang"] == "fr"


def test_base_options_key_file_only_when_it_exists(tmp_path: Path) -> None:
    settings = Settings()
    settings.key_file = str(tmp_path / "missing.cfg")
    assert "bluray-key-file" not in options.base_options(settings)

    real = tmp_path / "keys.cfg"
    real.write_bytes(b"")
    settings.key_file = str(real)
    assert options.base_options(settings)["bluray-key-file"] == str(real)


def test_base_options_log_file_is_set() -> None:
    # FIXES C1: mpv writes to its own log file; the app log belongs to
    # Python logging, and two writers in one file conflict on Windows.
    opts = options.base_options(Settings())
    assert opts["log-file"]
    assert opts["log-file"].endswith("mpv.log")


def test_base_options_returns_a_copy_each_call() -> None:
    first = options.base_options(Settings())
    first["vo"] = "changed"
    assert options.base_options(Settings())["vo"] == "gpu-next"


def test_quality_preset_has_exact_values() -> None:
    quality = options.quality_options("quality")
    assert quality == {
        "scale": "ewa_lanczossharp",
        "cscale": "ewa_lanczossharp",
        "dscale": "mitchell",
        "scale-antiring": "0.6",
        "correct-downscaling": "yes",
        "linear-downscaling": "yes",
        "sigmoid-upscaling": "yes",
        "hdr-compute-peak": "auto",
    }
    performance = options.quality_options("performance")
    assert performance == {
        "scale": "bilinear",
        "cscale": "bilinear",
        "dscale": "bilinear",
        "scale-antiring": "0",
        "correct-downscaling": "no",
        "linear-downscaling": "no",
        "sigmoid-upscaling": "no",
        "hdr-compute-peak": "no",
    }


def test_both_presets_share_the_same_keys() -> None:
    assert set(options.quality_options("quality")) == set(options.quality_options("performance"))


def test_quality_options_returns_a_copy() -> None:
    preset = options.quality_options("quality")
    preset["scale"] = "changed"
    assert options.quality_options("quality")["scale"] == "ewa_lanczossharp"


def test_unknown_preset_raises() -> None:
    with pytest.raises(ValueError):
        options.quality_options("balanced")


def test_passthrough_on() -> None:
    opts = options.passthrough_options(True)
    assert opts == {"audio-spdif": "ac3,eac3,dts-hd,truehd", "audio-exclusive": "yes"}


def test_passthrough_off() -> None:
    opts = options.passthrough_options(False)
    assert opts == {"audio-spdif": "", "audio-exclusive": "no"}


def test_resolve_preset_explicit_values_win() -> None:
    assert options.resolve_preset("quality", on_battery=True) == "quality"
    assert options.resolve_preset("performance", on_battery=False) == "performance"


def test_resolve_preset_auto_follows_battery() -> None:
    assert options.resolve_preset("auto", on_battery=False) == "quality"
    assert options.resolve_preset("auto", on_battery=True) == "performance"
    assert options.resolve_preset("auto") == "quality"  # battery defaults to False
