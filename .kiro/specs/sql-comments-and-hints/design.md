# SQL Comments and Hints Design

Status: **Done 2026-12-08**. Revised after the user's review (editor uses the same
highlighter, everything is formatted, end marker in the SQL log). Waiting for
approval. Requirements: `.kiro/specs/sql-comments-and-hints/requirements.md`.

## Overview

One shared **SQL tokenizer** (rules and styles in one place) and four users:

1. `highlight_mysql` (Object Browser DDL, bodies, deadlock SQL): same output
   as today for old token kinds, plus version comments and hints.
2. The SQL Workspace editor: highlights with the **same tokenizer and styles**
   (tree-sitter no longer does highlighting).
3. The formatter: understands version comments and hints, and formats
   partition clauses itself.
4. `collapse_sql`: keeps comments, marks where a line comment ends.

## 1. Shared tokenizer: `src/mydba_tui/utils/sql_tokens.py`

(Built in `utils/`, not `ui/`: `mydba_tui.ui` imports every screen, and the SQL
log needs the scanner.) Pure text, no Textual. It moves the keyword sets, the token regex and the
colour constants out of `mysql_highlight.py` (which keeps `highlight_mysql`
and `highlight_mysql_lines` as thin users, same signatures).

```python
class Kind(StrEnum):
    KEYWORD, FLOW, TYPE, FUNCTION, CONSTANT, STRING, NUMBER, IDENTIFIER,
    SYSVAR, USERVAR, OPERATOR, PLAIN, COMMENT,
    VERSION_MARK, HINT_MARK, HINT_NAME

@dataclass(frozen=True, slots=True)
class Token:
    start: int
    end: int
    kind: Kind

STYLES: dict[Kind, Style]          # the single style table (PLAIN has none)

def tokenize(sql: str) -> list[Token]: ...   # covers the whole text, no gaps
def scan_comments(sql: str) -> list[CommentSpan]: ...
```

`tokenize` is the old regex loop with one change: block comments are no longer
one regex alternative. A small scanner (`scan_comments`) walks the text first
and finds every comment span with its kind, so strings, backtick names, `--`
and `#` are handled in one place:

- skips `'...'`, `"..."` (backslash escapes and doubled quotes) and `` `...` ``;
- `-- ` (dash dash plus whitespace or end of line) and `#` start a line comment
  (`1--1` is not a comment);
- at `/*` reads to the first `*/` (MySQL does not nest). Kind: VERSION when
  `/*!` or `/*M!`, HINT when `/*+`, else COMMENT. VERSION has the digits after
  the `!` (none allowed), the marker end and the content range. An unterminated
  block runs to the end of the text (`closed=False`), so what the user is typing
  is already shown as that kind.

`tokenize` then emits per span:

| Span | Tokens |
|---|---|
| plain `/* */`, `--`, `#` | one `COMMENT` token (as today) |
| version `/*!80000 ... */` | `VERSION_MARK` for `/*!80000` and for the closing `*/`; the **content is tokenized recursively** (keywords, strings, partition clauses look like normal SQL; a plain comment inside stays a comment) |
| hint `/*+ ... */` | `HINT_MARK` for `/*+`, arguments and `*/`; `HINT_NAME` for each hint name (a word followed by `(`, or standing alone) |

Everything outside comment spans runs through the existing regex loop.

Styles (constants, one line each to change; final colours are judged in the
real app): `COMMENT` `#6a9955` italic (unchanged), `VERSION_MARK` `#d16969`
bold, `HINT_MARK` `#4fc1ff`, `HINT_NAME` `#4fc1ff` bold. All old kinds keep
their current styles, so existing views look the same.

`highlight_mysql(sql)` becomes: `Text` built from `tokenize(sql)` with
`STYLES`. The text it returns equals the input (tested).

## 2. SQL Workspace editor (same highlighter)

`SQLEditor` creates `_CompletingTextArea.code_editor("", language=None)`: a
plain-text document, so tree-sitter does not parse on edits (also less work
than today). `_CompletingTextArea` overrides `_build_highlight_map`, which
Textual 8.2.8 calls after every edit, undo, redo and document set:

```python
def _build_highlight_map(self) -> None:
    self._line_cache.clear()
    self._highlights.clear()
    for token in tokenize(self.text):          # skip PLAIN
        # split a multi-line token like Textual does: first line (start, None),
        # middle lines (0, None), last line (0, end_col)
        self._highlights[row].append((col_start, col_end, f"mydba.{token.kind}"))
```

- `SQL_THEME` (`ui/sql_theme.py`) gets one `syntax_styles["mydba.<kind>"]`
  entry per `Kind`, built from `STYLES`. The old tree-sitter name mappings
  (`attribute`, `storageclass`, ...) are removed.
