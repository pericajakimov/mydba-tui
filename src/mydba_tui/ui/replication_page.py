"""
The replication page of the Administration Replication tab.

Pure functions, no widgets: they turn one ``ReplicationInfo`` into the markup the body
shows and into the plain text that ``G`` copies and ``F`` saves. Both come from one
list of blocks (``InfoPage``), so the copy equals the screen. The look is the one of
the schema page: every block has a coloured title with a thin rule above it, the
"Facts to look at" block turns warning-coloured when it has findings and
success-coloured when it has none, and the colours are theme variables, so they follow
the light and the dark theme.

The General tab (``render_general``) has the facts to look at, the channel summary, the
replication clients, the binary logs, GTID and Galera; each channel tab
(``render_channel``) has the blocks of one channel. The copy is General, then every
channel. The banner (verdict), the graphs and the legend are drawn by the view;
``banner_markup`` and ``legend_markup`` build the text of two of them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from mydba_tui.renderers.copy_text import info_document
from mydba_tui.services.replication import (
    ReplicaChannel,
    ReplicationClient,
    ReplicationInfo,
    Transaction,
    WorkerStatus,
)
from mydba_tui.services.replication_findings import (
    KIND_TITLES,
    LAG_WARN_SECONDS,
    HealthVerdict,
    channel_label,
    compute_findings,
    compute_verdict,
    limit_findings,
)
from mydba_tui.ui.info_page import Cell, InfoPage, escape
from mydba_tui.utils.format import format_age, format_bytes, format_rate

_LABEL_WIDTH = 20
"""Width of the right-aligned label column (the longest label is 'Original commit')."""

_FINDING = "$text-warning"
_CLEAR = "$text-success"
_OK = "$text-success"
_BAD = "bold $text-error"

_STYLE = {
    "Channels": "$text-primary",
    "Channel": "$text-accent",
    "Replication Clients": "$text-secondary",
    "Binary Logs": "$text-primary",
    "GTID": "$text-secondary",
    "Galera": "$text-accent",
}
"""Title colour of each block (theme variables)."""

_LEVEL_STYLE = {"error": _BAD, "warn": _FINDING, "info": "$text-primary"}
"""Colour of a finding title by level."""

_BANNER_STYLE = {
    "healthy": "$text-success",
    "warn": "$text-warning",
    "error": "bold $text-error",
    "info": "$text-primary",
}

LAST_ERROR_WIDTH = 40
"""Characters of the last error in the channel table (the copy has it whole)."""

STATE_WIDTH = 50
"""Characters of a client's state on the screen (the copy has it whole)."""

RULE_WIDTH = 120
"""Characters of a filter rule on the screen (the copy has it whole)."""

WORKER_ERROR_WIDTH = 50
"""Characters of a worker's error on the screen (the copy has it whole)."""

RANGES_WIDTH = 48
"""Width at which the ranges of one GTID entry wrap."""

GTID_INDENT = 4
"""Indent of the GTID entries (the UUIDs start in this column)."""

CIPHER_MIN_WIDTH = 200
"""Terminal width from which the cipher is shown in the Encrypted cell on screen."""


def _cut(text: str, width: int) -> str:
    """The text cut to ``width`` characters, with an ellipsis when it was longer."""
    return text if len(text) <= width else text[: width - 1] + "…"


def banner_markup(verdict: HealthVerdict) -> str:
    """The banner line: a bullet and the verdict, coloured by its level."""
    style = _BANNER_STYLE.get(verdict.level, "$text-primary")
    return f"[{style}]● {escape(verdict.text)}[/]"


class LegendItem(NamedTuple):
    """One entry of the graph legend."""

    name: str
    """The channel name (``(default)`` for the unnamed one)."""
    style: str
    """The line's style (theme variable)."""
    marker: str
    """The marker character."""
    value: str
    """The latest value, readable (``3s``, ``NULL`` or empty)."""


