"""Command-line entry point.

PLAN.md section 9. ``--self-test`` proves that every mpv option name is valid
against the real libmpv, and — since UPDATE2 E2 — that the Java for disc
menus starts. Ordinary startup builds the interface (the home screen);
``--demo`` uses FakePlayer and an invented disc, so it works on Linux with no
libmpv. Qt and ``import mpv`` stay inside functions so this module imports
cleanly where libmpv is missing.
"""

from __future__ import annotations

import logging
import platform
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any

from windowsbluray import APP_NAME, __version__, paths, runtime, winapi
from windowsbluray.player import options as mpv_options
from windowsbluray.settings import Settings
from windowsbluray.settings import load as load_settings

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

    from windowsbluray.disc.models import DiscInfo
    from windowsbluray.ui.main_window import MainWindow

log = logging.getLogger(__name__)

# The one file handler configure_logging installed, so a second startup
# replaces it instead of writing every line twice.
_log_handler: logging.FileHandler | None = None

# FIXES D4: how long the self-test's playback step waits for the end-file
# event. The real run waits up to ten seconds; the tests shrink it.
SELF_TEST_PLAYBACK_TIMEOUT_S = 10.0

# UPDATE2 E2: the Java probe. A build must fail when the disc menus cannot
# start Java, and the tiny disc (disc/tiny_disc.py) proves it without a real
# disc: libbluray's Java code logs ``getBdjoN(00000.bdjo)`` when it starts.
# The tests shrink the wait.
SELF_TEST_JAVA_TIMEOUT_S = 30.0
_JAVA_MARKER = "getBdjoN(00000.bdjo)"
_JAVA_KEYWORDS = ("bdj", "bd-j", "java", "jvm")
_JAVA_DETAIL_LINES = 15
_PATH_IN_TEXT = re.compile(r"\S*[\\/]\S*")


class StepSkip(Exception):
    """A step that cannot run in this environment: reported SKIP, never FAIL.

    UPDATE2 E2: running from source without the bundled Java files skips the
    Java step instead of failing the build.
    """


