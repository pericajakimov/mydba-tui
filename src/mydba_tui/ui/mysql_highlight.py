"""
MySQL syntax highlighter for Rich views.

The rules and styles live in :mod:`mydba_tui.utils.sql_tokens`, shared with the SQL
Workspace editor, so SQL looks the same everywhere. This module turns the
tokens into a Rich ``Text``. Executable comments (``/*!80000 ... */``) and
optimizer hints (``/*+ ... */``) have their own styles; plain comments keep the
comment style.
"""

from rich.text import Text

from mydba_tui.utils.sql_tokens import STYLES, tokenize


def highlight_mysql(sql: str) -> Text:
    """Highlight MySQL SQL text and return a Rich Text object.

    Handles all MySQL syntax including DDL, DML, procedural code, comments,
    version comments and hints, strings, quoted names, variables, functions,
    types and numbers. The returned text equals ``sql``.

    Args:
        sql: The SQL text to highlight.

    Returns:
        Rich Text object with syntax styles applied.
    """
    text = Text()
    for token in tokenize(sql):
        text.append(sql[token.start : token.end], style=STYLES.get(token.kind))
    return text


def highlight_mysql_lines(sql: str) -> list[Text]:
    """Highlight MySQL SQL and return a list of Rich Text objects, one per line."""
    full = highlight_mysql(sql)
    return list(full.split("\n"))
