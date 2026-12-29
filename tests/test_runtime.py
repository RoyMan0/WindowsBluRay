"""Tests for runtime.py. libmpv is faked in a temp folder.

UPDATE2 D1: the Java for disc menus is bundled — ``java/`` and ``bdj/``
beside the app (or in ``vendor/``), never a user setting. The tests build
small invented trees; nothing here loads a real DLL.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from windowsbluray import paths, runtime, winapi
from windowsbluray.runtime import RuntimeMissing, prepare, status
from windowsbluray.settings import Settings

# UPDATE2 Part C: the two JAR names must match the pinned libmpv exactly.
JAR_MAIN = "libbluray-j2se-1.5.2.jar"
JAR_AWT = "libbluray-awt-j2se-1.5.2.jar"


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep everything, including the libs folder, inside the temp folder."""
    target = tmp_path / "data"
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(target))
    return target


@pytest.fixture(autouse=True)
def clean_java_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Java state lives in module globals; every test starts fresh.

    CI also runs these tests on real Windows. The invented DLLs are empty
    files there too, so loading one is always faked; the tests about loading
    put their own fakes on top.
    """
    monkeypatch.setattr(runtime, "_java_ready", False)
    monkeypatch.setattr(runtime, "_java_error", "")
    monkeypatch.setattr(runtime, "_java_load_failed", False)
    monkeypatch.setattr(runtime, "_jvm_dll", None)
    monkeypatch.setattr(runtime, "_dll_directories", [])
    monkeypatch.setattr(runtime, "_load_errors", {})
    monkeypatch.setattr(os, "add_dll_directory", lambda path: object(), raising=False)
    monkeypatch.setattr(runtime.ctypes, "WinDLL", lambda path, **kwargs: object(), raising=False)


@pytest.fixture
def app_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty app dir and environment variables the tests may mutate."""
    empty = tmp_path / "app"
    empty.mkdir()
    monkeypatch.setattr(paths, "app_dir", lambda: empty)
    for name in ("JAVA_HOME", "LIBBLURAY_CP", "PATH"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    for name in ("LIBBLURAY_PERSISTENT_ROOT", "LIBBLURAY_CACHE_ROOT"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    return empty


@pytest.fixture
def fake_libmpv(app_dir: Path) -> Path:
    name = runtime._libmpv_names()[0]
    target = app_dir / name
    target.write_bytes(b"not a real dll")
    return target


def make_java_tree(base: Path) -> tuple[Path, Path]:
    """A complete ``java/`` and ``bdj/`` pair under ``base``."""
    java = base / "java"
    (java / "bin" / "server").mkdir(parents=True)
    (java / "bin" / "server" / "jvm.dll").write_bytes(b"not a real dll")
    bdj = base / "bdj"
    bdj.mkdir()
    (bdj / JAR_MAIN).write_bytes(b"")
    (bdj / JAR_AWT).write_bytes(b"")
    return java, bdj


@pytest.fixture
def java_tree(app_dir: Path) -> tuple[Path, Path]:
    return make_java_tree(app_dir)


def test_missing_libmpv_raises(app_dir: Path) -> None:
    with pytest.raises(RuntimeMissing, match="libmpv"):
        prepare(Settings())


# --- the bundled Java (UPDATE2 D1) ------------------------------------------


def test_java_environment_is_set_even_when_libmpv_is_missing(
    app_dir: Path, java_tree: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    java, bdj = java_tree
    monkeypatch.setenv("JAVA_HOME", "old")
    with pytest.raises(RuntimeMissing):
        prepare(Settings())
    assert os.environ["JAVA_HOME"] == str(java)
    assert os.environ["LIBBLURAY_CP"] == str(bdj) + "\\"


def test_java_environment_replaces_the_system_values(
    app_dir: Path,
    java_tree: tuple[Path, Path],
    fake_libmpv: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    java, bdj = java_tree
    monkeypatch.setenv("JAVA_HOME", "C:\\system-java")
    monkeypatch.setenv("LIBBLURAY_CP", "C:\\system-bdj")
    prepare(Settings())
    assert os.environ["JAVA_HOME"] == str(java)
    assert os.environ["LIBBLURAY_CP"] == str(bdj) + "\\"


def test_java_environment_creates_the_bdj_data_folders(
    app_dir: Path, java_tree: tuple[Path, Path], fake_libmpv: Path
) -> None:
    prepare(Settings())
    persistent = paths.data_dir() / "bdj" / "persistent"
    cache = paths.data_dir() / "bdj" / "cache"
    assert os.environ["LIBBLURAY_PERSISTENT_ROOT"] == str(persistent)
    assert os.environ["LIBBLURAY_CACHE_ROOT"] == str(cache)
    assert persistent.is_dir()
    assert cache.is_dir()
    assert runtime.java_ready() is True


def test_java_is_found_in_the_vendor_folder(app_dir: Path, fake_libmpv: Path) -> None:
    vendor = app_dir / "vendor"
    vendor.mkdir()
    java, bdj = make_java_tree(vendor)
    prepare(Settings())
    assert os.environ["JAVA_HOME"] == str(java)
    assert os.environ["LIBBLURAY_CP"] == str(bdj) + "\\"
    assert runtime.java_ready() is True


def test_java_is_skipped_when_the_files_are_missing(
    app_dir: Path, fake_libmpv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JAVA_HOME", "keep-me")
    prepare(Settings())
    assert runtime.java_ready() is False
    assert os.environ["JAVA_HOME"] == "keep-me"


def test_java_needs_every_file(app_dir: Path, fake_libmpv: Path) -> None:
    """One missing JAR or no ``jvm.dll``: the pair is not usable."""
    java, bdj = make_java_tree(app_dir)
    (bdj / JAR_AWT).unlink()
    prepare(Settings())
    assert runtime.java_ready() is False
    (bdj / JAR_AWT).write_bytes(b"")
    (java / "bin" / "server" / "jvm.dll").unlink()
    prepare(Settings())
    assert runtime.java_ready() is False


def test_java_ready_is_false_until_prepare_runs(
    app_dir: Path, java_tree: tuple[Path, Path]
) -> None:
    assert runtime.java_ready() is False


def test_java_files_found_reflects_the_pair(app_dir: Path) -> None:
    """UPDATE2 E2: the self-test needs "the files are here" told apart
    from "Java is usable", without running prepare."""
    assert runtime.java_files_found() is False
    make_java_tree(app_dir)
    assert runtime.java_files_found() is True


def test_non_ascii_path_uses_the_short_form(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UPDATE2 D1: a path libbluray cannot read in the system code page
    is replaced by its Windows short form."""
    base = tmp_path / "Café"
    base.mkdir()
    monkeypatch.setattr(paths, "app_dir", lambda: base)
    java, bdj = make_java_tree(base)
    (base / runtime._libmpv_names()[0]).write_bytes(b"")
    seen: list[str] = []

    def fake_short(path: str) -> str:
        seen.append(path)
        return "C:\\SHORT~1"

    monkeypatch.setattr(winapi, "short_path", fake_short)
    prepare(Settings())
    assert runtime.java_ready() is True
    assert os.environ["JAVA_HOME"] == "C:\\SHORT~1"
    assert os.environ["LIBBLURAY_CP"] == "C:\\SHORT~1\\"
    assert seen == [str(java), str(bdj)]


def test_non_ascii_path_without_an_ascii_short_form_disables_java(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drive without short names returns the path unchanged, so a path
    that is not plain ASCII stays unusable."""
    monkeypatch.setattr(winapi, "short_path", lambda path: path)
    base = tmp_path / "Café"
    base.mkdir()
    monkeypatch.setattr(paths, "app_dir", lambda: base)
    make_java_tree(base)
    (base / runtime._libmpv_names()[0]).write_bytes(b"")
    monkeypatch.setenv("JAVA_HOME", "keep-me")
    prepare(Settings())
    assert runtime.java_ready() is False
    assert os.environ["JAVA_HOME"] == "keep-me"
    rows = {row.name: row for row in status(Settings())}
    assert rows["Java menus"].found is False
    assert rows["Java menus"].error == (
        "Move the app to a folder whose name has only English letters."
    )


def test_bdj_data_folders_exist_before_the_short_form_is_asked_for(
    app_dir: Path,
    fake_libmpv: Path,
    java_tree: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows only knows a short form for a folder that exists. On the first
    run in an account with an accented name, the data folders were not there
    yet, so Java was reported as unusable."""
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "Müller"))

    def fake_short(path: str) -> str:
        return "C:\\SHORT~1" if Path(path).is_dir() else path

    monkeypatch.setattr(winapi, "short_path", fake_short)
    prepare(Settings())
    assert runtime.java_ready() is True
    assert (tmp_path / "Müller" / "bdj" / "persistent").is_dir()
    assert (tmp_path / "Müller" / "bdj" / "cache").is_dir()


def test_unwritable_bdj_data_folder_does_not_stop_the_app(
    app_dir: Path, fake_libmpv: Path, java_tree: tuple[Path, Path], data_dir: Path
) -> None:
    """A file where the folder should be: no Java menus, but the app starts."""
    data_dir.mkdir(parents=True)
    (data_dir / "bdj").write_text("in the way", encoding="utf-8")
    assert prepare(Settings()) == fake_libmpv
    assert runtime.java_ready() is False
    rows = {row.name: row for row in status(Settings())}
    assert rows["Java menus"].error


def _fake_windows(monkeypatch: pytest.MonkeyPatch, app_dir: Path) -> None:
    """Pretend this is Windows: the libmpv name and the DLL steps follow."""
    monkeypatch.setattr(sys, "platform", "win32")
    (app_dir / "libmpv-2.dll").write_bytes(b"")


def test_windows_loads_jvm_dll_before_libmpv(
    app_dir: Path, java_tree: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    java, _bdj = java_tree
    _fake_windows(monkeypatch, app_dir)
    directory_handles: list[object] = []
    keep = object()

    def fake_add_dll_directory(path: str) -> object:
        directory_handles.append(path)
        return keep

    loaded: list[tuple[str, dict[str, object]]] = []
    jvm = object()

    def fake_windll(path: str, **kwargs: object) -> object:
        loaded.append((path, kwargs))
        return jvm

    monkeypatch.setattr(os, "add_dll_directory", fake_add_dll_directory, raising=False)
    monkeypatch.setattr(runtime.ctypes, "WinDLL", fake_windll, raising=False)
    found = prepare(Settings())
    assert found == app_dir / "libmpv-2.dll"
    assert directory_handles == [str(java / "bin")]
    assert loaded == [(str(java / "bin" / "server" / "jvm.dll"), {"winmode": runtime._WINMODE})]
    assert runtime._jvm_dll is jvm  # the reference is kept, not dropped
    assert runtime._dll_directories == [keep]
    assert runtime.java_ready() is True


def test_failed_jvm_load_leaves_playback_working(
    app_dir: Path, java_tree: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_windows(monkeypatch, app_dir)

    def boom(path: str, **kwargs: object) -> object:
        raise OSError("jvm.dll could not be loaded")

    monkeypatch.setattr(os, "add_dll_directory", lambda path: object(), raising=False)
    monkeypatch.setattr(runtime.ctypes, "WinDLL", boom, raising=False)
    found = prepare(Settings())  # must not raise
    assert found is not None
    assert runtime.java_ready() is False
    rows = {row.name: row for row in status(Settings())}
    assert rows["Java menus"].found is True
    assert "could not be loaded" in rows["Java menus"].error


# --- Phase 26, UPDATE3 D5: the reason Java is not ready, without paths ------


def test_java_not_ready_reason_when_files_missing(app_dir: Path) -> None:
    """D5: the session line names the reason — the files missing."""
    assert runtime.java_not_ready_reason() == "the bundled Java files are missing"


def test_java_not_ready_reason_when_jvm_dll_fails(
    app_dir: Path, java_tree: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D5: the recorded load error can carry a path; the reason never does."""
    java, _bdj = java_tree
    _fake_windows(monkeypatch, app_dir)

    def boom(path: str, **kwargs: object) -> object:
        raise OSError(f"the module was not found: {java}")

    monkeypatch.setattr(os, "add_dll_directory", lambda path: object(), raising=False)
    monkeypatch.setattr(runtime.ctypes, "WinDLL", boom, raising=False)
    prepare(Settings())  # must not raise
    assert runtime.java_not_ready_reason() == "jvm.dll could not be loaded"


def test_java_not_ready_reason_keeps_a_path_free_error(
    app_dir: Path, java_tree: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D5: a recorded error that carries no path is the reason itself."""
    monkeypatch.setattr(runtime, "_java_error", runtime._JAVA_NON_ASCII)
    assert runtime.java_not_ready_reason() == runtime._JAVA_NON_ASCII


def test_java_not_ready_reason_falls_back_without_an_error(
    app_dir: Path, java_tree: tuple[Path, Path]
) -> None:
    """D5: the files are there and nothing was recorded — the fallback."""
    assert runtime.java_not_ready_reason() == "Java could not start"


def test_java_not_ready_reason_is_empty_when_ready(
    app_dir: Path, java_tree: tuple[Path, Path]
) -> None:
    (app_dir / runtime._libmpv_names()[0]).write_bytes(b"")
    prepare(Settings())
    assert runtime.java_ready() is True
    assert runtime.java_not_ready_reason() == ""


# --- status ------------------------------------------------------------------


def test_status_reports_every_component(app_dir: Path) -> None:
    rows = {row.name: row for row in status(Settings())}
    assert set(rows) == {
        "libmpv",
        "AACS library",
        "BD+ library",
        "Key file",
        "Java menus",
    }
    # Nothing is installed in the empty app dir.
    assert rows["libmpv"].found is False
    assert rows["Key file"].found is False
    assert rows["Java menus"].found is False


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


def test_status_java_menus_row(app_dir: Path, java_tree: tuple[Path, Path]) -> None:
    java, _bdj = java_tree
    rows = {row.name: row for row in status(Settings())}
    assert rows["Java menus"].found is True
    assert rows["Java menus"].path == str(java)


def test_status_java_menus_needs_every_file(app_dir: Path) -> None:
    java, _bdj = make_java_tree(app_dir)
    (java / "bin" / "server" / "jvm.dll").unlink()
    rows = {row.name: row for row in status(Settings())}
    assert rows["Java menus"].found is False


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
