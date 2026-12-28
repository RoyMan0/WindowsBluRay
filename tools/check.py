#!/usr/bin/env python3
"""Run every project check and print a clear summary.

Checks, in order: ``ruff check``, ``ruff format --check``, ``pytest`` and
``tools/check_public.py``. Exits 0 only when all of them pass.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _checks() -> list[tuple[str, list[str]]]:
    py = sys.executable
    return [
        ("ruff check", [py, "-m", "ruff", "check", "."]),
        ("ruff format", [py, "-m", "ruff", "format", "--check", "."]),
        ("pytest", [py, "-m", "pytest", "-q"]),
        ("check_public", [py, str(ROOT / "tools" / "check_public.py")]),
    ]


def main() -> int:
    results: list[tuple[str, bool, str]] = []
    for name, cmd in _checks():
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        results.append((name, proc.returncode == 0, (proc.stdout + proc.stderr).strip()))

    failed = [name for name, ok, _ in results if not ok]
    width = max(len(name) for name, _, _ in results)
    print("=" * 62)
    for name, ok, output in results:
        print(f"  {name.ljust(width)}  {'PASS' if ok else 'FAIL'}")
        if not ok:
            print(output[-4000:])
            print("  " + "-" * 58)
    print("=" * 62)
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
