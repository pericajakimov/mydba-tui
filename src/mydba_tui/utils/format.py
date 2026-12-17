"""Small formatting helpers shared by the views."""

from __future__ import annotations


def format_bytes(size: int) -> str:
    """Format a byte size as a human-readable string (``1.5 GB``, ``0 B``)."""
    if size == 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    fsize = float(size)
    while fsize >= 1024 and i < len(units) - 1:
        fsize /= 1024
        i += 1
    if i == 0:
        return f"{size} B"
    return f"{fsize:.1f} {units[i]}"


def format_age(seconds: int | float | None) -> str:
    """Format a duration as ``45s``, ``12m 05s``, ``3h 20m`` or ``5d 4h``.

    ``None`` gives an empty string; a negative value is shown as ``0s``.
    """
    if seconds is None:
        return ""
    total = max(int(seconds), 0)
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m {total % 60:02d}s"
    if total < 86400:
        return f"{total // 3600}h {total % 3600 // 60:02d}m"
    return f"{total // 86400}d {total % 86400 // 3600}h"


def format_rate(bytes_per_second: int | float) -> str:
    """Format a transfer rate in the units of ``format_bytes`` (``12.0 MB/s``, ``0 B/s``)."""
    return f"{format_bytes(max(int(bytes_per_second), 0))}/s"