class StepFailure(Exception):
    """A failed step that carries extra lines for the report (UPDATE2 E2).

    The Java step reports the last Java-related log lines this way when the
    probe times out; ``run_self_test`` prints them under the FAIL line.
    """

    def __init__(self, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.details = details or []


def _redact_paths(line: str) -> str:
    """Remove anything that looks like a folder path from a log line.

    UPDATE2 E2: the failure report must not carry the machine's folder names
    — the temporary disc folder, a user name inside a path — so every token
    that holds a separator becomes ``[path]``.
    """
    return _PATH_IN_TEXT.sub("[path]", line)


def _java_log_tail(lines: list[str], limit: int = _JAVA_DETAIL_LINES) -> list[str]:
    """The last ``limit`` log lines that mention Java, without folder names."""
    matched = [line for line in lines if any(key in line.lower() for key in _JAVA_KEYWORDS)]
    return [_redact_paths(line) for line in matched[-limit:]]


def _request_end_file(m: Any) -> None:
    """Ask libmpv to deliver END_FILE events to ``m``.

    python-mpv never turns the event on by itself — the same call
    ``MpvPlayer._enable_file_events`` makes — so the self-test requests it
    through the module's private function when it exists.
    """
    import mpv as mpv_module

    request = getattr(mpv_module, "_mpv_request_event", None)
    handle = getattr(m, "_event_handle", None)
    if request is None or handle is None:
        return
    request(handle, mpv_module.MpvEventID.END_FILE, 1)


def _keep_last_mpv_log() -> None:
    """UPDATE3 D4: keep the log of the last run.

    mpv empties ``mpv.log`` at every start, so the log of a crash would be
    lost when the app starts again. Before mpv exists, ``mpv.log`` is
    renamed to ``mpv.previous.log``, replacing an older one. An error is
    logged and ignored — it must never stop the app from starting.
    """
    source = paths.mpv_log()
    target = paths.mpv_previous_log()
    try:
        if source.exists():
            target.unlink(missing_ok=True)
            source.rename(target)
    except OSError:
        log.warning("the mpv log of the last run could not be kept", exc_info=True)


def configure_logging() -> None:
    """Log to the app log file (FIXES C1).

    UPDATE3 D4 first renames ``mpv.log`` to ``mpv.previous.log``, so the
    log of the last run survives; the size limit then applies to
    ``app.log`` only, because ``mpv.log`` is gone by then.
    ``paths.trim_logs()`` deletes an oversized log, then the root logger
    writes UTF-8 to ``paths.app_log()``. mpv writes to its own
    ``paths.mpv_log()``; two writers in one file conflict on Windows. A log
    that cannot be opened is recorded and skipped — it must never stop the
    app from starting.
    """
    global _log_handler
    _keep_last_mpv_log()  # UPDATE3 D4: before mpv exists, and before the limit
    paths.trim_logs()
    try:
        handler = logging.FileHandler(paths.app_log(), encoding="utf-8")
    except OSError:
        log.warning("the app log could not be opened", exc_info=True)
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    if _log_handler is not None:
        root.removeHandler(_log_handler)
        _log_handler.close()
    root.addHandler(handler)
    _log_handler = handler
    # UPDATE2 B2: the root logger defaults to WARNING, which would keep the
    # INFO timing lines from ever reaching the log file.
    root.setLevel(logging.INFO)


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
        except StepSkip as exc:  # cannot run here: not a failure (UPDATE2 E2)
            lines.append(f"SKIP  {name}: {exc}")
        except StepFailure as exc:  # a failure that carries its own report lines
            all_ok = False
            lines.append(f"FAIL  {name}: {exc}")
            lines.extend(exc.details)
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
            # The same call MpvPlayer makes; it raises for an unknown name.
            holder["m"]._set_property(key, value)

    def read_version() -> None:
        if not holder["m"].mpv_version:
            raise RuntimeError("mpv-version came back empty")

    def play_wav() -> None:
        """FIXES D4: play a real file and wait for its end.

        The old step deleted the WAV right after the non-blocking
        ``loadfile`` and never checked the result, so it proved nothing.
        The file is deleted only after the playback check.
        """
        import os
        import tempfile
        import threading
        import wave

        import mpv as mpv_module

        handle, path = tempfile.mkstemp(suffix=".wav")
        os.close(handle)
        try:
            with wave.open(path, "w") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(8000)
                wav.writeframes(b"\x00\x00" * 8000)  # one second of silence
            m = holder["m"]
            _request_end_file(m)
            finished = threading.Event()
            reasons: list[Any] = []

            def on_event(event: Any) -> None:
                # Runs on python-mpv's event thread; only touch the Event
                # and the list (PLAN.md section 3, fact 14).
                event_id = getattr(event, "event_id", None)
                if getattr(event_id, "value", event_id) != mpv_module.MpvEventID.END_FILE:
                    return
                reasons.append(getattr(getattr(event, "data", None), "reason", None))
                finished.set()

            m.register_event_callback(on_event)
            m.loadfile(path)
            if not finished.wait(timeout=SELF_TEST_PLAYBACK_TIMEOUT_S):
                raise RuntimeError("no end-file event arrived in time")
            if not reasons or reasons[0] != mpv_module.MpvEventEndFile.EOF:
                raise RuntimeError(f"the file did not play to its end (reason {reasons[0]!r})")
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def shutdown() -> None:
        holder["m"].terminate()

    def start_java() -> None:
        """UPDATE2 E2: prove that libbluray can start Java for disc menus.

        A second player loads ``bd://menu`` from a tiny disc written to a
        temporary folder. libbluray's Java code logs ``getBdjoN(00000.bdjo)``
        when it starts, which proves Java runs and can talk to the player;
        the errors after that line are expected, because the tiny disc holds
        no program. The second player ends before the first player's
        shutdown step, and the folder is deleted even after a failure.
        """
        if not runtime.java_files_found():
            if getattr(sys, "frozen", False):
                raise RuntimeError("the bundled Java files are missing from the build")
            raise StepSkip("the bundled Java files are missing when running from source")

        import shutil
        import tempfile
        import time

        import mpv as mpv_module

        from windowsbluray.disc import tiny_disc

        log_lines: list[str] = []

        def on_log(_level: str, _prefix: str, text: str) -> None:
            # Runs on python-mpv's log thread; only append to the list
            # (PLAN.md section 3, fact 14).
            log_lines.append(text)

        root = Path(tempfile.mkdtemp(prefix="windowsbluray-java-"))
        second: Any = None
        try:
            tiny_disc.write(root)
            options = mpv_options.base_options(settings)
            options["vo"] = "null"  # the probe opens no window, like the first player
            options["ao"] = "null"
            options.update(mpv_options.quality_options("quality"))
            second = mpv_module.MPV(log_handler=on_log, loglevel="trace", **options)
            second._set_property("bluray-device", str(root))
            second.loadfile("bd://menu")
            deadline = time.monotonic() + SELF_TEST_JAVA_TIMEOUT_S
            while True:
                if any(_JAVA_MARKER in line for line in log_lines):
                    return
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.1)
            raise StepFailure(
                f"Java did not start within {SELF_TEST_JAVA_TIMEOUT_S:g} s",
                _java_log_tail(log_lines),
            )
        finally:
            if second is not None:
                second.terminate()
            shutil.rmtree(root, ignore_errors=True)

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
    record("start Java for disc menus", start_java)  # UPDATE2 E2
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


