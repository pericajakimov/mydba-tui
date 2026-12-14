"""
Monitoring screen.

A lightweight, live "what's happening right now" dashboard — deliberately not a
PMM/Grafana replacement. It presents a small, curated set of braille sparkline
graphs plus instant metrics, organized into sub-tabs (Overview, InnoDB,
Throughput & Traffic, Locks & Contention, and — on a replica — Replication).

Every metric comes from a single cheap ``SHOW GLOBAL STATUS`` snapshot per tick;
rates are computed as deltas between snapshots. Sampling runs in the background
on the Monitoring connection (see ``services/monitoring_sampler.py``), starting
the first time this screen opens and continuing whichever screen is shown, so
the graphs are already filled when the user returns. This screen only draws the
shared history. Live is ON by default (``L`` pauses, ``R`` samples now, ``I``
changes the interval).
"""

from __future__ import annotations

import time
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Grid, Vertical
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import Header, Static, TabbedContent, TabPane

from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.logging.actions import log_interval, log_live
from mydba_tui.logging.nav import LoggedScreen, log_graph_draw, log_tab_shown
from mydba_tui.renderers.chart import render_timeseries
from mydba_tui.services.monitoring import Snapshot
from mydba_tui.services.monitoring_sampler import HistoryView, MonitoringSampler
from mydba_tui.services.monitoring_specs import (
    HISTORY_SECONDS as _HISTORY_SECONDS,
)
from mydba_tui.services.monitoring_specs import (
    INNODB,
    LOCKS,
    OVERVIEW,
    THROUGHPUT,
    GraphSpec,
    MetricSpec,
    fmt_bytes,
    fmt_conns,
    fmt_num,
    fmt_uptime,
)
from mydba_tui.ui import keymap
from mydba_tui.ui.background import BackgroundLoad
from mydba_tui.ui.errors import error_markup, reconnect_hint
from mydba_tui.ui.help_topics import help_topic
from mydba_tui.ui.navigation import ModuleKeys
from mydba_tui.ui.screens.administration import _can_poll, _current_interval, _cycle_interval
from mydba_tui.ui.widgets import StatusBar
from mydba_tui.ui.widgets.key_footer import KeyFooter

# Kept under their old names: the graphs, metrics, and formatters moved to
# ``services/monitoring_specs.py`` so the sampler thread can use them UI-free.
_GraphSpec = GraphSpec
_MetricSpec = MetricSpec
_fmt_num = fmt_num
_fmt_bytes = fmt_bytes
_fmt_conns = fmt_conns
_fmt_uptime = fmt_uptime

_FALLBACK_NOTE = (
    "[yellow]Monitoring connection unavailable: sampling on the UI connection "
    "while this screen is open.[/yellow]"
)


