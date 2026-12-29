"""Fetch and build the Java files the BD-J disc menus need (UPDATE2.md Part C).

Standard library only, same style as ``fetch_libmpv.py``. Two steps:

1. Download the pinned Eclipse Temurin 17 JRE, check its SHA-256 and unpack
   it with ``zipfile`` into ``vendor/java``. The runtime has no compiler —
   ``javac`` comes from the build machine's own Java 17.
2. Build the two libbluray JAR files (``libbluray-j2se-<version>.jar`` and
   ``libbluray-awt-j2se-<version>.jar``) from the unchanged source of
   libbluray tag 1.5.2, with ``javac`` only — no Ant, no meson — and pack
   them into ``vendor/bdj``. The version must equal the libbluray inside
   the pinned ``libmpv-2.dll``.

Java 17 is required and the script refuses any other ``javac`` major
version: the pinned DLL does not support Java 18 or newer, menus would fail
there. Never commit the JAR files; ``.gitignore`` and
``tools/check_public.py`` block them.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "vendor"  # where runtime.prepare looks when not frozen

DLL_NAME = "libmpv-2.dll"
CHUNK = 1 << 20  # one MiB

# Step 1: the pinned Java runtime (UPDATE2.md Part C).
JRE_URL = (
    "https://github.com/adoptium/temurin17-binaries/releases/download/"
    "jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip"
)
JRE_SHA256 = "739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795"
JVM_RELPATH = Path("bin") / "server" / "jvm.dll"
RELEASE_RELPATH = Path("release")

# Step 2: the libbluray source and the Java the build needs.
LIBBLURAY_TAG = "1.5.2"
LIBBLURAY_REPO = "https://code.videolan.org/videolan/libbluray.git"
LIBBLURAY_HEAD = "9a9f9c7c10c911dcf5bb95548947b5047c72159d"
REQUIRED_JAVAC_MAJOR = "17"
ASM_SOURCE_FOLDER = Path("contrib") / "asm" / "src"
BDJ_SOURCE_ROOT = Path("src") / "libbluray" / "bdj"
BDJ_SOURCE_FOLDERS = ("java", "java-j2se", "java-build-support")  # never java-j2me
COMPILE_OPTIONS = (
    "-nowarn",
    "-encoding",
    "UTF-8",
    "-g",
    "-XDignore.symbol.file",
    "-source",
    "7",
    "-target",
    "7",
)

# Packing the two JARs: paths are relative to the classes folder.
AWT_PREFIXES = ("java/awt/", "sun/")
EXCLUDED_PREFIXES = ("java/awt/event/FocusEvent", "sun/awt/CausedFocusEvent")
EXPECTED_MAIN_CLASSES = 759
EXPECTED_AWT_CLASSES = 33
MANIFEST = b"Manifest-Version: 1.0\r\n\r\n"

_BDJ_JAR_RE = re.compile(rb"libbluray-j2se-([0-9.]+)\.jar")
_JAVAC_VERSION_RE = re.compile(r"javac\s+(\d+)")
_JAVAC_HOME_VARS = ("JAVA_HOME_17_X64", "JAVA_HOME")
_JAVAC_NAMES = ("javac.exe", "javac")


# ------------------------------------------------------------------ downloading


def download(url: str, dest: Path) -> None:
    """Download *url* to *dest*, streaming in chunks."""
    request = urllib.request.Request(url, headers={"User-Agent": "WindowsBluRay-fetch-java"})
    with urllib.request.urlopen(request, timeout=60) as response, open(dest, "wb") as output:
        shutil.copyfileobj(response, output, CHUNK)


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file's bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, expected_sha256: str) -> bool:
    """True when the file matches *expected_sha256* (case-insensitive)."""
    return sha256_of(path) == expected_sha256.strip().lower()


def _new_temp_archive() -> Path:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip", prefix="temurin-") as handle:
        return Path(handle.name)


# ------------------------------------------------------------- step 1: the JRE


def unpack_jre(archive: Path, dest: Path) -> None:
    """Unpack the JRE archive into *dest*, stripping its single top folder.

    Everything goes in, ``legal`` and ``NOTICE`` included. The result must
    hold ``bin/server/jvm.dll`` and ``release``, which is what makes the
    runtime usable.
    """
    with zipfile.ZipFile(archive) as zf:
        names = [name for name in zf.namelist() if not name.endswith("/")]
        if not names:
            raise RuntimeError("the JRE archive is empty")
        tops = {name.split("/", 1)[0] for name in names}
        if len(tops) != 1:
            raise RuntimeError(f"the JRE archive has more than one top folder: {sorted(tops)}")
        prefix = tops.pop() + "/"
        for name in names:
            if not name.startswith(prefix):
                continue
            relative = name[len(prefix) :]
            if not relative or relative.startswith("/") or ".." in Path(relative).parts:
                raise RuntimeError(f"unsafe path in the JRE archive: {name}")
            target = dest / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as source, open(target, "wb") as output:
                shutil.copyfileobj(source, output, CHUNK)
    missing = [str(part) for part in (JVM_RELPATH, RELEASE_RELPATH) if not (dest / part).is_file()]
    if missing:
        raise RuntimeError(
            "the JRE archive did not produce " + " and ".join(missing) + f" under {dest}"
        )


def fetch_runtime(url: str = JRE_URL, expected_sha256: str = JRE_SHA256) -> None:
    """Step 1: download, verify and unpack the pinned JRE into ``vendor/java``."""
    temp = _new_temp_archive()
    try:
        print("downloading the Temurin 17 JRE")
        download(url, temp)
        if not verify(temp, expected_sha256):
            raise RuntimeError(
                f"checksum mismatch: expected {expected_sha256}, got {sha256_of(temp)}"
            )
        print("unpacking the JRE")
        unpack_jre(temp, VENDOR_DIR / "java")
    finally:
        temp.unlink(missing_ok=True)
    print(f"installed the Java runtime into {VENDOR_DIR / 'java'}")


# ------------------------------------------------- step 2: the version in the DLL


def bluray_version(dll: Path) -> str:
    """The libbluray jar version named inside *dll*, which must be 1.5.2."""
    if not dll.is_file():
        raise RuntimeError(f"{dll} is missing; run tools/fetch_libmpv.py first")
    match = _BDJ_JAR_RE.search(dll.read_bytes())
    if match is None:
        raise RuntimeError(f"{dll} does not name a libbluray-j2se jar")
    version = match.group(1).decode("ascii")
    if version != LIBBLURAY_TAG:
        raise RuntimeError(
            f"the pinned libmpv names libbluray-j2se-{version}.jar, but the "
            f"Java files must match {LIBBLURAY_TAG}; update the pin or the DLL"
        )
    return version


# ---------------------------------------------------------- step 2: the source


def clone_libbluray(dest: Path) -> None:
    """Shallow-clone the libbluray 1.5.2 tag into *dest*."""
    command = [
        "git",
        "clone",
        "--depth",
        "1",
        "--branch",
        LIBBLURAY_TAG,
        LIBBLURAY_REPO,
        str(dest),
    ]
    subprocess.run(command, check=True, capture_output=True)


def check_libbluray_head(repo: Path) -> None:
    """Stop unless the clone sits on the pinned commit."""
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    )
    head = proc.stdout.strip()
    if head != LIBBLURAY_HEAD:
        raise RuntimeError(f"libbluray {LIBBLURAY_TAG} is {head}, expected {LIBBLURAY_HEAD}")


# ------------------------------------------------------------ step 2: the compiler


def _javac_in(home: str) -> Path | None:
    for name in _JAVAC_NAMES:
        candidate = Path(home) / "bin" / name
        if candidate.is_file():
            return candidate
    return None


def find_javac(environ: Mapping[str, str] | None = None) -> Path:
    """The Java 17 compiler: ``JAVA_HOME_17_X64``, then ``JAVA_HOME``, then PATH.

    The JRE from step 1 has no compiler, so a real JDK must be installed;
    GitHub's Windows runners carry one and set ``JAVA_HOME_17_X64``.
    """
    env = os.environ if environ is None else environ
    for var in _JAVAC_HOME_VARS:
        home = env.get(var, "").strip()
        if home:
            found = _javac_in(home)
            if found is not None:
                return found
    for name in _JAVAC_NAMES:
        on_path = shutil.which(name)
        if on_path is not None:
            return Path(on_path)
    raise RuntimeError(
        "javac was not found: JAVA_HOME_17_X64, JAVA_HOME and PATH carry no "
        "compiler; install the Temurin 17 JDK (the JRE this script downloads "
        "has no compiler)"
    )


def check_javac(javac: Path) -> None:
    """``javac -version`` must say 17; the pinned DLL does not support 18+."""
    proc = subprocess.run([str(javac), "-version"], capture_output=True, text=True)
    output = f"{proc.stdout} {proc.stderr}".strip()
    match = _JAVAC_VERSION_RE.search(output)
    if proc.returncode != 0 or match is None:
        raise RuntimeError(f"javac -version failed: {output or 'no output'}")
    if match.group(1) != REQUIRED_JAVAC_MAJOR:
        raise RuntimeError(
            f"Java {REQUIRED_JAVAC_MAJOR} is required, but javac says {output!r}; "
            "the pinned libmpv does not support Java 18 or newer"
        )


# -------------------------------------------------------- step 2: the two runs


def java_sources(root: Path) -> list[Path]:
    """Every ``.java`` file under *root*, sorted."""
    return sorted(root.rglob("*.java"))


def write_response_list(sources: list[Path], list_path: Path) -> None:
    """One path per line, double-quoted, with forward slashes.

    The command line would be too long for Windows, and a backslash is an
    escape character there.
    """
    lines = [f'"{source.as_posix()}"' for source in sources]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def compile_sources(
    javac: Path, sources: list[Path], classes: Path, classpath: Path | None, list_path: Path
) -> None:
    """One ``javac`` run into *classes*; warnings are normal, the exit code is not."""
    if not sources:
        raise RuntimeError(f"no .java files found for {list_path}")
    write_response_list(sources, list_path)
    classes.mkdir(parents=True, exist_ok=True)
    command = [str(javac), *COMPILE_OPTIONS]
    if classpath is not None:
        command += ["-cp", str(classpath)]
    command += ["-d", str(classes), f"@{list_path}"]
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-10:])
        raise RuntimeError(f"javac failed:\n{tail}")


# --------------------------------------------------------- step 2: packing JARs


def split_classes(classes: Path) -> tuple[list[Path], list[Path]]:
    """Every file under *classes* as ``(main JAR, awt JAR)`` paths.

    Files under ``java/awt/`` and ``sun/`` go into the awt JAR, except the
    ``FocusEvent`` and ``CausedFocusEvent`` paths, which stay out of both.
    """
    main: list[Path] = []
    awt: list[Path] = []
    for path in sorted(classes.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(classes).as_posix()
        if relative.startswith(EXCLUDED_PREFIXES):
            continue
        (awt if relative.startswith(AWT_PREFIXES) else main).append(path)
    return main, awt


def write_jar(jar: Path, files: list[Path], root: Path) -> None:
    """A JAR whose first entry is the manifest, with CRLF line ends."""
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("META-INF/MANIFEST.MF", MANIFEST)
        for path in files:
            archive.write(path, path.relative_to(root).as_posix())


def pack_jars(classes: Path, bdj_dir: Path, version: str) -> tuple[int, int]:
    """Pack the main and the awt JAR into *bdj_dir*; returns the class counts."""
    main_files, awt_files = split_classes(classes)
    main = [path for path in main_files if path.suffix == ".class"]
    awt = [path for path in awt_files if path.suffix == ".class"]
    if not main:
        raise RuntimeError("the main JAR would hold no classes")
    if not awt:
        raise RuntimeError("the awt JAR would hold no classes")
    bdj_dir.mkdir(parents=True, exist_ok=True)
    write_jar(bdj_dir / f"libbluray-j2se-{version}.jar", main_files, classes)
    write_jar(bdj_dir / f"libbluray-awt-j2se-{version}.jar", awt_files, classes)
    if len(main) != EXPECTED_MAIN_CLASSES:
        print(f"warning: the main JAR holds {len(main)} classes, expected {EXPECTED_MAIN_CLASSES}")
    if len(awt) != EXPECTED_AWT_CLASSES:
        print(f"warning: the awt JAR holds {len(awt)} classes, expected {EXPECTED_AWT_CLASSES}")
    return len(main), len(awt)


def fetch_jars() -> None:
    """Step 2: build the two libbluray JAR files into ``vendor/bdj``."""
    version = bluray_version(VENDOR_DIR / DLL_NAME)
    with tempfile.TemporaryDirectory(prefix="windowsbluray-bdj-") as work_dir:
        work = Path(work_dir)
        repo = work / "libbluray"
        print(f"cloning libbluray {LIBBLURAY_TAG}")
        clone_libbluray(repo)
        check_libbluray_head(repo)
        javac = find_javac()
        check_javac(javac)
        print(f"compiling with {javac}")
        classes = work / "classes"
        compile_sources(
            javac,
            java_sources(repo / ASM_SOURCE_FOLDER),
            classes,
            None,
            work / "asm-list.txt",
        )
        sources: list[Path] = []
        for folder in BDJ_SOURCE_FOLDERS:
            sources += java_sources(repo / BDJ_SOURCE_ROOT / folder)
        compile_sources(javac, sources, classes, classes, work / "bdj-list.txt")
        counts = pack_jars(classes, VENDOR_DIR / "bdj", version)
    print(
        f"installed the Java files into {VENDOR_DIR / 'bdj'} ({counts[0]} and {counts[1]} classes)"
    )


# ------------------------------------------------------------------------- main


def fetch_java() -> int:
    """Both steps; returns 0 when every Java file is in place."""
    fetch_runtime()
    fetch_jars()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_java",
        description="Fetch the Java runtime and build the BD-J JAR files into vendor/.",
    )
    parser.parse_args(argv)
    try:
        return fetch_java()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"fetch_java: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
