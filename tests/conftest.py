"""Shared test configuration."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Point HOME at a temporary directory for every test.

    The app writes ``~/.config/mydba/logs/sql.log`` and ``app.log`` (and reads
    settings and profiles) relative to the home directory. Without this, running
    the test suite appends test statements to the developer's real SQL log.
    """
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    return home
