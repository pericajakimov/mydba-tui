"""The Replication tab: the page, a graph with a line per channel, and its full-size draw."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from mysql.connector import errors as me
from textual.app import App, ComposeResult
from textual.widgets import Static, TabbedContent, TabPane
from textual.widgets._tabbed_content import ContentTab

from mydba_tui.renderers.copy_text import markup_to_plain
from mydba_tui.services.errors import classify
from mydba_tui.services.innodb_status import (
    DeadlockInfo,
    HistoryListInfo,
    InnoDbStatus,
    TrxSummary,
)
from mydba_tui.services.replication import (
    PrimaryInfo,
    ReplicaChannel,
    ReplicationClient,
    ReplicationInfo,
)
from mydba_tui.ui import replication_graph
from mydba_tui.ui.screens import administration as admin
from mydba_tui.ui.screens.administration import InnoDbStatusView, ReplicationView
from mydba_tui.utils.format import format_age


def _channel(name: str, lag: int | None = 0, **kw: Any) -> ReplicaChannel:
    base: dict[str, Any] = {
        "channel": name,
        "io_running": "Yes",
        "sql_running": "Yes",
        "seconds_behind": lag,
        "source_host": f"source-{name or 'main'}.example",
        "source_port": "3306",
        "source_log_file": "bin.000001",
        "read_source_log_pos": "10",
        "relay_source_log_file": "bin.000001",
        "exec_source_log_pos": "10",
        "relay_log_file": "relay.000001",
        "relay_log_pos": "4",
        "relay_log_space": 0,
        "retrieved_gtid_set": "",
        "executed_gtid_set": "",
        "auto_position": True,
        "parallel_workers": 0,
        "parallel_type": "",
        "busy_workers": 0,
        "last_io_error": "",
        "last_sql_error": "",
        "last_io_errno": "0",
        "last_sql_errno": "0",
    }
    base.update(kw)
    return ReplicaChannel(**base)


def _info(a: int | None = 0, b: int | None = 0, *names: str) -> ReplicationInfo:
    channels = [_channel("a", a), _channel("b", b)] + [_channel(n, 0) for n in names]
    return ReplicationInfo(channels=channels)


class ViewApp(App[None]):
    """The view on the second tab, so it has no size until the tab is selected."""

    server_info: object = None

    def __init__(self, first: str = "one") -> None:
        super().__init__()
        self._first = first

    def compose(self) -> ComposeResult:
        with TabbedContent(initial=self._first):
            with TabPane("One", id="one"):
                yield Static("first")
            with TabPane("Two", id="two"):
                yield ReplicationView()
            with TabPane("Three", id="three"):
                yield InnoDbStatusView()


@pytest.fixture
def widths(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str]]:
    """The ``(width, kind)`` of every chart the Replication view draws.

    ``kind`` is ``"general"`` for the General graph and ``"channel"`` for a channel graph
    (both are ``GRAPH_HEIGHT`` rows high, so the height no longer tells them apart).
    """
    seen: list[tuple[int, str]] = []
    real_general: Callable[..., Any] = replication_graph.lag_chart
    real_channel: Callable[..., Any] = replication_graph.channel_chart

    def general(history: Any, palette: Any, width: int, *args: Any, **kwargs: Any) -> Any:
        seen.append((width, "general"))
        return real_general(history, palette, width, *args, **kwargs)

    def channel(history: Any, name: Any, palette: Any, width: int, *args: Any, **kw: Any) -> Any:
        seen.append((width, "channel"))
        return real_channel(history, name, palette, width, *args, **kw)

    monkeypatch.setattr(replication_graph, "lag_chart", general)
    monkeypatch.setattr(replication_graph, "channel_chart", channel)
    return seen


def _general_widths(seen: list[tuple[int, str]]) -> list[int]:
    return [w for w, kind in seen if kind == "general"]


def _channel_widths(seen: list[tuple[int, str]]) -> list[int]:
    return [w for w, kind in seen if kind == "channel"]


def _info_of(**lags: int | None) -> ReplicationInfo:
    """A load with one channel per keyword (``default`` is the unnamed channel)."""
    return ReplicationInfo(
        channels=[_channel("" if n == "default" else n, lag) for n, lag in lags.items()]
    )


async def _settle(pilot: Any) -> None:
    """Let the tab changes (``add_pane`` and ``remove_pane`` complete later) and draws finish."""
    for _ in range(4):
        await pilot.pause()


def _text(view: ReplicationView, widget_id: str) -> str:
    return markup_to_plain(str(view.query_one(f"#{widget_id}", Static).render()))


def _pane_ids(view: ReplicationView) -> list[str]:
    """Ids of the sub-tab panes, in tab order."""
    tabs = view.query_one("#repl-tabs", TabbedContent)
    return [str(t.id).removeprefix("--content-tab-") for t in tabs.query(ContentTab)]


def test_two_channels_banner_legend_chart_and_pages() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40))
            await _settle(pilot)
            banner = view.query_one("#repl-banner", Static)
            assert "LAGGING" in str(banner.render())
            legend = str(view.query_one("#repl-legend", Static).render())
            assert "a" in legend and "b" in legend and "3s" in legend and "40s" in legend
            chart = view.query_one("#repl-lag", Static)
            assert chart.display and "└" in str(chart.render())
            general = str(view.query_one("#repl-body", Static).render())
            assert "Facts to look at" in general and "Channels" in general
            assert "Channel 'a'" not in general  # the channel blocks are in their own tabs
            a_page = str(view.query_one("#repl-cbody-0", Static).render())
            b_page = str(view.query_one("#repl-cbody-1", Static).render())
            assert "Channel 'a'" in a_page and "Channel 'b'" not in a_page
            assert "Channel 'b'" in b_page and "Source" in b_page

    asyncio.run(go())


def test_every_graph_is_10_rows_and_the_y_axis_ends_at_40_s() -> None:
    from mydba_tui.ui import replication_graph as g

    assert (g.GRAPH_HEIGHT, g.Y_STEP) == (10, 40)
    assert not hasattr(g, "GENERAL_HEIGHT") and not hasattr(g, "CHANNEL_HEIGHT")
    assert not hasattr(g, "Y_FLOOR")

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 60)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(0, 0))
            await _settle(pilot)
            general = _text(view, "repl-lag").split("\n")
            assert len(general) == 10 + 2  # the rows and the two axis rows
            assert general[0].strip().startswith("40s")  # a flat 0 sits on a 40 s axis
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-0"
            await _settle(pilot)
            channel = _text(view, "repl-chart-0").split("\n")
            assert len(channel) == 10 + 2  # the same height as the General graph
            assert channel[0].strip().startswith("40s")

    asyncio.run(go())


def test_the_window_changes_with_the_width_and_the_interval_not_with_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The x axis window is dot columns x interval: fixed until a resize or an interval change."""

    async def go() -> None:
        app = ViewApp("two")
        app.settings = SimpleNamespace(refresh_interval=5)  # type: ignore[attr-defined]
        async with app.run_test(size=(120, 60)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(0, 0))
            await _settle(pilot)

            def axis(widget_id: str = "repl-lag") -> str:
                return _text(view, widget_id).split("\n")[-1].strip()

            width = view.query_one("#repl-lag", Static).size.width
            window = (width - 7) * 2 * 5
            assert axis().startswith(f"-{format_age(window)}") and axis().endswith("now")
            assert "~" not in axis()
            for _ in range(5):  # new samples do not change it
                view._on_fetched(_info(0, 0))
                await _settle(pilot)
            assert axis().startswith(f"-{format_age(window)}")
            history_before = list(view._rp_lag_history)

            def cycle(app_: Any) -> int:  # the real one saves the user's settings file
                app_.settings.refresh_interval = 10
                return 10

            monkeypatch.setattr(admin, "_cycle_interval", cycle)
            view.action_cycle_interval()  # the `I` key
            await _settle(pilot)
            assert axis().startswith(f"-{format_age(window * 2)}")  # a new interval, a new window
            assert view._rp_lag_history == history_before  # the history is kept
            general_axis = axis("repl-lag")
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-0"
            await _settle(pilot)
            assert axis("repl-chart-0") == general_axis  # a channel graph has the same window

    asyncio.run(go())


