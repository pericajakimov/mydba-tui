# SQL Comments and Hints Tasks

Requirements and design approved 2026-12-08. **Done 2026-12-08** (confirmed by the user in the real app).

## Build

- [x] 1. Shared tokenizer `src/mydba_tui/utils/sql_tokens.py` (moved out of
      `ui/` so `logging` can use it without importing the UI package): kinds,
      one style table, `tokenize`, `scan_comments`, `significant_words`.
- [x] 2. `ui/mysql_highlight.py` is a thin user of `tokenize`; version comment
      markers, content as code, hints with names; plain comments unchanged;
      `--` needs whitespace after it.
- [x] 3. `ui/widgets/sql_text_area.py` (`SqlTextArea`) highlights with the same
      tokenizer; the SQL Workspace editor (`language=None`) and the read-only
      SQL area in the Object Browser use it; `ui/sql_theme.py` takes its token
      styles from the shared table.
- [x] 4. Formatter `workspace/formatting.py`: per-statement sqlglot, trailing
      version comments formatted on their own (partition layout), inner version
      comments re-anchored by token alignment, unreadable statements left as
      written and counted; `action_format_sql` uses it and notifies.
- [x] 5. `logging/sql_log.py`: no comment is removed; `///` where a `--` or `#`
      comment ends.
- [x] 6. Tests: `tests/ui/test_sql_tokens.py`, `tests/ui/test_sql_text_area.py`,
      `tests/workspace/test_formatting.py`, `tests/logging/test_sql_log.py`
      (five `test_strips_*` rewritten). 1004 tests; `make format lint typecheck
      test` pass.

## After the user confirms

- [x] 7. User tries it in the real app (editor, DDL of a partitioned table,
      hint, `Ctrl+Shift+F`, `sql.log`) and confirms or asks for changes
      (colours are constants in `utils/sql_tokens.py`).
- [x] 8. Align docs: `docs/08-sql-workspace.md` (highlighting, formatting,
      partitions, SQL log), `docs/09-rendering.md`, `docs/02-architecture.md`,
      `docs/13-configuration.md`, `docs/16-coding-standards.md` (SQL log text),
      `docs/22-credits-and-libraries.md` (tree-sitter no longer used for
      highlighting), a decision-log entry (one highlighter for every SQL view),
      `CHANGELOG.md`, `ROADMAP.md`, `docs/21-project-status.md`; mark this spec
      done.
- [x] 9. Provide the commit message.
