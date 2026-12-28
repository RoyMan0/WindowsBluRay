"""Command-line entry point.

PLAN.md section 9. ``--self-test`` proves that every mpv option name is valid
in the real libmpv; the full UI startup lands with the home and playback
screens in later phases. ``import mpv`` stays inside the self-test steps so
this module imports cleanly where libmpv is missing.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from windowsbluray import APP_NAME, __version__, runtime
from windowsbluray.player import options as mpv_options
from windowsbluray.settings import Settings
from windowsbluray.settings import load as load_settings


def run_self_test(settings: Settings, report_path: Path) -> int:
    """Run every option against the real libmpv and write an OK/FAIL report.

    Returns the process exit code: 0 only when every step passed. Each step is
    wrapped so a failure is reported, never raised; the self-test must not
    crash the process.
    """
    lines: list[str] = []
    all_ok = True
    holder: dict[str, Any] = {}

    def record(name: str, fn: Callable[[], None]) -> None:
        nonlocal all_ok
        try:
            fn()
            lines.append(f"OK    {name}")
        except Exception as exc:  # the self-test reports, it never crashes
            all_ok = False
            lines.append(f"FAIL  {name}: {type(exc).__name__}: {exc}")

    def create_mpv() -> None:
        import mpv

        options = mpv_options.base_options(settings)
        options["vo"] = "null"  # a self-test opens no window
        options["ao"] = "null"
        options.update(mpv_options.quality_options("quality"))
        holder["m"] = mpv.MPV(log_handler=lambda *args: None, loglevel="no", **options)

    def apply(options: dict[str, str]) -> None:
        for key, value in options.items():
            holder["m"][key] = value

    def read_version() -> None:
        if not holder["m"]["mpv-version"]:
            raise RuntimeError("mpv-version came back empty")

    def play_wav() -> None:
        import os
        import tempfile
        import wave

        handle, path = tempfile.mkstemp(suffix=".wav")
        os.close(handle)
        try:
            with wave.open(path, "w") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(8000)
                wav.writeframes(b"\x00\x00" * 8000)  # one second of silence
            holder["m"].loadfile(path)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def shutdown() -> None:
        holder["m"].terminate()

    record("runtime.prepare", lambda: runtime.prepare(settings))
    record("create MPV with the section 6.2 and 6.3 options", create_mpv)
    for preset in ("quality", "performance"):
        record(
            f"apply the {preset} quality preset",
            lambda p=preset: apply(mpv_options.quality_options(p)),
        )
    for enabled in (True, False):
        record(
            f"apply passthrough {'on' if enabled else 'off'}",
            lambda e=enabled: apply(mpv_options.passthrough_options(e)),
        )
    for mode in ("auto", "yes", "no"):
        record(f"apply deinterlace {mode}", lambda m=mode: apply({"deinterlace": m}))
    record(
        "apply the subtitle peak options",
        lambda: apply({"image-subs-hdr-peak": "150", "sub-hdr-peak": "150"}),
    )
    record("read mpv-version", read_version)
    record("play a one-second WAV", play_wav)
    record("shut down", shutdown)

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


def _self_test_report(args: list[str]) -> str | None:
    """The report path from ``--self-test PATH`` or ``--self-test=PATH``."""
    for index, arg in enumerate(args):
        if arg == "--self-test":
            return args[index + 1] if index + 1 < len(args) else ""
        if arg.startswith("--self-test="):
            return arg.split("=", 1)[1]
    return None


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and start the application."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args:
        print(f"{APP_NAME} {__version__}")
        return 0
    report = _self_test_report(args)
    if report is not None:
        if not report:
            print("--self-test needs a report file path.")
            return 2
        return run_self_test(load_settings(), Path(report))
    print(f"{APP_NAME} {__version__}: full startup arrives in a later phase.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