def test_there_is_no_note_under_the_legend_for_equal_lines() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 60)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(0, 0))  # two flat lines at 0: only the first is visible
            await _settle(pilot)
            assert not view.query("#repl-spread")
            assert "drawn apart" not in _text(view, "repl-lag")
            general = _text(view, "repl-lag").split("\n")
            assert general[11].strip() != ""  # the baseline row carries the first line

    asyncio.run(go())


def test_chart_is_drawn_at_full_width_after_the_hidden_tab_is_shown(
    widths: list[tuple[int, str]],
) -> None:
    async def go() -> None:
        app = ViewApp("one")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            chart = view.query_one("#repl-lag", Static)
            assert view.size.width == 0 and chart.size.width == 0
            view._on_fetched(_info(3, 40))
            await pilot.pause()
            assert widths == []  # no size, nothing drawn at a guessed width
            assert view._rp_chart_args is not None  # the arguments are kept
            app.query_one(TabbedContent).active = "two"
            await _settle(pilot)
            general = _general_widths(widths)
            assert general, "the chart was not drawn when the tab was shown"
            assert chart.size.width > 40
            assert general[-1] == chart.size.width
            assert min(general) == chart.size.width  # never drawn at the small minimum

    asyncio.run(go())


def test_the_chart_of_a_hidden_channel_tab_is_drawn_at_full_width_when_shown(
    widths: list[tuple[int, str]],
) -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40))
            await _settle(pilot)
            chart = view.query_one("#repl-chart-1", Static)
            assert chart.size.width == 0  # its tab is not shown
            assert _channel_widths(widths) == []  # nothing drawn at a guess
            assert view._rp_chart_args is not None
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-1"
            await _settle(pilot)
            drawn = _channel_widths(widths)
            assert drawn and chart.size.width > 40
            assert set(drawn) == {chart.size.width}
            assert "└" in str(chart.render())

    asyncio.run(go())


