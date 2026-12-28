"""Tests for tools/fetch_libmpv.py.

There is no network and no 7-Zip on the development machine, so every HTTP
call, the 7z subprocess and the vendor folder are faked. What gets verified is
the logic that matters: which asset names qualify, that a checksum mismatch
stops the script before extraction, that the 7z command extracts only the
DLL, and the CLI dispatch and error handling.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from types import ModuleType

import pytest

_REPO = Path(__file__).resolve().parents[1]

VALID_NAME = "mpv-dev-x86_64-20261210-git-afd386480c.7z"
DIGEST = "sha256:" + "ab" * 32


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "fetch_libmpv", _REPO / "tools" / "fetch_libmpv.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


class _FakeResponse(io.BytesIO):
    """A context-manager file object standing in for an HTTP response."""

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def _release(name: str, url: str = "https://example.invalid/x.7z") -> dict:
    return {"assets": [{"name": name, "browser_download_url": url, "digest": DIGEST}]}


# ------------------------------------------------------------------- asset rules


def test_is_candidate_accepts_the_pinned_shape() -> None:
    assert tool.is_candidate(VALID_NAME) is True


@pytest.mark.parametrize(
    "name",
    [
        "mpv-dev-aarch64-20261210-git-afd386480c.7z",
        "mpv-dev-i686-20261210-git-afd386480c.7z",
        "mpv-dev-x86_64-v3-20261210-git-afd386480c.7z",
        "mpv-dev-x86_64-2026121-git-afd386480c.7z",
        "mpv-dev-x86_64-20261210-git-afd386480c.zip",
        "libmpv-2.dll",
    ],
)
def test_is_candidate_rejects_everything_else(name: str) -> None:
    assert tool.is_candidate(name) is False


def test_select_latest_picks_the_first_matching_asset() -> None:
    releases = [
        _release(VALID_NAME, "https://example.invalid/new.7z"),
        _release("mpv-dev-x86_64-20260101-git-aaaaaaa.7z", "https://example.invalid/old.7z"),
    ]
    asset = tool.select_latest(releases)
    assert asset["browser_download_url"] == "https://example.invalid/new.7z"


def test_select_latest_skips_assets_that_are_not_candidates() -> None:
    releases = [
        {"assets": [{"name": "mpv-dev-aarch64-20261210-git-afd386480c.7z"}]},
        {"assets": []},
        {},
        _release(VALID_NAME),
    ]
    assert tool.select_latest(releases)["name"] == VALID_NAME


def test_select_latest_without_a_candidate_raises() -> None:
    with pytest.raises(ValueError):
        tool.select_latest([{"assets": []}, {}])


@pytest.mark.parametrize(
    "digest,expected",
    [(DIGEST, "ab" * 32), ("sha256:" + "AB" * 32, "ab" * 32)],
)
def test_check_digest_returns_the_hex_part(digest: str, expected: str) -> None:
    assert tool.check_digest(digest) == expected


@pytest.mark.parametrize(
    "digest",
    ["", "sha256:xyz", "sha256:" + "ab" * 31, "sha256:" + "ab" * 33, "md5:" + "ab" * 32],
)
def test_check_digest_rejects_malformed_values(digest: str) -> None:
    with pytest.raises(ValueError):
        tool.check_digest(digest)


# --------------------------------------------------------------------- hashing


def test_sha256_of_matches_the_known_digest_of_abc(tmp_path: Path) -> None:
    target = tmp_path / "blob.bin"
    target.write_bytes(b"abc")
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert tool.sha256_of(target) == expected
    assert tool.verify(target, expected) is True
    assert tool.verify(target, expected.upper()) is True
    assert tool.verify(target, "0" * 64) is False


# ------------------------------------------------------------------- extraction


def test_seven_z_command_extracts_only_the_dll(tmp_path: Path) -> None:
    archive = tmp_path / "mpv.7z"
    dest = tmp_path / "vendor"
    assert tool.seven_z_command("7z", archive, dest) == [
        "7z",
        "x",
        "-y",
        f"-o{dest}",
        str(archive),
        "libmpv-2.dll",
    ]


def test_extract_dll_needs_the_7z_program(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tool.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="7-Zip"):
        tool.extract_dll(tmp_path / "a.7z", tmp_path / "vendor")


def test_extract_dll_runs_7z_and_returns_the_dll(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[str]] = []
    vendor = tmp_path / "vendor"

    def fake_run(command: list[str], **kwargs: object) -> object:
        seen.append(command)
        (vendor / tool.DLL_NAME).write_bytes(b"dll")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(tool.shutil, "which", lambda name: "/usr/bin/7z")
    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    target = tool.extract_dll(tmp_path / "a.7z", vendor)
    assert target == vendor / tool.DLL_NAME
    assert seen == [
        ["/usr/bin/7z", "x", "-y", f"-o{vendor}", str(tmp_path / "a.7z"), "libmpv-2.dll"]
    ]


def test_extract_dll_reports_when_7z_produced_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tool.shutil, "which", lambda name: "/usr/bin/7z")
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0),
    )
    with pytest.raises(RuntimeError, match="libmpv-2.dll"):
        tool.extract_dll(tmp_path / "a.7z", tmp_path / "vendor")


def test_extract_dll_lets_a_failing_7z_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tool.shutil, "which", lambda name: "/usr/bin/7z")

    def boom(command: list[str], **kwargs: object) -> None:
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(tool.subprocess, "run", boom)
    with pytest.raises(subprocess.CalledProcessError):
        tool.extract_dll(tmp_path / "a.7z", tmp_path / "vendor")


# ------------------------------------------------------------------ downloading


def test_download_streams_the_body_and_sends_a_user_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[object] = []

    def fake_urlopen(request: object, timeout: float) -> _FakeResponse:
        seen.append(request)
        return _FakeResponse(b"payload-bytes")

    monkeypatch.setattr(tool.urllib.request, "urlopen", fake_urlopen)
    dest = tmp_path / "dl.7z"
    tool.download("https://example.invalid/file.7z", dest)
    assert dest.read_bytes() == b"payload-bytes"
    request = seen[0]
    assert isinstance(request, urllib.request.Request)
    assert request.get_header("User-agent") == tool.USER_AGENT


# ------------------------------------------------------------------ fetch modes


def _patch_7z(monkeypatch: pytest.MonkeyPatch, vendor: Path) -> list[list[str]]:
    """Fake the 7z program so it writes a DLL; returns the recorded commands."""
    runs: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> object:
        runs.append(command)
        (vendor / tool.DLL_NAME).write_bytes(b"dll")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(tool.shutil, "which", lambda name: "/usr/bin/7z")
    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    return runs


def test_fetch_pinned_verifies_before_extracting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vendor = tmp_path / "vendor"
    monkeypatch.setattr(tool, "VENDOR_DIR", vendor)
    monkeypatch.setattr(tool, "download", lambda url, dest: dest.write_bytes(b"fake-archive"))
    runs = _patch_7z(monkeypatch, vendor)

    good = hashlib.sha256(b"fake-archive").hexdigest()
    assert tool.fetch_pinned("https://example.invalid/x.7z", good) == 0
    assert (vendor / tool.DLL_NAME).is_file()
    assert len(runs) == 1  # 7z runs exactly once


def test_fetch_pinned_stops_on_a_checksum_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(tool, "VENDOR_DIR", tmp_path / "vendor")
    monkeypatch.setattr(tool, "download", lambda url, dest: dest.write_bytes(b"fake-archive"))
    runs = _patch_7z(monkeypatch, tmp_path / "vendor")

    assert tool.fetch_pinned("https://example.invalid/x.7z", "0" * 64) == 1
    assert runs == []  # nothing was extracted
    assert "checksum mismatch" in capsys.readouterr().err


def test_fetch_latest_prints_the_url_and_hash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    releases = [
        {
            "assets": [
                {
                    "name": VALID_NAME,
                    "browser_download_url": "https://example.invalid/new.7z",
                    "digest": DIGEST,
                }
            ]
        }
    ]
    monkeypatch.setattr(
        tool.urllib.request,
        "urlopen",
        lambda request, timeout: _FakeResponse(json.dumps(releases).encode()),
    )
    assert tool.fetch_latest() == 0
    out = capsys.readouterr().out
    assert "https://example.invalid/new.7z" in out
    assert "ab" * 32 in out


def test_fetch_latest_without_a_candidate_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tool.urllib.request, "urlopen", lambda request, timeout: _FakeResponse(b"[]")
    )
    with pytest.raises(ValueError):
        tool.fetch_latest()


# -------------------------------------------------------------------------- CLI


def test_main_dispatches_between_pinned_and_latest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(tool, "fetch_pinned", lambda: calls.append("pinned") or 0)
    monkeypatch.setattr(tool, "fetch_latest", lambda: calls.append("latest") or 0)
    assert tool.main([]) == 0
    assert tool.main(["--latest"]) == 0
    assert calls == ["pinned", "latest"]


def test_main_reports_failures_with_exit_code_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom() -> int:
        raise ValueError("no candidate asset")

    monkeypatch.setattr(tool, "fetch_pinned", boom)
    assert tool.main([]) == 1
    assert "no candidate asset" in capsys.readouterr().err


# ----------------------------------------------------------------------- pins


def test_the_vendor_folder_is_where_the_runtime_looks() -> None:
    # runtime._find_libmpv checks app_dir()/vendor when the app is not frozen.
    assert tool.VENDOR_DIR == _REPO / "vendor"


def test_the_pin_is_a_well_formed_url_and_hash() -> None:
    assert tool.PINNED_URL.endswith("/" + VALID_NAME)
    assert tool.check_digest("sha256:" + tool.PINNED_SHA256) == tool.PINNED_SHA256


def test_the_fetch_script_is_standard_library_only() -> None:
    # PLAN.md section 11: "tools/fetch_libmpv.py: standard library only."
    tree = ast.parse((_REPO / "tools" / "fetch_libmpv.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in sys.stdlib_module_names, name
