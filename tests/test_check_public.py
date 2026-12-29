"""Tests for tools/check_public.py.

Every piece of bad test data is assembled from fragments at runtime, so
this test file never trips the scanner it tests.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

_REPO = Path(__file__).resolve().parents[1]
_BS = chr(92)  # backslash


def _load_scanner() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_public", _REPO / "tools" / "check_public.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scanner = _load_scanner()


def _at() -> str:
    return scanner._AT


def _bad_email() -> str:
    return "some.person" + _at() + "secret-corp.io"


def _bad_ip() -> str:
    return "10." + "1.4.7"


def _bad_ip_192() -> str:
    return "192." + "168.44.1"


def _bad_ip_172() -> str:
    return "172." + "20.9.30"


def _ok_ip() -> str:
    return "8." + "8.6.15"


def _bad_home_linux() -> str:
    return "/home/" + "first.last" + "/notes.txt"


def _bad_home_mac() -> str:
    return "/Users/" + "first.last" + "/notes.txt"


def _bad_home_win() -> str:
    return "C:" + _BS + "Users" + _BS + "first.last" + _BS + "notes.txt"


def _ok_home() -> str:
    return "/home/" + "runner" + "/work"


def _bad_key() -> str:
    return "-" * 5 + "BEGIN RSA PRIVATE KEY" + "-" * 5


def _bad_token() -> str:
    return "".join(("gh", "p_", "AB12" * 6))


def _bad_token_aws() -> str:
    return "".join(("AK", "IA") + ("ABCDEFGHIJ",) * 2)


def test_banned_names() -> None:
    banned = (
        "KEYDB.cfg",
        "keydb.CFG",
        "libmpv-2.dll",
        "app.exe",
        "movie.iso",
        "clip.m2ts",
        "manual.pdf",
        ".env",
        ".env.local",
        "libbluray-j2se-1.5.2.jar",
        "libbluray-awt-j2se-1.5.2.jar",
    )
    for name in banned:
        assert scanner.check_name(Path("folder") / name) is not None, name


def test_gitignore_ignores_jars() -> None:
    # UPDATE2.md Part C: the built JAR files are never committed.
    lines = (_REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "*.jar" in lines


def test_allowed_names() -> None:
    for name in ("app.py", "README.md", "env.py", "LICENSE", "ci.yml"):
        assert scanner.check_name(Path("src") / name) is None, name


def test_email_flagged_and_allowed() -> None:
    assert scanner.check_text(_bad_email())
    assert scanner.check_text("ping " + "support" + _at() + "secret-corp.io" + " now")
    assert not scanner.check_text("contact " + "team" + _at() + "example.com" + " please")
    assert not scanner.check_text("bot " + "ci" + _at() + "users.noreply.github.com" + " ok")


def test_private_ip() -> None:
    for bad in (_bad_ip(), _bad_ip_192(), _bad_ip_172(), "192.168.1" + ".255"):
        assert scanner.check_text(bad), bad
    assert not scanner.check_text("address " + _ok_ip() + " here")


def test_home_paths() -> None:
    assert scanner.check_text(_bad_home_linux())
    assert scanner.check_text(_bad_home_mac())
    assert scanner.check_text(_bad_home_win())
    assert not scanner.check_text(_ok_home())
    assert not scanner.check_text("C:" + _BS + "Users" + _BS + "Public" + _BS)


def test_private_key() -> None:
    assert scanner.check_text(_bad_key())
    assert not scanner.check_text("BEGIN PRIVATE KEYWORDS without dashes")


def test_tokens() -> None:
    assert scanner.check_text(_bad_token())
    assert scanner.check_text(_bad_token_aws())
    assert not scanner.check_text("the gh and p_ words stay separate")


def test_check_path_name_and_content(tmp_path: Path) -> None:
    banned = tmp_path / "libmpv.dll"
    banned.write_bytes(bytes(range(8)))
    assert scanner.check_path(banned)

    leaking = tmp_path / "note.txt"
    leaking.write_text(_bad_email())
    assert scanner.check_path(leaking)

    clean = tmp_path / "clean.txt"
    clean.write_text("nothing to see here")
    assert scanner.check_path(clean) == []


def test_binary_file_is_skipped(tmp_path: Path) -> None:
    data = tmp_path / "data.bin"
    data.write_bytes(bytes(range(256)))  # not valid UTF-8
    assert scanner.check_path(data) == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_main_over_a_temporary_repo(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "ok.txt").write_text("all good")
    subprocess.run(["git", "add", "ok.txt"], cwd=tmp_path, check=True, capture_output=True)
    assert scanner.main(tmp_path) == 0

    (tmp_path / "secret.dll").write_text("payload")
    subprocess.run(["git", "add", "secret.dll"], cwd=tmp_path, check=True, capture_output=True)
    assert scanner.main(tmp_path) == 1