def test_returning_to_the_tab_draws_from_the_cache_at_full_width(
    widths: list[tuple[int, str]],
) -> None:
    """The fault: a draw from the cache while the tab was not laid out used the minimum."""

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            chart = view.query_one("#repl-lag", Static)
            await pilot.pause()
            view._on_fetched(_info(1, 2))
            await _settle(pilot)
            full = chart.size.width
            assert full > 40 and _general_widths(widths)[-1] == full
            app.query_one(TabbedContent).active = "one"
            await pilot.pause()
            widths.clear()
            view.refresh_data()  # what the tab does when it is shown again
            await pilot.pause()
            assert widths == []  # hidden: nothing drawn at a guess
            app.query_one(TabbedContent).active = "two"
            await _settle(pilot)
            assert widths and {w for w, _ in widths} == {full}

    asyncio.run(go())


def test_a_terminal_resize_draws_the_charts_again(widths: list[tuple[int, str]]) -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            chart = view.query_one("#repl-lag", Static)
            await pilot.pause()
            view._on_fetched(_info(1, 2))
            await _settle(pilot)
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-0"
            await _settle(pilot)
            channel = view.query_one("#repl-chart-0", Static)
            before = channel.size.width
            assert before > 40
            await pilot.resize_terminal(90, 50)
            await _settle(pilot)
            assert channel.size.width < before
            assert _channel_widths(widths)[-1] == channel.size.width
            view.query_one("#repl-tabs", TabbedContent).active = "repl-tab-general"
            await _settle(pilot)
            assert chart.size.width < before + 8  # drawn at the new width, not the old one
            assert _general_widths(widths)[-1] == chart.size.width

    asyncio.run(go())


