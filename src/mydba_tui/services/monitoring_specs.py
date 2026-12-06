"""
Monitoring dashboard specs.

What each Monitoring sub-tab graphs and shows, as pure data and pure functions of
status snapshots (no UI imports), so the background sampler can compute series
without touching any widget. The Monitoring screen renders them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from mydba_tui.services.monitoring import Snapshot, rate, sum_rate

# How much history the graphs keep, as a duration; the sample cap is derived
# from the refresh interval (matching the replication lag graph).
HISTORY_SECONDS = 30 * 60


@dataclass
class GraphSpec:
    """One graph in a sub-view.

    Attributes:
        key: Stable id (used for the widget id and the series store).
        title: Human title shown above the chart.
        value: Given (prev, cur) snapshots, returns the value to plot now.
        unit: Short unit label for the current/peak readout (e.g. "/s", "%").
        color: Chart line colour.
    """

    key: str
    title: str
    value: Callable[[Snapshot, Snapshot], float]
    unit: str = "/s"
    color: str = "cyan"


@dataclass
class MetricSpec:
    """One instant metric in the strip.

    Attributes:
        label: Metric label.
        value: Given the current snapshot, returns the display string.
    """

    label: str
    value: Callable[[Snapshot], str]


def fmt_num(n: float) -> str:
    """Format a rate/number compactly (e.g. 1.2k, 3.4M)."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    if n >= 100:
        return f"{n:.0f}"
    return f"{n:.1f}"


def fmt_bytes(n: float) -> str:
    """Format a byte count as human-readable (KiB/MiB/GiB)."""
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    value = float(n)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n:.0f} B"


def fmt_conns(s: Snapshot) -> str:
    """Format 'connected / max' from a snapshot."""
    connected = int(s.gauge("Threads_connected"))
    maximum = int(s.var_float("max_connections"))
    return f"{connected} / {maximum}"


def fmt_uptime(seconds: float) -> str:
    """Format an uptime in seconds as e.g. '12d 04h' or '3h 12m'."""
    secs = int(seconds)
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours:02d}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def buffer_pool_hit_rate(prev: Snapshot, cur: Snapshot) -> float:
    """InnoDB buffer pool hit rate (%) between two snapshots.

    hit% = 100 * (1 - disk_reads / logical_read_requests) over the interval.
    Returns 100.0 when there were no logical reads (nothing to miss).
    """
    requests = cur.gauge("Innodb_buffer_pool_read_requests") - prev.gauge(
        "Innodb_buffer_pool_read_requests"
    )
    disk = cur.gauge("Innodb_buffer_pool_reads") - prev.gauge("Innodb_buffer_pool_reads")
    if requests <= 0:
        return 100.0
    hit = 100.0 * (1.0 - (disk / requests))
    return max(0.0, min(100.0, hit))


def pct_dirty(s: Snapshot) -> str:
    """Percentage of buffer pool pages that are dirty."""
    total = s.gauge("Innodb_buffer_pool_pages_total")
    dirty = s.gauge("Innodb_buffer_pool_pages_dirty")
    if total <= 0:
        return "—"
    return f"{100.0 * dirty / total:.1f}%"


def history_list(s: Snapshot) -> str:
    """History list length (purge lag), or unknown when unavailable."""
    return str(s.history_list_length) if s.history_list_length >= 0 else "—"


def connection_errors(s: Snapshot) -> str:
    """Sum of the Connection_errors_* counters (0 when none present)."""
    total = sum(v for k, v in s.status.items() if k.startswith("connection_errors_"))
    return str(int(total))


@dataclass
class ViewSpec:
    """The graphs and metrics strip of one counter-based sub-tab."""

    graphs: tuple[GraphSpec, ...]
    metrics: tuple[MetricSpec, ...]


