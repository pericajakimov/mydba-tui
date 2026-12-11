# SQL Workspace

## Purpose

The SQL Workspace is the primary environment for writing, executing, and reviewing SQL statements.

It is designed to preserve the familiar workflow of the traditional MySQL client while providing the editing capabilities expected from a modern SQL editor.

The SQL Workspace is intended to become the place where a DBA spends most of the interactive session.

---

# Design Goals

The SQL Workspace should:

- Feel familiar to MySQL users.
- Support efficient SQL editing.
- Preserve execution history.
- Display results in a readable format.
- Support large SQL scripts.
- Support multiple result sets.
- Integrate naturally with the Object Browser.
- Never hide executed SQL.

---

# Workspace Layout

The workspace consists of two primary areas.

```
+---------------------------------------------------------------+
| SQL Editor                                                    |
|                                                               |
| SELECT ...                                                    |
|                                                               |
+---------------------------------------------------------------+

| Result #1                                                     |
|                                                               |
| ...                                                           |
|                                                               |
+---------------------------------------------------------------+

| Result #2                                                     |
|                                                               |
| ...                                                           |
|                                                               |
+---------------------------------------------------------------+
```

The SQL editor remains at the top of the workspace.

Executed results are appended below the editor in chronological order.

---

# SQL Editor

The editor supports:

- Multi-line editing
- Syntax highlighting
- Standard text selection
- Copy and paste
- Undo and redo
- Scrolling
- Large SQL scripts

The editor should behave predictably and remain responsive for large scripts.

---

# SQL Execution

The SQL Workspace follows the execution model used by Microsoft SQL Server Management Studio (SSMS).

Execution is controlled by a single command.

If text is selected:

- Execute only the selected text.

If nothing is selected:

- Execute the entire editor contents.

This behavior should remain consistent throughout the application.

---

# Multiple Statements

The workspace supports execution of multiple SQL statements.

Statements are executed sequentially.

Results appear in the same order as execution.

---

# Multiple Result Sets

If a statement produces multiple result sets, they are displayed one after another.

Each result set has its own header.

Execution order is preserved.

---

# Result History

Results remain visible after execution.

Executing another query appends new results below the previous ones.

The workspace therefore acts as a session history.

Results remain available until:

- The application exits.
- The workspace is explicitly cleared.

---

# Query Cancellation

A statement runs on the SQL Workspace's own connection (`mydba [sql workspace]`,
your session), so the rest of the tool stays usable while it runs.

Press `F9` to cancel the running statement. `mydba` sends `KILL QUERY` for your
session from its UI connection, without a confirmation, skips the remaining
statements of the batch, and shows "Statement cancelled" in the results.
`Ctrl+C` is not used for cancel: in the editor it copies the selection.

In single-connection mode (the server refused extra connections) `mydba` opens a
short-lived connection just for the `KILL QUERY`, like the `mysql` client. If
the server refuses that too, it says so and you wait for the statement to
finish.

Query timeouts continue to be managed by MySQL session settings of your
session.

## Leaving the Workspace during a run

You can leave the SQL Workspace while a statement runs (to browse, watch
Monitoring, or look at the Process List). When you leave, a message tells you
that the statement keeps running and that you will be told when it is done. The
results appear in the Workspace when it finishes.

When it finishes (or fails, or is cancelled) while you are on another screen, a
message appears on whatever screen is open. It does **not** disappear by itself:
it stays until you dismiss it with `Ctrl+N` (on any screen, also inside the
editor), so you still see it when you come back hours later from a long export. If you are in the Workspace when it finishes, the results
are right there and no message is shown.

## Session ID

The status bar shows your session ID (`SQL session #123`, the MySQL connection
ID), updated after a reconnect. It matches the `Id` in the Process List, where
the session is marked `▶`.

## Current database

The editor's autocomplete uses the database of your session: after
`USE other_db` the completion offers `other_db`'s objects. `mydba` follows it
from the statements you run, without asking the server: `USE name` sets it, and
statements that cannot change it (`SELECT`, DML, `SHOW`, `SET`, `CALL`, most DDL)
leave it. Only after a statement that could change it in a way the client cannot
tell (`DROP DATABASE`, an unknown keyword, or `USE` on a server with
`lower_case_table_names = 2`) does it send one `SELECT DATABASE()` at the end of
the batch.

---

# SQL Files

The workspace allows loading SQL files from disk.

A simple file browser is used for file selection.

Loaded files replace the current editor contents.

---

# Syntax Highlighting

SQL displayed in the editor uses syntax highlighting.

The objective is to improve readability rather than introduce visual decoration.

Formatting should remain consistent with the rendering used throughout the application.

The editor uses the same highlighter as every other place that shows SQL (the DDL views, routine and trigger bodies, the Administration details). One tokenizer and one style table (`utils/sql_tokens.py`) serve both, so SQL looks the same in the editor and in the views, and code copied from a view looks the same in the editor.