def legend_markup(items: Sequence[LegendItem]) -> str:
    """The legend under the graph: a coloured marker, the channel name and its latest lag."""
    parts = []
    for item in items:
        value = f" [dim]{escape(item.value)}[/]" if item.value else ""
        parts.append(f"[{item.style}]{item.marker}[/] {escape(item.name)}{value}")
    return "   ".join(parts)


# --- GTID sets ---


class GtidEntry(NamedTuple):
    """One entry of a GTID set: a server UUID and its ranges."""

    uuid: str
    """The server UUID; empty for an entry of an unknown form."""
    ranges: str
    """The text after the first colon (``1-5:7-9``, or ``tag:1-5`` with a GTID tag); the
    whole entry when ``uuid`` is empty."""


def gtid_entries(text: str) -> list[GtidEntry]:
    """Split a GTID set into its entries.

    MySQL returns the set as ``uuid:ranges,\\nuuid:ranges``. The text is split at commas
    and at line breaks, each entry is trimmed and split at its first colon. A GTID tag
    of MySQL 8.4 stays inside the ranges (``uuid:tag:1-5``). An entry with no colon is
    kept whole with an empty UUID.
    """
    entries: list[GtidEntry] = []
    for chunk in text.replace("\r", "\n").replace("\n", ",").split(","):
        item = chunk.strip()
        if not item:
            continue
        uuid, sep, rest = item.partition(":")
        entries.append(GtidEntry(uuid.strip(), rest.strip()) if sep else GtidEntry("", item))
    return entries


def wrap_ranges(ranges: str, width: int = RANGES_WIDTH) -> list[str]:
    """The ranges of one entry cut into lines of at most ``width`` characters, at a colon.

    Every line but the last ends with the colon, so joining the lines gives the text again.
    """
    if len(ranges) <= width or ":" not in ranges:
        return [ranges]
    pieces = ranges.split(":")
    lines: list[str] = []
    line = ""
    for n, piece in enumerate(pieces):
        part = piece + (":" if n < len(pieces) - 1 else "")
        if line and len(line) + len(part) > width:
            lines.append(line)
            line = ""
        line += part
    lines.append(line)
    return lines


def _gtid_lines(entries: Sequence[GtidEntry]) -> tuple[list[str], list[str]]:
    """The lines of a GTID set as ``(markup, plain)``: one entry per line, same indent.

    The UUID is 36 characters, so the ranges start in the same column too; a long range
    list continues under the first range.
    """
    markup: list[str] = []
    plain: list[str] = []
    pad = " " * GTID_INDENT
    for entry in entries:
        if not entry.uuid:
            markup.append(f"{pad}{escape(entry.ranges)}")
            plain.append(f"{pad}{entry.ranges}")
            continue
        parts = wrap_ranges(entry.ranges)
        hang = " " * (GTID_INDENT + len(entry.uuid) + 1)
        markup.append(f"{pad}[$text-accent]{escape(entry.uuid)}[/][dim]:[/]{escape(parts[0])}")
        plain.append(f"{pad}{entry.uuid}:{parts[0]}")
        for part in parts[1:]:
            markup.append(f"{hang}{escape(part)}")
            plain.append(f"{hang}{part}")
    return markup, plain


def _gtid_set(page: InfoPage, title: str, text: str, style: str) -> None:
    """A GTID set under its own subheading, with the number of server UUIDs."""
    entries = gtid_entries(text)
    uuids = sum(1 for e in entries if e.uuid)
    page.subheading(title, style, uuids if uuids else None)
    if not entries:
        page.note("    (empty)")
        return
    markup, plain = _gtid_lines(entries)
    page.markup.extend(markup)
    page.plain.append("\n".join(plain))


# --- Values ---


def _bytes_pair(value: int) -> tuple[str, str]:
    """A size for the screen and for the copy (with the exact byte count)."""
    return format_bytes(value), f"{format_bytes(value)} ({value})"


def _age_pair(seconds: int | None) -> tuple[str, str]:
    """A duration for the screen (``12m 05s``) and for the copy (``12m 05s (725 s)``)."""
    if seconds is None:
        return "", ""
    return format_age(seconds), f"{format_age(seconds)} ({seconds} s)"


