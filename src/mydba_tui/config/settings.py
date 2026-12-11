"""
Application settings management.

Handles loading, saving, and accessing application settings stored
in settings.yaml. The settings file is created with defaults on first run.
"""

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from mydba_tui.config.defaults import (
    CLIPBOARD_MODES,
    DEFAULT_CLIPBOARD,
    DEFAULT_EXPORT_FORMAT,
    DEFAULT_LOG_LEVEL,
    DEFAULT_REFRESH_INTERVAL,
    DEFAULT_RESULT_FORMAT,
    DEFAULT_SQL_LOG_ENABLED,
    DEFAULT_THEME,
)
from mydba_tui.config.paths import ensure_config_dir, get_settings_path

_log = logging.getLogger("mydba.config")

# Values as last loaded or saved; ``save_settings`` compares with them to log what changed.
_last_known: dict[str, Any] | None = None


def settings_changes(old: dict[str, Any] | None, new: dict[str, Any]) -> list[str]:
    """Describe the keys whose value differs, as ``key:old->new`` (settings hold no secrets).

    Args:
        old: Earlier values, or None when nothing is known (first save).
        new: Current values.

    Returns:
        One entry per changed key, in key order; empty when nothing changed.
    """
    if old is None:
        return [f"{key}:{value}" for key, value in new.items()]
    return [f"{key}:{old.get(key)}->{value}" for key, value in new.items() if old.get(key) != value]


@dataclass(slots=True)
class Settings:
    """Application settings.

    Attributes:
        theme: Textual theme name (e.g. "textual-dark", "nord", "dracula").
        log_level: Application log verbosity (DEBUG, INFO, WARNING, ERROR). The
            ``--log-level`` command-line option overrides it for one run and is
            never written back here.
        sql_log_enabled: Whether SQL statements are written to the SQL log.
        refresh_interval: Auto-refresh interval in seconds for live
            Administration tabs (one of 5, 10, 30, 60; cycled with the I key).
        export_format: Default export format (csv, tsv, sql, jsonl).
        result_format: Table style for every table shown as text ('mysql' for bordered,
            'simple' for plain): SQL Workspace results, detail views, copied text.
        clipboard: How a copy reaches the clipboard (auto, osc52, local, off).
        format_rules: SQL formatter configuration rules.
    """

    theme: str = DEFAULT_THEME
    log_level: str = DEFAULT_LOG_LEVEL
    sql_log_enabled: bool = DEFAULT_SQL_LOG_ENABLED
    refresh_interval: int = DEFAULT_REFRESH_INTERVAL
    export_format: str = DEFAULT_EXPORT_FORMAT
    result_format: str = DEFAULT_RESULT_FORMAT
    clipboard: str = DEFAULT_CLIPBOARD
    format_rules: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.format_rules is None:
            self.format_rules = {
                "select_star_inline": True,
                "keyword_case": "upper",
                "indent_width": 2,
            }


def _clipboard_mode(value: Any) -> str:
    """The ``clipboard`` setting as one of ``CLIPBOARD_MODES`` (anything else: ``auto``)."""
    mode = str(value).strip().lower()
    if mode in CLIPBOARD_MODES:
        return mode
    _log.warning(
        "Unknown clipboard setting %r; using %s (valid: %s)",
        value,
        DEFAULT_CLIPBOARD,
        ", ".join(CLIPBOARD_MODES),
    )
    return DEFAULT_CLIPBOARD


