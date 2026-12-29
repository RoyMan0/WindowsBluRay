"""Tests for runtime.py. libmpv is faked in a temp folder."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from windowsbluray import paths, runtime
from windowsbluray.runtime import RuntimeMissing, prepare, status
from windowsbluray.settings import Settings


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep everything, including the libs folder, inside the temp folder."""
    target = tmp_path / "data"
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(target))
    return target


@pytest.fixture
def app_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty app dir and environment variables the tests may mutate."""
    empty = tmp_path / "app"
    empty.mkdir()
    monkeypatch.setattr(paths, "app_dir", lambda: empty)
    for name in ("JAVA_HOME", "LIBBLURAY_CP", "PATH"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    return empty


@pytest.fixture
def fake_libmpv(app_dir: Path) -> Path:
    name = runtime._libmpv_names()[0]
    target = app_dir / name
    target.write_bytes(b"not a real dll")
    return target


def test_missing_libmpv_raises(app_dir: Path) -> None:
    with pytest.raises(RuntimeMissing, match="libmpv"):
        prepare(Settings())


def test_java_environment_is_set_even_when_libmpv_is_missing(
    app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings()
    settings.java_home = "C:\\Java"
    settings.bdj_jar = "C:\\Java\\bdj.jar"
    monkeypatch.setenv("JAVA_HOME", "old")
    with pytest.raises(RuntimeMissing):
        prepare(settings)
    assert os.environ["JAVA_HOME"] == "C:\\Java"
    assert os.environ["LIBBLURAY_CP"] == "C:\\Java\\bdj.jar"


def test_prepare_finds_libmpv_and_sets_path(app_dir: Path, fake_libmpv: Path) -> None:
    found = prepare(Settings())
    assert found == fake_libmpv
    assert os.environ["PATH"].startswith(str(app_dir))


def test_prepare_uses_the_vendor_folder(app_dir: Path) -> None:
    name = runtime._libmpv_names()[0]
    vendor = app_dir / "vendor"
    vendor.mkdir()
    target = vendor / name
    target.write_bytes(b"")
    assert prepare(Settings()) == target


def test_prepare_skips_empty_java_settings(app_dir: Path, fake_libmpv: Path) -> None:
    os.environ["JAVA_HOME"] = "keep-me"
    prepare(Settings())
    assert os.environ["JAVA_HOME"] == "keep-me"


def test_status_reports_every_component(app_dir: Path) -> None:
    rows = {row.name: row for row in status(Settings())}
    assert set(rows) == {
        "libmpv",
        "AACS library",
        "BD+ library",
        "Key file",
        "Java",
        "BD-J jar",
    }
    # Nothing is installed in the empty app dir.
    assert rows["libmpv"].found is False
    assert rows["Key file"].found is False
    assert rows["Java"].found is False
    assert rows["BD-J jar"].found is False


def test_status_finds_a_installed_libmpv(app_dir: Path, fake_libmpv: Path) -> None:
    rows = {row.name: row for row in status(Settings())}
    assert rows["libmpv"].found is True
    assert rows["libmpv"].path == str(fake_libmpv)


def test_status_finds_user_libraries(app_dir: Path) -> None:
    (app_dir / "libaacs.dll").write_bytes(b"")
    rows = {row.name: row for row in status(Settings())}
    assert rows["AACS library"].found is True
    assert rows["BD+ library"].found is False


def test_status_key_file_chosen_first(app_dir: Path, tmp_path: Path) -> None:
    chosen = tmp_path / "mykeys.cfg"
    chosen.write_bytes(b"")
    settings = Settings()
    settings.key_file = str(chosen)
    rows = {row.name: row for row in status(settings)}
    assert rows["Key file"].found is True
    assert rows["Key file"].path == str(chosen)


def test_status_key_file_default_location(
    app_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only an empty temporary file outside the repository is created here.
    monkeypatch.setenv("APPDATA", str(tmp_path))
    aacs = tmp_path / "aacs"
    aacs.mkdir()
    (aacs / "KEYDB.cfg").write_text("")
    rows = {row.name: row for row in status(Settings())}
    assert rows["Key file"].found is True
    assert rows["Key file"].path.endswith(str(Path("aacs") / "KEYDB.cfg"))


def test_status_java_and_jar(app_dir: Path, tmp_path: Path) -> None:
    java_home = tmp_path / "jdk"
    java_home.mkdir()
    jar = tmp_path / "bdj.jar"
    jar.write_bytes(b"")
    settings = Settings()
    settings.java_home = str(java_home)
    settings.bdj_jar = str(jar)
    rows = {row.name: row for row in status(settings)}
    assert rows["Java"].found is True
    assert rows["BD-J jar"].found is True


def test_status_java_home_must_be_a_directory(app_dir: Path, tmp_path: Path) -> None:
    settings = Settings()
    settings.java_home = str(tmp_path / "nowhere")
    rows = {row.name: row for row in status(settings)}
    assert rows["Java"].found is False


def test_runtime_module_never_imports_mpv() -> None:
    # Importing runtime must not pull in python-mpv: libmpv may be missing.
    source = Path(runtime.__file__).read_text(encoding="utf-8")
    assert "import mpv" not in source


def test_preload_always_uses_the_winmode_flag(
    app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D5: the preload always passes the winmode flag it needs."""
    (app_dir / "libaacs.dll").write_bytes(b"")
    calls: list[tuple[str, dict[str, object]]] = []

    class FakeWinDLL:
        def __init__(self, path: str, **kwargs: object) -> None:
            calls.append((path, kwargs))

    monkeypatch.setattr(runtime.ctypes, "WinDLL", FakeWinDLL, raising=False)
    runtime._preload_user_libraries()
    assert calls, "the found library should have been loaded"
    for _path, kwargs in calls:
        assert kwargs.get("winmode") == runtime._WINMODE


def test_preload_has_no_flagless_fallback() -> None:
    """D5: ``winmode`` has existed since Python 3.8 and the app needs
    ``>=3.12``, so the ``TypeError`` fallback is gone; loading without the
    flag would hide missing dependencies."""
    source = Path(runtime.__file__).read_text(encoding="utf-8")
    assert "except TypeError" not in source
