"""Time formatting for the interface.

Two formats: a clock for elapsed and total time ("1:02:15"), and a human
summary for fact lines ("2 h 14 min").
"""

from __future__ import annotations

import math


def _clamp(seconds: float) -> float:
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return 0.0
    return seconds


def format_time(seconds: float) -> str:
    """Clock format: ``0:00``, ``1:05``, ``1:01:11``. Unusable input is ``0:00``."""
    total = int(_clamp(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_duration(seconds: float) -> str:
    """Human summary: ``35 s``, ``14 min``, ``2 h 14 min``, ``2 h``."""
    total = int(_clamp(seconds))
    if total < 60:
        return f"{total} s"
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours} h" if not minutes else f"{hours} h {minutes} min"
    return f"{minutes} min"