def load_settings(path: Path | None = None) -> Settings:
    """Load application settings from disk.

    If the settings file does not exist, default settings are created
    and saved automatically.

    Args:
        path: Optional override for the settings file path.

    Returns:
        Loaded application settings.
    """
    settings_path = path or get_settings_path()

    if not settings_path.exists():
        settings = Settings()
        save_settings(settings, settings_path)
        return settings

    with settings_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    settings = Settings(
        theme=data.get("theme", DEFAULT_THEME),
        log_level=data.get("log_level", DEFAULT_LOG_LEVEL),
        sql_log_enabled=data.get("sql_log_enabled", DEFAULT_SQL_LOG_ENABLED),
        refresh_interval=data.get("refresh_interval", DEFAULT_REFRESH_INTERVAL),
        export_format=data.get("export_format", DEFAULT_EXPORT_FORMAT),
        result_format=data.get("result_format", DEFAULT_RESULT_FORMAT),
        clipboard=_clipboard_mode(data.get("clipboard", DEFAULT_CLIPBOARD)),
        format_rules=data.get("format_rules", None),
    )
    global _last_known
    _last_known = asdict(settings)
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    """Save application settings to disk.

    Creates the configuration directory if it does not exist.

    Args:
        settings: Settings instance to save.
        path: Optional override for the settings file path.
    """
    settings_path = path or get_settings_path()
    ensure_config_dir()

    lines = [
        "# mydba application settings",
        "# Edit this file to customize mydba behavior.",
        "#",
        "# theme: Visual theme for the application.",
        "#   Values: textual-dark, textual-light, nord, dracula, monokai,",
        "#           gruvbox, catppuccin-mocha, tokyo-night, solarized-light",
        f"theme: {settings.theme}",
        "",
        "# log_level: Application log verbosity.",
        "#   Values: DEBUG, INFO, WARNING, ERROR",
        "#   ERROR:   unclassified errors with a traceback, and crashes.",
        "#   WARNING: also handled errors, UI stalls, and tool limits not applied.",
        "#   INFO:    also run start and stop, connect and reconnect, screen changes with",
        "#            timing, slow or failed loads, kill, export, settings save, theme,",
        "#            and live-update changes. (default)",
        "#   DEBUG:   also every load, tab switch, worker start and finish, monitoring",
        "#            ticks, and the UI thread's stack during a stall.",
        "#   The application log never contains SQL or data. Override for one run with",
        "#   mydba --log-level LEVEL (not saved).",
        f"log_level: {settings.log_level}",
        "",
        "# sql_log_enabled: Whether executed SQL is written to the SQL log file.",
        "#   Values: true, false",
        f"sql_log_enabled: {str(settings.sql_log_enabled).lower()}",
        "",
        "# refresh_interval: Auto-refresh interval (seconds) for live Administration tabs.",
        "#   Values: 5, 10, 30, 60 (cycle in-app with the I key)",
        f"refresh_interval: {settings.refresh_interval}",
        "",
        "# export_format: Default format for data export.",
        "#   Values: csv, tsv, sql, jsonl",
        f"export_format: {settings.export_format}",
        "",
        "# result_format: Table format for every table shown as text: SQL Workspace",
        "#   results, detail views, and the text copied from them.",
        "#   Values: mysql (bordered +---+ style), simple (plain dashes)",
        f"result_format: {settings.result_format}",
        "",
        "# clipboard: Where the G key (copy) puts the text.",
        "#   mydba always keeps the text in its own clipboard (Ctrl+V pastes it inside",
        "#   mydba). The values decide what else happens:",
        "#   auto   (default) Also sends it to your terminal with the OSC 52 escape",
        "#          sequence, which sets the clipboard of the machine your terminal runs",
        "#          on (also when mydba runs on a server over ssh or AWS SSM), and writes",
        "#          it with a local tool when one works here (pbcopy on macOS; wl-copy,",
        "#          xclip or xsel on a Linux desktop). The message shows a warning when",
        "#          the terminal is known not to accept OSC 52.",
        "#   osc52  Own clipboard and OSC 52 only, no local tool. Says that your terminal",
        "#          accepts OSC 52 (iTerm2 with the access setting on, kitty, WezTerm,",
        "#          Windows Terminal). Use it when auto shows the warning by mistake.",
        "#   local  Own clipboard and the local tool only; nothing is sent to the",
        "#          terminal. Use it when mydba runs on your own machine in a terminal",
        "#          that ignores OSC 52 (macOS Terminal, GNOME Terminal).",
        "#   off    Own clipboard only; nothing leaves mydba. Use it when a program on a",
        "#          server must not write to your clipboard.",
        "#   The F key saves the same text to a file, whatever this is set to.",
        f"clipboard: {settings.clipboard}",
        "",
        "# format_rules: SQL formatter configuration (F3 in the SQL Workspace).",
        "#   select_star_inline: Keep SELECT * on one line (true/false)",
        "#   keyword_case: Keyword casing (upper, lower, preserve)",
        "#   indent_width: Spaces per indent level (integer)",
        "format_rules:",
        f"  select_star_inline: "
        f"{str((settings.format_rules or {}).get('select_star_inline', True)).lower()}",
        f"  keyword_case: {(settings.format_rules or {}).get('keyword_case', 'upper')}",
        f"  indent_width: {(settings.format_rules or {}).get('indent_width', 2)}",
        "",
    ]

    with settings_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    global _last_known
    current = asdict(settings)
    changed = settings_changes(_last_known, current)
    _last_known = current
    if changed:
        _log.info("Settings saved: path=%s changed=%s", settings_path, ",".join(changed))
