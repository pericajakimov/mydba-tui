# SQL Comments and Hints Requirements

Status: **Done 2026-12-08** (built and confirmed by the user). Questions answered 2026-12-08; stories 7 (formatter) and 8 (SQL
log) added; story 4 (same highlighting everywhere), 7 (format everything) and 8
(end marker) tightened after the design review. Waiting for the user's approval
of the requirements and the design.

## Goal

In MySQL, some `/* ... */` blocks are not comments. The server executes them:

- **Version comments** (executable comments): `/*!80000 ... */`,
  `/*!50100 PARTITION BY ... */`, `/*!40101 SET ... */`. The server runs the
  content when its version is at least the number. `SHOW CREATE TABLE` uses
  them, for example for the partitions part of a DDL.
- **Optimizer hints**: `/*+ INDEX(t idx) */`, `/*+ MAX_EXECUTION_TIME(1000) */`.
  They change the plan.
- **MariaDB** variant: `/*M!100100 ... */` (executable on MariaDB only).

Today `highlight_mysql` paints every `/* ... */` as a comment (dim), so a DBA
reads real code as if it were a note. The goal is to show these blocks as what
they are, and keep plain comments looking like comments.

## Findings (checked in the code on 2026-12-08)

- There are two highlighters:
  1. `highlight_mysql` in `src/mydba_tui/ui/mysql_highlight.py`: a regex
     tokenizer returning a Rich `Text`. Its first alternative,
     `block_comment` (`/\*[\s\S]*?\*/`), swallows every block and uses the
     `_C_COMMENT` style. It is used by the Object Browser DDL, trigger,
     routine and view bodies (`main_workspace.py`: `_update_tab_sql`,
     `_update_tab_with_body`, triggers tab) and the deadlock SQL in
     Administration.
  2. The SQL Workspace editor and `_update_tab_plain_sql` use a Textual
     `TextArea` with `language="sql"` (tree-sitter) and the `mydba` theme in
     `src/mydba_tui/ui/sql_theme.py`. There, comment nodes are styled by the
     theme as comments, again with no difference for `/*! */` and `/*+ */`.
- The partitions example: `SHOW CREATE TABLE` on a partitioned table ends with
  `/*!50100 PARTITION BY RANGE (...) (PARTITION p0 VALUES LESS THAN (10) ENGINE = InnoDB, ...) */`.
  It is shown fully dim today.
- `tag_sql` in `services/sql_loader.py` prepends a `/* mydba ... */` tag to
  the app's own statements. That one is a real comment and must stay one.
- `logging/sql_log.py` removes all `/* */` blocks from logged SQL. That also
  removes executable comments and hints from the SQL log, so a logged
  statement can differ from what ran. Decided: stop stripping (story 8).
- `workspace/session_state.py` already knows that an executable comment is
  not a plain comment (returns `UNKNOWN`); its behaviour is not part of this
  spec.

## User Stories and Acceptance Criteria

### 1. Version comments are shown as code
As a DBA, I want `/*!NNNNN ... */` blocks shown as code with a visible marker,
so that I do not skip the partitions or other clauses a server will execute.

- WHEN SQL contains `/*!` followed by an optional version number THEN the
  highlighter SHALL show the opening marker (`/*!80000`) and the closing `*/`
  in a marker style, and the content between them highlighted as normal SQL
  (keywords, strings, identifiers, numbers).
- The marker style SHALL be different from the comment style and from every
  other token style, and readable on the supported themes.
- WHEN the content holds a nested plain comment THEN that comment SHALL still
  show as a comment.
- WHEN `/*!` has no version number (`/*! ... */`) THEN it SHALL be treated the
  same way.

### 2. Optimizer hints are shown as hints
As a DBA, I want `/*+ ... */` shown as an optimizer hint, so that I notice a
statement that forces a plan.

- WHEN SQL contains `/*+ ... */` THEN the highlighter SHALL show it in a hint
  style, different from comments and from version comments. Hint names (for
  example `INDEX`, `MAX_EXECUTION_TIME`, `NO_RANGE_OPTIMIZATION`) SHALL stand
  out from the arguments.
- A hint is recognised only directly after `SELECT`, `INSERT`, `UPDATE`,
  `DELETE`, `REPLACE` or `/*+` in a position the server accepts; elsewhere
  `/*+ ... */` is a plain comment to the server. See open question 2.

