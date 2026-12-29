"""Tests for tools/fetch_java.py.

There is no network, no git remote, no real JDK and no libbluray source on
the development machine, so the download, the git clone, the HEAD check and
every ``javac`` run are faked; the archives are small invented zips built
with the standard ``zipfile``. What gets verified is the logic UPDATE2.md
Part C pins down: the JRE is unpacked with its single top folder stripped
and ``legal``/``NOTICE`` kept, the DLL's libbluray version must be 1.5.2,
the clone must sit on the pinned commit, ``javac`` must be Java 17, the two
compile runs use the plan's options and quoted forward-slashed ``@`` lists
without ever touching ``java-j2me``, and the two JARs split the classes by
path with a CRLF manifest first.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import io
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

_REPO = Path(__file__).resolve().parents[1]

JRE_TOP = "jdk-17.0.21.1+2-jre"


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_java", _REPO / "tools" / "fetch_java.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


def _jre_zip(entries: dict[str, bytes] | None = None, top: str = JRE_TOP) -> bytes:
    """A small invented Temurin-shaped JRE archive."""
    if entries is None:
        entries = {
            "bin/server/jvm.dll": b"MZ-jvm",
            "release": b'JAVA_VERSION="17.0.21"',
            "legal/java.base/LICENSE": b"license text",
            "NOTICE": b"notice text",
        }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for relative, data in entries.items():
            archive.writestr(f"{top}/{relative}", data)
    return buffer.getvalue()


def _write_javac_home(tmp_path: Path, name: str, executable: str = "javac") -> Path:
    home = tmp_path / name
    (home / "bin").mkdir(parents=True)
    (home / "bin" / executable).write_text("# fake compiler\n")
    return home


# ------------------------------------------------------------------ step 1: JRE


def test_unpack_jre_strips_the_top_folder_and_keeps_everything(tmp_path: Path) -> None:
    archive = tmp_path / "jre.zip"
    archive.write_bytes(_jre_zip())
    dest = tmp_path / "java"
    tool.unpack_jre(archive, dest)
    assert (dest / "bin" / "server" / "jvm.dll").read_bytes() == b"MZ-jvm"
    assert (dest / "release").is_file()
    # The legal folder and the NOTICE stay: nothing is filtered out.
    assert (dest / "legal" / "java.base" / "LICENSE").read_bytes() == b"license text"
    assert (dest / "NOTICE").read_bytes() == b"notice text"
    assert not (dest / JRE_TOP).exists()


def test_unpack_jre_requires_a_single_top_folder(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("one/a.txt", b"a")
        archive.writestr("two/b.txt", b"b")
    archive = tmp_path / "two-tops.zip"
    archive.write_bytes(buffer.getvalue())
    with pytest.raises(RuntimeError, match="top folder"):
        tool.unpack_jre(archive, tmp_path / "java")


def test_unpack_jre_rejects_a_path_that_escapes(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{JRE_TOP}/../../evil.dll", b"x")
    archive = tmp_path / "escape.zip"
    archive.write_bytes(buffer.getvalue())
    with pytest.raises(RuntimeError, match="unsafe"):
        tool.unpack_jre(archive, tmp_path / "java")


def test_unpack_jre_requires_the_jvm(tmp_path: Path) -> None:
    archive = tmp_path / "jre.zip"
    archive.write_bytes(_jre_zip({"release": b"x"}))
    with pytest.raises(RuntimeError, match="jvm.dll"):
        tool.unpack_jre(archive, tmp_path / "java")


def test_unpack_jre_requires_the_release_file(tmp_path: Path) -> None:
    archive = tmp_path / "jre.zip"
    archive.write_bytes(_jre_zip({"bin/server/jvm.dll": b"x"}))
    with pytest.raises(RuntimeError, match="release"):
        tool.unpack_jre(archive, tmp_path / "java")


def test_fetch_runtime_installs_the_jre(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    vendor = tmp_path / "vendor"
    payload = _jre_zip()
    monkeypatch.setattr(tool, "VENDOR_DIR", vendor)
    monkeypatch.setattr(tool, "download", lambda url, dest: dest.write_bytes(payload))
    tool.fetch_runtime("https://example.invalid/jre.zip", hashlib.sha256(payload).hexdigest())
    assert (vendor / "java" / "bin" / "server" / "jvm.dll").read_bytes() == b"MZ-jvm"
    assert (vendor / "java" / "release").is_file()


def test_fetch_runtime_stops_on_a_checksum_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    vendor = tmp_path / "vendor"
    monkeypatch.setattr(tool, "VENDOR_DIR", vendor)
    monkeypatch.setattr(tool, "download", lambda url, dest: dest.write_bytes(b"junk"))
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        tool.fetch_runtime("https://example.invalid/jre.zip", "0" * 64)
    assert not (vendor / "java").exists()  # nothing was unpacked


# ------------------------------------------------- step 2: the version in the DLL


def test_bluray_version_reads_the_jar_name_from_the_dll(tmp_path: Path) -> None:
    dll = tmp_path / "libmpv-2.dll"
    dll.write_bytes(b"prefix\x00libbluray-j2se-1.5.2.jar\x00suffix")
    assert tool.bluray_version(dll) == "1.5.2"


def test_bluray_version_says_which_version_is_needed(tmp_path: Path) -> None:
    dll = tmp_path / "libmpv-2.dll"
    dll.write_bytes(b"libbluray-j2se-1.4.0.jar")
    with pytest.raises(RuntimeError, match="1.5.2"):
        tool.bluray_version(dll)


def test_bluray_version_stops_when_the_dll_names_no_jar(tmp_path: Path) -> None:
    dll = tmp_path / "libmpv-2.dll"
    dll.write_bytes(b"no jar name in here")
    with pytest.raises(RuntimeError, match="libbluray"):
        tool.bluray_version(dll)


def test_bluray_version_stops_when_the_dll_is_missing(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="fetch_libmpv"):
        tool.bluray_version(tmp_path / "libmpv-2.dll")


# ------------------------------------------------------------- step 2: the clone


def test_clone_libbluray_runs_the_pinned_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> object:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    dest = tmp_path / "libbluray"
    tool.clone_libbluray(dest)
    assert seen == [
        [
            "git",
            "clone",
            "--depth",
            "1",
            "--branch",
            "1.5.2",
            "https://code.videolan.org/videolan/libbluray.git",
            str(dest),
        ]
    ]


def test_check_libbluray_head_accepts_the_pinned_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, stdout=tool.LIBBLURAY_HEAD + "\n"
        ),
    )
    tool.check_libbluray_head(tmp_path)  # must not raise


def test_check_libbluray_head_stops_on_any_other_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, stdout="f" * 40 + "\n"),
    )
    with pytest.raises(RuntimeError, match=tool.LIBBLURAY_HEAD):
        tool.check_libbluray_head(tmp_path)


# ------------------------------------------------------------ step 2: finding javac


def test_find_javac_prefers_java_home_17_x64(tmp_path: Path) -> None:
    home17 = _write_javac_home(tmp_path, "jdk17")
    home_other = _write_javac_home(tmp_path, "jdk21", "javac.exe")
    found = tool.find_javac({"JAVA_HOME_17_X64": str(home17), "JAVA_HOME": str(home_other)})
    assert found == home17 / "bin" / "javac"


def test_find_javac_accepts_javac_exe_in_a_home(tmp_path: Path) -> None:
    home = _write_javac_home(tmp_path, "jdk", "javac.exe")
    assert tool.find_javac({"JAVA_HOME": str(home)}) == home / "bin" / "javac.exe"


def test_find_javac_falls_back_to_java_home(tmp_path: Path) -> None:
    home = _write_javac_home(tmp_path, "jdk")
    assert tool.find_javac({"JAVA_HOME": str(home)}) == home / "bin" / "javac"


def test_find_javac_falls_back_to_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    on_path = tmp_path / "bin" / "javac"
    on_path.parent.mkdir()
    on_path.write_text("# fake\n")
    monkeypatch.setattr(
        tool.shutil, "which", lambda name: str(on_path) if name == "javac" else None
    )
    assert tool.find_javac({}) == on_path


def test_find_javac_without_a_compiler_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tool.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="javac"):
        tool.find_javac({"JAVA_HOME_17_X64": str(tmp_path / "empty")})


@pytest.mark.parametrize("output", ["javac 17.0.2\n", "javac 17\n"])
def test_check_javac_accepts_17(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output: str
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, stdout=output),
    )
    tool.check_javac(tmp_path / "javac")  # must not raise


def test_check_javac_reads_the_version_from_stderr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, stdout="", stderr="javac 17.0.2\n"
        ),
    )
    tool.check_javac(tmp_path / "javac")


@pytest.mark.parametrize(
    "output",
    ["javac 11.0.2\n", "javac 21.0.1\n", "javac 1.8.0_402\n", "boom\n"],
)
def test_check_javac_stops_on_any_other_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output: str
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, stdout=output),
    )
    with pytest.raises(RuntimeError):
        tool.check_javac(tmp_path / "javac")


# --------------------------------------------------------- step 2: the compile runs


def test_write_response_list_quotes_every_path(tmp_path: Path) -> None:
    first = tmp_path / "a" / "A.java"
    second = tmp_path / "b" / "B.java"
    for path in (first, second):
        path.parent.mkdir()
        path.write_text("")
    list_path = tmp_path / "list.txt"
    tool.write_response_list([first, second], list_path)
    assert list_path.read_text(encoding="utf-8").splitlines() == [
        f'"{first.as_posix()}"',
        f'"{second.as_posix()}"',
    ]


def test_compile_sources_builds_the_command_and_the_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    javac = tmp_path / "javac"
    source = tmp_path / "src" / "A.java"
    source.parent.mkdir()
    source.write_text("")
    classes = tmp_path / "classes"
    list_path = tmp_path / "list.txt"
    seen: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> object:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    tool.compile_sources(javac, [source], classes, None, list_path)
    assert seen[0] == [
        str(javac),
        "-nowarn",
        "-encoding",
        "UTF-8",
        "-g",
        "-XDignore.symbol.file",
        "-source",
        "7",
        "-target",
        "7",
        "-d",
        str(classes),
        f"@{list_path}",
    ]
    assert list_path.read_text(encoding="utf-8") == f'"{source.as_posix()}"\n'

    tool.compile_sources(javac, [source], classes, classes, list_path)
    assert seen[1][seen[1].index("-cp") + 1] == str(classes)


def test_compile_sources_stops_on_a_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "A.java"
    source.write_text("")

    def fake_run(command: list[str], **kwargs: object) -> object:
        return subprocess.CompletedProcess(
            command, 1, stdout="", stderr="error: cannot find symbol"
        )

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="javac failed"):
        tool.compile_sources(
            tmp_path / "javac", [source], tmp_path / "classes", None, tmp_path / "l.txt"
        )


def test_compile_sources_treats_warnings_as_normal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "A.java"
    source.write_text("")

    def fake_run(command: list[str], **kwargs: object) -> object:
        return subprocess.CompletedProcess(
            command, 0, stdout="", stderr="warning: [options] bootstrap class path not set"
        )

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    tool.compile_sources(
        tmp_path / "javac", [source], tmp_path / "classes", None, tmp_path / "l.txt"
    )


def test_compile_sources_stops_without_sources(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError, match="no .java files"):
        tool.compile_sources(tmp_path / "javac", [], tmp_path / "classes", None, tmp_path / "l.txt")


def test_java_sources_finds_every_file_sorted(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    for relative in ("b/B.java", "a/A.java", "c/C.txt", "d/e/E.java"):
        path = root / relative
        path.parent.mkdir(parents=True)
        path.write_text("")
    assert tool.java_sources(root) == sorted(
        [root / "a" / "A.java", root / "b" / "B.java", root / "d" / "e" / "E.java"]
    )


# ------------------------------------------------------------- step 2: packing JARs


def _fake_classes(tmp_path: Path) -> Path:
    classes = tmp_path / "classes"
    layout = {
        "org/objectweb/asm/ClassWriter.class": b"1",
        "java/lang/String.class": b"2",
        "java/awt/Component.class": b"3",
        "java/awt/event/FocusListener.class": b"4",
        "java/awt/event/FocusEvent.class": b"5",
        "java/awt/event/FocusEvent$Handler.class": b"6",
        "sun/awt/CausedFocusEvent.class": b"7",
        "sun/misc/Foo.class": b"8",
    }
    for relative, data in layout.items():
        path = classes / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return classes


def test_split_classes_splits_by_path_and_drops_the_excluded(tmp_path: Path) -> None:
    classes = _fake_classes(tmp_path)
    main, awt = tool.split_classes(classes)
    main_rel = {path.relative_to(classes).as_posix() for path in main}
    awt_rel = {path.relative_to(classes).as_posix() for path in awt}
    assert main_rel == {"org/objectweb/asm/ClassWriter.class", "java/lang/String.class"}
    assert awt_rel == {
        "java/awt/Component.class",
        "java/awt/event/FocusListener.class",
        "sun/misc/Foo.class",
    }


def test_pack_jars_writes_both_jars_with_the_manifest_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    classes = _fake_classes(tmp_path)
    bdj = tmp_path / "bdj"
    tool.pack_jars(classes, bdj, "1.5.2")
    main_jar = bdj / "libbluray-j2se-1.5.2.jar"
    awt_jar = bdj / "libbluray-awt-j2se-1.5.2.jar"
    assert main_jar.is_file() and awt_jar.is_file()
    with zipfile.ZipFile(main_jar) as archive:
        assert archive.namelist()[0] == "META-INF/MANIFEST.MF"
        assert archive.read("META-INF/MANIFEST.MF") == b"Manifest-Version: 1.0\r\n\r\n"
        names = set(archive.namelist())
        assert "org/objectweb/asm/ClassWriter.class" in names
        assert "java/lang/String.class" in names
        assert "java/awt/Component.class" not in names
    with zipfile.ZipFile(awt_jar) as archive:
        assert archive.namelist()[0] == "META-INF/MANIFEST.MF"
        names = set(archive.namelist())
        assert "java/awt/Component.class" in names
        assert "java/awt/event/FocusListener.class" in names
        assert "sun/misc/Foo.class" in names
        assert "java/awt/event/FocusEvent.class" not in names
        assert "org/objectweb/asm/ClassWriter.class" not in names


def test_pack_jars_stops_when_the_main_jar_would_be_empty(tmp_path: Path) -> None:
    classes = tmp_path / "classes"
    path = classes / "sun" / "awt" / "CausedFocusEvent.class"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"1")
    with pytest.raises(RuntimeError, match="no classes"):
        tool.pack_jars(classes, tmp_path / "bdj", "1.5.2")


def test_pack_jars_stops_when_the_awt_jar_would_be_empty(tmp_path: Path) -> None:
    classes = tmp_path / "classes"
    path = classes / "org" / "objectweb" / "asm" / "ClassWriter.class"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"1")
    with pytest.raises(RuntimeError, match="no classes"):
        tool.pack_jars(classes, tmp_path / "bdj", "1.5.2")


# ------------------------------------------------------------- step 2: end to end


def test_fetch_jars_builds_both_jars_from_the_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "libmpv-2.dll").write_bytes(b"\x00libbluray-j2se-1.5.2.jar\x00")
    monkeypatch.setattr(tool, "VENDOR_DIR", vendor)

    jdk_home = tmp_path / "jdk17"
    (jdk_home / "bin").mkdir(parents=True)
    javac = jdk_home / "bin" / "javac"
    javac.write_text("# fake compiler\n")
    monkeypatch.setenv("JAVA_HOME_17_X64", str(jdk_home))
    monkeypatch.delenv("JAVA_HOME", raising=False)

    # An invented libbluray tree: the three compiled folders plus a
    # java-j2me folder that must never be compiled.
    java_files = {
        "contrib/asm/src/org/objectweb/asm/ClassWriter.java": b"fake",
        "src/libbluray/bdj/java/java/lang/String.java": b"fake",
        "src/libbluray/bdj/java/java/awt/Component.java": b"fake",
        "src/libbluray/bdj/java/java/awt/event/FocusEvent.java": b"fake",
        "src/libbluray/bdj/java/sun/awt/CausedFocusEvent.java": b"fake",
        "src/libbluray/bdj/java/sun/misc/Foo.java": b"fake",
        "src/libbluray/bdj/java-j2se/bdj/Main.java": b"fake",
        "src/libbluray/bdj/java-build-support/Support.java": b"fake",
        "src/libbluray/bdj/java-j2me/Me.java": b"fake",
    }
    markers = (
        "contrib/asm/src/",
        "src/libbluray/bdj/java/",
        "src/libbluray/bdj/java-j2se/",
        "src/libbluray/bdj/java-build-support/",
    )
    lists_seen: list[str] = []

    def fake_run(command: list[str], **kwargs: object) -> object:
        command = [str(part) for part in command]
        if command[:2] == ["git", "clone"]:
            repo = Path(command[-1])
            for relative, data in java_files.items():
                target = repo / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            return subprocess.CompletedProcess(command, 0)
        if command[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(command, 0, stdout=tool.LIBBLURAY_HEAD + "\n")
        if command[0] == str(javac) and "-version" in command:
            return subprocess.CompletedProcess(command, 0, stdout="javac 17.0.2\n")
        if command[0] == str(javac):
            # A compile run: mirror every listed source as a .class file.
            assert command[-1].startswith("@"), command
            list_path = Path(command[-1][1:])
            content = list_path.read_text(encoding="utf-8")
            lists_seen.append(content)
            assert "\\" not in content, "the list must use forward slashes"
            dest = Path(command[command.index("-d") + 1])
            for line in content.splitlines():
                source_text = line.strip('"')
                for marker in markers:
                    index = source_text.find(marker)
                    if index >= 0:
                        relative = source_text[index + len(marker) :].removesuffix(".java")
                        (dest / (relative + ".class")).parent.mkdir(parents=True, exist_ok=True)
                        (dest / (relative + ".class")).write_bytes(b"fake")
                        break
            return subprocess.CompletedProcess(command, 0)
        raise AssertionError(f"unexpected command: {command}")

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    tool.fetch_jars()

    main_jar = vendor / "bdj" / "libbluray-j2se-1.5.2.jar"
    awt_jar = vendor / "bdj" / "libbluray-awt-j2se-1.5.2.jar"
    assert main_jar.is_file() and awt_jar.is_file()
    with zipfile.ZipFile(main_jar) as archive:
        names = set(archive.namelist())
        assert archive.namelist()[0] == "META-INF/MANIFEST.MF"
        assert archive.read("META-INF/MANIFEST.MF") == b"Manifest-Version: 1.0\r\n\r\n"
        assert {
            "org/objectweb/asm/ClassWriter.class",
            "java/lang/String.class",
            "bdj/Main.class",
            "Support.class",
        } <= names
        assert "java/awt/Component.class" not in names
        assert "Me.class" not in names
    with zipfile.ZipFile(awt_jar) as archive:
        names = set(archive.namelist())
        assert archive.namelist()[0] == "META-INF/MANIFEST.MF"
        assert {"java/awt/Component.class", "sun/misc/Foo.class"} <= names
        assert "java/awt/event/FocusEvent.class" not in names
        assert "sun/awt/CausedFocusEvent.class" not in names
        assert "org/objectweb/asm/ClassWriter.class" not in names
    # The two compile runs never saw java-j2me.
    assert len(lists_seen) == 2
    assert all("java-j2me" not in content for content in lists_seen)


# ---------------------------------------------------------------------- the flow


def test_fetch_java_runs_both_steps_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(tool, "fetch_runtime", lambda: calls.append("runtime"))
    monkeypatch.setattr(tool, "fetch_jars", lambda: calls.append("jars"))
    assert tool.fetch_java() == 0
    assert calls == ["runtime", "jars"]


def test_main_reports_failures_with_exit_code_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom() -> int:
        raise RuntimeError("javac was not found")

    monkeypatch.setattr(tool, "fetch_java", boom)
    assert tool.main([]) == 1
    assert "javac was not found" in capsys.readouterr().err


# --------------------------------------------------------------------------- pins


def test_the_pins_match_update2_part_c() -> None:
    assert tool.JRE_URL.endswith("/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip")
    assert "jdk-17.0.21.1%2B2" in tool.JRE_URL
    assert len(tool.JRE_SHA256) == 64
    assert all(char in "0123456789abcdef" for char in tool.JRE_SHA256)
    assert tool.LIBBLURAY_TAG == "1.5.2"
    assert tool.LIBBLURAY_HEAD == "9a9f9c7c10c911dcf5bb95548947b5047c72159d"
    assert len(tool.LIBBLURAY_HEAD) == 40
    assert tool.EXPECTED_MAIN_CLASSES == 759
    assert tool.EXPECTED_AWT_CLASSES == 33


def test_the_vendor_folder_is_where_the_runtime_looks() -> None:
    assert tool.VENDOR_DIR == _REPO / "vendor"


def test_the_fetch_script_is_standard_library_only() -> None:
    # UPDATE2.md Part C: "standard library only, same style as
    # tools/fetch_libmpv.py".
    tree = ast.parse((_REPO / "tools" / "fetch_java.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in sys.stdlib_module_names, name