def _error_line(number: str, message: str) -> str:
    return f"{number}: {message}" if number and number != "0" else message


def _channel_error(ch: ReplicaChannel) -> str:
    """The error of the channel for the summary: the SQL error, else the IO error."""
    if ch.last_sql_error.strip():
        return _error_line(ch.last_sql_errno, ch.last_sql_error.strip())
    if ch.last_io_error.strip():
        return _error_line(ch.last_io_errno, ch.last_io_error.strip())
    for worker in ch.workers:
        if worker.has_error:
            return f"worker {worker.worker_id}: " + _error_line(
                worker.error_number, worker.error_message.strip()
            )
    return ""


def _thread_cell(value: str) -> tuple[str, str]:
    return (value or "—", _OK if value.lower() == "yes" else _BAD)


def _facts(page: InfoPage, pairs: Sequence[tuple[str, str, str]]) -> None:
    """Facts without the rows that have no value."""
    shown = [p for p in pairs if p[1]]
    if shown:
        page.facts(shown)


def _plain_fact(label: str, value: str) -> tuple[str, str, str]:
    return label, value, ""


# --- Blocks ---


def _findings_block(page: InfoPage, info: ReplicationInfo) -> None:
    """The "Facts to look at" block: each finding names the channel, thread or client."""
    if not info.channels and not info.clients:
        return
    findings = compute_findings(info)
    listed, cut = limit_findings(findings)
    if findings:
        page.heading("Facts to look at", _FINDING, f"⚠ {len(findings)} to look at")
    else:
        page.heading("Facts to look at", _CLEAR, "✔ nothing to report")
        return
    kinds: list[str] = []
    for f in listed:
        if f.kind not in kinds:
            kinds.append(f.kind)
    for kind in kinds:
        group = [f for f in listed if f.kind == kind]
        total = len(group) + cut.get(kind, 0)
        style = _LEVEL_STYLE[group[0].level]
        page.subheading(KIND_TITLES[kind], style, total)
        for f in group:
            if f.text:
                page.note(
                    f"  {f.subject}: {f.text}",
                    f"  [bold]{escape(f.subject)}[/]: {escape(f.text)}",
                )
            else:  # the title says what is the case (a client): the account once
                page.note(f"  {f.subject}", f"  [bold]{escape(f.subject)}[/]")
        if cut.get(kind):
            page.note(f"  {cut[kind]:,} more not listed.")


def _summary_block(
    page: InfoPage,
    info: ReplicationInfo,
    trends: Mapping[str, str],
    styles: Mapping[str, str],
    fmt: str,
) -> None:
    """The channel table: one row per channel."""
    if not info.channels:
        return
    n = len(info.channels)
    page.heading("Channels", _STYLE["Channels"], f"({n})")
    if not info.channel_detail:
        page.note("Connection and applier detail is not available on this server.")
    rows: list[list[Cell]] = []
    copy_rows: list[list[str]] = []
    for ch in info.channels:
        trend = trends.get(ch.channel, "")
        if ch.seconds_behind is None:
            lag: Cell = ("NULL", _FINDING)
            lag_copy = "NULL"
        else:
            text = f"{ch.seconds_behind}s {trend}".rstrip()
            lag = (text, _FINDING) if ch.seconds_behind >= LAG_WARN_SECONDS + ch.sql_delay else text
            lag_copy = f"{ch.seconds_behind}s"
        source = f"{ch.source_host or '—'}:{ch.source_port or '—'}"
        delay = f"{ch.sql_delay}s" if ch.sql_delay > 0 else "-"
        workers = f"{ch.workers_busy}/{ch.workers_total}" if ch.workers_total else "-"
        error = _channel_error(ch)
        rows.append(
            [
                (channel_label(ch), f"bold {_channel_style(ch, styles)}"),
                _thread_cell(ch.io_running),
                _thread_cell(ch.sql_running),
                lag,
                source,
                delay,
                workers,
                (_cut(error, LAST_ERROR_WIDTH), _BAD) if error else "",
            ]
        )
        copy_rows.append(
            [
                channel_label(ch),
                ch.io_running or "—",
                ch.sql_running or "—",
                lag_copy,
                source,
                delay,
                workers,
                error,
            ]
        )
    page.table(
        ["Channel", "IO", "SQL", "Lag", "Source", "Delay", "Workers", "Last error"],
        rows,
        right=(3, 6),
        copy_rows=copy_rows,
        fmt=fmt,
    )