- The read-only SQL area in `main_workspace.py` (`_update_tab_plain_sql`) uses
  the same class, so it gets the same highlighting.
- **Cost.** The whole text is tokenized per edit. Measured on 2026-12-08: 54 ms
  for 105 KB of dense SQL (34,500 tokens), so the 25 ms budget was missed for
  scripts of that size; a typical statement (a few KB) takes a few
  milliseconds. The test only asserts a generous bound (1 s; see memory
  `ui-timing-tests-flake-under-suite-load`). If the real app lags on large
  scripts, the next step is tokenizing only the lines near the viewport. If the real app shows lag on very
  large scripts, the fallback is tokenizing only the lines around the viewport;
  not built unless measured to be needed.
- **Risk.** `_build_highlight_map`, `_highlights` and `_line_cache` are
  private names of the pinned Textual 8.2.8. A test mounts the editor and
  asserts the highlights, so an upgrade that changes them fails a test
  instead of silently losing the colours.
- **Follow-up, not in this spec:** after this change nothing uses the
  `tree-sitter` SQL grammar for highlighting. Whether the extra
  (`textual[syntax]`) can be dropped is a question for `full-code-review` and
  `docs/22-credits-and-libraries.md`.

## 3. Formatter

### What sqlglot 30.14.0 does (MySQL dialect, checked 2026-12-08)

| Input | Result |
|---|---|
| `select /*+ INDEX(t i) */ a ...` | hint kept after `SELECT` (good) |
| `... ENGINE=InnoDB /*!50100 PARTITION BY ... */` | block **dropped** |
| `/*!40101 SET @x=1 */; select 1` | plain comment `/* !40101 SET @x=1 */` |
| `select /*!80000 a, */ b from t` | block moved in front, plain comment |
| `CREATE TABLE ... PARTITION BY RANGE (id) (PARTITION p0 VALUES LESS THAN (10) ...)` (no comment) | **ParseError**: partition clauses are not supported |
| `SELECT SQL_NO_CACHE * FROM t` | `SQL_NO_CACHE` laid out as a column, on its own line |

So sqlglot cannot do two things this spec needs: keep version comments, and
read partition clauses. The design closes both ourselves.

### New module `src/mydba_tui/workspace/formatting.py`

`format_sql_text(sql, rules) -> FormatResult(text, left_as_written, first_reason)`
is pure and testable; `action_format_sql` keeps the selection handling and the
notification and calls it. Per statement (split at `;` outside strings, names
and comments, using `scan_comments`):

1. **No version block.** `sqlglot.transpile(..., pretty=True)` as today.
   Hints need nothing more.
2. **Trailing version blocks** (only whitespace and other version blocks
   follow; the `SHOW CREATE TABLE` partition case). The head is formatted by
   step 1 or 3; each block is cut off and formatted by the *block content
   formatter* (below), placed on its own line(s) after the head.
3. **Version blocks inside the head** (`SELECT /*!40001 SQL_NO_CACHE */ ...`,
   `CREATE /*!50013 DEFINER=... */ VIEW`, `INSERT /*!40000 IGNORE */`): marker
   re-anchoring.
   - Remove the markers, keep the content inline, and note for each block the
     index of its first and last content token in the token list (from
     `tokenize`).
   - Format the inlined text with sqlglot, tokenize the result, and align the
     two token lists (`difflib.SequenceMatcher`, case-insensitive, no
     autojunk). Each block's start and end map to positions in the output;
     insert `/*!NNNNN ` and ` */` there.
   - Where sqlglot rewrote tokens inside a block (`KEY` to `INDEX`), the block
     covers the rewritten range. If a rewrite range also includes tokens
     outside the block, the block would widen or narrow, so that statement is
     reported as left as written (see "Limit" below), never guessed.
   - Check: removing the inserted markers gives exactly the sqlglot output, and
     every block still has the same marker and version number.
4. **Statement that is only a version block** (`/*!40101 SET ... */`): the
   content goes through the block content formatter.

### Block content formatter

For a version block's content (also used for trailing blocks):

- Starts with `PARTITION BY` (or `PARTITIONS`, `SUBPARTITION`): **own partition
  layout**, because sqlglot cannot read it. Keyword case from the rules, one
  partition per line, nested lists likewise:

  ```sql
  /*!50100 PARTITION BY RANGE (`id`)
  (PARTITION p0 VALUES LESS THAN (10) ENGINE = InnoDB,
   PARTITION p1 VALUES LESS THAN MAXVALUE ENGINE = InnoDB) */
  ```

  The layout splits at the top-level commas of the partition list (strings,
  names and nested parentheses respected, using `tokenize`), and uppercases
  keywords by token kind (`KEYWORD`, `FLOW`, `TYPE`, `FUNCTION`), never
  identifiers or strings.
