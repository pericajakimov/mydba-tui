# Performance Query Highlight Tasks

Status: **Done 2026-12-17** (all tasks done, 1704 tests pass with
`make format lint typecheck test`; the user checked the real app on a dark theme: works).
Requirements and design are approved.

Each build task ends with its tests passing. The agent never runs `make run`; the user tries the
app in task 5.

Rules while building (project notes): the UI thread sends no statement; no import of
`mydba_tui.logging` from `config/`; tests have no async plugin (use `asyncio.run` with `run_test`
as in `tests/ui/test_admin_details.py`); no timing assertions. `make format` also reformats
Markdown code blocks: after it runs, check `git status` and revert unrelated `.md` changes
(`git checkout -- .kiro/specs/_archive docs/coding-standards.md`, nothing broader).

## Build

- [x] 1. **Helper.** Add `sql_display_cell(value, limit)` to `src/mydba_tui/ui/mysql_highlight.py`
      as in design 4.1: empty and `NULL` go to `styled_display_cell`; otherwise collapse
      whitespace, cut to `limit` characters plus `…`, then `highlight_mysql`. Tests
      `tests/ui/test_sql_display_cell.py`, design section 6 tests 1 to 4 (collapse, cut and
      ellipsis, cut inside a string or comment, empty and `NULL` unchanged).
- [x] 2. **Declaration and cell building.** In `src/mydba_tui/ui/screens/administration.py`:
      `PerfGridView.sql_columns: tuple[str, ...] = ()`, `TopQueriesView.sql_columns = ("query",)`
      (`FullScansView` inherits it), and `_row_cells` builds the listed columns with
      `sql_display_cell(value, _PERF_CELL_TRUNCATE)` and every other cell as today (design 4.2).
      Test 5 of design section 6: the `query` cell has SQL spans, a number cell keeps its style,
      a view with no `sql_columns` gives the same cells as before, raw row and `_row_key`
      unchanged.
- [x] 3. **Quality gates.** `make format lint typecheck test`. Check `git status` for unrelated
      reformatted `.md` files and revert only those. All gates pass.
- [x] 4. **Help and docs.** Align `src/mydba_tui/help/administration/performance-top-queries.md`
      and `performance-full-scans.md` (one line each, `**Note:**`, as design section 7),
      `docs/administration.md`, `CHANGELOG.md` (unreleased 0.10.0), `ROADMAP.md` (status cell, the
      **Now** block, test count), and mark requirements, design and this file done. Done after the
      user has tested (task 5).

## The user's check

- [x] 5. **Real app, dark theme only.** The user runs `make all`, opens Administration,
      Performance, Top Queries and Full Scans, and checks: the `query` column is coloured,
      readable on the cursor row and on the zebra stripes, columns keep their width, `R` and the
      live refresh still work, Enter opens the detail, `G` copies the plain text. If the text is
      hard to read, the spec is closed as ➖ (requirements, decision 4) and the code is
      reverted. Light themes are not checked (spec `sql-highlight-themes`).

## Order and size

Tasks 1 and 2 touch different files but 2 uses 1, so they run in order. The whole build is small
(about 20 lines of code and 5 tests): it is built in the chat session, not as a workflow.
