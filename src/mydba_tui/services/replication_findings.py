"""
Replication findings and the health verdict.

Pure functions of ``ReplicationInfo``: no connection, no widget. A finding names what
is wrong (the channel, the thread, the worker, the client), as plain facts and without
advice. The page shows them in the "Facts to look at" block and the banner shows the
verdict. The limits are constants here (there is no setting before the settings editor).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from mydba_tui.utils.format import format_bytes

if TYPE_CHECKING:
    from mydba_tui.services.replication import ReplicaChannel, ReplicationClient, ReplicationInfo

LAG_WARN_SECONDS = 30
"""Lag (seconds) at or above which a running channel is flagged as lagging (plus its delay)."""

BACKLOG_WARN_BYTES = 512 * 1024**2
"""Retrieved but not applied bytes from which a channel is flagged."""

RELAY_SPACE_WARN_BYTES = 4 * 1024**3
"""Relay log size from which a channel is flagged."""

FINDINGS_PER_KIND = 20
"""Findings listed per kind; the page says how many more there are."""

LOCAL_HOSTS = frozenset({"socket", "localhost", "127.0.0.1", "::1"})
"""Hosts of a client on this machine; such a client is never flagged for encryption."""

_LEVEL_ORDER = {"error": 0, "warn": 1, "info": 2}

KIND_ORDER = (
    "stopped",
    "error",
    "lagging",
    "lag_unknown",
    "backlog",
    "relay_space",
    "delayed",
    "client_plain",
    "client_uncompressed",
)
"""Kinds in the order the page lists them inside a level."""

KIND_TITLES = {
    "stopped": "Stopped threads",
    "error": "Errors",
    "lagging": "Lagging channels",
    "lag_unknown": "Lag not known",
    "backlog": "Backlog not applied",
    "relay_space": "Relay log size",
    "delayed": "Delayed channels",
    "client_plain": "Clients without encryption",
    "client_uncompressed": "Clients without compression",
}
"""Title of each kind of finding."""


@dataclass(frozen=True, slots=True)
class Finding:
    """One fact to look at.

    Attributes:
        level: ``error``, ``warn`` or ``info``.
        kind: One of ``KIND_ORDER``.
        subject: The channel (``(default)`` for the unnamed one) or ``user@host``.
        text: What is the case, as a plain sentence.
    """

    level: str
    kind: str
    subject: str
    text: str


@dataclass(slots=True)
class HealthVerdict:
    """A one-line, colour-coded health summary for the banner.

    Attributes:
        level: One of "healthy", "warn", "error", "info".
        text: The message to display.
    """

    level: str
    text: str


def channel_label(channel: ReplicaChannel) -> str:
    """The name of a channel for the page: ``(default)`` for the unnamed one."""
    return channel.channel or "(default)"


def _lag_limit(channel: ReplicaChannel) -> int:
    """The lag from which a channel counts as lagging: the limit plus its own delay."""
    return LAG_WARN_SECONDS + max(channel.sql_delay, 0)


def _error_text(number: str, message: str, stamp: str) -> str:
    head = f"{number}: {message}" if number and number != "0" else message
    return f"{head} (at {stamp})" if stamp else head


def _channel_findings(ch: ReplicaChannel) -> list[Finding]:
    name = channel_label(ch)
    found: list[Finding] = []

    def add(level: str, kind: str, text: str) -> None:
        found.append(Finding(level, kind, name, text))

    io = ch.io_running.strip()
    if io.lower() == "connecting":
        add("error", "stopped", "IO thread connecting (not receiving from the source)")
    elif io.lower() != "yes":
        add("error", "stopped", f"IO thread is not running ({io or 'no state'})")
    if ch.sql_running.strip().lower() != "yes":
        add(
            "error",
            "stopped",
            f"SQL thread is not running ({ch.sql_running.strip() or 'no state'})",
        )

    # A worker error is named before the channel's SQL error: that row is usually the
    # summary of the worker's.
    for worker in ch.workers:
        if worker.has_error:
            add(
                "error",
                "error",
                f"worker {worker.worker_id} error "
                + _error_text(
                    worker.error_number, worker.error_message.strip(), worker.error_timestamp
                ),
            )
    if ch.last_sql_error.strip():
        add(
            "error",
            "error",
            "SQL error "
            + _error_text(ch.last_sql_errno, ch.last_sql_error.strip(), ch.last_sql_error_ts),
        )
    if ch.last_io_error.strip():
        add(
            "error",
            "error",
            "IO error "
            + _error_text(ch.last_io_errno, ch.last_io_error.strip(), ch.last_io_error_ts),
        )

    lag = ch.seconds_behind
    if lag is not None and lag >= _lag_limit(ch):
        beyond = f" (beyond its delay of {ch.sql_delay}s)" if ch.sql_delay > 0 else ""
        add("warn", "lagging", f"{lag}s behind the source{beyond}")
    if lag is None and io.lower() == "yes" and ch.sql_running.strip().lower() == "yes":
        add("warn", "lag_unknown", "both threads run but Seconds_Behind_Source is NULL")
    if ch.sql_delay > 0:
        left = (
            f", {ch.sql_remaining_delay}s remaining" if ch.sql_remaining_delay is not None else ""
        )
        add("info", "delayed", f"delayed by {ch.sql_delay}s{left}")

    unapplied = ch.unapplied_bytes
    if unapplied is not None and unapplied >= BACKLOG_WARN_BYTES:
        add("warn", "backlog", f"{format_bytes(unapplied)} retrieved and not applied")
    if ch.relay_log_space >= RELAY_SPACE_WARN_BYTES:
        add("warn", "relay_space", f"relay logs take {format_bytes(ch.relay_log_space)}")
    return found


def _client_findings(clients: list[ReplicationClient]) -> list[Finding]:
    found: list[Finding] = []
    for client in clients:
        if client.host.strip().lower() in LOCAL_HOSTS:
            continue
        # The group title ("Clients without encryption") says what is the case, so the
        # finding is the account alone, shown once (no text).
        who = f"{client.user}@{client.host}"
        if client.encrypted is False:
            found.append(Finding("info", "client_plain", who, ""))
        if client.compressed is False:
            found.append(Finding("info", "client_uncompressed", who, ""))
    return found


def compute_findings(info: ReplicationInfo) -> list[Finding]:
    """Every fact to look at, errors first, then warnings, then information.

    Inside a level the order is the channel (table order), then the kind (``KIND_ORDER``),
    then the order the rule produced them (a worker error before the SQL error).
    """
    found: list[Finding] = []
    for ch in info.channels:
        found.extend(_channel_findings(ch))
    found.extend(_client_findings(info.clients))
    order = {name: n for n, name in enumerate(_subjects(info))}
    return sorted(
        found,
        key=lambda f: (
            _LEVEL_ORDER[f.level],
            order.get(f.subject, len(order)),
            KIND_ORDER.index(f.kind),
        ),
    )


def _subjects(info: ReplicationInfo) -> list[str]:
    """Channel labels in table order (clients sort after them, by their own order)."""
    return [channel_label(c) for c in info.channels]


def limit_findings(findings: list[Finding]) -> tuple[list[Finding], dict[str, int]]:
    """Cut the list to ``FINDINGS_PER_KIND`` per kind.

    Returns:
        The findings that are listed, and for each kind that was cut the number of
        findings that are not listed.
    """
    listed: list[Finding] = []
    taken: dict[str, int] = {}
    cut: dict[str, int] = {}
    for finding in findings:
        if taken.get(finding.kind, 0) < FINDINGS_PER_KIND:
            taken[finding.kind] = taken.get(finding.kind, 0) + 1
            listed.append(finding)
        else:
            cut[finding.kind] = cut.get(finding.kind, 0) + 1
    return listed, cut


# --- Health verdict (interpretation, kept in Python) ---


def _broken_detail(ch: ReplicaChannel) -> str:
    """The text after ``BROKEN — channel 'x'``: the error, or ``stopped``."""
    err = ch.last_sql_error or ch.last_io_error
    errno = ch.last_sql_errno if ch.last_sql_error else ch.last_io_errno
    if not err:
        for worker in ch.workers:
            if worker.has_error:
                err, errno = worker.error_message, worker.error_number
                break
    return f": {errno} {err}" if err else " stopped"


def _is_broken(ch: ReplicaChannel) -> bool:
    return ch.has_error or not ch.healthy or any(w.has_error for w in ch.workers)


def compute_verdict(info: ReplicationInfo) -> HealthVerdict:
    """Summarize replication state into a single banner verdict.

    Priority: a broken replica thread is the most urgent thing to surface, then lag,
    then healthy replication, then primary/cluster/standalone. All channels count:
    the worst level decides and the text names the worst channel. A server with one
    channel keeps the wording it always had. A channel with a configured delay is not
    lagging until it is behind by more than its delay.
    """
    several = len(info.channels) > 1

    broken = [c for c in info.channels if _is_broken(c)]
    if broken:
        ch = broken[0]
        label = f"channel '{ch.channel}'" if ch.channel else "replica"
        more = f" (+{len(broken) - 1} more broken)" if len(broken) > 1 else ""
        return HealthVerdict("error", f"BROKEN — {label}{_broken_detail(ch)}{more}")

    if info.channels:
        lagging = [
            c
            for c in info.channels
            if c.seconds_behind is not None and c.seconds_behind >= _lag_limit(c)
        ]
        if lagging:
            worst = max(lagging, key=lambda c: c.seconds_behind or 0)
            if not several:
                return HealthVerdict("warn", f"LAGGING — {worst.seconds_behind}s behind source")
            name = f"channel '{worst.channel}'" if worst.channel else "default channel"
            more = f" (+{len(lagging) - 1} more lagging)" if len(lagging) > 1 else ""
            return HealthVerdict(
                "warn", f"LAGGING — {name} {worst.seconds_behind}s behind source{more}"
            )
        # A delayed channel is as far behind as its delay when it is on time.
        lags = [
            max(c.seconds_behind - c.sql_delay, 0)
            for c in info.channels
            if c.seconds_behind is not None
        ]
        n = len(info.channels)
        chans = f"{n} channel{'s' if n != 1 else ''}"
        if several:
            behind = f"worst lag {max(lags)}s" if lags else "lag unknown"
        else:
            behind = f"{max(lags)}s behind" if lags else "lag unknown"
        return HealthVerdict("healthy", f"HEALTHY — {chans} running, {behind}")

    # Galera cluster node.
    if info.cluster.enabled:
        synced = info.cluster.local_state.lower() == "synced"
        level = "healthy" if synced else "warn"
        return HealthVerdict(
            level,
            f"GALERA — {info.cluster.local_state or 'unknown'} "
            f"({info.cluster.cluster_size or '?'} nodes)",
        )

    # Something reads this server's binary log.
    if info.is_primary:
        n = len(info.clients)
        return HealthVerdict("info", f"PRIMARY — {n} replication client{'s' if n != 1 else ''}")

    return HealthVerdict("info", "STANDALONE — no replication configured")