### 3. Plain comments stay comments
- `/* ... */`, `-- ...` and `# ...` SHALL look as today (dim comment style).
- `--` without a following space or control character is not a comment in
  MySQL (`1--1` is `1 - -1`). The highlighter SHALL follow the MySQL rule
  (`--` plus whitespace or end of line).
- The `/* mydba ... */` tag on the app's own statements SHALL show as a
  comment.
- A `*/` inside a string or a backtick name SHALL not end a comment, and
  `/*` inside a string SHALL not start one (already true for strings that
  appear first; to be covered by tests).

### 4. The same highlighting everywhere
As a DBA, I want SQL to look the same in the editor and in every view, so that
code I copy from a view into the editor (see backlog item `sql-copy`) looks the
same and I find what I look for at a glance.

- The SQL Workspace editor SHALL use the same highlighter as `highlight_mysql`:
  the same token rules and the same styles for every kind of token (keywords,
  functions, types, strings, numbers, names, variables, plain comments, version
  comments, hints), not only for the new ones. One definition of the rules and
  styles, used by both.
- Typing SHALL stay responsive (budget in the design).

### 5. One shared definition
As a maintainer, I want one place that decides what a version comment and a
hint are.

- The recognition rules (patterns and the three styles) SHALL live in one
  module used by `highlight_mysql` and by the editor theme or overlay.
- New SQL views get the behaviour by using `highlight_mysql`.

### 6. Copy and export unchanged
- Only the display changes. Text copied, exported or sent to the server SHALL
  stay exactly as it is.

### 7. The formatter handles these blocks
As a DBA, I want `Ctrl+Shift+F` to format SQL that holds version comments and
hints without damaging it.

Checked on 2026-12-08 with sqlglot 30.14.0 (MySQL dialect): hints survive, but
version comments do not. `/*!50100 PARTITION BY ... */` after `CREATE TABLE`
is **dropped**, `/*!40101 SET ... */` becomes the plain comment
`/* !40101 SET ... */` (the content no longer runs), and
`select /*!80000 a, */ b` is moved in front of the statement.

- WHEN the SQL holds `/*+ ... */` THEN the formatter SHALL keep the hint
  right after its keyword.
- WHEN the SQL holds `/*! ... */` (or `/*M! ... */`) THEN the formatter SHALL
  keep the block executable and in its place, and SHALL format its content
  where that is possible.
- The formatter SHALL format SQL that holds these blocks as fully as SQL
  without them: statement layout, keyword case, partition clauses, and the
  content of the blocks (decision 2026-12-08: no "left as written" for the
  presence of a block, anywhere in a statement).
- The formatter SHALL never drop, move to another place, or turn into a plain
  comment any of these blocks, and SHALL never widen or narrow the part of the
  statement a block covers.
- A statement that the parser (sqlglot) cannot read at all, with or without
  blocks, is the one case the formatter cannot lay out. It SHALL then be left
  as written, the rest of the text SHALL still be formatted, and the
  notification SHALL say how many statements were left and why (today one such
  statement stops the whole format).

### 8. The SQL log keeps the statement as sent
As a DBA, I want `sql.log` to show the statement as it ran, including
executable comments and hints.

- `collapse_sql` SHALL NOT remove any comment (`/* */`, `--`, `#`). It keeps
  collapsing whitespace so that an entry is one line.
- Where a line comment (`-- ...` or `# ...`) ends, the collapsed line SHALL
  show an end marker (` /// `, decision 2026-12-08), so the reader sees where
  the comment stops and the SQL goes on. Block comments need no marker.
- This replaces the earlier rule that stripped comments (tests
  `test_strips_*` in `tests/logging/test_sql_log.py` change).
- The `/* mydba ... */` tag the app puts on its own statements will now show
  in the log; that is accepted.

## Out of Scope

- Evaluating the version number against the connected server (greying out a
  block the server would skip). Could be a later step.
- Validating hint names or hint syntax.
- Changes to the theme palette beyond the new styles, and to `settings.yaml`.

## Decisions (user, 2026-12-08)

1. **Styles:** as proposed: version comment markers in the keyword purple
   family with the content highlighted normally; hints in a distinct colour
   with bold hint names; plain comments unchanged.
2. **Hint position:** simple. Every `/*+ ... */` is shown as a hint.
3. **Formatter:** these blocks are formatted too, not left alone (story 7).
4. **SQL log:** keeps everything as sent, no stripping (story 8).
5. **MariaDB `/*M!NNNNN ... */`:** treated like a version comment.

## Open Questions

None.