def _parse_start_args(args: list[str]) -> tuple[bool, bool, str | None]:
    """Split ``[path] [--demo] [--safe-video]`` into its three parts."""
    demo = "--demo" in args
    safe_video = "--safe-video" in args
    path = next((arg for arg in args if arg and not arg.startswith("--")), None)
    return demo, safe_video, path


def _demo_disc() -> DiscInfo:
    """An invented disc for ``--demo``, so the interface has something to show."""
    from windowsbluray.disc.models import (
        AudioStream,
        DiscInfo,
        MenuKind,
        SourceKind,
        SubtitleStream,
        Title,
        VideoStream,
    )

    title = Title(
        playlist=800,
        duration=8040.0,
        clips=(("00800.m2ts", 0, 100),),
        chapters=tuple(float(i * 300) for i in range(24)),
        angles=1,
        video=(
            VideoStream(codec="HEVC", resolution="3840x2160", fps="23.976", dynamic_range="HDR10"),
        ),
        audio=(AudioStream(codec="DTS-HD MA", channels="7.1", language="en"),),
        subtitles=(SubtitleStream(language="en"),),
    )
    return DiscInfo(
        kind=SourceKind.FOLDER,
        device="demo",
        root=None,
        name="Demo Disc",
        disc_id="demo-disc",
        is_uhd=True,
        menu=MenuKind.HDMV,
        titles=(title,),
        encrypted=False,
    )


def _create_window(args: list[str], settings: Settings) -> tuple[QApplication, MainWindow]:
    """Build the QApplication, the player and the main window.

    Raises :class:`runtime.RuntimeMissing` when the real player is asked for
    and libmpv is not installed.
    """
    from PySide6.QtWidgets import QApplication

    from windowsbluray.resume import ResumeStore
    from windowsbluray.ui import theme
    from windowsbluray.ui.main_window import MainWindow

    demo, safe_video, path = _parse_start_args(args)
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(theme.stylesheet())
    if demo:
        from windowsbluray.player.fake_player import FakePlayer

        player = FakePlayer()
    else:
        from windowsbluray.player.mpv_player import MpvPlayer

        player = MpvPlayer(settings, safe_video=safe_video)
    window = MainWindow(player, settings, resume_store=ResumeStore(), initial_path=path)
    if demo:
        window.show_disc(_demo_disc())
    return app, window


def _show_dialog(message: str) -> None:
    """Show a simple error dialog, creating a QApplication if needed."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    if QApplication.instance() is None:
        QApplication([])
    QMessageBox.warning(None, APP_NAME, message)


def run_ui(args: list[str], settings: Settings) -> int:
    """Start the interface and run the event loop. Returns the exit code."""
    configure_logging()  # FIXES C1: errors are logged, they never vanish
    # UPDATE3 D5: the session starts with the versions, without paths.
    log.info("%s %s on %s", APP_NAME, __version__, platform.platform())
    winapi.suppress_disk_dialogs()  # FIXES C3: no Windows disk-error dialogs

    def hook(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        log.error("unhandled error", exc_info=(exc_type, exc_value, exc_tb))
        try:
            _show_dialog("The application hit an error and must close.")
        except Exception:
            pass

    sys.excepthook = hook
    app, window = _create_window(args, settings)
    # UPDATE3 D5: the Java menus are ready, or the session names why not.
    if runtime.java_ready():
        log.info("Java menus ready")
    else:
        log.info("Java menus not ready: %s", runtime.java_not_ready_reason())
    window.start()
    window.show()
    app.exec()
    window.shutdown()
    return 0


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
    settings = load_settings()
    try:
        return run_ui(args, settings)
    except runtime.RuntimeMissing as exc:
        _show_dialog(str(exc))
        return 1
    except Exception:
        log.exception("fatal error during startup")
        _show_dialog("The application hit an error and must close.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
