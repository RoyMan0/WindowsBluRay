"""Turn mpv log lines into friendly messages (PLAN.md section 6.6).

Matching is case-insensitive and the first matching rule wins. The BD-J
notice is not an error; it explains a fallback that already happened.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class ErrorKind(Enum):
    ERROR = "error"
    NOTICE = "notice"


@dataclass(frozen=True)
class FriendlyError:
    title: str
    detail: str
    kind: ErrorKind


# (patterns, title, detail). An empty detail means "show the matching log line".
_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("cannot find libaacs",),
        "This disc is encrypted",
        "Playing it needs an AACS library, which is not included. See Settings > Disc support.",
    ),
    (
        ("missing config file",),
        "No disc keys found",
        "The AACS library is installed but has no key file. See Settings > Disc support.",
    ),
    (
        ("no matching processing key", "no matching device key"),
        "No key for this disc",
        "The installed key file does not cover this disc.",
    ),
    (
        ("certificate has been revoked", "no valid certificate"),
        "The drive refused access",
        "The drive did not accept the AACS library's certificate.",
    ),
    (
        ("mmc open failed", "mmc failed"),
        "Could not talk to the drive",
        "Check the drive, or try reconnecting it.",
    ),
    (
        ("cannot find libbdplus", "cannot decrypt bd+"),
        "This disc uses BD+ protection",
        "Playing it needs a BD+ library, which is not included.",
    ),
    (
        ("clip is encrypted and cannot be decrypted",),
        "This disc could not be decrypted",
        "The disc opened, but its video is still encrypted.",
    ),
    (
        ("not a blu-ray", "any blu-ray-compatible title"),
        "Not a playable Blu-ray",
        "No Blu-ray titles were found here.",
    ),
    (
        ("couldn't open blu-ray device",),
        "Could not open the disc",
        "Check that the disc is inserted and readable.",
    ),
    (("aacs error",), "Could not unlock this disc", ""),
    (
        ("couldn't start blu-ray hdmv playback",),
        "The disc menu could not start",
        "Close the app, open it again and try Disc menu once more. "
        "All titles plays the movie without the menu.",
    ),
]

_BDJ_NOTICE_PATTERN = "uses bd-j menus"
_BDJ_NOTICE_TITLE = "Menu needs Java"
# UPDATE2 D3: the notice matches the home page's disabled-menu text.
_BDJ_NOTICE_DETAIL = (
    "This disc's menu needs Java, which could not be started. Use All titles instead."
)

FALLBACK_TITLE = "Playback failed"
FALLBACK_DETAIL = "No details were recorded."
MAX_DETAIL_LENGTH = 300


def _matching_line(lines: list[str], pattern: str) -> str:
    for line in lines:
        if pattern in line.lower():
            return line
    return ""


def explain(log_lines: Iterable[str]) -> FriendlyError:
    """Map log lines to a friendly error. The first matching rule wins."""
    lines = [line.strip() for line in log_lines if line and line.strip()]
    haystack = "\n".join(lines).lower()

    for patterns, title, detail in _RULES:
        for pattern in patterns:
            if pattern in haystack:
                if not detail:
                    detail = _matching_line(lines, pattern) or "Check the disc and try again."
                return FriendlyError(
                    title=title, detail=detail[:MAX_DETAIL_LENGTH], kind=ErrorKind.ERROR
                )

    if _BDJ_NOTICE_PATTERN in haystack:
        return FriendlyError(
            title=_BDJ_NOTICE_TITLE, detail=_BDJ_NOTICE_DETAIL, kind=ErrorKind.NOTICE
        )

    fallback_detail = lines[-1] if lines else FALLBACK_DETAIL
    return FriendlyError(
        title=FALLBACK_TITLE, detail=fallback_detail[:MAX_DETAIL_LENGTH], kind=ErrorKind.ERROR
    )