def _worker_cells(worker: WorkerStatus) -> tuple[list[Cell], list[str]]:
    """One row of the workers table: for the screen and for the copy."""
    current = worker.applying.gtid if worker.busy else worker.last_applied.gtid
    seconds = worker.last_applied.apply_seconds
    apply_time = f"{seconds:.2f}s" if seconds is not None else ""
    error = (
        _error_line(worker.error_number, worker.error_message.strip()) if worker.has_error else ""
    )
    screen: list[Cell] = [
        worker.worker_id,
        (worker.state or "—", _OK if worker.state.upper() == "ON" else _FINDING),
        current,
        worker.last_applied.end,
        apply_time,
        (_cut(error, WORKER_ERROR_WIDTH), _BAD) if error else "",
    ]
    copy = [
        worker.worker_id,
        worker.state or "—",
        current,
        worker.last_applied.end,
        apply_time,
        error,
    ]
    return screen, copy


def _channel_block(page: InfoPage, ch: ReplicaChannel, trend: str, style: str, fmt: str) -> None:
    """One channel: source, position, applier and workers, delay, transactions, errors, filters."""
    name = channel_label(ch)
    page.heading(f"Channel '{name}'" if ch.channel else "Channel (default)", style)

    # Source and connection
    io = _thread_cell(ch.io_running)
    sql = _thread_cell(ch.sql_running)
    if ch.seconds_behind is None:
        lag_pair = ("NULL (not replicating)", f"[{_BAD}]NULL (not replicating)[/]")
    else:
        text = f"{ch.seconds_behind}s {trend}".rstrip()
        lag_pair = (text, "")
    ssl = ""
    if ch.ssl_allowed or ch.tls_version or ch.ssl_cipher:
        extra = ", ".join(p for p in (ch.tls_version, ch.ssl_cipher) if p)
        ssl = ch.ssl_allowed.lower() + (f" ({extra})" if extra else "")
    heartbeat = ""
    if ch.heartbeat_interval:
        heartbeat = f"every {ch.heartbeat_interval}s"
        if ch.received_heartbeats is not None:
            heartbeat += f", {ch.received_heartbeats:,} received"
        if ch.last_heartbeat:
            heartbeat += f", last at {ch.last_heartbeat}"
    retry = ""
    if ch.connect_retry:
        retry = f"every {ch.connect_retry}s"
        if ch.retry_count:
            retry += f", up to {ch.retry_count} times"
    page.subheading("Source", style)
    _facts(
        page,
        [
            ("IO thread", io[0], f"[{io[1]}]{escape(io[0])}[/]"),
            ("SQL thread", sql[0], f"[{sql[1]}]{escape(sql[0])}[/]"),
            ("Lag", lag_pair[0], lag_pair[1]),
            _plain_fact("Source", f"{ch.source_host or '—'}:{ch.source_port or '—'}"),
            _plain_fact("User", ch.source_user),
            _plain_fact("UUID", ch.source_uuid),
            _plain_fact("Server id", ch.source_server_id),
            _plain_fact("Connection", ch.conn_state),
            _plain_fact("SSL", ssl),
            _plain_fact("Compression", ch.compression_algorithm),
            _plain_fact("Heartbeat", heartbeat),
            _plain_fact("Retry", retry),
            _plain_fact("GTID only", "yes" if ch.gtid_only in ("1", "ON", "YES") else ""),
        ],
    )

    # Position
    position: list[tuple[str, str, str]] = [
        _plain_fact("Source log", f"{ch.source_log_file or '—'} @ {ch.read_source_log_pos or '—'}"),
        _plain_fact(
            "Applied", f"{ch.relay_source_log_file or '—'} @ {ch.exec_source_log_pos or '—'}"
        ),
    ]
    unapplied = ch.unapplied_bytes
    if unapplied is not None:
        short, full = _bytes_pair(unapplied)
        position.append(
            (
                "Unapplied",
                f"{full} retrieved, not applied",
                f"{escape(short)} [dim](retrieved, not applied)[/]",
            )
        )
    position.append(
        _plain_fact("Relay log", f"{ch.relay_log_file or '—'} @ {ch.relay_log_pos or '—'}")
    )
    if ch.relay_log_space:
        short, full = _bytes_pair(ch.relay_log_space)
        position.append(("Relay log size", full, escape(short)))
    position.append(_plain_fact("Auto-position", "on" if ch.auto_position else "off"))
    page.subheading("Position", style)
    _facts(page, position)

    # Applier and workers
    if ch.parallel_workers > 0:
        ptype = f" [{ch.parallel_type}]" if ch.parallel_type else ""
        mode = f"{ch.parallel_workers} workers{ptype}"
    else:
        mode = "single-threaded"
    busy = f"{ch.workers_busy} busy of {ch.workers_total}" if ch.workers_total else ""
    page.subheading("Applier", style)
    _facts(
        page,
        [
            _plain_fact("State", ch.sql_running_state),
            _plain_fact("Applier", ch.applier_state),
            _plain_fact("Coordinator", ch.coordinator_state),
            _plain_fact("Mode", mode),
            _plain_fact("Workers", busy),
        ],
    )
    if ch.workers:
        screen_rows, copy_rows = zip(*(_worker_cells(w) for w in ch.workers), strict=True)
        page.table(
            [
                "Worker",
                "State",
                "Applying / last applied",
                "Last applied at",
                "Apply time",
                "Error",
            ],
            list(screen_rows),
            right=(4,),
            copy_rows=list(copy_rows),
            fmt=fmt,
        )
        more = ch.workers_total - len(ch.workers)
        if more > 0:
            page.note(f"  {more:,} more workers not listed.")

    # Delay
    if ch.sql_delay > 0:
        remaining = f"{ch.sql_remaining_delay}s" if ch.sql_remaining_delay is not None else "—"
        page.subheading("Delay", style)
        _facts(
            page,
            [
                ("Configured delay", f"{ch.sql_delay}s", f"[{_FINDING}]{ch.sql_delay}s[/]"),
                _plain_fact("Remaining", remaining),
            ],
        )

    # Last transaction: which one, and how long after its commit on the source it was
    # applied (that time is the real lag of the last transaction). The last queued one is
    # shown only when it is not the applied one: then the channel has work waiting.
    applied = _last_applied(ch)
    queued = ch.last_queued
    transactions: list[tuple[str, str, str]] = []
    if applied is not None and applied.gtid:
        transactions.append(_plain_fact("Last applied", applied.gtid))
        after = applied.commit_to_end_seconds
        if after is not None:
            transactions.append(
                _plain_fact(
                    "Applied after commit",
                    f"{_short_duration(after)} (committed on the source at "
                    f"{applied.original_commit})",
                )
            )
    if queued is not None and queued.gtid and (applied is None or queued.gtid != applied.gtid):
        transactions.append(_plain_fact("Last queued", queued.gtid))
    if ch.queueing_trx:
        transactions.append(_plain_fact("Queueing now", ch.queueing_trx))
    if any(t[1] for t in transactions):
        page.subheading("Last transaction", style)
        _facts(page, transactions)

    # Errors
    errors: list[tuple[str, str, str]] = []
    for label, number, message, stamp in _error_rows(ch):
        text = _error_line(number, message) + (f"  (at {stamp})" if stamp else "")
        errors.append((label, text, f"[{_BAD}]{escape(text)}[/]"))
    if errors:
        page.subheading("Errors", _LEVEL_STYLE["error"])
        page.facts(errors)

    # Filters
    if ch.filters or ch.replicate_columns:
        page.subheading("Filters", style)
        if ch.filters:
            rows: list[list[Cell]] = [[f.name, _cut(f.rule, RULE_WIDTH)] for f in ch.filters]
            copy = [[f.name, f.rule] for f in ch.filters]
        else:
            rows = [[k, _cut(v, RULE_WIDTH)] for k, v in ch.replicate_columns.items()]
            copy = [[k, v] for k, v in ch.replicate_columns.items()]
        page.table(["Filter", "Rule"], rows, copy_rows=copy, fmt=fmt)

    # GTID retrieved by this channel
    if ch.retrieved_gtid_set.strip():
        _gtid_set(page, "GTID retrieved", ch.retrieved_gtid_set, _STYLE["GTID"])