def test_history_is_kept_per_channel_with_gaps() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(1, None))
            view._on_fetched(_info(2, 5, "c"))
            view._on_fetched(_info(None, 7, "c"))
            h = view._rp_lag_history
            assert h[0].lags == {"a": 1, "b": None}
            assert h[1].lags == {"a": 2, "b": 5, "c": 0}
            assert h[2].lags["a"] is None and h[2].lags["b"] == 7
            assert h[0].time <= h[1].time <= h[2].time  # the time of each load
            series = replication_graph.series_of(h, "c")
            assert series == [None, 0, 0]
            # each channel keeps its colour as others appear
            assert view._rp_palette == {"a": 0, "b": 1, "c": 2}

    asyncio.run(go())


def test_a_channel_with_no_value_leaves_the_legend_and_has_no_graph() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(1, None))
            await _settle(pilot)
            legend = str(view.query_one("#repl-legend", Static).render())
            assert "a" in legend and "b" not in legend.replace("[", "")
            # its tab has no graph, a dim note instead, and its blocks
            assert not view.query_one("#repl-chart-1", Static).display
            note = view.query_one("#repl-cnote-1", Static)
            assert note.display and "No lag value in the window." in str(note.render())
            assert view.query_one("#repl-chart-0", Static).display
            assert not view.query_one("#repl-cnote-0", Static).display

    asyncio.run(go())


def test_the_trend_arrow_is_per_channel() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(140, 60)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(1, 9))
            view._on_fetched(_info(5, 2))
            await _settle(pilot)
            body = markup_to_plain(str(view.query_one("#repl-body", Static).render()))
            row_a = next(r for r in body.split("\n") if r.strip().startswith("a ") and "5s" in r)
            row_b = next(r for r in body.split("\n") if r.strip().startswith("b ") and "2s" in r)
            assert "▲" in row_a and "▼" in row_b

    asyncio.run(go())


def test_a_new_server_clears_the_history(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Any] = []

    def fake_start(view: Any, fetch: Any, *args: Any, **kwargs: Any) -> bool:
        started.append(fetch)
        return True

    monkeypatch.setattr(admin, "_start_load", fake_start)

    async def go() -> None:
        app = ViewApp("two")
        app.server_info = first = object()
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._do_fetch()
            view._on_fetched(_info(1, 2))
            view._on_fetched(_info(2, 3))
            assert len(view._rp_lag_history) == 2
            view._rp_features.no_client_status = True
            view._do_fetch()  # same server: history and what it lacks stay
            assert len(view._rp_lag_history) == 2 and view._rp_features.no_client_status
            app.server_info = object()
            assert app.server_info is not first
            view._do_fetch()  # a new connection set: start again
            assert view._rp_lag_history == [] and view._rp_palette == {}
            assert not view._rp_features.no_client_status
            assert view._rp_client_bytes == {} and view._rp_chart_args is None

    asyncio.run(go())


def test_a_lost_connection_clears_the_history(monkeypatch: pytest.MonkeyPatch) -> None:
    err = classify(me.OperationalError("gone", errno=2013), "x")
    monkeypatch.setattr(admin, "report_view_error", lambda *a, **k: err)

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(1, 2))
            assert view._rp_lag_history
            view._on_fetch_failed(me.OperationalError("gone", errno=2013))
            assert view._rp_lag_history == [] and view._rp_client_bytes == {}

    asyncio.run(go())


def test_client_rate_needs_two_loads() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()

            def info(sent: int) -> ReplicationInfo:
                client = ReplicationClient(connection_id=4, user="cdc", host="h", bytes_sent=sent)
                return ReplicationInfo(
                    clients=[client], primary=PrimaryInfo(binlog_file="bin.000001")
                )

            first = info(1000)
            view._on_fetched(first)
            assert first.clients[0].bytes_per_second is None
            second = info(5000)
            view._on_fetched(second)
            assert second.clients[0].bytes_per_second is not None
            assert second.clients[0].bytes_per_second > 0

    asyncio.run(go())


