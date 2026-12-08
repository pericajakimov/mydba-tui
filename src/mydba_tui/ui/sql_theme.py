"""
Custom SQL theme for TextArea widgets.

Takes the editor chrome (cursor, selection, gutter) from vscode_dark and the
token styles from ``mydba_tui.utils.sql_tokens``, the same styles the Rich views use.
"""

from __future__ import annotations

from textual.widgets._text_area import TextAreaTheme  # type: ignore[attr-defined]

from mydba_tui.utils.sql_tokens import STYLES, highlight_name

# Name used to register and reference this theme
SQL_THEME_NAME = "mydba"

# Build custom theme extending vscode_dark
_base = TextAreaTheme.get_builtin_theme("vscode_dark")
assert _base is not None

SQL_THEME = TextAreaTheme(
    name=SQL_THEME_NAME,
    base_style=_base.base_style,
    cursor_style=_base.cursor_style,
    cursor_line_style=_base.cursor_line_style,
    bracket_matching_style=_base.bracket_matching_style,
    cursor_line_gutter_style=_base.cursor_line_gutter_style,
    selection_style=_base.selection_style,
    gutter_style=_base.gutter_style,
    # One entry per token kind, from the same table the Rich views use, so SQL
    # looks the same in the editor and everywhere else.
    syntax_styles={highlight_name(kind): style for kind, style in STYLES.items()},
)