class MetricGraph(Static):
    """A bordered graph box: a title, a current/peak readout, and a framed chart.

    Each graph lives in its own rounded box (the metric name is the box title)
    so several can be scanned and correlated at a glance. The chart spans a
    fixed time window and fills from the right (see render_timeseries).
    """

    DEFAULT_CSS = """
    MetricGraph {
        height: 100%;
        border: round $accent;
        border-title-color: $text;
        border-title-style: bold;
        padding: 0 1;
    }
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize with no stored draw request."""
        super().__init__(*args, **kwargs)
        self._draw_args: tuple[str, list[float], str, str, float, int] | None = None

    def render_series(
        self,
        title: str,
        series: list[float],
        unit: str,
        color: str,
        interval: float,
        window_seconds: int,
    ) -> None:
        """Render the graph for a rolling series over a fixed time window.

        The arguments are kept so the graph can be drawn again when the widget
        gets its real size (first layout, tab shown, terminal resize). While the
        widget has no size, nothing is drawn.
        """
        self._draw_args = (title, series, unit, color, interval, window_seconds)
        self._draw()

    def on_resize(self, event: events.Resize) -> None:
        """Draw again from the stored arguments for the new size (no sampler tick)."""
        if self._draw_args is not None:
            self._draw()

    def _draw(self) -> None:
        """Draw the stored series at the widget's current size."""
        assert self._draw_args is not None
        title, series, unit, color, interval, window_seconds = self._draw_args
        self.border_title = title
        if not series:
            self.update(Text("collecting…", style="dim"))
            return
        size = self.size
        if size.width == 0 or size.height == 0:
            log_graph_draw(self.id, size.width, size.height, len(series))
            return
        started = time.perf_counter()
        # Account for the border (2 cells each axis) plus the y-axis gutter.
        width = max(size.width - 2, 20)
        height = max(size.height - 4, 3)
        current = series[-1]
        peak = max(series)
        head = Text()
        head.append(f"{_fmt_num(current)}{unit}", style=color)
        head.append(f"   peak {_fmt_num(peak)}{unit}", style="dim")
        head.append("\n")
        chart = render_timeseries(
            series,
            width,
            height,
            int(interval),
            window_seconds,
            unit=unit,
            color=color,
            y_max=max(peak, 1.0),
            value_fmt=_fmt_num,
        )
        self.update(head + chart)
        log_graph_draw(self.id, size.width, size.height, len(series), started)


