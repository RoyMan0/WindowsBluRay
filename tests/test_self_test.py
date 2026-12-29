"""Tests for the ``--self-test`` entry point (PLAN.md section 9).

The self-test drives real libmpv, which this Linux box does not have. The tests
stub the ``mpv`` module and ``runtime.prepare`` so the report mechanism itself
is what gets verified: one OK line per step, exit 0 when every step passes, and
exit 1 with a FAIL line when a step raises. ``windowsbluray.__main__`` must
import cleanly with no libmpv present.

FIXES D4: the playback step waits for an END_FILE event, so the stub's
``auto_end_file`` knob makes ``loadfile`` fire one; a test that leaves it unset
exercises the "no event arrived" failure.

UPDATE2 E2: the "start Java for disc menus" step runs after the WAV step; the
stub's ``auto_log`` knob fires trace log lines on ``loadfile``. The tests pin
the SKIP when running from source without the bundled files, the FAIL of a
frozen build that misses them, and the redacted log tail of a timeout.
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import mpv_stub
import pytest

from windowsbluray import __main__ as entry
from windowsbluray import paths, runtime
from windowsbluray.settings import Settings


@pytest.fixture(autouse=True)
def hermetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the log file and settings lookup inside the temp folder."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "data"))


def install_playing_stub(monkeypatch: pytest.MonkeyPatch) -> mpv_stub.types.ModuleType:
    """The stub whose ``loadfile`` fires an END_FILE with reason EOF."""
    module = mpv_stub.install(monkeypatch)
    module.MPV.auto_end_file = mpv_stub.MpvEventEndFile.EOF
    return module


def test_self_test_writes_an_ok_line_per_step_and_returns_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    lines = report.read_text(encoding="utf-8").splitlines()
    # UPDATE2 E2 added the Java step; from source without the bundled files
    # it reports SKIP instead of failing the run.
    assert len(lines) == 14
    assert sum(line.startswith("OK") for line in lines) == 13
    assert any(line.startswith("SKIP  start Java for disc menus") for line in lines)


def test_self_test_reports_a_failure_and_returns_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(settings: Settings) -> None:
        raise RuntimeError("libmpv was not found")

    monkeypatch.setattr(runtime, "prepare", boom)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 14
    assert any(line.startswith("FAIL") for line in lines)
    assert sum(line.startswith("OK") for line in lines) == 12


def test_self_test_equals_form_writes_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main([f"--self-test={report}"]) == 0
    assert report.exists()


def test_self_test_renames_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """UPDATE3 D4: ``--self-test`` renames nothing — ``mpv.log`` stays
    where it is and no ``mpv.previous.log`` appears."""
    logs = paths.logs_dir()
    (logs / "mpv.log").write_text("keep me", encoding="utf-8")
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    assert (logs / "mpv.log").read_text(encoding="utf-8") == "keep me"
    assert not (logs / "mpv.previous.log").exists()


def test_self_test_playback_fails_without_an_end_file_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D4: the playback step waits for the end-file event; none fails it."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)  # auto_end_file stays unset: no event
    monkeypatch.setattr(entry, "SELF_TEST_PLAYBACK_TIMEOUT_S", 0.05)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    failures = [line for line in lines if line.startswith("FAIL") and "WAV" in line]
    assert len(failures) == 1
    assert "end-file" in failures[0]


def test_self_test_playback_fails_when_the_reason_is_not_eof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D4: the end-file reason must be end of file."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    module = mpv_stub.install(monkeypatch)
    module.MPV.auto_end_file = mpv_stub.MpvEventEndFile.ERROR
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("FAIL") and "WAV" in line for line in lines)


def test_self_test_playback_deletes_the_wav(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D4: the WAV is deleted after the playback check, not before it."""
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    module = install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    loaded = module.created[0].loaded
    assert len(loaded) == 1
    path = loaded[0][0]
    assert path.endswith(".wav")
    assert not os.path.exists(path)


def test_self_test_without_a_value_returns_two() -> None:
    assert entry.main(["--self-test"]) == 2


# --- Phase 21, UPDATE2 E2: the "start Java for disc menus" step -------------


def _empty_app_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An app folder without the bundled Java files."""
    base = tmp_path / "app"
    base.mkdir()
    monkeypatch.setattr(paths, "app_dir", lambda: base)


def _java_tree_app_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An app folder with a complete, invented ``java/`` and ``bdj/`` pair."""
    base = tmp_path / "app"
    (base / "java" / "bin" / "server").mkdir(parents=True)
    (base / "java" / "bin" / "server" / "jvm.dll").write_bytes(b"")
    (base / "bdj").mkdir()
    (base / "bdj" / "libbluray-j2se-1.5.2.jar").write_bytes(b"")
    (base / "bdj" / "libbluray-awt-j2se-1.5.2.jar").write_bytes(b"")
    monkeypatch.setattr(paths, "app_dir", lambda: base)