def _channel_style(ch: ReplicaChannel, styles: Mapping[str, str]) -> str:
    """The colour of a channel: its line colour, or the default block colour."""
    return styles.get(ch.channel, _STYLE["Channel"])


def _short_duration(seconds: float) -> str:
    """A short time for a transaction: ``121 ms``, ``3.4 s``, or ``12m 05s`` from a minute on."""
    if seconds < 1:
        return f"{round(seconds * 1000)} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    return format_age(int(seconds))


def _last_applied(ch: ReplicaChannel) -> Transaction | None:
    """The transaction most recently applied by any worker, or None."""
    known = [w.last_applied for w in ch.workers if not w.last_applied.empty]
    if not known:
        return None
    return max(known, key=lambda t: t.end)


def _error_rows(ch: ReplicaChannel) -> list[tuple[str, str, str, str]]:
    """``(label, number, message, time)`` of every error of a channel, without repeats."""
    rows: list[tuple[str, str, str, str]] = []
    if ch.last_io_error.strip():
        rows.append(("IO error", ch.last_io_errno, ch.last_io_error.strip(), ch.last_io_error_ts))
    if ch.last_sql_error.strip():
        rows.append(
            ("SQL error", ch.last_sql_errno, ch.last_sql_error.strip(), ch.last_sql_error_ts)
        )
    seen = {r[2] for r in rows}
    for label, error in (
        ("Connection error", ch.conn_error),
        ("Coordinator error", ch.coordinator_error),
    ):
        if error is not None and error[1] and error[1] not in seen:
            rows.append((label, error[0], error[1], error[2]))
    for worker in ch.workers:
        if worker.has_error:
            rows.append(
                (
                    f"Worker {worker.worker_id}",
                    worker.error_number,
                    worker.error_message.strip(),
                    worker.error_timestamp,
                )
            )
    return rows


