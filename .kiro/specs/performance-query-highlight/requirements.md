# Performance Query Highlight Requirements

Status: **Done 2026-12-17** (approved 2026-12-17; the `sql_theme.yaml` file is discussed in the spec `sql-highlight-themes`). Version 0.10.0 Insight. Size S.
Feasibility report: `.agents/tasks/performance-query-highlight/report.md` (verdict: GO with
limits, 2026-12-17).

## Goal

The `query` column of the Administration, Performance grids shows the SQL with the same
colours as everywhere else in the app, so a DBA finds the statement faster in a list of 200
rows.

This started as an idea. It is built only because it is cheap. If the real screen shows a
problem that cannot be fixed inside this spec (see decision 4), the spec is closed as ➖.

## Findings (checked in the code on 2026-12-17)

- The grid is `PerfGridView(LiveTableView)` in `ui/screens/administration.py`, a Textual
  `DataTable` whose cells are Rich `Text`. `TopQueriesView` (tab Top Queries) and
  `FullScansView` use it.
- `PerfGridView._row_cells` cuts every value to `_PERF_CELL_TRUNCATE = 60` characters plus
  `…` and passes it to `styled_display_cell`, which colours number-like text only.
- `highlight_mysql(sql) -> Text` (`ui/mysql_highlight.py`, tokens in `utils/sql_tokens.py`) is
  the one SQL highlighter. The detail screens already use it.
- The `query` column comes from `sys.statement_analysis` (`sql/admin/perf/statement_analysis.sql`,
  `LIMIT 200`), already shortened by the `sys` view to about 64 characters.
- The cell text is not used for sorting, copy (`G`), export, filter or the row key; those use
  the raw row strings.
- Measured: about 0.04 ms per cell, about 8 ms for 200 rows. About 190 ms if the 60 character
  cut were removed.

## Decisions

1. **Reuse `highlight_mysql`.** No second highlighter, no new colours, no new setting. The
   grid uses the same SQL colour scheme as the rest of the app: the built-in colours, or the
   user's own colours if they have set them in the optional file `~/.config/mydba/sql_theme.yaml`
   (described in `docs/configuration.md`). This spec does not change that file or its format.
2. **Only the SQL text column** of the Performance grids is highlighted. Numbers, schema
   names and every other column stay as they are.
3. **The 60 character cut stays.** It is what keeps the cost small and the column narrow.
4. **Light themes are out of scope.** The SQL colour scheme is known not to read well on
   light themes; this is the same everywhere SQL is shown and is handled by the new roadmap
   spec `sql-highlight-themes`. This spec does not look at light themes. The user checks the
   result on a dark theme only; if the cursor row or the zebra stripes make the text hard to
   read there, the spec is closed as ➖.
5. **Cell building stays on the UI thread.** It is CPU only and sends no statement.

## Requirements

### R1. Highlighted query cell

- R1.1 In `TopQueriesView` and `FullScansView` the `query` cell is the statement text
  highlighted with `highlight_mysql`.
- R1.2 Before highlighting, whitespace and line breaks are collapsed to single spaces, then
  the text is cut as today (60 characters plus `…`).
- R1.3 A cut inside a string or comment must not fail; the rest of the cell takes that
  token colour. An empty or `NULL` value shows as it does today.
- R1.4 All other columns are built exactly as today.

### R2. Nothing else changes

- R2.1 The row key, the filter, `G` copy, export and the detail screen (Enter) use the raw
  values and behave as today.
- R2.2 Cursor, zebra stripes, column widths, right alignment of numbers and the live refresh
  keep working as today.
- R2.3 No statement is sent and no new thread or timer is added; refresh time grows by about
  8 ms for 200 rows.

### R3. Documentation and help

- R3.1 The help topic of Top Queries (`help/administration/performance-top-queries.md`, and
  the Full Scans topic if it describes the column) says the query is highlighted and cut.
- R3.2 `docs/administration.md`, `CHANGELOG.md` and `ROADMAP.md` are aligned.

## Out of scope

- Light theme colours and theme-aware SQL colours (spec `sql-highlight-themes`).
- A wider cut, or reading the full digest text in the grid.
- Highlighting in other grids (Process List, Transactions, locks); they can follow the same
  helper later if wanted.

## Open points

1. Does any other `PerfGridView` subclass have a SQL text column? The feasibility report
   checked Top Queries and Full Scans only. The design checks the others and lists them; the
   default is to include only a column that holds SQL.
2. Where does the helper live (`renderers/table.py` next to `styled_display_cell`, or next to
   `highlight_mysql`)? The design decides.