def test_java_step_skips_when_running_from_source_without_java(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2: from source without the bundled files the step is SKIP, never FAIL."""
    _empty_app_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    lines = report.read_text(encoding="utf-8").splitlines()
    skips = [line for line in lines if line.startswith("SKIP")]
    assert len(skips) == 1
    assert "start Java for disc menus" in skips[0]


def test_java_step_skips_before_importing_mpv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2: the skip check runs before ``import mpv``, so a machine without
    libmpv still reports SKIP for the Java step instead of failing it."""
    _empty_app_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    monkeypatch.setitem(sys.modules, "mpv", None)  # every import of mpv fails here
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1  # the other steps fail
    lines = report.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("SKIP  start Java for disc menus") for line in lines)
    assert not any(line.startswith("FAIL") and "Java" in line for line in lines)


def test_java_step_fails_when_a_frozen_build_misses_java(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2: a frozen build without the files must fail the run."""
    _empty_app_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    install_playing_stub(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    failures = [line for line in lines if line.startswith("FAIL") and "Java" in line]
    assert len(failures) == 1
    assert "missing" in failures[0]


def test_java_step_passes_when_java_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """E2: the trace log's ``getBdjoN(00000.bdjo)`` line proves Java runs.

    The second player carries the same options as the first, logs at trace
    level, loads the tiny disc as ``bd://menu`` and is terminated before the
    first player's shutdown step; the tiny disc folder is deleted.
    """
    _java_tree_app_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    module = install_playing_stub(monkeypatch)
    module.MPV.auto_log = [("info", "bdj", "getBdjoN(00000.bdjo) found the title")]
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    lines = report.read_text(encoding="utf-8").splitlines()
    assert "OK    start Java for disc menus" in lines
    assert lines.index("OK    start Java for disc menus") < lines.index("OK    shut down")
    first, second = module.created
    assert second.loglevel == "trace"
    assert second.creation_options == first.creation_options
    assert second.loaded == [("bd://menu", "replace", None, {})]
    assert not Path(second.properties["bluray-device"]).exists()
    assert first.terminate_calls == 1
    assert second.terminate_calls == 1


def test_java_step_fails_with_a_redacted_log_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2: a timeout fails the step and shows the last Java log lines,
    with every folder name removed."""
    _java_tree_app_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    module = install_playing_stub(monkeypatch)
    module.MPV.auto_log = [
        ("info", "bdj", "bdj_open: opening the disc"),
        ("warn", "bdj", "bdj: could not read C:\\secret\\folder\\index.bdmv"),
        ("info", "core", "playing a file"),
        ("error", "jvm", "java machine could not start"),
    ]
    monkeypatch.setattr(entry, "SELF_TEST_JAVA_TIMEOUT_S", 0.05)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    failures = [line for line in lines if line.startswith("FAIL") and "Java" in line]
    assert len(failures) == 1
    assert "did not start" in failures[0]
    # The matching detail lines follow the FAIL line; the non-matching one
    # is left out and no folder name survives.
    tail = lines[lines.index(failures[0]) + 1 : lines.index(failures[0]) + 4]
    assert tail == [
        "bdj_open: opening the disc",
        "bdj: could not read [path]",
        "java machine could not start",
    ]
    assert "C:\\secret" not in report.read_text(encoding="utf-8")
    # The tiny disc folder is deleted even after the failure.
    second = module.created[1]
    assert not Path(second.properties["bluray-device"]).exists()


def test_java_log_tail_keeps_the_last_fifteen_matching_lines() -> None:
    """E2: the report shows at most the last 15 Java log lines."""
    lines = [f"bdj line {i}" for i in range(20)]
    assert entry._java_log_tail(lines) == [f"bdj line {i}" for i in range(5, 20)]


def test_java_log_tail_filters_by_keyword_and_redacts_paths() -> None:
    lines = [
        "bdj: read C:\\temp\\x\\index.bdmv",
        "playing a file",
        "JVM started",
    ]
    assert entry._java_log_tail(lines) == ["bdj: read [path]", "JVM started"]


def test_redact_paths_replaces_path_like_tokens() -> None:
    assert entry._redact_paths("open /mnt/disc/BDMV/index.bdmv") == "open [path]"
    assert entry._redact_paths("no paths here") == "no paths here"


def test_self_test_report_parsing() -> None:
    assert entry._self_test_report(["--self-test", "r.txt"]) == "r.txt"
    assert entry._self_test_report(["--self-test=r.txt"]) == "r.txt"
    assert entry._self_test_report(["--self-test"]) == ""
    assert entry._self_test_report(["--version"]) is None
    assert entry._self_test_report([]) is None


def test_main_module_has_no_top_level_mpv_import() -> None:
    tree = ast.parse(Path(entry.__file__).read_text(encoding="utf-8"))
    for node in tree.body:  # top level only; the lazy import lives inside a step
        if isinstance(node, ast.Import):
            assert all(alias.name != "mpv" for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "mpv"
