# Performance Query Highlight Design

Status: **Done 2026-12-17** (built as designed; confirmed by the user in the real app).
Requirements: `.kiro/specs/performance-query-highlight/requirements.md` (approved 2026-12-17).

## 1. Summary

`PerfGridView` gets a class attribute `sql_columns`, the names of the columns that hold
SQL text. `_row_cells` builds those cells with a new helper, `sql_display_cell`, instead of
`styled_display_cell`. The helper collapses whitespace, cuts the text like today, and runs
`highlight_mysql`. Every other cell, the row key, the filter, copy and the drill-down are
untouched. No statement, no thread, no new setting.

| Part | Where | What |
|---|---|---|
| Helper | `src/mydba_tui/ui/mysql_highlight.py` | `sql_display_cell(value, limit)` (new) |
| Declaration | `ui/screens/administration.py` | `PerfGridView.sql_columns = ()`; `TopQueriesView.sql_columns = ("query",)` |
| Cell building | `ui/screens/administration.py` | `PerfGridView._row_cells` |
| Help | `src/mydba_tui/help/administration/performance-top-queries.md`, `performance-full-scans.md` | One line each |

## 2. Findings (checked in the code on 2026-12-17)

1. **Open point 1: which views have a SQL column.** The `PerfGridView` subclasses are
   `TopQueriesView`, `FullScansView` (a subclass of `TopQueriesView`), `UsersPerfView`,
   `HostsPerfView`, `WaitsPerfView`, `IoPerfView`, `TablesPerfView`, `IndexesPerfView` and
   `MemoryPerfView`. I read the SQL file of each grid fetch. Only `statement_analysis.sql`
   (Top Queries) and `statements_with_full_table_scans.sql` (Full Scans) select `query`, the
   statement text. The others hold users, hosts, event names, file paths, table and index names,
   or counters (`user_summary.sql` has `statements`, a count). No other `LiveTableView` is in the
   Performance tab. Process List, Transactions and Locks are other Administration sections and
   stay out of scope. **Included: Top Queries and Full Scans, column `query`.** Because
   `FullScansView` extends `TopQueriesView`, one declaration on `TopQueriesView` covers both.
2. **`_row_cells` is the only place that builds the grid cells** (`administration.py`, about
   line 3981). It gets a row of raw strings, applies the `_PERF_CELL_TRUNCATE = 60` cut, and calls
   `styled_display_cell`. The row has the same order as `self._grid.columns`.
3. **`highlight_mysql(sql)` returns a new `Text` whose plain text equals the input**, built from
   `tokenize` tokens. The tokenizer is shared with the editor, which highlights unfinished SQL, so
   a cut inside a string or comment is an input it already meets. A test pins this (section 6).
4. **`align_cell` returns the same `Text` for a left-aligned column and a copy (`justify="right"`)
   for a numeric one.** The `query` column is text, so it is not numeric and the cell goes to the
   `DataTable` as built. A copy would also leave the spans intact.
5. **Column width is by text.** `_sync_alignment` decides alignment from `Text.plain` of the cells
   (`numeric_columns`); `DataTable` measures a `Text` cell by `cell_len` of its plain text. Spans do
   not change either. The plain text of the new cell is the collapsed, cut string, never longer than
   `_PERF_CELL_TRUNCATE + 1` characters, so the column is as wide as today at most (collapsing
   whitespace can only make it shorter).
6. **Who reads the cells.** Only `LiveTableView._render_table` (`add_row`) and `_sync_alignment`.
   `LiveTableView.copy_doc` reads `cell.plain`, but `PerfGridView.copy_doc` overrides it and uses
   the raw row and `self._grid.columns`. `_row_key` and `_matches` use the raw row strings, and
   `_row_dict` (Enter, open in Workspace) also uses the raw row. Nothing else reads the cell objects.
7. **Import direction.** `ui/*` imports `renderers/*`, never the other way (no `renderers` module
   imports from `mydba_tui.ui`). I found no memory-notes file in the repository, so I checked this
   in the code: `renderers/table.py` imports only `re`, `datetime`, `decimal` and `rich`.