def _client_cells(c: ReplicationClient, show_cipher: bool) -> tuple[list[Cell], list[str]]:
    """One row of the clients table: for the screen and for the copy."""
    age_short, age_copy = _age_pair(c.seconds_open)
    if c.encrypted is None:
        enc_screen: Cell = ("?", "dim")
        enc_copy = "?"
    elif c.encrypted:
        shown = f"{c.tls_version} {c.cipher}".strip() if show_cipher else c.tls_version
        enc_screen = (shown, _OK)
        enc_copy = f"{c.tls_version} {c.cipher}".strip()
    else:
        enc_screen = ("no", _FINDING)
        enc_copy = "no"
    if c.compressed is None:
        comp = "?"
    elif c.compressed:
        comp = c.compression_algorithm or "yes"
    else:
        comp = "no"
    if c.bytes_sent is None:
        sent_short, sent_copy = "-", "-"
    else:
        sent_short, sent_copy = _bytes_pair(c.bytes_sent)
    rate = format_rate(c.bytes_per_second) if c.bytes_per_second is not None else "-"
    mark_screen: Cell = ("-", "dim")
    mark = "-"
    if c.is_replica:
        mark = f"server {c.server_id} {c.replica_uuid}".strip()
        mark_screen = mark
    screen: list[Cell] = [
        c.host or "—",
        c.user,
        c.kind,
        age_short,
        enc_screen,
        comp,
        sent_short,
        rate,
        _cut(c.state, STATE_WIDTH),
        mark_screen,
    ]
    copy = [
        c.host or "—",
        c.user,
        f"{c.kind} ({c.command})" if c.command else c.kind,
        age_copy,
        enc_copy,
        comp,
        sent_copy,
        rate,
        c.state,
        mark,
    ]
    return screen, copy


