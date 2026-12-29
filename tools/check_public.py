#!/usr/bin/env python3
"""Block private data and banned files from the public repository.

Scans every file git knows about (tracked, untracked and not ignored).
Fails on banned file names and on private content patterns. The content
patterns and any test data are assembled from joined pieces so that this
file does not flag itself.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ names

_D = "."
_BANNED_SUFFIXES = tuple(_D + part for part in ("dll", "exe", "iso", "m2ts", "pdf", "jar"))
_BANNED_PREFIXES = (".env",)
_BANNED_STEMS = ("keydb",)


def check_name(path: Path) -> str | None:
    """Return a problem description when the file name is banned."""
    low = path.name.lower()
    if low.endswith(_BANNED_SUFFIXES) or low.startswith(_BANNED_PREFIXES + _BANNED_STEMS):
        return f"banned file name: {path}"
    return None


# ---------------------------------------------------------------- content
# Every pattern below is built from pieces, so the source of this file
# contains no literal that its own patterns could match.

_AT = chr(0x40)  # at sign, as a code point

_EMAIL_RE = re.compile(rf"[A-Za-z0-9._%+-]+{_AT}[A-Za-z0-9.-]+\.[A-Za-z]{{2,}}")
_EMAIL_ALLOWED_DOMAINS = ("example.com", "users.noreply.github.com")

_PT = r"\."
_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
_PRIVATE_IP_RE = re.compile(
    rf"\b(?:10{_PT}{_OCTET}{_PT}{_OCTET}{_PT}{_OCTET}"
    rf"|192{_PT}168{_PT}{_OCTET}{_PT}{_OCTET}"
    rf"|172{_PT}(?:1[6-9]|2[0-9]|3[01]){_PT}{_OCTET}{_PT}{_OCTET})\b"
)

_HOME_ALLOWED_USERS = frozenset(
    {
        "runner",
        "public",
        "default",
        "default user",
        "all users",
        "defaultuser0",
        "defaultuser000",
        "wdagutilityaccount",
    }
)
_HOME_LINUX_RE = re.compile(r"/home/([A-Za-z0-9._-]+)(?![A-Za-z0-9._-])", re.MULTILINE)
_HOME_MAC_RE = re.compile(r"/Users/([A-Za-z0-9._-]+)(?![A-Za-z0-9._-])", re.MULTILINE)
_HOME_WIN_RE = re.compile(
    r"[A-Za-z]:[\\/]+Users[\\/]+([A-Za-z0-9._ -]+?)(?=[\\/]|$)", re.IGNORECASE | re.MULTILINE
)

_DASH5 = "-" * 5
_PRIVATE_KEY_RE = re.compile(_DASH5 + r"BEGIN[A-Z0-9 ]{0,24}PRIVATE KEY" + _DASH5)

_TOKEN_PREFIXES = tuple(
    "".join(piece)
    for piece in (
        ("gh", "p_"),
        ("gh", "o_"),
        ("gh", "u_"),
        ("gh", "s_"),
        ("gh", "r_"),
        ("github", "_pat_"),
        ("gl", "pat-"),
        ("xox", "b"),
        ("xox", "a"),
        ("xox", "p"),
        ("xox", "r"),
        ("xox", "s"),
        ("AK", "IA"),
        ("AI", "za"),
        ("sk-", "ant-"),
        ("sk-", "proj-"),
    )
)
_TOKEN_RE = re.compile(
    "|".join(re.escape(prefix) + r"[A-Za-z0-9_\-]{16,}" for prefix in _TOKEN_PREFIXES)
)


def check_text(text: str, origin: str = "") -> list[str]:
    """Return a list of problem descriptions found in *text*."""
    problems: list[str] = []

    def add(spans: Iterable[int], label: str) -> None:
        where = f" in {origin}" if origin else ""
        for pos in spans:
            problems.append(f"{label} at line {text.count(chr(10), 0, pos) + 1}{where}")

    emails = [
        m.start()
        for m in _EMAIL_RE.finditer(text)
        if m.group(0).rsplit(_AT, 1)[-1].lower() not in _EMAIL_ALLOWED_DOMAINS
    ]
    add(emails, "email address")
    add([m.start() for m in _PRIVATE_IP_RE.finditer(text)], "private IP address")
    for regex, label in (
        (_HOME_LINUX_RE, "Linux home directory path"),
        (_HOME_MAC_RE, "macOS home directory path"),
        (_HOME_WIN_RE, "Windows home directory path"),
    ):
        add(
            [
                m.start()
                for m in regex.finditer(text)
                if m.group(1).lower() not in _HOME_ALLOWED_USERS
            ],
            label,
        )
    add([m.start() for m in _PRIVATE_KEY_RE.finditer(text)], "private key header")
    add([m.start() for m in _TOKEN_RE.finditer(text)], "token")
    return problems


def check_path(path: Path, origin: str = "") -> list[str]:
    """Check one file: name rules first, then content rules when readable."""
    name_problem = check_name(path)
    if name_problem is not None:
        return [name_problem + (f" in {origin}" if origin else "")]
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []  # binary or unreadable; the name rules already cover the risk
    return check_text(text, origin)


def repo_files(root: Path) -> list[Path]:
    """All files git knows about: tracked, untracked and not ignored."""
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files failed: " + proc.stderr.strip())
    return [root / line for line in proc.stdout.splitlines() if line.strip()]


def main(root: Path | None = None) -> int:
    root = root or ROOT
    try:
        files = repo_files(root)
    except RuntimeError as exc:
        print(f"check_public: {exc}")
        return 1
    problems: list[str] = []
    for path in files:
        problems.extend(check_path(path, origin=str(path.relative_to(root))))
    if problems:
        print(f"check_public: {len(problems)} problem(s):")
        for problem in problems:
            print("  - " + problem)
        return 1
    print(f"check_public: OK, {len(files)} files scanned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