## 3. Decisions

**Helper location (open point 2): `ui/mysql_highlight.py`.** The helper needs `highlight_mysql`.
Putting it in `renderers/table.py` would make `renderers` import from `ui` (a reverse dependency)
or move the highlighter. In `mysql_highlight.py` the helper sits next to the one function it wraps,
and `administration.py` already imports from `ui`. `styled_display_cell` is left alone. The helper
has no import from `mydba_tui.logging` and no Textual import.

**Declaration: a class attribute, by column name.** `sql_columns: tuple[str, ...] = ()` on
`PerfGridView`; `TopQueriesView` sets `("query",)`. Names, not positions, because the grid columns
are discovered at runtime from the SQL result and the two views have the same first column today
but the name is what is documented in the SQL files. Considered and rejected: a boolean flag per
view (cannot name the column) and a per-cell callback (more code for no gain).

**Cut and collapse.** Collapse first, then cut, so that the 60 characters hold SQL and not
line breaks. The cut value is the same as today: the first `_PERF_CELL_TRUNCATE` characters plus
`…`.

## 4. The change

### 4.1 Helper

```python
def sql_display_cell(value: str, limit: int) -> Text:
    """A one-line, highlighted grid cell for SQL text, cut to ``limit`` characters plus ``…``.

    Whitespace and line breaks collapse to single spaces. An empty or ``NULL`` value is
    built by ``styled_display_cell``, as the other cells show it.
    """
    if not value or value == "NULL":
        from mydba_tui.renderers.table import styled_display_cell

        return styled_display_cell(value)
    one_line = " ".join(value.split())
    if len(one_line) > limit:
        one_line = one_line[:limit] + "…"
    return highlight_mysql(one_line)
```

A value that is only whitespace collapses to `""`; `highlight_mysql("")` returns an empty `Text`,
so that case needs no branch. The empty and `NULL` branch exists because `styled_display_cell`
shows `NULL` in the grey italic NULL style; the helper must not colour it as a keyword. It calls
`styled_display_cell(value)` for those two inputs so the look stays exactly as today (import
inside the function, as `_row_cells` does now).

### 4.2 `_row_cells`

```python
def _row_cells(self, item: object) -> list[Text]:
    from mydba_tui.renderers.table import styled_display_cell
    from mydba_tui.ui.mysql_highlight import sql_display_cell

    row: list[str] = item  # type: ignore[assignment]
    sql_idx = {i for i, name in enumerate(self._grid.columns) if name in self.sql_columns}
    cells: list[Text] = []
    for i, value in enumerate(row):
        if i in sql_idx:
            cells.append(sql_display_cell(value, _PERF_CELL_TRUNCATE))
            continue
        text = value if len(value) <= _PERF_CELL_TRUNCATE else value[:_PERF_CELL_TRUNCATE] + "…"
        cells.append(styled_display_cell(text))
    return cells
```

The set is built once per row from at most 13 names; if it matters it moves out of the loop over
rows, but the cost is far below the highlighter (about 0.04 ms per cell, report measured). A view
with `sql_columns = ()` builds exactly the cells it builds today.

### 4.3 What the cell does in the grid

- `Text` is built fresh per refresh, never mutated afterwards. `align_cell` either returns it as
  is or copies it.
- Cursor and zebra: `DataTable` paints the row style under the `Text` spans. Spans set only a
  foreground colour, so the cursor and zebra backgrounds still show. Legibility of the colours on
  them is the one thing not verified (section 8).
- Row key, filter, `G`, export, Enter: raw strings, unchanged (finding 6).

## 5. Error handling and edge cases

