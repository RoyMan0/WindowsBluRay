"""Tests for timefmt.py."""

from __future__ import annotations

import pytest

from windowsbluray.timefmt import format_duration, format_time


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0:00"),
        (5, "0:05"),
        (59.9, "0:59"),  # truncated, not rounded
        (60, "1:00"),
        (65, "1:05"),
        (600, "10:00"),
        (3600, "1:00:00"),
        (3671, "1:01:11"),
        (8070, "2:14:30"),
        (360000, "100:00:00"),
    ],
)
def test_format_time(seconds: float, expected: str) -> None:
    assert format_time(seconds) == expected


@pytest.mark.parametrize("seconds", [-5, -0.1, float("nan"), float("inf"), float("-inf")])
def test_format_time_clamps_unusable_input(seconds: float) -> None:
    assert format_time(seconds) == "0:00"


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0 s"),
        (35, "35 s"),
        (59, "59 s"),
        (60, "1 min"),
        (840, "14 min"),
        (3599, "59 min"),
        (3600, "1 h"),
        (7200, "2 h"),
        (8070, "2 h 14 min"),
        (86400, "24 h"),
    ],
)
def test_format_duration(seconds: float, expected: str) -> None:
    assert format_duration(seconds) == expected


@pytest.mark.parametrize("seconds", [-1, float("nan")])
def test_format_duration_clamps_unusable_input(seconds: float) -> None:
    assert format_duration(seconds) == "0 s"