def test_copy_text_is_the_whole_report_general_then_every_channel() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            assert view.copy_doc() is None  # nothing loaded, nothing to copy
            info = _info(3, 40)
            info.clients = [ReplicationClient(connection_id=4, user="cdc", host="h.example")]
            info.primary = PrimaryInfo(binlog_file="bin.000001")
            view._on_fetched(info)
            await _settle(pilot)
            # the active tab does not matter: G and F copy every tab
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-1"
            await _settle(pilot)
            doc = view.copy_doc()
            assert doc is not None and doc.kind == "info"
            assert doc.text.startswith("Replication\n\nLAGGING")
            assert "[bold" not in doc.text
            order = [
                doc.text.index(t)
                for t in ("Facts to look at", "Channels", "Replication Clients", "Channel 'a'")
            ]
            assert order == sorted(order)
            assert doc.text.index("Channel 'a'") < doc.text.index("Channel 'b'")
            # the copy is built from the pages the tabs show
            from mydba_tui.ui.replication_page import replication_copy_text

            trends = replication_graph.trends(view._rp_lag_history)
            assert doc.text == replication_copy_text(info, trends=trends)
            shown = {" ".join(r.split()) for r in _text(view, "repl-cbody-1").split("\n")}
            copied = {" ".join(r.split()) for r in doc.text.split("\n")}
            wanted = {"IO thread: Yes", "Auto-position: on"}
            assert wanted <= shown and wanted <= copied

    asyncio.run(go())


def test_no_statement_on_the_ui_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """The view only hands the fetch to ``_start_load``; it never reads on its own thread."""
    called: list[str] = []
    started: list[Any] = []
    monkeypatch.setattr(admin, "fetch_replication", lambda *a, **k: called.append("read"))
    monkeypatch.setattr(admin, "_start_load", lambda view, fetch, *a, **k: started.append(fetch))

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._do_fetch()
            assert started and called == []

    asyncio.run(go())


def test_keys_and_the_help_topic_do_not_change() -> None:
    keys = {b.key for b in ReplicationView.BINDINGS}
    assert {"r", "l", "i", "g", "f"} <= keys
    from mydba_tui.ui.help_topics import registered_topics

    owners = registered_topics()["administration/replication"]
    assert f"{ReplicationView.__module__}.ReplicationView" in owners


def test_keys_and_the_help_topics() -> None:
    keys = {b.key for b in ReplicationView.BINDINGS}
    assert {"r", "l", "i", "g", "f"} <= keys
    from mydba_tui.ui.help_topics import registered_topics

    topics = registered_topics()
    assert f"{ReplicationView.__module__}.ReplicationView" in topics["administration/replication"]
    assert any(
        owner.endswith("_ChannelScroll") for owner in topics["administration/replication-channel"]
    )


# --- The InnoDB Status chart had the same fault ---


def _status() -> InnoDbStatus:
    return InnoDbStatus(HistoryListInfo(length=10), TrxSummary(), DeadlockInfo())


def test_innodb_chart_is_drawn_at_full_width_after_the_tab_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []
    real = admin._render_hll_chart

    def spy(samples: list[int], width: int, *args: Any, **kwargs: Any) -> Any:
        seen.append(width)
        return real(samples, width, *args, **kwargs)

    monkeypatch.setattr(admin, "_render_hll_chart", spy)

    async def go() -> None:
        app = ViewApp("one")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(InnoDbStatusView)
            chart = view.query_one("#ist-chart", Static)
            assert chart.size.width == 0
            view._hll_samples = [1, 2, 3]
            view._render_view(_status())
            await pilot.pause()
            assert seen == []
            app.query_one(TabbedContent).active = "three"
            await pilot.pause()
            await pilot.pause()
            assert seen and chart.size.width > 40
            assert set(seen) == {chart.size.width}

    asyncio.run(go())


def _long_info() -> ReplicationInfo:
    return _info(3, 40, "c", "d", "e")


def test_the_arrow_page_home_and_end_keys_scroll_every_pane() -> None:
    """The page scrolled with the mouse only: a plain container has no scroll keys."""

    async def scroll_all_ways(pilot: Any, pane: Any) -> None:
        pane.focus()
        await _settle(pilot)
        assert pane.max_scroll_y > 0  # the page is taller than the pane
        assert pane.scroll_y == 0
        await pilot.press("down")
        await _settle(pilot)
        assert pane.scroll_y > 0
        await pilot.press("up")
        await _settle(pilot)
        assert pane.scroll_y == 0
        await pilot.press("pagedown")
        await _settle(pilot)
        assert pane.scroll_y > 1
        await pilot.press("end")
        await _settle(pilot)
        assert pane.scroll_y == pane.max_scroll_y
        await pilot.press("home")
        await _settle(pilot)
        assert pane.scroll_y == 0

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 20)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_long_info())
            await _settle(pilot)
            await scroll_all_ways(pilot, view.query_one("#repl-general"))
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-2"
            await _settle(pilot)
            await scroll_all_ways(pilot, view.query_one("#repl-sc-2"))

    asyncio.run(go())