Executable comments and hints are code, not notes, and are shown differently from plain comments:

- **Version comments** `/*!80000 ... */` (and MariaDB `/*M!100100 ... */`) run on servers of that version or newer. `SHOW CREATE TABLE` uses them for the partitions part of a DDL. The opening marker (`/*!80000`) and the closing `*/` have their own style (red-pink, bold); the content between them is highlighted as normal SQL.
- **Optimizer hints** `/*+ ... */`: the marker and arguments are blue, the hint names (`INDEX`, `MAX_EXECUTION_TIME`, ...) are bold.
- **Plain comments** (`/* */`, `-- `, `#`) keep the comment style. `--` is a comment only when whitespace follows it, as in MySQL (`1--1` is arithmetic).

---

# SQL Formatting

The workspace provides automatic SQL formatting via `F3`.

Autocomplete never waits for the server: it answers from what it already has (keywords and the data cached so far) and the schema and object names are read in the background on first use; the popup refreshes when they arrive.

Behavior:

- If text is selected, only the selected text is formatted.
- If nothing is selected, the entire editor contents are formatted.

The formatter uses the MySQL dialect and produces:

- Uppercased keywords (configurable)
- Indented clauses (SELECT, FROM, WHERE, JOIN on separate lines)
- Proper alignment of subqueries and conditions
- One statement per block, separated by blank lines

Configurable rules in `settings.yaml`:

```yaml
format_rules:
  select_star_inline: true   # Keep SELECT * on one line
  keyword_case: upper        # upper, lower, or preserve
  indent_width: 2            # Spaces per indent level
```

The formatter is powered by sqlglot with MySQL dialect awareness (`workspace/formatting.py`).

sqlglot drops or damages version comments and cannot read partition clauses, so the formatter handles them itself:

- Optimizer hints stay right after their keyword.
- A version comment at the end of a statement (the `PARTITION BY` part of a DDL) is formatted on its own: keywords in the chosen case, one partition per line, sub-partitions nested.
- A version comment inside a statement (`SELECT /*!40001 SQL_NO_CACHE */ ...`) stays around the same tokens after the statement is laid out.
- A version comment that is a whole statement (`/*!40101 SET ... */`) has its content formatted.
- A block is never dropped, moved to other tokens, or turned into a plain comment.
- A statement sqlglot cannot read at all is left as written; the other statements are still formatted, and the notification says how many were left and why.

---

# Result Rendering

Query results are displayed as formatted tables.

The renderer should support:

- Horizontal scrolling
- Vertical scrolling
- Wide result sets
- Large result sets

The presentation should remain readable even in narrow terminal windows.

---

# Vertical Output

The workspace supports vertical result display similar to the MySQL client's `\G` output.

Field names are right-aligned to the separator.

Example:

```
*************************** 1. row ***************************

             id: 123
           name: Example
         status: ACTIVE
     created_at: 2025-01-01 12:00:00
```

Vertical output is intended for:

- Wide rows
- JSON columns
- Inspection of individual records

---

# JSON Rendering

JSON values displayed in vertical output are automatically formatted.

Requirements:

- Proper indentation
- Syntax highlighting
- Consistent formatting
- Scrollable output

The renderer should make complex JSON documents easy to inspect without collapsing sections.

---

# EXPLAIN Support

Dedicated shortcuts provide quick access to query execution plans.

Supported execution modes:

- EXPLAIN (Tree)
- EXPLAIN FORMAT=JSON
- EXPLAIN ANALYZE

The SQL editor contents are used as the input.

The resulting plans are displayed using the standard rendering engine.

---

# Export

Query results may be exported after execution.

Supported formats:

- CSV
- TSV
- SQL INSERT
- JSONL

The export operation acts on the selected result set.

---

# Large Exports

Large exports are initiated before query execution.

Instead of displaying rows in the workspace, query output is redirected directly to the selected export file.

The workspace displays:

- Execution status
- Number of exported rows
- Execution time
- Destination file path

This avoids consuming unnecessary memory while exporting large datasets.

---

# SQL Logging

Every SQL statement executed from the workspace is recorded in the SQL log.

The SQL log contains only SQL statements together with execution timestamps and execution duration.

Statements are logged as sent: comments, version comments (`/*!80000 ... */`) and hints (`/*+ ... */`) are kept, because they change what runs. Whitespace is collapsed so an entry is one line, and `///` is written where a `--` or `#` comment ends, so the reader sees where the comment stops and the SQL goes on (`-- comment /// SELECT 1`).

No Python logging messages appear in the SQL log.

---

# Autocomplete

SQL autocomplete triggers automatically while typing (after 2+ characters).

Completion sources:

- MySQL keywords (context-aware: only statement starters at the beginning)
- MySQL built-in functions (200+)
- MySQL data types
- Schema names (all schemas on the server)
- Tables, views, procedures, functions from the current database
- Objects from a specific schema after typing `schema_name.`

