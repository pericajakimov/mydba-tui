"""Monitoring without a Monitoring connection samples on a worker (story 5)."""

import asyncio

from tests.ui.test_object_browser_background import Env


def test_the_fallback_sample_runs_on_a_worker_not_the_ui_thread() -> None:
    env = Env(delay=0.1, monitoring=False)

    async def go() -> None:
        async with env.app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.3)
            env.connect()
            await env.app.push_screen("monitoring")
            await pilot.pause(1.2)
            env.app.disconnect()
            await pilot.pause(0.1)

    asyncio.run(go())
    assert env.latent.calls, "the fallback sampled"
    assert env.latent.main_thread_calls() == []
