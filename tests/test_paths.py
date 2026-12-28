"""Tests for paths.py. Every test points the data dir at a temp folder."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from windowsbluray import paths


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    target = tmp_path / "data"
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(target))
    return target


def test_data_dir_override_is_used_and_created(data: Path) -> None:
    assert paths.data_dir() == data
    assert data.is_dir()


def test_file_locations(data: Path) -> None:
    assert paths.settings_file() == data / "settings.json"
    assert paths.resume_file() == data / "resume.json"
    assert paths.app_log() == data / "logs" / "app.log"
    assert paths.mpv_log() == data / "logs" / "mpv.log"
    assert paths.libs_dir() == data / "libs"
    assert paths.libs_dir().is_dir()


def test_app_dir_is_the_repository_root() -> None:
    # Not frozen on the test machine: the repo root is two levels above this file.
    assert paths.app_dir() == Path(paths.__file__).resolve().parents[2]
    assert (paths.app_dir() / "src").is_dir()


def test_app_dir_follows_sys_executable_when_frozen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_exe = tmp_path / "frozen" / "WindowsBluRay"
    fake_exe.parent.mkdir()
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    assert paths.app_dir() == fake_exe.parent


def test_windows_branch_uses_local_appdata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert paths.data_dir() == tmp_path / "local" / paths.APP_NAME


def test_windows_branch_falls_back_to_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.data_dir() == tmp_path / "AppData" / "Local" / paths.APP_NAME


def test_xdg_branch_uses_xdg_data_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert paths.data_dir() == tmp_path / "xdg" / paths.APP_NAME


def test_xdg_branch_falls_back_to_local_share(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.data_dir() == tmp_path / ".local" / "share" / paths.APP_NAME


def test_trim_logs_removes_oversized_files(data: Path) -> None:
    logs = paths.logs_dir()
    big = logs / "app.log"
    big.write_bytes(b"x" * (paths.MAX_LOG_BYTES + 1))
    small = logs / "mpv.log"
    small.write_bytes(b"x" * 1024)
    paths.trim_logs()
    assert not big.exists()
    assert small.exists()


def test_trim_logs_keeps_files_at_the_limit(data: Path) -> None:
    logs = paths.logs_dir()
    edge = logs / "app.log"
    edge.write_bytes(b"x" * paths.MAX_LOG_BYTES)
    paths.trim_logs()
    assert edge.exists()
