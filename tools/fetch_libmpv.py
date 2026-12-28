"""Download and verify the pinned libmpv build (PLAN.md sections 2 and 11).

Standard library only. The pinned archive uses BCJ2 compression, which
``py7zr`` cannot extract, so extraction shells out to the ``7z`` program.
``--latest`` asks the GitHub releases API for the newest
``mpv-dev-x86_64-<date>-...`` build and prints its URL and SHA-256 so the pin
below can be updated when the old release disappears: that project keeps only
its 30 newest releases.

A checksum mismatch stops the script before anything is extracted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "vendor"  # where runtime.prepare looks when not frozen

# The pinned build (PLAN.md section 2). Refresh with ``--latest``.
PINNED_URL = (
    "https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/"
    "20261210/mpv-dev-x86_64-20261210-git-afd386480c.7z"
)
PINNED_SHA256 = "9f7cb0c52e4e1297aa5ab2e33fe59273b81646a8d93b9361042d8d4c875d3af5"

RELEASES_API = "https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases"
USER_AGENT = "WindowsBluRay-fetch-libmpv"
DLL_NAME = "libmpv-2.dll"
CHUNK = 1 << 20  # one MiB

_ASSET_RE = re.compile(r"^mpv-dev-x86_64-\d{8}-git-[0-9a-f]{7,40}\.7z$")
_EXCLUDED_MARKERS = ("v3", "aarch64", "i686")
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")
_DIGEST_PREFIX = "sha256:"


# ------------------------------------------------------------ asset selection


def is_candidate(name: str) -> bool:
    """True when an asset name is the x86_64 Windows build this project wants."""
    if not _ASSET_RE.match(name):
        return False
    return not any(marker in name for marker in _EXCLUDED_MARKERS)


def select_latest(releases: list[dict]) -> dict:
    """The newest candidate asset across *releases*, in the API's own order.

    The releases API returns the newest release first. Raises ``ValueError``
    when no release carries a usable asset.
    """
    for release in releases:
        for asset in release.get("assets", []):
            if is_candidate(str(asset.get("name", ""))):
                return asset
    raise ValueError("no mpv-dev-x86_64 release asset found")


def check_digest(digest: str) -> str:
    """Validate the API's ``sha256:<hex>`` digest and return the hex part."""
    if not digest.startswith(_DIGEST_PREFIX):
        raise ValueError(f"unexpected digest: {digest!r}")
    hex_part = digest[len(_DIGEST_PREFIX) :]
    if not _SHA256_HEX_RE.fullmatch(hex_part):
        raise ValueError(f"unexpected digest: {digest!r}")
    return hex_part.lower()


# ------------------------------------------------------------------ downloading


def _headers() -> dict[str, str]:
    """GitHub rejects requests without a User-Agent."""
    return {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}


def download(url: str, dest: Path) -> None:
    """Download *url* to *dest*, streaming in chunks."""
    request = urllib.request.Request(url, headers=_headers())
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


# -------------------------------------------------------------------- extracting


def seven_z_command(program: str, archive: Path, dest: Path) -> list[str]:
    """The 7z invocation that extracts only the DLL into *dest*."""
    return [program, "x", "-y", f"-o{dest}", str(archive), DLL_NAME]


def extract_dll(archive: Path, dest: Path) -> Path:
    """Run 7z on *archive* and return the path of the extracted DLL.

    Raises ``RuntimeError`` when the 7z program is missing or the archive did
    not produce the DLL, and lets a failing 7z raise
    ``subprocess.CalledProcessError``.
    """
    program = shutil.which("7z")
    if program is None:
        raise RuntimeError("the 7z program was not found; install 7-Zip and put it on PATH")
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(seven_z_command(program, archive, dest), check=True, capture_output=True)
    target = dest / DLL_NAME
    if not target.is_file():
        raise RuntimeError(f"7z did not produce {DLL_NAME}")
    return target


# ------------------------------------------------------------------------ modes


def _new_temp_archive() -> Path:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".7z", prefix="libmpv-") as handle:
        return Path(handle.name)


def fetch_pinned(url: str = PINNED_URL, expected_sha256: str = PINNED_SHA256) -> int:
    """Download, verify and extract the pinned archive. Returns an exit code."""
    temp = _new_temp_archive()
    try:
        print(f"downloading {url}")
        download(url, temp)
        if not verify(temp, expected_sha256):
            print(
                f"checksum mismatch: expected {expected_sha256}, got {sha256_of(temp)}",
                file=sys.stderr,
            )
            return 1
        target = extract_dll(temp, VENDOR_DIR)
        print(f"installed {target}")
        return 0
    finally:
        temp.unlink(missing_ok=True)


def fetch_latest() -> int:
    """Print the newest release's URL and SHA-256 so the pin can be updated."""
    request = urllib.request.Request(RELEASES_API, headers=_headers())
    with urllib.request.urlopen(request, timeout=60) as response:
        releases = json.load(response)
    asset = select_latest(releases if isinstance(releases, list) else [])
    url = str(asset.get("browser_download_url", ""))
    if not url:
        raise ValueError("the release asset carries no download URL")
    print(url)
    print(check_digest(str(asset.get("digest", ""))))
    return 0


# ------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_libmpv",
        description="Download and verify the pinned libmpv build into vendor/.",
    )
    parser.add_argument(
        "--latest",
        action="store_true",
        help="print the newest release's URL and SHA-256 instead of fetching the pin",
    )
    args = parser.parse_args(argv)
    try:
        return fetch_latest() if args.latest else fetch_pinned()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"fetch_libmpv: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