| Case | Behaviour |
|---|---|
| Empty value, `NULL` | Same cell as today (`styled_display_cell`) |
| Only whitespace or line breaks | Collapses to `""`; empty cell |
| Cut inside a string, comment or quoted name | `tokenize` colours the rest as that token; no exception. Pinned by a test |
| `query` column not in the result (a server version without it) | `sql_idx` is empty, plain cells as today |
| `highlight_mysql` raises | Not expected (pure function over a string). Not caught: a swallowed error would hide a tokenizer bug. A failure in `_render_table` already shows as the view's load error path |
| Very long value | Cut before highlighting; cost bounded (about 8 ms per 200 rows) |

No input is read from the user: values come from the server result as strings.

## 6. Tests

No timing assertions. The repo has no async pytest plugin; UI tests use `asyncio.run(go())` with
`run_test`, as in `tests/ui/test_admin_details.py`.

`tests/ui/test_sql_display_cell.py` (pure, no app; next to `tests/ui/test_sql_tokens.py`):

1. `test_collapses_whitespace_and_keeps_the_text`: input with line breaks and tabs gives
   `plain == " ".join(value.split())`, and the keyword `SELECT` has a span style.
2. `test_cuts_like_the_grid_and_adds_the_ellipsis`: a 100 character statement gives 60 characters
   plus `…`; one of exactly 60 has no ellipsis.
3. `test_cut_inside_a_string_or_comment_does_not_fail`: `'abc ...` and `/* x ...` cut inside the
   token return a `Text` whose plain text ends in `…`.
4. `test_empty_and_null_are_unchanged`: `""` and `"NULL"` equal `styled_display_cell` for the same
   input (same plain text and spans).

`tests/ui/test_administration.py` (or the same new file; cells need only the class, no app):

5. `test_perf_row_cells_highlight_only_the_sql_column`: a `TopQueriesView` with `_grid` set to
   columns `query, db, exec_count` and one row; the `query` cell has SQL spans, the `exec_count`
   cell has the number style as before, and a `PerfGridView` subclass with no `sql_columns` gives
   the same cells as before. The raw row and `_row_key` are asserted unchanged. If a bare widget
   cannot be built outside an app, the test uses `run_test` as in `test_admin_details.py`.

`make format lint typecheck test` must pass.

## 7. Docs and help

- `src/mydba_tui/help/administration/performance-top-queries.md`: say in `## Using this view` that
  the `query` column is highlighted like SQL elsewhere, shown on one line and cut to about 60
  characters; Enter shows the full text. Add the callout `**Note:**`.
- `src/mydba_tui/help/administration/performance-full-scans.md`: the same line, if the page
  describes the column.
- `docs/administration.md`: the Performance, Top Queries and Full Scans part.
- `CHANGELOG.md`: an entry under the unreleased 0.10.0 section.
- `ROADMAP.md`: status cell of this spec and the **Now** block.
- Not changed: `docs/configuration.md`, `sql_theme.yaml` and its format (spec
  `sql-highlight-themes`).

The help tests (`tests/helpsys/test_content.py`, `tests/ui/test_help_coverage.py`) check that the
files are valid; whether the text is true is a manual check.

## 8. Not verified

- The look on a dark theme (cursor row, zebra stripes): the UI was not run. The user checks it in
  the real app. If the text is hard to read, the spec is closed as ➖ (requirements, decision 4).
- Light themes: out of scope (spec `sql-highlight-themes`).
- The full `DataTable` paint cost with spans. The report timed only the highlighter.
- Whether a bare `TopQueriesView()` can be built outside an app for test 5 (the fallback is
  stated there).

## 9. Files

| File | Change |
|---|---|
| `src/mydba_tui/ui/mysql_highlight.py` | Add `sql_display_cell` |
| `src/mydba_tui/ui/screens/administration.py` | `sql_columns` on `PerfGridView` and `TopQueriesView`; `_row_cells` |
| `tests/ui/test_sql_display_cell.py` | New, tests 1 to 5 |
| `src/mydba_tui/help/administration/performance-top-queries.md`, `performance-full-scans.md` | One line each |
| `docs/administration.md`, `CHANGELOG.md`, `ROADMAP.md` | Aligned |