def _clients_summary(clients: Sequence[ReplicationClient]) -> str:
    """``3 clients, 2 GTID, 1 position, 2 encrypted, 1 compressed``."""
    n = len(clients)
    gtid = sum(1 for c in clients if c.kind == "GTID")
    encrypted = sum(1 for c in clients if c.encrypted)
    compressed = sum(1 for c in clients if c.compressed)
    return (
        f"{n} client{'s' if n != 1 else ''}, {gtid} GTID, {n - gtid} position, "
        f"{encrypted} encrypted, {compressed} compressed"
    )


def _clients_block(page: InfoPage, info: ReplicationInfo, fmt: str, show_cipher: bool) -> None:
    """The clients that read the binary log; left out when the server writes no binary log."""
    clients = info.clients
    if not clients and not info.primary.binlog_file:
        return
    page.heading(f"Replication Clients ({len(clients)})", _STYLE["Replication Clients"])
    if not clients:
        page.note("No replication clients connected.")
        return
    page.note(_clients_summary(clients))
    screen, copy = zip(*(_client_cells(c, show_cipher) for c in clients), strict=True)
    page.table(
        [
            "Host",
            "User",
            "Streaming",
            "Open for",
            "Encrypted",
            "Compressed",
            "Sent",
            "Rate",
            "State",
            "MySQL replica",
        ],
        list(screen),
        right=(6, 7),
        copy_rows=list(copy),
        fmt=fmt,
    )


def _binlog_block(page: InfoPage, info: ReplicationInfo) -> None:
    p = info.primary
    if not (info.is_primary or p.binlog_file):
        return
    page.heading("Binary Logs", _STYLE["Binary Logs"])
    pairs: list[tuple[str, str, str]] = []
    if p.binlog_file:
        pairs.append(_plain_fact("Current binlog", f"{p.binlog_file} @ {p.binlog_pos}"))
    pairs.append(_plain_fact("Format", p.binlog_format))
    pairs.append(_plain_fact("Row image", p.binlog_row_image))
    pairs.append(_plain_fact("Row metadata", p.binlog_row_metadata))
    if p.binlog_count:
        short = format_bytes(p.binlog_total_bytes)
        exact = f"{p.binlog_count} ({short}, {p.binlog_total_bytes} bytes)"
        pairs.append(("Binary logs", exact, escape(f"{p.binlog_count} ({short})")))
    _facts(page, pairs)


def _gtid_block(page: InfoPage, info: ReplicationInfo) -> None:
    if not info.gtid.enabled:
        return
    page.heading("GTID", _STYLE["GTID"])
    _gtid_set(page, "Executed", info.gtid.executed, _STYLE["GTID"])
    _gtid_set(page, "Purged", info.gtid.purged, _STYLE["GTID"])


def _galera_block(page: InfoPage, info: ReplicationInfo) -> None:
    c = info.cluster
    if not c.enabled:
        return
    page.heading("Galera / PXC Cluster", _STYLE["Galera"])
    synced = c.local_state.lower() == "synced"
    state_style = _OK if synced else _FINDING
    state = c.local_state or "—"
    _facts(
        page,
        [
            _plain_fact("Cluster", c.cluster_name or "—"),
            _plain_fact("Status", c.cluster_status or "—"),
            ("Local state", state, f"[{state_style}]{escape(state)}[/]"),
            _plain_fact("Nodes", c.cluster_size or "—"),
            _plain_fact("Flow control paused", c.flow_control_paused or "0"),
        ],
    )


