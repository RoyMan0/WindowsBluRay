"""Pure functions that build mpv options (PLAN.md sections 6.2 to 6.4).

No Qt widgets live here. Every function returns a plain dict of mpv option
name to value; values are strings because that is what libmpv accepts at
creation time.
"""

from __future__ import annotations

from pathlib import Path

from windowsbluray import paths
from windowsbluray.settings import Settings

# Options that never depend on settings or the preset (section 6.2).
_BASE_FIXED: dict[str, str] = {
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

# Options for a ``bd://menu`` file only (0.2.1). Some discs' Java menus wait
# about a second between two clips. mpv gives up a moment earlier, reports the
# end of the file and closes the menu. With keep-open it goes on asking the
# disc, so the menu continues. mpv drops per-file options when the file ends.
MENU_FILE_OPTIONS: dict[str, str] = {
    "keep_open": "yes",
    "keep_open_pause": "no",
}

# Both presets set the same keys, so switching during playback leaves
# nothing behind (section 6.3).
_QUALITY: dict[str, str] = {
    "scale": "ewa_lanczossharp",
    "cscale": "ewa_lanczossharp",
    "dscale": "mitchell",
    "scale-antiring": "0.6",
    "correct-downscaling": "yes",
    "linear-downscaling": "yes",
    "sigmoid-upscaling": "yes",
    "hdr-compute-peak": "auto",
}

_PERFORMANCE: dict[str, str] = {
    "scale": "bilinear",
    "cscale": "bilinear",
    "dscale": "bilinear",
    "scale-antiring": "0",
    "correct-downscaling": "no",
    "linear-downscaling": "no",
    "sigmoid-upscaling": "no",
    "hdr-compute-peak": "no",
}


def base_options(settings: Settings, safe_video: bool = False) -> dict[str, str]:
    """Options for the MPV constructor (section 6.2).

    ``safe_video`` is the ``--safe-video`` escape hatch for PCs where
    ``d3d11`` fails: ``vo=gpu``, ``hwdec=no`` and no forced GPU API.
    """
    if safe_video:
        options: dict[str, str] = {"vo": "gpu", "hwdec": "no"}
    else:
        options = {
            "vo": "gpu-next",
            "gpu-api": "d3d11",
            "hwdec": "d3d11va" if settings.hardware_decoding else "no",
        }
    options.update(_BASE_FIXED)
    # FIXES C1: mpv writes to its own log file. The app log (app.log)
    # belongs to Python logging; two writers in one file conflict on Windows.
    options["log-file"] = str(paths.mpv_log())
    if settings.audio_language:
        options["alang"] = settings.audio_language
    if settings.subtitle_language:
        options["slang"] = settings.subtitle_language
    key_file = (settings.key_file or "").strip()
    if key_file and Path(key_file).is_file():
        options["bluray-key-file"] = key_file
    return options


def quality_options(preset: str) -> dict[str, str]:
    """Scaling and HDR options for one preset. Unknown presets raise."""
    if preset == "quality":
        return dict(_QUALITY)
    if preset == "performance":
        return dict(_PERFORMANCE)
    raise ValueError(f"unknown quality preset: {preset!r}")


def passthrough_options(enabled: bool) -> dict[str, str]:
    """Audio options for the passthrough switch (section 6.4)."""
    if enabled:
        return {"audio-spdif": "ac3,eac3,dts-hd,truehd", "audio-exclusive": "yes"}
    return {"audio-spdif": "", "audio-exclusive": "no"}


def resolve_preset(quality: str, on_battery: bool = False) -> str:
    """``"auto"`` means Performance on battery and Quality otherwise."""
    if quality in ("quality", "performance"):
        return quality
    return "performance" if on_battery else "quality"