def test_the_panes_scroll_and_the_view_does_not() -> None:
    from textual.containers import ScrollableContainer

    from mydba_tui.ui.screens.administration import _ReplicationScroll

    assert issubclass(_ReplicationScroll, ScrollableContainer)
    assert issubclass(InnoDbStatusView, ScrollableContainer)
    assert not ReplicationView.can_focus  # the focus is in a pane; the keys are the view's


def test_the_keys_work_from_a_channel_pane(monkeypatch: pytest.MonkeyPatch) -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40))
            await _settle(pilot)
            view.query_one("#repl-tabs", TabbedContent).active = "repl-ch-1"
            await _settle(pilot)
            view.query_one("#repl-sc-1").focus()
            await _settle(pilot)
            called: list[str] = []
            monkeypatch.setattr(view, "action_copy_view", lambda: called.append("copy"))
            monkeypatch.setattr(view, "action_save_view", lambda: called.append("save"))
            monkeypatch.setattr(view, "action_refresh", lambda: called.append("refresh"))
            await pilot.press("g")
            await pilot.press("f")
            await pilot.press("r")
            assert called == ["copy", "save", "refresh"]
            assert not view._live
            await pilot.press("l")
            assert view._live and called[-1] == "refresh"  # L starts live updates and loads
            monkeypatch.setattr(view, "action_cycle_interval", lambda: called.append("interval"))
            await pilot.press("i")
            assert called[-1] == "interval"
            assert app.query_one("#repl-tabs", TabbedContent).active == "repl-ch-1"

    asyncio.run(go())


# --- Sub-tabs: General and one per channel ---


def test_tabs_are_general_and_one_per_channel_with_the_channel_names() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            tabs = view.query_one("#repl-tabs", TabbedContent)
            assert _pane_ids(view) == ["repl-tab-general"]  # before the first load
            view._on_fetched(_info_of(a=1, default=0, b=2))
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general", "repl-ch-0", "repl-ch-1", "repl-ch-2"]
            labels = [
                str(tabs.get_tab(pid).label) for pid in ("repl-ch-0", "repl-ch-1", "repl-ch-2")
            ]
            assert labels == ["channel: a", "channel: default", "channel: b"]
            assert str(tabs.get_tab("repl-tab-general").label) == "General"
            assert tabs.active == "repl-tab-general"  # a load never changes the active tab

    asyncio.run(go())


def test_a_long_channel_name_is_cut_in_the_label_and_whole_inside() -> None:
    name = "replica_of_the_reporting_source_1"  # 33 characters

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(**{name: 1}))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            label = str(tabs.get_tab("repl-ch-0").label)
            assert label == "channel: " + name[:23] + "…" and len(label) == len("channel: ") + 24
            assert f"Channel '{name}'" in _text(view, "repl-cbody-0")

    asyncio.run(go())


def test_a_channel_name_is_not_read_as_markup_in_its_label() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(**{"[bold]x": 1}))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            assert str(tabs.get_tab("repl-ch-0").label) == "channel: [bold]x"

    asyncio.run(go())


