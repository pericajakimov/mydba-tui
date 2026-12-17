"""Formatting helpers: sizes, durations and rates."""

from __future__ import annotations

import pytest

from mydba_tui.utils.format import format_age, format_bytes, format_rate


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (None, ""),
        (0, "0s"),
        (-5, "0s"),
        (45, "45s"),
        (59, "59s"),
        (60, "1m 00s"),
        (725, "12m 05s"),
        (3599, "59m 59s"),
        (3600, "1h 00m"),
        (12000, "3h 20m"),
        (86399, "23h 59m"),
        (86400, "1d 0h"),
        (446400, "5d 4h"),
        (45.9, "45s"),
    ],
)
def test_format_age(seconds: float | None, expected: str) -> None:
    assert format_age(seconds) == expected


@pytest.mark.parametrize(
    ("rate", "expected"),
    [
        (0, "0 B/s"),
        (-1, "0 B/s"),
        (512, "512 B/s"),
        (12 * 1024 * 1024, "12.0 MB/s"),
        (1536.7, "1.5 KB/s"),
        (3 * 1024**4, "3.0 TB/s"),
    ],
)
def test_format_rate(rate: float, expected: str) -> None:
    assert format_rate(rate) == expected


def test_format_bytes_large_and_zero() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(1023) == "1023 B"
    assert format_bytes(1536) == "1.5 KB"
    assert format_bytes(5 * 1024**5) == "5120.0 TB"