OVERVIEW = ViewSpec(
    graphs=(
        GraphSpec("qps", "Queries/sec", lambda p, c: rate(p, c, "Queries"), color="cyan"),
        GraphSpec(
            "conns",
            "Threads connected",
            lambda p, c: c.gauge("Threads_connected"),
            unit="",
            color="green",
        ),
        GraphSpec(
            "rows_read",
            "InnoDB rows read/sec",
            lambda p, c: rate(p, c, "Innodb_rows_read"),
            color="magenta",
        ),
        GraphSpec(
            "rows_written",
            "InnoDB rows written/sec",
            lambda p, c: sum_rate(
                p, c, ("Innodb_rows_inserted", "Innodb_rows_updated", "Innodb_rows_deleted")
            ),
            color="yellow",
        ),
    ),
    metrics=(
        MetricSpec("Connections", lambda s: fmt_conns(s)),
        MetricSpec("Threads running", lambda s: str(int(s.gauge("Threads_running")))),
        MetricSpec("Uptime", lambda s: fmt_uptime(s.gauge("Uptime"))),
    ),
)

INNODB = ViewSpec(
    graphs=(
        GraphSpec(
            "hit_rate", "Buffer pool hit rate", buffer_pool_hit_rate, unit="%", color="green"
        ),
        GraphSpec(
            "flushed",
            "Pages flushed/sec",
            lambda p, c: rate(p, c, "Innodb_buffer_pool_pages_flushed"),
            color="yellow",
        ),
        GraphSpec(
            "rows_rw",
            "Rows read/sec",
            lambda p, c: rate(p, c, "Innodb_rows_read"),
            color="magenta",
        ),
        GraphSpec(
            "row_lock_waits",
            "Row lock waits/sec",
            lambda p, c: rate(p, c, "Innodb_row_lock_waits"),
            color="red",
        ),
    ),
    metrics=(
        MetricSpec("Buffer pool", lambda s: fmt_bytes(s.var_float("innodb_buffer_pool_size"))),
        MetricSpec("Dirty pages", pct_dirty),
        MetricSpec("History list", history_list),
        MetricSpec("Log waits", lambda s: str(int(s.gauge("Innodb_log_waits")))),
    ),
)

LOCKS = ViewSpec(
    graphs=(
        GraphSpec(
            "row_lock_waits",
            "Row lock waits/sec",
            lambda p, c: rate(p, c, "Innodb_row_lock_waits"),
            color="red",
        ),
        GraphSpec(
            "row_lock_time_avg",
            "Avg row lock wait",
            lambda p, c: c.gauge("Innodb_row_lock_time_avg"),
            unit="ms",
            color="yellow",
        ),
        GraphSpec(
            "table_locks_waited",
            "Table locks waited/sec",
            lambda p, c: rate(p, c, "Table_locks_waited"),
            color="magenta",
        ),
        GraphSpec(
            "row_lock_current",
            "Row lock current waits",
            lambda p, c: c.gauge("Innodb_row_lock_current_waits"),
            unit="",
            color="cyan",
        ),
    ),
    metrics=(
        MetricSpec(
            "Current row-lock waits",
            lambda s: str(int(s.gauge("Innodb_row_lock_current_waits"))),
        ),
    ),
)

THROUGHPUT = ViewSpec(
    graphs=(
        GraphSpec("selects", "SELECT/sec", lambda p, c: rate(p, c, "Com_select"), color="cyan"),
        GraphSpec(
            "writes",
            "Writes/sec (ins+upd+del)",
            lambda p, c: sum_rate(p, c, ("Com_insert", "Com_update", "Com_delete")),
            color="yellow",
        ),
        GraphSpec(
            "net_in",
            "Bytes received/sec",
            lambda p, c: rate(p, c, "Bytes_received"),
            unit="B/s",
            color="green",
        ),
        GraphSpec(
            "net_out",
            "Bytes sent/sec",
            lambda p, c: rate(p, c, "Bytes_sent"),
            unit="B/s",
            color="magenta",
        ),
    ),
    metrics=(
        MetricSpec("Received", lambda s: fmt_bytes(s.gauge("Bytes_received"))),
        MetricSpec("Sent", lambda s: fmt_bytes(s.gauge("Bytes_sent"))),
        MetricSpec("Slow queries", lambda s: str(int(s.gauge("Slow_queries")))),
        MetricSpec("Aborted connects", lambda s: str(int(s.gauge("Aborted_connects")))),
        MetricSpec("Conn errors", connection_errors),
    ),
)

# Sub-tab id prefix -> spec. The Replication sub-tab has no counter graphs.
VIEW_SPECS: dict[str, ViewSpec] = {
    "mon-overview": OVERVIEW,
    "mon-innodb": INNODB,
    "mon-locks": LOCKS,
    "mon-throughput": THROUGHPUT,
}