def test_the_label_colour_is_the_legend_colour_and_a_theme_variable_resolves() -> None:
    """A theme variable in a tab label resolves, so no fallback to plain text is needed.

    The label is a ``Content`` styled with the channel colour (``$text-accent`` and so on);
    the screenshot shows the colour the theme gives that variable, for a tab that is not
    shown and for the one that is.
    """
    import re

    def fills(svg: str) -> dict[str, str]:
        classes = dict(re.findall(r"\.(terminal-[\w-]+-r\d+) \{ fill: (#[0-9a-fA-F]+)", svg))
        found: dict[str, str] = {}
        for m in re.finditer(r'<text class="([^"]+)"[^>]*>(channel:&#160;\w)</text>', svg):
            found[m.group(2)[-1]] = classes[m.group(1).split()[-1]].lower()
        return found

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            legend = {
                i.name: i.style
                for i in replication_graph.legend_items(view._rp_lag_history, view._rp_palette)
            }
            for pid, name in (("repl-ch-0", "a"), ("repl-ch-1", "b")):
                content = tabs.get_tab(pid).label
                assert [span.style for span in content.spans] == [legend[name]]
            variables = app.get_css_variables()
            expected = {n: variables[legend[n][1:]].lower() for n in ("a", "b")}
            assert fills(app.export_screenshot()) == expected  # not shown
            tabs.active = "repl-ch-0"
            await _settle(pilot)
            assert fills(app.export_screenshot())["b"] == expected["b"]

    asyncio.run(go())


def test_a_channel_that_appears_gets_a_tab_and_the_other_tab_stays_active() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 22)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            tabs.active = "repl-ch-1"
            await _settle(pilot)
            scroll = view.query_one("#repl-sc-1")
            scroll.focus()
            await pilot.press("pagedown")
            await _settle(pilot)
            offset = scroll.scroll_y
            assert offset > 0
            general = view.query_one("#repl-general")
            view._on_fetched(_info_of(a=1, b=3, c=4))  # a channel appears
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general", "repl-ch-0", "repl-ch-1", "repl-ch-2"]
            assert tabs.active == "repl-ch-1"  # the active tab is kept
            assert view.query_one("#repl-sc-1") is scroll  # updated in place, not rebuilt
            assert scroll.scroll_y == offset  # and so is its scroll position
            assert general is view.query_one("#repl-general")
            assert "Channel 'c'" in _text(view, "repl-cbody-2")
            assert "3s" in _text(view, "repl-cbody-1")  # the new value is in the open tab
            assert str(tabs.get_tab("repl-ch-2").label) == "channel: c"

    asyncio.run(go())


def test_a_channel_that_goes_away_loses_its_tab_and_the_other_tab_stays_active() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 22)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2, c=3))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            tabs.active = "repl-ch-0"
            await _settle(pilot)
            view._on_fetched(_info_of(a=1, b=2))  # c is gone
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general", "repl-ch-0", "repl-ch-1"]
            assert tabs.active == "repl-ch-0"
            assert not list(view.query("#repl-sc-2"))  # its pane is gone with its content
            assert tabs.active_pane is not None and tabs.active_pane.display

    asyncio.run(go())


def test_the_active_tab_that_goes_away_falls_back_to_general() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            tabs.active = "repl-ch-1"
            await _settle(pilot)
            view._on_fetched(_info_of(a=1))
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general", "repl-ch-0"]
            assert tabs.active == "repl-tab-general"
            assert tabs.active_pane is not None and tabs.active_pane.display

    asyncio.run(go())


def test_loads_in_a_row_that_add_and_remove_never_overlap() -> None:
    """``add_pane`` and ``remove_pane`` finish later: two loads at once still end right."""

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            view._on_fetched(_info_of(a=1, c=2))  # b goes, c comes, before the first is done
            view._on_fetched(_info_of(a=1, b=2, c=3))  # and b is back (its pane id again)
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general", "repl-ch-0", "repl-ch-1", "repl-ch-2"]
            tabs = view.query_one("#repl-tabs", TabbedContent)
            assert [str(tabs.get_tab(p).label) for p in _pane_ids(view)[1:]] == [
                "channel: a",
                "channel: b",
                "channel: c",
            ]

    asyncio.run(go())


def test_a_channel_that_returns_keeps_its_colour_and_pane_id() -> None:
    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            await _settle(pilot)
            view._on_fetched(_info_of(a=1))
            await _settle(pilot)
            view._on_fetched(_info_of(a=1, b=5))
            await _settle(pilot)
            assert _pane_ids(view)[-1] == "repl-ch-1"
            assert view._rp_palette == {"a": 0, "b": 1}
            assert "5s" in _text(view, "repl-cbody-1")

    asyncio.run(go())