class MonitoringSubView(Vertical):
    """Base for a Monitoring sub-tab: a 2x2 graph grid + an instant-metrics strip.

    The sub-tab owns no data: the background sampler fills a shared history and
    the screen asks every sub-tab to draw its part of it (``refresh_from``), so
    all sub-tabs stay continuous whichever one is visible.
    """

    DEFAULT_CSS = """
    MonitoringSubView {
        height: 1fr;
    }

    MonitoringSubView .mon-graphs {
        grid-size: 2 2;
        grid-gutter: 1;
        height: 1fr;
        padding: 1 1 0 1;
    }

    MonitoringSubView .mon-metrics {
        height: auto;
        padding: 1 2;
        color: $text-muted;
        border-top: solid $panel;
    }
    """

    # Subclasses override.
    id_prefix: str = "mon"
    graphs: tuple[GraphSpec, ...] = ()
    metrics: tuple[MetricSpec, ...] = ()

    def __init__(self) -> None:
        """Initialize sub-view state."""
        super().__init__()
        self._live: bool = True  # dashboards start live
        self._interval: float = 5
        self._last: Snapshot | None = None
        self._sample_cap: int = 360
        self._extra_metrics_cache: list[tuple[str, str]] = []
        self._note: str = ""

    def compose(self) -> ComposeResult:
        """Build the 2x2 graph grid and the metrics strip."""
        with Grid(classes="mon-graphs"):
            for spec in self.graphs:
                yield MetricGraph(id=f"{self.id_prefix}-{spec.key}")
        yield Static("", classes="mon-metrics", id=f"{self.id_prefix}-metrics")

    def set_context(self, interval: float, live: bool) -> None:
        """Push the screen-level live/interval state used for rendering.

        Each view only needs the current interval (for the chart window) and the
        live flag (for the status line).
        """
        self._interval = interval
        self._live = live
        self._sample_cap = max(int(_HISTORY_SECONDS // max(interval, 1)), 2)

    # --- Rendering ---

    def refresh_from(self, view: HistoryView, note: str = "") -> None:
        """Draw this sub-tab from a copy of the shared history."""
        self._note = note
        self._last = view.last
        if view.last is None:
            if view.error is not None:
                self._render_metrics_message(
                    error_markup(view.error, reconnect=reconnect_hint(self.screen))
                )
            else:
                self._render_metrics_message("[dim]Collecting the first samples…[/dim]")
            return
        series = view.series.get(self.id_prefix, {})
        for spec in self.graphs:
            try:
                graph = self.query_one(f"#{self.id_prefix}-{spec.key}", MetricGraph)
            except Exception:
                continue
            graph.render_series(
                spec.title,
                series.get(spec.key, []),
                spec.unit,
                spec.color,
                self._interval,
                _HISTORY_SECONDS,
            )
        self._extra_metrics_cache = self._extra_for(view)
        if view.error is not None:
            self._render_metrics_message(
                error_markup(view.error, reconnect=reconnect_hint(self.screen))
            )
            return
        self._render_metrics()

    def _extra_for(self, view: HistoryView) -> list[tuple[str, str]]:
        """Optional extra (label, value) metrics read in the same tick. Default: none."""
        return []

    def _render_metrics(self) -> None:
        """Render the instant-metrics strip (metrics + live/interval status)."""
        parts: list[str] = []
        if self._last is not None:
            for spec in self.metrics:
                try:
                    parts.append(f"[bold]{spec.label}:[/bold] {spec.value(self._last)}")
                except Exception:
                    parts.append(f"[bold]{spec.label}:[/bold] —")
        for label, value in self._extra_metrics_cache:
            parts.append(f"[bold]{label}:[/bold] {value}")
        live = "[green]● live[/green]" if self._live else "[dim]○ paused[/dim]"
        status = f"{live} · every {self._interval:g}s · L pause · I interval"
        body = "   ".join(parts)
        text = f"{body}\n{status}" if body else status
        if self._note:
            text = f"{text}\n{self._note}"
        self._set_metrics(text)

    def _stop_live(self) -> None:
        """Pause the dashboard's sampling (the sampler owns the data)."""
        stop = getattr(self.screen, "stop_live", None)
        if callable(stop):
            stop()

    def _render_metrics_message(self, markup: str) -> None:
        """Show a message in the metrics strip."""
        text = f"{markup}\n{self._note}" if self._note else markup
        self._set_metrics(text)

    def _set_metrics(self, markup: str) -> None:
        try:
            self.query_one(f"#{self.id_prefix}-metrics", Static).update(markup)
        except Exception:
            pass


@help_topic("monitoring/overview", fallback="monitoring/panel")
class OverviewView(MonitoringSubView):
    """Overview — the one-glance dashboard: QPS, connections, InnoDB rows."""

    id_prefix = "mon-overview"
    graphs = OVERVIEW.graphs
    metrics = OVERVIEW.metrics


@help_topic("monitoring/innodb", fallback="monitoring/panel")
class InnoDBView(MonitoringSubView):
    """InnoDB — buffer pool, flushing, row activity, and lock waits."""

    id_prefix = "mon-innodb"
    graphs = INNODB.graphs
    metrics = INNODB.metrics


@help_topic("monitoring/locks", fallback="monitoring/panel")
class LocksView(MonitoringSubView):
    """Locks & Contention — the live pulse of blocking on the server.

    Shows lock-wait rates and, as instant metrics, the current number of
    blocked sessions and the longest current wait (from sys.innodb_lock_waits,
    the same source as the Administration InnoDB Locks tab). This is the "is
    something blocked right now?" glance; go to Administration to see *who*.
    """

    id_prefix = "mon-locks"
    graphs = LOCKS.graphs
    metrics = LOCKS.metrics

    def _extra_for(self, view: HistoryView) -> list[tuple[str, str]]:
        """Blocked-session count and longest wait, read by the sampler this tick."""
        return view.lock_extras


@help_topic("monitoring/throughput", fallback="monitoring/panel")
class ThroughputView(MonitoringSubView):
    """Throughput & Traffic — statement mix, network bytes, aborted connects."""

    id_prefix = "mon-throughput"
    graphs = THROUGHPUT.graphs
    metrics = THROUGHPUT.metrics


@help_topic("monitoring/replication", fallback="monitoring/panel")
class ReplicationMonView(MonitoringSubView):
    """Replication — a focused live replica-lag graph plus per-channel status.

    Unlike the counter-rate sub-tabs, this one shows replica lag from
    SHOW REPLICA STATUS (read by the sampler in the same tick) and reuses the
    same lag chart as the Administration Replication tab. On a non-replica it
    shows a short note rather than an empty graph.
    """

    id_prefix = "mon-repl"

    # No status-counter graphs; this view manages its own lag series + body.
    graphs = ()
    metrics = ()

    DEFAULT_CSS = """
    ReplicationMonView #mon-repl-lag {
        height: auto;
        padding: 1 2 0 2;
    }

    ReplicationMonView #mon-repl-body {
        height: 1fr;
        padding: 1 2;
    }
    """

    def __init__(self) -> None:
        """Initialize the replication view with its own lag series."""
        super().__init__()
        self._lag_series: list[int] = []
        self._lag_shown: list[int] = []

    def compose(self) -> ComposeResult:
        """Build the lag graph, the status body, and the metrics strip."""
        yield Static("", id="mon-repl-lag")
        yield Static("", id="mon-repl-body")
        yield Static("", classes="mon-metrics", id=f"{self.id_prefix}-metrics")

    def refresh_from(self, view: HistoryView, note: str = "") -> None:
        """Draw replication state from the shared history."""
        self._note = note
        self._last = view.last
        self._lag_series = view.lag_series
        if view.replication_error is not None:
            self._render_metrics_message(
                error_markup(view.replication_error, reconnect=reconnect_hint(self.screen))
            )
            return
        info = view.replication
        if info is None:
            if view.error is not None:
                self._render_metrics_message(
                    error_markup(view.error, reconnect=reconnect_hint(self.screen))
                )
            else:
                self._render_metrics_message("[dim]Collecting the first samples…[/dim]")
            return
        if not info.channels:
            self._set_body("[dim]This server is not a replica.[/dim]")
            self._render_lag([])
            self._extra_metrics_cache = []
            self._render_metrics()
            return
        self._render_lag(self._lag_series)
        self._set_body(self._build_body(info))
        self._extra_metrics_cache = []
        self._render_metrics()

    def on_resize(self, event: events.Resize) -> None:
        """Draw the lag chart again for the new width (no sampler tick)."""
        if self._lag_shown:
            self._render_lag(self._lag_shown)

    def _render_lag(self, series: list[int]) -> None:
        """Render the lag chart via the shared Administration renderer."""
        from mydba_tui.ui.screens.administration import _render_lag_chart

        self._lag_shown = series
        lag = self.query_one("#mon-repl-lag", Static)
        if not series:
            lag.update("")
            return
        if self.size.width == 0:
            log_graph_draw("mon-repl-lag", 0, 0, len(series))
            return
        width = max(self.size.width - 4, 20)
        lag.update(_render_lag_chart(series, width, 6, int(self._interval)))

    def _build_body(self, info: object) -> str:
        """Build a compact per-channel status body."""
        from mydba_tui.services.replication import ReplicationInfo, lag_trend

        assert isinstance(info, ReplicationInfo)
        lines: list[str] = []
        for ch in info.channels:
            name = f" (channel '{ch.channel}')" if ch.channel else ""
            io_c = "green" if ch.io_running.lower() == "yes" else "red"
            sql_c = "green" if ch.sql_running.lower() == "yes" else "red"
            if ch.seconds_behind is None:
                lag = "[red]NULL (not replicating)[/red]"
            else:
                lag = f"{ch.seconds_behind}s {lag_trend(self._lag_series)}"
            lines.append(f"[bold cyan]Replica{name}[/bold cyan]")
            lines.append(
                f"  IO [{io_c}]{ch.io_running or '—'}[/{io_c}]  ·  "
                f"SQL [{sql_c}]{ch.sql_running or '—'}[/{sql_c}]  ·  Lag {lag}"
            )
            lines.append(f"  Source: {ch.source_host or '—'}:{ch.source_port or '—'}")
            lines.append("")
        return "\n".join(lines)

    def _set_body(self, markup: str) -> None:
        try:
            self.query_one("#mon-repl-body", Static).update(markup)
        except Exception:
            pass


@help_topic("monitoring/panel")
class MonitoringScreen(ModuleKeys, LoggedScreen, Screen[None]):
    """Monitoring — a lightweight live dashboard, organized into sub-tabs."""

    BINDINGS = keymap.screen_bindings("monitoring")

    CSS = """
    MonitoringScreen {
        overflow: hidden;
    }

    MonitoringScreen #monitoring-tabs {
        height: 1fr;
    }

    MonitoringScreen KeyFooter {
        dock: bottom;
    }

    MonitoringScreen TabPane {
        padding: 0;
        height: 1fr;
    }
    """

    def compose(self) -> ComposeResult:
        """Build the tabbed monitoring layout."""
        yield Header()
        yield StatusBar(id="status-bar")
        with TabbedContent(id="monitoring-tabs"):
            with TabPane("Overview", id="mon-tab-overview"):
                yield OverviewView()
            with TabPane("InnoDB", id="mon-tab-innodb"):
                yield InnoDBView()
            with TabPane("Throughput", id="mon-tab-throughput"):
                yield ThroughputView()
            with TabPane("Locks", id="mon-tab-locks"):
                yield LocksView()
            with TabPane("Replication", id="mon-tab-replication"):
                yield ReplicationMonView()
        yield KeyFooter()

    def __init__(self) -> None:
        """Initialize screen-level interval and fallback-timer state."""
        super().__init__()
        self._interval: float = 5
        # Only used when the Monitoring connection is unavailable (fallback).
        self._fallback_timer: Timer | None = None
        self._fallback_load: BackgroundLoad[bool] = BackgroundLoad(self, "monitoring.fallback")

    # --- Sampler access ---

    @property
    def _sampler(self) -> MonitoringSampler | None:
        """The app's sampler (a new one replaces it after a manual reconnect)."""
        return getattr(self.app, "sampler", None)

    @property
    def _live(self) -> bool:
        sampler = self._sampler
        return sampler is None or not sampler.paused

    def _in_fallback(self) -> bool:
        """True when there is no Monitoring connection to sample on."""
        return getattr(self.app, "monitoring_connection", None) is None

    # --- Lifecycle ---

    def on_mount(self) -> None:
        """Start (or join) the background sampler and draw what it has."""
        self._sync_status_bar()
        self._interval = _current_interval(self.app)
        ensure = getattr(self.app, "ensure_monitoring_sampler", None)
        if callable(ensure):
            ensure(self._interval)
        self._push_context()
        self._restart_fallback_timer()
        if self._in_fallback():
            self._sample_fallback()
        self.redraw()

    def on_screen_resume(self) -> None:
        """Re-join the sampler and draw immediately when returning to the screen."""
        self._sync_status_bar()
        ensure = getattr(self.app, "ensure_monitoring_sampler", None)
        if callable(ensure):
            ensure(self._interval)
        self._push_context()
        if self._in_fallback():
            self._sample_fallback()
        self.redraw()

    def _views(self) -> list[MonitoringSubView]:
        """All monitoring sub-views, regardless of which tab is visible."""
        return list(self.query(MonitoringSubView))

    def _push_context(self) -> None:
        """Share the current interval/live state with every sub-view."""
        for view in self._views():
            view.set_context(self._interval, self._live)

    def _note(self) -> str:
        """A line under the metrics strip for the degraded states."""
        app = self.app
        is_lost = getattr(app, "is_lost", None)
        if callable(is_lost) and is_lost(ConnectionRole.MONITORING):
            return "[yellow]Monitoring connection lost, reconnecting by itself …[/yellow]"
        if self._in_fallback():
            return _FALLBACK_NOTE
        return ""

    def redraw(self) -> None:
        """Draw every sub-tab from the sampler's history (UI thread, cheap)."""
        sampler = self._sampler
        if sampler is None or not self.is_mounted:
            return
        data = sampler.history.view()
        note = self._note()
        for view in self._views():
            view.refresh_from(data, note)

    def on_sampled(self) -> None:
        """The sampler recorded a tick: draw it if this screen is the one shown."""
        from mydba_tui.ui.screens.administration import _screen_is_visible

        if self.is_mounted and _screen_is_visible(self):
            self.redraw()

    # --- Fallback sampling (no Monitoring connection) ---

    def _restart_fallback_timer(self) -> None:
        if self._fallback_timer is not None:
            self._fallback_timer.stop()
        self._fallback_timer = self.set_interval(max(self._interval, 1), self._on_fallback_tick)

    def _on_fallback_tick(self) -> None:
        """Timer callback: sample on the UI connection while this screen is shown.

        Textual keeps this timer running after the user leaves the screen, so it
        checks that the screen is visible (``_can_poll``) before querying.
        """
        sampler = self._sampler
        if not self._in_fallback() or sampler is None or sampler.paused or not _can_poll(self):
            return
        self._sample_fallback()
        self.redraw()

    def _sample_fallback(self) -> None:
        """Take one sample on the UI connection from a worker (no Monitoring connection).

        The screen is redrawn when the sample arrives. A sample still running is
        not stacked on.
        """
        sampler = self._sampler
        connection = getattr(self.app, "db_connection", None)
        if sampler is None or connection is None or self._fallback_load.running:
            return
        self._fallback_load.start(
            lambda _conn: sampler.sample_once(connection),
            lambda _ok: self.redraw(),
            lambda _exc: self.redraw(),
            use="ui",
        )

    # --- Actions ---

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Log which Monitoring tab was shown (``DEBUG``)."""
        log_tab_shown(self, "monitoring", event.pane.id or "-")

    def stop_live(self) -> None:
        """Pause sampling (used when the connection is lost)."""
        sampler = self._sampler
        if sampler is not None:
            sampler.pause()
        self._push_context()
        self.redraw()

    def action_refresh(self) -> None:
        """Sample once now."""
        sampler = self._sampler
        if sampler is None:
            return
        if self._in_fallback():
            self._sample_fallback()
            self.redraw()
        else:
            sampler.sample_now()

    def action_toggle_live(self) -> None:
        """Pause or resume live sampling for the whole dashboard."""
        sampler = self._sampler
        if sampler is None:
            return
        if sampler.paused:
            sampler.resume()
        else:
            sampler.pause()
        self._push_context()
        self.notify("Live updates on." if self._live else "Live updates paused.")
        log_live("monitoring", "on" if self._live else "off")
        self.redraw()

    def action_cycle_interval(self) -> None:
        """Cycle the shared refresh interval."""
        self._interval = _cycle_interval(self.app)
        sampler = self._sampler
        if sampler is not None:
            sampler.set_interval(self._interval)
        self._push_context()
        self._restart_fallback_timer()
        self.redraw()
        self.notify(f"Interval: {self._interval:g}s.")
        log_interval("monitoring", self._interval)

    def _sync_status_bar(self) -> None:
        """Sync the status bar with the current connection state."""
        status = getattr(self.app, "connection_status", "")
        if status:
            try:
                self.query_one("#status-bar", StatusBar).status_text = status
            except Exception:
                pass

    def action_reconnect(self) -> None:
        """Reconnect to the current profile (same action as in the browser)."""
        self.app.reconnect()  # type: ignore[attr-defined]

    def reload_after_reconnect(self) -> None:
        """Draw immediately after a successful reconnect or restore."""
        self._sync_status_bar()
        sampler = self._sampler
        if sampler is not None:
            sampler.sample_now()
        self.redraw()

    def action_go_back(self) -> None:
        """Return to the previous screen."""
        self.app.pop_screen()

    def action_quit(self) -> None:
        """Exit the application."""
        self.app.exit()