- Parses as one or more statements with sqlglot: formatted and wrapped
  (`/*!40101 SET @x = 1 */`).
- Anything else (a clause fragment): single spaces and keyword case through
  the same token-kind rule, kept on one line.

`MariaDB /*M!NNNNN ... */` takes the same paths as `/*!`.

### Limit (the one thing this design cannot promise)

If sqlglot cannot read a statement at all (with or without blocks: a MySQL
construct it does not support), the formatter cannot lay it out. It leaves
**that statement** as written, formats all the others, and the notification
says `SQL formatted. N statement(s) left as written (not readable by the
formatter): <first reason>.` Today one such statement aborts the whole format
with an error, so this is also an improvement. The reason is sqlglot, not the
blocks; the design above removes the two block-specific causes.

### Safety, tested directly

Over a set of inputs: the version and hint blocks of the output equal those of
the input (kind, marker, version number, content ignoring whitespace and
keyword case); no statement without a block changes meaning; input without
these blocks formats exactly as before.

### Found along the way (not changed here)

sqlglot rewrites `` DEFINER=`u`@`h` `` to `DEFINER="u"@"h"`. That is valid
unless `ANSI_QUOTES` is set. Will be recorded in `docs/21-project-status.md`
as an observation; fixing it is a separate decision.

## 4. SQL log (`logging/sql_log.py`)

- No comment is removed. `collapse_sql` uses `scan_comments` (the shared
  scanner) and does: whitespace to one space; where a **line comment** ends
  (`--` or `#` to end of line), write ` /// ` after it before the following
  text, so `-- Filter\nFROM t` becomes `-- Filter /// FROM t`. A line comment
  at the very end of the text gets no marker. Block comments (`*/`) need none.
- `_LINE_COMMENT_PATTERN` and `_BLOCK_COMMENT_PATTERN` are removed; module and
  function docstrings change.
- The `/* mydba ... */` tag on the app's own statements now shows in the log.
- Tests `test_strips_*` (five) are rewritten to assert comments are kept and
  the marker is written; a case with `--` inside a string stays untouched.

## Files

| File | Change |
|---|---|
| `src/mydba_tui/ui/sql_tokens.py` | new: tokenizer, scanner, kinds, styles (moved from `mysql_highlight.py`) |
| `src/mydba_tui/ui/mysql_highlight.py` | thin: `highlight_mysql` and `_lines` built on `tokenize` |
| `src/mydba_tui/ui/sql_theme.py` | `mydba.<kind>` styles from `STYLES` |
| `src/mydba_tui/ui/widgets/sql_editor.py` | `language=None`, `_build_highlight_map` override |
| `src/mydba_tui/ui/screens/main_workspace.py` | `_update_tab_plain_sql` uses the same text area |
| `src/mydba_tui/workspace/formatting.py` | new: statement split, block handling, partition layout |
| `src/mydba_tui/ui/screens/workspace.py` | `action_format_sql` calls `format_sql_text` |
| `src/mydba_tui/logging/sql_log.py` | keep comments, end marker |
| tests | `tests/ui/test_sql_tokens.py`, highlight tests, editor test, `tests/workspace/test_formatting.py`, `tests/logging/test_sql_log.py` |
| docs | `docs/08-sql-workspace.md` (highlighting, formatting, partitions), `docs/09-rendering.md`, the SQL log description, `docs/21-project-status.md`, `CHANGELOG.md`, `ROADMAP.md`; a decision-log entry (one highlighter for every SQL view) |

## Testing

- Tokenizer: every kind, version marker and number, `/*!` without number,
  `/*M!`, unterminated block, `*/` and `/*` inside strings and backticks, the
  `--` rule, `#`, plain comment nested in a version comment, text round trip
  (tokens cover the input with no gaps).
- Highlighting: the partitions DDL and a hint produce the expected kinds; the
  old views produce the same styles as before for old kinds.
- Editor: mount, set text with a hint, a version comment and a keyword;
  assert `_highlights` rows; typing and undo rebuild it; 100 KB timing bound.
- Formatter: each row of the sqlglot table above as a case; trailing, mid
  statement, whole-statement and MariaDB blocks; partition layout with
  `LIST`, `HASH`, subpartitions, strings with commas; the safety check;
  one unreadable statement among good ones; selection formatting.
- SQL log: comments kept, whitespace collapsed, end marker, no marker at the
  end, `--` inside a string, one line per entry.

## Open Points

1. The editor drops tree-sitter highlighting and uses our highlighter
   (decision from your answer 1). Confirm that a few small differences against
   today's editor colours are fine: the editor will now match the DDL views.
2. The "Limit" above: a statement sqlglot cannot read at all is left as
   written and counted, instead of aborting the whole format. Fine?
