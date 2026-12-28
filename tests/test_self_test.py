"""Tests for the ``--self-test`` entry point (PLAN.md section 9).

The self-test drives real libmpv, which this Linux box does not have. The tests
stub the ``mpv`` module and ``runtime.prepare`` so the report mechanism itself
is what gets verified: one OK line per step, exit 0 when every step passes, and
exit 1 with a FAIL line when a step raises. ``windowsbluray.__main__`` must
import cleanly with no libmpv present.
"""

from __future__ import annotations

import ast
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


def test_self_test_writes_an_ok_line_per_step_and_returns_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 0
    lines = report.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 13
    assert all(line.startswith("OK") for line in lines)


def test_self_test_reports_a_failure_and_returns_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(settings: Settings) -> None:
        raise RuntimeError("libmpv was not found")

    monkeypatch.setattr(runtime, "prepare", boom)
    mpv_stub.install(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main(["--self-test", str(report)]) == 1
    lines = report.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 13
    assert any(line.startswith("FAIL") for line in lines)
    assert sum(line.startswith("OK") for line in lines) == 12


def test_self_test_equals_form_writes_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "prepare", lambda settings: None)
    mpv_stub.install(monkeypatch)
    report = tmp_path / "report.txt"
    assert entry.main([f"--self-test={report}"]) == 0
    assert report.exists()


def test_self_test_without_a_value_returns_two() -> None:
    assert entry.main(["--self-test"]) == 2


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