Behavior:

- Popup appears below the cursor (or above if near the editor bottom)
- Tab or Enter accepts the highlighted suggestion
- Up/Down arrows navigate the list
- Esc dismisses the popup
- Typing continues to filter results in real-time
- Space is added automatically after keywords (not after object names)

The metadata cache is built on first trigger and reused within the session.

---

# Session Lifetime

The SQL Workspace belongs to the current application session. Its contents are
not persisted to disk and are not restored after restarting the application.
This intentionally matches the workflow of the traditional MySQL client.

## Session Log

Query execution, EXPLAIN, and direct export write to a session log stored under
`~/.config/mydba/logs/sessions/` with owner-only permissions. The log is created
lazily on the first execution and persists while you move between the Object
Browser and the SQL Workspace.

The log is deleted on a clean exit (F10) unless you explicitly save it
(`F2`, then `G`).

## Reconnect and profile changes

The lifetime of the editor contents and session log depends on how the
connection changes:

- **Reconnect to the same endpoint (`F2`, then `X`)** — a fresh MySQL session
  against the same host, port, and user. The editor contents and session log are
  **preserved**; only server metadata (schema tree, autocomplete cache) is
  reloaded. Server-side session state (open transaction, session variables,
  temporary tables) is reset, and `mydba` tells you so. The SQL Workspace
  connection is never reconnected automatically.
- **Switching to a different profile endpoint** — treated as a new work
  session. The session log is rotated (the old one removed unless saved) and the
  editor and results are cleared.

---

# Keybindings

Every key is listed in [`23-key-reference.md`](23-key-reference.md). The
SQL Workspace uses plain function keys; they work whichever panel has focus.

| Key | Action |
|-----|--------|
| F1 | Help for this screen (empty for now) |
| F2 | More actions menu |
| F3 | Format SQL (selected text or all) |
| F4 | Switch focus (editor / results); in a full-screen view it restores the split |
| F5 | Run SQL (selected text or all) |
| F6 | Explain menu: tree, JSON, analyze |
| F7 | Editor full screen (press again to restore) |
| F8 | Results full screen (press again to restore) |
| F9 | Cancel the running statement |
| F10 | Exit application |
| Ctrl+S | Save SQL file |
| Ctrl+O | Open SQL file |
| Esc | Back to Object Browser |

## The `F2` menu

A letter picks an item (either case), or `Up` / `Down` and `Enter`; `Esc`
closes it.

| Letter | Action |
|---|---|
| E | Export last result set |
| D | Direct export (stream to file) |
| L | Clear results |
| R | Cycle row display limit (the menu shows the current one) |
| G | Save session log |
| X | Reconnect (same profile) |
| B A M C | Go to the Object Browser, Administration, Monitoring, Connections |

## The `F6` menu

`T` EXPLAIN (tree), `J` EXPLAIN FORMAT=JSON, `A` EXPLAIN ANALYZE. `Enter` takes
the highlighted one (the tree). Like `F5`, it uses the selected text, or the
whole editor when nothing is selected.

## Full-screen editor and results

`F7` hides the results so the editor fills the screen; `F8` hides the editor so
the results fill it. The hidden part stays as it is (text, undo history,
results). From one full-screen view the other key goes straight to the other
view, and `F4` or the same key again returns to the split. A statement run
while the results are hidden shows a message when it finishes (it stays until
`Ctrl+N`); the view does not change by itself, `F8` shows the results.

## Editing keys

The editor is a normal text editor: `Ctrl+Z` undo, `Ctrl+Y` redo, `Ctrl+X`
cut, `Ctrl+C` copy, `Ctrl+V` paste, `Ctrl+A` select all, `Home` / `End` line
start and end, `Tab` indent. Cut with no selection cuts the line. Format, a file
load and a query sent from another screen are each one undo step. `Ctrl+V`
pastes what was copied inside `mydba`; use the terminal's own paste for text
copied elsewhere. `F4`, not `Tab`, leaves the editor.

## Copy and save
In the editor, `Ctrl+G` copies the SQL (the selection, or all of it) and `Ctrl+S`
saves it to a file. With the results focused, `G` copies them as shown (the
statements, the tables in the `result_format` style, the summaries, with the blank
lines of the screen) and `F` saves them to a file; `G` and `F` type letters while
the editor has focus. The `F2` menu has the same actions for the part that had focus.
The statement in each result block is highlighted like the editor. The editor has
focus whenever the Workspace is shown (the results when they are full screen), and the
focused part has the theme's focus frame.

---

# Design Principles

The SQL Workspace follows these principles:

- Familiar SQL workflow.
- Keyboard-first operation.
- Predictable execution.
- Persistent session history.
- Readable output.
- Excellent support for large SQL statements.
- Transparent SQL execution.
- Simple, focused user experience.