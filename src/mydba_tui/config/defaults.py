"""
Default configuration values.

These constants define the initial settings used when no configuration
file exists. They represent sensible defaults for a first-time user.
"""

# Application defaults
DEFAULT_THEME = "textual-dark"
"""Default visual theme (Textual built-in theme name)."""

DEFAULT_LOG_LEVEL = "INFO"
"""Default application log level."""

DEFAULT_SQL_LOG_ENABLED = True
"""Whether SQL logging is enabled by default."""

DEFAULT_REFRESH_INTERVAL = 5
"""Default auto-refresh interval in seconds (for live Administration tabs)."""

REFRESH_INTERVAL_CHOICES = (5, 10, 30, 60)
"""Selectable auto-refresh intervals (seconds), cycled with the interval key."""

DEFAULT_EXPORT_FORMAT = "csv"
"""Default export format."""

DEFAULT_RESULT_FORMAT = "mysql"
"""Default result table format: 'mysql' (bordered) or 'simple' (plain)."""

DEFAULT_CLIPBOARD = "auto"
"""Default clipboard mode (see ``CLIPBOARD_MODES``)."""

CLIPBOARD_MODES = ("auto", "osc52", "local", "off")
"""Accepted values of the ``clipboard`` setting."""

DEFAULT_PROFILE_GROUPS = (
    ("DEV", "green"),
    ("QA", "#5cacee"),
    ("STAGE", "#ff8c00"),
    ("PROD", "red"),
)
"""Default profile groups as (name, colour), in display order."""
