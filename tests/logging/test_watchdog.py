"""UI-thread stall detector."""

import ast
import threading
import time
from collections.abc import Callable
from pathlib import Path

from mydba_tui.logging import watchdog
from mydba_tui.logging.watchdog import StallWatchdog


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_one_start_and_one_end_per_stall(applog: Callable[[], str]) -> None:
    clock = Clock()
    dog = StallWatchdog(label=lambda: "last_screen=workspace last_nav=pop", clock=clock)
    dog.beat()
    # Responsive: nothing is logged.
    for _ in range(5):
        clock.now += 0.1
        dog.beat()
        dog.check(clock.now)
    assert "UI stall" not in applog()
    # The UI thread stops answering for 0.6 s (several checks while it is stuck).
    for _ in range(12):
        clock.now += 0.05
        dog.check(clock.now)
    clock.now += 0.1
    dog.beat()
    dog.check(clock.now)
    dog.check(clock.now)
    text = applog()
    assert text.count("UI stall started") == 1
    assert text.count("UI stall ended") == 1
    assert "[WARNING]" in text
    assert "last_screen=workspace last_nav=pop" in text
    assert "total_ms=7" in text  # 0.7 s from the last beat to the one that came back


def test_stack_is_logged_at_debug_and_repeated(applog: Callable[[], str]) -> None:
    clock = Clock()
    dog = StallWatchdog(clock=clock)
    dog._ui_thread_id = threading.get_ident()
    dog.beat()
    for _ in range(25):  # 1.25 s of stall
        clock.now += 0.05
        dog.check(clock.now)
    text = applog()
    assert text.count("UI thread stack:") >= 2
    assert "test_stack_is_logged_at_debug_and_repeated" in text


def test_thread_runs_and_stops(applog: Callable[[], str]) -> None:
    dog = StallWatchdog(poll_s=0.01)
    scheduled: list[tuple[float, object]] = []
    dog.start(lambda seconds, cb: scheduled.append((seconds, cb)))
    assert scheduled == [(watchdog.HEARTBEAT_S, dog.beat)]
    assert any(t.name == "mydba-watchdog" and t.daemon for t in threading.enumerate())
    dog.stop()
    time.sleep(0.05)
    assert not any(t.name == "mydba-watchdog" for t in threading.enumerate())


def test_module_imports_no_database_or_widget_code() -> None:
    source = Path(watchdog.__file__).read_text(encoding="utf-8")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = ("connection", "services", "ui", "textual", "mysql")
    for name in imported:
        parts = name.split(".")
        assert not any(p in forbidden for p in parts), name


def test_blocked_ui_thread_in_the_real_app_logs_one_stall(applog: Callable[[], str]) -> None:
    import asyncio

    from mydba_tui.app import MyDBAApp

    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.5)
            assert "UI stall" not in applog()  # responsive: no line
            time.sleep(0.6)  # block the UI thread
            await pilot.pause(0.5)

    asyncio.run(go())
    text = applog()
    assert text.count("UI stall started") == 1
    assert text.count("UI stall ended") == 1
    assert not any(t.name == "mydba-watchdog" for t in threading.enumerate())
