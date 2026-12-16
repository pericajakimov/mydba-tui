# Schema Details Tasks

Status: **Built 2026-12-16** (tasks 1 to 11 done, 1473 tests pass with
`make format lint typecheck test`; tasks 12 and 13 are the user's real-app checks). Requirements and design are approved. The three open
points of the design are decided as proposed: pattern grants on the schema page only, the load
starts with the graph build, the Aurora check is done by the user in the last task.

Each build task ends with its tests passing. `make format lint typecheck test` runs at the end of
every task from 5 on. The agent never runs `make run`; the user tries the app in task 13.

Rules while building (project notes): attribute names on screens start with `_sd_` or `_cp_` and
are grepped against Textual's names first; no `on_*` handler in a mixin; no import of
`mydba_tui.logging` from `config/`; the UI thread sends no statement; tests mount the real view
with `run_test` (no async plugin); timing tests must not assert on elapsed time.
`make format` also reformats Markdown code blocks: after it runs, check `git status` and revert
unrelated `.md` changes.

## Build

- [x] 1. **Statements.** Six files in `src/mydba_tui/sql/browser/`: `schema_details.sql`,
      `schema_details_legacy.sql`, `schema_engines.sql`, `schema_top_tables.sql`,
      `schema_autoinc.sql`, `schema_grants.sql` (header comment as the other files: what it
      returns, called from, columns in order). Run each against the local server with the
      `mysql` client (read only) and check the column order and types. Test
      `tests/sql/test_schema_sql_files.py` (as the existing SQL file tests, if any): files
      load through `load_sql`, no placeholder is left, column count per file is fixed.
- [x] 2. **Data model and reader.** `src/mydba_tui/services/schema_details.py`: dataclasses of
      design section 4, `Features`, `load_schema_details(connection, features)` with the
      fallbacks (errno 1054 and 1146 to the legacy header, 1064 to no largest tables), soft
      sections with `classify`, `checkpoint()` between statements, `log_sql` per statement,
      rows read by position. Tests `tests/services/test_schema_details.py` with a fake
      connection: several schemas in one result, empty schema, no tables, fallback run and
      remembered, no window functions, failing grants, failing autoinc, failing engines,
      cancel at a checkpoint, decimal `max_value`.
- [x] 3. **Auto increment usage and pattern grants.** In the same module: `AutoIncUsage.usage`,
      `SchemaDetailsCache.grants_for(schema)` with the pattern match of design section 6
      (exact, `%`, `_`, `\_`, `\%`, case by `lower_case_table_names`, GLOBAL once, order).
      Tests `tests/services/test_schema_grants_match.py` and usage cases (tinyint to bigint,
      signed and unsigned, the 80 % and 95 % edges).
- [x] 4. **Shared formatting.** Move `_format_bytes` from `ui/screens/main_workspace.py` to
      `utils/format.py` (imported by the screen, same output); extract the table tab's grants
      table into `grants_table_markup(grants)` in `ui/schema_view.py`; `_render_grants_tab`
      calls it. Tests: same output as before for the table tab (existing tests stay green) and
      a test that the table tab and the schema page give the same table for the same rows.
- [x] 5. **Page builder and copy text.** `ui/schema_view.py`: `render_schema(entry, cache, now)`
      and `schema_copy_text(...)` from one list of pairs and table blocks; sections of design
      7.1 (sections left out when empty, soft failure line, `No tables.`, share of server,
      usage marks with the words warning and critical, byte counts in the copy). Tables use
      `table_rich` and `table_text` (`result_format`). Tests `tests/ui/test_schema_view.py`:
      every section present and absent, alignment, marks at 80 and 95 %, copy equals screen
      text without markup, long names, a server without encryption and read-only columns.
- [x] 6. **Screen life cycle.** In `main_workspace.py`: `_sd_*` state, `_start_schema_details`,
      done and fail with the epoch check, start in `_refresh_on_show` and in `action_refresh`,
      reset in `_reset_content_panel`, `_show_schema` for a schema node (states ready, loading,
      error, idle, not in cache), redraw of the shown page when the load ends, `_SchemaPage`
      declared with `@help_topic("browser/schema", fallback="browser/panel")`, `copy_doc`
      and `copy_loads` for the page. Tests `tests/ui/test_schema_details_screen.py`: select
      while loading, after loading, after a failed load, after `R`, schema not in the cache,
      selecting sends no statement (a fake connection counts), copy waits for the load.
- [x] 7. **Logging.** The load line carries `rows=` and `statements=N`; a `Schema details`
      INFO line at start and end with the number of schemas and the duration; no SQL text or
      grants in `app.log` (redaction check). Test with `caplog`.
- [x] 8. **Help.** `help/browser/schema.md` (three parts, callout words, tables, keys),
      update `help/browser/panel.md` (tree level table, `R`), `related` links from
      `browser/table-general` and `browser/table-grants`. The help coverage and content tests
      pass; read the text against the code once more (rule of `help-content.md`).
- [x] 9. **Docs.** `docs/06-object-browser.md`: "Schema View" section, the cache life cycle,
      the statements and the pattern-grants note; Navigation text. `docs/16-coding-standards.md`
      only if a rule is added. `docs/17-decision-log.md`: a new MDBA entry for the details cache
      (read once for all schemas after connect, refreshed with `R`).
- [x] 10. **Check against the local server (read only).** A script run (not part of the
      tests) or `mysql` client runs the five statements again on the final files; record the
      statement count and duration from `app.log` for a connect and for `R`, and the memory of
      the cache for 16 schemas, in `design.md` section 13 (results). Also run the statements on
      a server with many tables if one is available (the 8 GB schema is the biggest local one).
- [x] 11. **Quality gate.** `make format lint typecheck test`; revert unrelated `.md` changes
      from `make format`; `git status` shows only files of this spec.

## Verification by the user

- [x] 12. **Real app, local.** The user connects, selects schemas (user schema, `mysql`,
      `information_schema`, an empty one), presses `R`, copies with `G` and saves with `F`, and
      checks the Grants section and the auto increment list against a table with a small
      `int` column.
- [x] 13. **Real app, Aurora over SSH.** (Not run: the user confirmed the page on the local server; the Aurora check stays a note for the 1.0 test round.) The user connects to the Aurora cluster, reads the
      statement count and the duration in `app.log`, checks that the Grants section works (or
      shows the error text) and that the first Monitoring tick is not noticeably late. If it is,
      the load moves after the first tick (design risk 3). Results are written to `design.md`
      section 13.

## Close

- [x] 14. **Docs aligned.** `README.md` (feature list), `ROADMAP.md` (item marked done),
      `CHANGELOG.md` (`[Unreleased]`), `docs/21-project-status.md` (Active Spec, Completed Specs,
      item 9 done, backlog counts, health snapshot), `docs/06-object-browser.md`; spec status
      lines marked done; help topics checked.
- [x] 15. **One commit message** for code, tests, help and docs, in the format of
      `.kiro/steering/workflow.md`. The agent does not commit.

## Notes for `small-improvements` (later, from this spec)

- The auto increment usage in the table General tab (reuse `AutoIncUsage` and the limit table).
- Pattern grants (`mysql.db` patterns) on the table Grants tab.