def test_a_failed_load_that_says_no_access_removes_the_channel_tabs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    err = classify(me.ProgrammingError("denied", errno=1227), "x")
    monkeypatch.setattr(admin, "report_view_error", lambda *a, **k: err)

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            await _settle(pilot)
            assert len(_pane_ids(view)) == 3
            view._on_fetch_failed(me.ProgrammingError("denied", errno=1227))
            await _settle(pilot)
            assert _pane_ids(view) == ["repl-tab-general"]

    asyncio.run(go())


def test_every_pane_declares_its_help_topic_and_the_file_exists() -> None:
    from mydba_tui.helpsys.topics import HelpLibrary
    from mydba_tui.ui.help_topics import resolve_topic
    from tests.ui.test_help_coverage import declared_in

    library = HelpLibrary()

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info_of(a=1, b=2))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            expected = {
                "repl-tab-general": "administration/replication",
                "repl-ch-0": "administration/replication-channel",
                "repl-ch-1": "administration/replication-channel",
            }
            for pane in tabs.query(TabPane):
                topics = declared_in(pane)
                assert topics == [expected[str(pane.id)]], pane.id
                assert library.topic(topics[0]) is not None
            # F1 on the focused pane gives the topic of that pane
            view.query_one("#repl-general").focus()
            await _settle(pilot)
            assert resolve_topic(app.screen).topic_id == "administration/replication"
            tabs.active = "repl-ch-1"
            await _settle(pilot)
            view.query_one("#repl-sc-1").focus()
            await _settle(pilot)
            assert resolve_topic(app.screen).topic_id == "administration/replication-channel"

    asyncio.run(go())


def test_a_channel_has_one_colour_in_the_legend_the_summary_and_its_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from mydba_tui.ui import replication_page

    general: list[dict[str, str]] = []
    channels: dict[str, str] = {}
    real_general = replication_page.render_general
    real_channel = replication_page.render_channel

    def spy_general(info: Any, **kwargs: Any) -> str:
        general.append(dict(kwargs["styles"]))
        return real_general(info, **kwargs)

    def spy_channel(info: Any, name: str, **kwargs: Any) -> str:
        channels[name] = kwargs["styles"][name]
        return real_channel(info, name, **kwargs)

    monkeypatch.setattr(replication_page, "render_general", spy_general)
    monkeypatch.setattr(replication_page, "render_channel", spy_channel)

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 50)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40, "c"))
            await _settle(pilot)
            legend = {
                item.name: item.style
                for item in replication_graph.legend_items(view._rp_lag_history, view._rp_palette)
            }
            styles = general[-1]
            # the colours of the page are the colours of the legend, one per channel
            assert {name: styles[name] for name in ("a", "b", "c")} == legend
            assert channels == legend  # and the title of each channel tab's block
            assert len(set(styles.values())) == 3

    asyncio.run(go())


def test_switching_a_tab_moves_focus_from_a_pane_to_the_new_pane_but_not_from_the_tab_bar() -> None:
    from textual.widgets import Tabs

    async def go() -> None:
        app = ViewApp("two")
        async with app.run_test(size=(120, 40)) as pilot:
            view = app.query_one(ReplicationView)
            await pilot.pause()
            view._on_fetched(_info(3, 40))
            await _settle(pilot)
            tabs = view.query_one("#repl-tabs", TabbedContent)
            view.query_one("#repl-general").focus()
            await _settle(pilot)
            tabs.active = "repl-ch-0"  # a click on a tab, or code: the pane was in use
            await _settle(pilot)
            assert app.focused is view.query_one("#repl-sc-0")
            # with the focus on the tab bar the arrow keys go on switching tabs
            tabs.query_one(Tabs).focus()
            await _settle(pilot)
            await pilot.press("right")
            await _settle(pilot)
            assert tabs.active == "repl-ch-1"
            assert isinstance(app.focused, Tabs)

    asyncio.run(go())
