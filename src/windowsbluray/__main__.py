"""Command-line entry point.

Grown in later phases: real startup lands with the player and the UI.
"""

from __future__ import annotations

import sys

from windowsbluray import APP_NAME, __version__


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and start the application."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args:
        print(f"{APP_NAME} {__version__}")
        return 0
    print(f"{APP_NAME} {__version__}: full startup arrives in a later phase.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