def _build_general(
    info: ReplicationInfo,
    trends: Mapping[str, str],
    styles: Mapping[str, str],
    fmt: str,
    show_cipher: bool,
) -> InfoPage:
    """The blocks of the General tab: findings, summary, clients, binary logs, GTID, Galera."""
    page = InfoPage(_LABEL_WIDTH)
    _findings_block(page, info)
    _summary_block(page, info, trends, styles, fmt)
    _clients_block(page, info, fmt, show_cipher)
    _binlog_block(page, info)
    _gtid_block(page, info)
    _galera_block(page, info)
    if not page.markup:
        page.note("No replication configured on this server.")
    return page


def _build_channel(
    ch: ReplicaChannel,
    trends: Mapping[str, str],
    styles: Mapping[str, str],
    fmt: str,
) -> InfoPage:
    """The blocks of one channel tab."""
    page = InfoPage(_LABEL_WIDTH)
    _channel_block(page, ch, trends.get(ch.channel, ""), _channel_style(ch, styles), fmt)
    return page


def _find_channel(info: ReplicationInfo, channel_name: str) -> ReplicaChannel | None:
    return next((c for c in info.channels if c.channel == channel_name), None)


def render_general(
    info: ReplicationInfo,
    *,
    trends: Mapping[str, str] | None = None,
    styles: Mapping[str, str] | None = None,
    fmt: str = "mysql",
    width: int = 0,
) -> str:
    """The body of the General tab as markup.

    Args:
        info: What the load read.
        trends: Trend arrow per channel name (from that channel's own lag series).
        styles: Colour (a theme variable) per channel name: the colour of its line and
            legend entry, used for its name in the summary. A channel without one gets the
            default block colour.
        fmt: ``result_format`` setting, for the table text of the copy.
        width: Width of the view; the cipher shows in the Encrypted cell from
            ``CIPHER_MIN_WIDTH``.
    """
    page = _build_general(info, trends or {}, styles or {}, fmt, width >= CIPHER_MIN_WIDTH)
    return "\n".join(page.markup)


def render_channel(
    info: ReplicationInfo,
    channel_name: str,
    *,
    trends: Mapping[str, str] | None = None,
    styles: Mapping[str, str] | None = None,
    fmt: str = "mysql",
) -> str:
    """The body of one channel tab as markup (empty when the channel is not in ``info``).

    ``channel_name`` is the name of the channel (an empty string for the default one); the
    other arguments are those of ``render_general``. The title of the block is in the
    channel's colour.
    """
    ch = _find_channel(info, channel_name)
    if ch is None:
        return ""
    return "\n".join(_build_channel(ch, trends or {}, styles or {}, fmt).markup)


def render_replication(
    info: ReplicationInfo,
    *,
    trends: Mapping[str, str] | None = None,
    styles: Mapping[str, str] | None = None,
    fmt: str = "mysql",
    width: int = 0,
) -> str:
    """The General body followed by every channel body, as the tabs show them together.

    The view draws the tabs one by one (``render_general``, ``render_channel``); this is
    the whole page in one string.
    """
    parts = [render_general(info, trends=trends, styles=styles, fmt=fmt, width=width)]
    parts += [
        render_channel(info, c.channel, trends=trends, styles=styles, fmt=fmt)
        for c in info.channels
    ]
    return "\n".join(parts)


def replication_copy_text(
    info: ReplicationInfo,
    *,
    trends: Mapping[str, str] | None = None,
    fmt: str = "mysql",
) -> str:
    """The plain text of the whole tab, as ``G`` copies and ``F`` saves it.

    The verdict comes first, then the General blocks and the blocks of every channel in
    tab order, with times and sizes readable and the plain numbers next to them. They come
    from the same functions as the tabs, so the copy equals what the tabs show. The graphs
    are drawings and are not in the text.
    """
    trend = trends or {}
    plain = list(_build_general(info, trend, {}, fmt, True).plain)
    for ch in info.channels:
        plain.append("")
        plain.extend(_build_channel(ch, trend, {}, fmt).plain)
    verdict = compute_verdict(info)
    return info_document("Replication", "\n".join([verdict.text, "", *plain]))
