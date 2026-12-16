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
