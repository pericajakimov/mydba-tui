# Schema Details Design

Status: **Done 2026-12-16** (confirmed by the user in the real app; results and changes in section 13).
Requirements: `.kiro/specs/schema-details/requirements.md` (approved 2026-12-16).

## 1. Summary

Details of every schema are read once after the connection is up, by one background
load of five aggregate statements, and kept in memory (the *schema details cache*).
Selecting a schema node draws the page from the cache and never sends a statement.
`R` clears the cache and reads again.

| Part | Where | What |
|---|---|---|
| Statements | `src/mydba_tui/sql/browser/schema_*.sql` (six files, five run) | Aggregates for all schemas |
| Reader | `src/mydba_tui/services/schema_details.py` (new) | Runs the statements, returns plain data (`SchemaDetailsCache`) |
| Page builder | `src/mydba_tui/ui/schema_view.py` (new) | Pure: cache entry to Rich markup and to copy text |
| Screen | `ui/screens/main_workspace.py` | Starts the load, holds the cache, draws on selection |
| Help | `src/mydba_tui/help/browser/schema.md` (new) | Topic `browser/schema` |

`main_workspace.py` is already about 2000 lines, so the reader and the page builder are
new modules and the screen only gets the life cycle code.

## 2. Findings that shaped the design

All checked on 2026-12-16 on a local MySQL 8.4.10 (16 schemas, 376 tables, one table of
8 GB), read only.

1. **One statement can carry the whole schema header.** `schemata` LEFT JOIN a
   `GROUP BY table_schema` derived table of `tables`, and small derived tables for routines,
   events and triggers, gives one row per schema with sizes, counts, partitioned tables, the
   three facts and the create and update times. It took 0.14 s for all 16 schemas (cold).
2. **`schemata_extensions` and `default_encryption` exist from 8.0.** `OPTIONS` is empty for a
   normal schema (it holds `READ ONLY=1` for a read-only one). On 5.7 and MariaDB the
   statement fails (errno 1146 or 1054), so a second form without them is the fallback.
3. **`ROW_NUMBER() OVER (PARTITION BY table_schema ...)` gives the top 10 per schema in one
   statement** and keeps the cache small. It needs MySQL 8.0 (not 5.7; MariaDB 10.2+ has it).
4. **The auto increment limit must be chosen by `data_type`** with `unsigned` taken from
   `column_type`. `18446744073709551615` is a `DECIMAL` in a `CASE`; the division stays exact
   enough for a percentage (checked, the unsigned bigint value is returned whole).
5. **`information_schema` column names come back in capitals** from MySQL 8 for plain column
   references (`TABLE_SCHEMA`), so the reader indexes the rows by position, as the other
   readers do, and never by name.
6. **`mysql.db.db` can hold a pattern** (`app\_%`, `%`). `table_grants.sql` compares it with
   `=`, so a pattern grant does not show on the table tab today. For the schema page, the reader
   matches the pattern in Python (section 6). The table tab is not changed in this spec.
7. The Monitoring connection holds a guard while a load runs (`BackgroundLoad`); the dependency
   graph build holds it the same way. Both run at connect, one after the other. The Monitoring
   tick waits for the guard, so the first tick can be about 1 to 2 s later on a slow link
   (section 9).

## 3. The statements

All statements are plain `SELECT`s, tagged with `tag_sql`, logged with `log_sql` (sources
`browser.schema_details`, `browser.schema_engines`, `browser.schema_tables`,
`browser.schema_autoinc`, `browser.schema_grants`) and read by position. None has a
placeholder, so there is nothing to escape.

### 3.1 `schema_details.sql` (hard: a failure fails the load)

One row per schema. Columns, in order: `schema_name`, `default_character_set`,
`default_collation`, `default_encryption`, `options`, `tables_count`, `views_count`,
`partitioned_count`, `rows_total`, `data_size`, `index_size`, `data_free`,
`collation_differs`, `fragmented`, `oldest_create`, `newest_create`, `latest_update`,
`procedures_count`, `functions_count`, `events_count`, `triggers_count`.

```sql
SELECT
    s.schema_name, s.default_character_set_name, s.default_collation_name,
    s.default_encryption, x.options,
    COALESCE(t.tables_count, 0), COALESCE(t.views_count, 0),
    COALESCE(t.partitioned_count, 0), COALESCE(t.rows_total, 0),
    COALESCE(t.data_size, 0), COALESCE(t.index_size, 0), COALESCE(t.data_free, 0),
    COALESCE(t.collation_differs, 0), COALESCE(t.fragmented, 0),
    t.oldest_create, t.newest_create, t.latest_update,
    COALESCE(r.procedures_count, 0), COALESCE(r.functions_count, 0),
    COALESCE(e.events_count, 0), COALESCE(g.triggers_count, 0)
FROM information_schema.schemata s
LEFT JOIN information_schema.schemata_extensions x ON x.schema_name = s.schema_name
LEFT JOIN (
    SELECT tb.table_schema,
           SUM(tb.table_type = 'BASE TABLE') AS tables_count,
           SUM(tb.table_type IN ('VIEW', 'SYSTEM VIEW')) AS views_count,
           SUM(tb.table_type = 'BASE TABLE'
               AND tb.create_options LIKE '%partitioned%') AS partitioned_count,
           SUM(IF(tb.table_type = 'BASE TABLE', tb.table_rows, 0)) AS rows_total,
           SUM(IF(tb.table_type = 'BASE TABLE', tb.data_length, 0)) AS data_size,
           SUM(IF(tb.table_type = 'BASE TABLE', tb.index_length, 0)) AS index_size,
           SUM(IF(tb.table_type = 'BASE TABLE', tb.data_free, 0)) AS data_free,
           SUM(tb.table_type = 'BASE TABLE'
               AND tb.table_collation <> sc.default_collation_name) AS collation_differs,
           SUM(tb.table_type = 'BASE TABLE' AND tb.data_free > 104857600
               AND tb.data_free > 0.3 * (tb.data_length + tb.index_length)) AS fragmented,
           MIN(IF(tb.table_type = 'BASE TABLE', tb.create_time, NULL)) AS oldest_create,
           MAX(IF(tb.table_type = 'BASE TABLE', tb.create_time, NULL)) AS newest_create,
           MAX(IF(tb.table_type = 'BASE TABLE', tb.update_time, NULL)) AS latest_update
    FROM information_schema.tables tb
    JOIN information_schema.schemata sc ON sc.schema_name = tb.table_schema
    GROUP BY tb.table_schema
) t ON t.table_schema = s.schema_name
LEFT JOIN (SELECT routine_schema,
                  SUM(routine_type = 'PROCEDURE') AS procedures_count,
                  SUM(routine_type = 'FUNCTION') AS functions_count
           FROM information_schema.routines GROUP BY routine_schema) r
       ON r.routine_schema = s.schema_name
LEFT JOIN (SELECT event_schema, COUNT(*) AS events_count
           FROM information_schema.events GROUP BY event_schema) e
       ON e.event_schema = s.schema_name
LEFT JOIN (SELECT trigger_schema, COUNT(*) AS triggers_count
           FROM information_schema.triggers GROUP BY trigger_schema) g
       ON g.trigger_schema = s.schema_name
ORDER BY s.schema_name
```

The fragmentation thresholds (100 MB free and above 30 % of data plus index) are the fixed
values of requirement R2. The same statement with the three 8.0-only parts removed
(`default_encryption`, the `schemata_extensions` join; `NULL` in their place) is
`schema_details_legacy.sql`. It runs when the first one fails with errno 1054 or 1146 and the
screen remembers that for the connection set (section 5.3).

The "Facts to look at" counts, the size and the object counts are all one pass over
`information_schema.tables`, which MySQL 8.0 serves from the data dictionary and its cached
statistics. No table is opened.

### 3.2 `schema_engines.sql` (soft)

Columns: `schema_name`, `engine`, `tables_count`, `total_size`. One row per schema and engine,
base tables only, ordered by schema and size descending.

```sql
SELECT table_schema, COALESCE(engine, ''), COUNT(*), SUM(data_length + index_length)
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
GROUP BY table_schema, engine
ORDER BY table_schema, SUM(data_length + index_length) DESC
```

### 3.3 `schema_top_tables.sql` (soft, MySQL 8.0 and later)

Columns: `schema_name`, `table_name`, `engine`, `table_rows`, `data_length`, `index_length`,
`rank_in_schema`. At most 10 rows per schema, plus the tables count is already known from
3.1, so "N more tables" is `tables_count - listed`.

```sql
SELECT table_schema, table_name, COALESCE(engine, ''), COALESCE(table_rows, 0),
       data_length, index_length, ranked
FROM (SELECT table_schema, table_name, engine, table_rows, data_length, index_length,
             ROW_NUMBER() OVER (PARTITION BY table_schema
                                ORDER BY data_length + index_length DESC, table_name) AS ranked
      FROM information_schema.tables WHERE table_type = 'BASE TABLE') x
WHERE ranked <= 10
ORDER BY table_schema, ranked
```

If it fails (5.7: errno 1064), the page leaves the "Largest tables" section out and the
engine table stays (requirement decision 10).

### 3.4 `schema_autoinc.sql` (soft)

Columns: `schema_name`, `table_name`, `column_name`, `column_type`, `next_value`, `max_value`.
Only rows at or above 80 %, highest first. The limit is chosen by `data_type`
and `unsigned` in `column_type`; types without a limit (float, double, decimal) give
`max_value` NULL and are dropped by the `WHERE`.

```sql
SELECT * FROM (
    SELECT c.table_schema, c.table_name, c.column_name, c.column_type,
           t.auto_increment AS next_value,
           CASE LOWER(c.data_type)
               WHEN 'tinyint'   THEN IF(c.column_type LIKE '%unsigned%', 255, 127)
               WHEN 'smallint'  THEN IF(c.column_type LIKE '%unsigned%', 65535, 32767)
               WHEN 'mediumint' THEN IF(c.column_type LIKE '%unsigned%', 16777215, 8388607)
               WHEN 'int'       THEN IF(c.column_type LIKE '%unsigned%', 4294967295, 2147483647)
               WHEN 'bigint'    THEN IF(c.column_type LIKE '%unsigned%',
                                        CAST('18446744073709551615' AS DECIMAL(20, 0)),
                                        9223372036854775807)
           END AS max_value
    FROM information_schema.columns c
    JOIN information_schema.tables t
      ON t.table_schema = c.table_schema AND t.table_name = c.table_name
    WHERE c.extra LIKE '%auto_increment%'
      AND t.table_type = 'BASE TABLE' AND t.auto_increment IS NOT NULL
) x
WHERE max_value IS NOT NULL AND next_value >= 0.8 * max_value
ORDER BY next_value / max_value DESC
```

The percentage is computed in Python from `next_value` and `max_value` (both come back whole,
the unsigned bigint limit as a `Decimal`), so the statement has no percentage column.
`next_value >= 0.8 * max_value` is the 80 % threshold of requirement R8.6. The next value is
the value the *next* insert gets, so it is the used part plus one; for the percentage this is
off by one value and not worth correcting. The page says "next value".

The statement is read from `information_schema.columns`, which is the heaviest of the five on
a server with very many columns. On the local server (376 tables) it takes a few
milliseconds. The cost on a big server is checked in the verification task (section 11).

### 3.5 `schema_grants.sql` (soft)

Columns: `user`, `host`, `grant_level`, `schema_pattern`, `privileges`. One result for the
whole server: the GLOBAL rows once (`schema_pattern` NULL) and the SCHEMA rows from
`mysql.db` with their `db` value. The privilege list is the same `CONCAT_WS` of the same eleven
privileges as `table_grants.sql`, so the two tabs read alike.

```sql
SELECT user, host, 'GLOBAL' AS grant_level, NULL AS schema_pattern,
       CONCAT_WS(',', IF(Select_priv = 'Y', 'SELECT', NULL), ... ) AS privileges
FROM mysql.user
WHERE (Select_priv = 'Y' OR ... OR Trigger_priv = 'Y') AND user != ''
UNION ALL
SELECT user, host, 'SCHEMA', db, CONCAT_WS(',', ... )
FROM mysql.db
WHERE user != ''
ORDER BY user, host, FIELD(grant_level, 'GLOBAL', 'SCHEMA'), schema_pattern
```

(`...` is the same list as `table_grants.sql`; the file has it in full.) Like the table tab, a
failure (no `SELECT` on `mysql.user`, Aurora and RDS without it) is kept as a `DbError` for the
Grants section only.

### 3.6 Statement count

| Case | Statements |
|---|---|
| MySQL 8.0 and later (normal) | 5 |
| MySQL 5.7, MariaDB without the 8.0 columns | 1 failed + 1 legacy + engines + top tables (fails) + autoinc + grants, at most 6; remembered, so a later `R` sends 4 |
| Grant tables unreadable | 5, the grants one fails softly |

On a slow link each costs a round trip (Aurora over SSH, about 330 ms), so about 1.7 s in the
background (section 9). The count is logged as `statements=N` on the load line, as for the other
loads. Folding the engines into 3.1 (a `GROUP_CONCAT`) or the autoinc rows into 3.3 was
considered and rejected: the row shapes differ, and a string packed in SQL has to be parsed
again in Python. Five is the target of requirement decision 2.

## 4. Data model (`services/schema_details.py`)

Plain dataclasses, no Textual, no connector types in them.

```python
@dataclass(slots=True)
class EngineUsage:      engine: str; tables: int; total_size: int
@dataclass(slots=True)
class LargeTable:       name: str; engine: str; rows: int; data_size: int; index_size: int
@dataclass(slots=True)
class AutoIncUsage:     table: str; column: str; column_type: str
                        next_value: int; max_value: int          # usage = next / max
@dataclass(slots=True)
class SchemaGrant:      user: str; host: str; level: str; privileges: str

@dataclass(slots=True)
class SchemaDetails:
    name: str
    character_set: str; collation: str
    encryption: str | None          # None: the server has no such column
    read_only: bool | None          # None: not known
    tables: int; views: int; procedures: int; functions: int; events: int; triggers: int
    partitioned: int
    rows: int; data_size: int; index_size: int; data_free: int
    collation_differs: int; fragmented: int
    oldest_create: datetime | None; newest_create: ...; latest_update: ...
    engines: list[EngineUsage]
    largest: list[LargeTable] | None        # None: not available on this server
    autoinc: list[AutoIncUsage]

@dataclass(slots=True)
class SchemaDetailsCache:
    schemas: dict[str, SchemaDetails]
    read_at: datetime
    server_data_size: int; server_index_size: int      # for the share of the server
    grants: list[SchemaGrant]                           # the GLOBAL and SCHEMA rows as read
    grants_error: DbError | None
    autoinc_error: DbError | None
    engines_error: DbError | None
    features: Features                                  # what the server has (section 5.3)
```

- `total_size` of a schema is `data_size + index_size`; fragmentation percent is
  `data_free / total_size`, as the table General tab does.
- `usage` of an `AutoIncUsage` is `next_value / max_value` as a plain float; the threshold marks
  (95 % critical, 80 % warning) live in `ui/schema_view.py`.
- `grants_for(schema)` is a method of the cache, not a stored list per schema (section 6).
- Rows of `SchemaDetails` for an unlisted schema do not exist: a schema created after the load
  is "not in the cache" (requirement R1.5).
- Memory: one `SchemaDetails` per schema with at most 10 `LargeTable`, a few engines, and only
  the auto increment columns at 80 % or more. A server with 5,000 schemas holds about 50,000
  small objects, well under 20 MB.

### 4.1 The reader

`load_schema_details(connection, features) -> SchemaDetailsCache` runs on the worker:

1. `checkpoint()`, then statement 3.1 (or the legacy one when `features.legacy_details`);
   on errno 1054 or 1146 it switches to the legacy statement, sets `features.legacy_details`,
   and runs it. Any other error propagates (hard failure).
2. `checkpoint()`, statement 3.2 in a `try`; an error is kept as `engines_error`.
3. `checkpoint()`, statement 3.3 unless `features.no_window_functions`; an error with errno 1064
   sets that flag and leaves `largest = None`; another error is treated the same way for the
   section but is also logged at warning level.
4. `checkpoint()`, statement 3.4 in a `try`; an error is kept as `autoinc_error`.
5. `checkpoint()`, statement 3.5 in a `try`; an error is kept as `grants_error`.

Each statement is run through one helper that executes with a buffered cursor, closes it in a
`finally`, and calls `log_sql(sql, duration, source)`, like `get_object_counts`. A soft error
is classified with `classify(exc, source)`.

`Features` is a small mutable dataclass held by the screen per connection set and passed to the
reader (the fallbacks are remembered, `remote-connection-speed` style). It is reset on a new
connection set. `R` does not reset it, so a 5.7 server does not send the failing statement
again.

## 5. Life cycle in the screen

### 5.1 State (names with the `_sd_` prefix, grepped against Textual's names first)

| Attribute | Meaning |
|---|---|
| `_sd_load` | `BackgroundLoad[SchemaDetailsCache]` with source `browser.schema_details` |
| `_sd_cache` | the `SchemaDetailsCache` or None |
| `_sd_error` | `DbError` of a failed load, or None |
| `_sd_state` | `idle`, `loading`, `ready`, `error` (as `_dep_state`) |
| `_sd_epoch` | the connection set the cache belongs to (as `_graph_epoch`) |
| `_sd_features` | `Features`, per connection set |
| `_sd_shown` | the schema name whose page is shown, or `""` |
| `_cp_schema_doc` | the `CopyDoc` of the shown page |

### 5.2 Start and refresh

- `_refresh_on_show`: next to the graph (`if epoch is not self._graph_epoch`), add
  `if epoch is not self._sd_epoch: self._start_schema_details(manual=False)`. A return from
  another module does nothing (requirement R1.5).
- `action_refresh`: after `_full_reload(epoch)` and `_start_graph_build(manual=True)`, call
  `_start_schema_details(manual=True)`.
- `_start_schema_details(manual)`: sets `_sd_epoch`, clears `_sd_cache` and `_sd_error`, sets
  state `loading`, starts `_sd_load.start(fetch, done, fail, rows=len(cache.schemas),
  fallback_ui_connection=manual)`. The `fetch` is
  `lambda conn: load_schema_details(conn, self._sd_features)`. With no background connection
  and `manual=False` nothing starts and the state is `idle` (the page then says "Press R to
  read the schema details"); this is how the dependency graph behaves in single connection
  mode. Then it redraws a shown schema page.
- `done(cache)`: drops the result if the epoch changed (`self._connection_set()`), sets the
  cache and state `ready`, and redraws the shown page. A manual refresh notifies "Schema details
  read: N schemas."
- `fail(exc)`: drops it if the epoch changed, classifies the error (`classify(exc,
  "browser.schema_details")`), sets state `error`, calls `notify_failure` (once, as for the
  graph) and redraws the shown page.
- `_reset_content_panel` also clears `_sd_shown` and `_cp_schema_doc` (not the cache; a new
  connection set replaces the cache in `_start_schema_details`).

`BackgroundLoad` already gives "latest wins" for `R` pressed twice and drops a late answer for
a screen that is gone.

### 5.3 Selecting a schema node

`on_tree_node_selected`, branch `type == "schema"`, calls `_show_schema(name)` instead of the
placeholder:

```text
_sd_shown = name; _selected_schema/_object/_category cleared (as for a category node)
state ready:
    entry = cache.schemas.get(name)
    entry is None -> text "Not in the schema details. Press R to read them again."
    else -> render_schema(entry, cache) -> page, copy text
state loading -> loading("schema details") (the same "Loading ..." look)
state error   -> error_markup(self._sd_error, reconnect=reconnect_hint(self))
state idle    -> "Schema details are not read yet. Press R."
```

The page is mounted into `#content-panel` with `_show_page(markup)`; this reuses the
Static-in-VerticalScroll pattern so a long page scrolls. A category or object node resets
`_sd_shown` to `""`.

### 5.4 Guarantees

- Selecting a schema sends no statement (only reads the cache); a test checks this
  (requirement R7.3).
- The load runs on a worker; the UI thread only receives the finished cache.
- A late answer for a connection that is gone is dropped by the epoch check, as for the tree.

## 6. Grants of a schema

`SchemaDetailsCache.grants_for(schema)` returns the rows to show:

1. All GLOBAL rows (they apply to every schema), in the order read.
2. The SCHEMA rows whose `schema_pattern` matches the schema name:
   - the pattern equals the name, or
   - the pattern is a MySQL grant pattern: `\_` and `\%` are literal, an unescaped `%` is any
     run of characters, an unescaped `_` is any one character (MySQL compares `db` patterns case
     sensitively on a case-sensitive file system; the match uses the server's
     `lower_case_table_names` through `ServerInfo` only for the comparison case: 0 exact,
     1 and 2 lower-cased).
3. Order: GLOBAL first, then SCHEMA, each by user and host, as the table tab.

A pattern row shows its pattern in the level column as `SCHEMA` and, only when the pattern is
not the schema name, the pattern in dim after the privileges (`app\_%`), so the DBA can see why
it matches. The row rendering is `render_grants(rows)`, a copy of the layout of the table tab
(`User`, `Level`, `Privileges`, dynamic user column width, `GLOBAL`, `SCHEMA` levels,
`No grants.`, error text through `error_markup`). To keep the two tabs identical it is
extracted: `_render_grants_tab` calls the same helper `grants_table_markup(grants)` (a new pure
function in `ui/schema_view.py`), and a test runs both with the same rows.

## 7. The page (`ui/schema_view.py`)

Pure functions, tested without a screen:

- `render_schema(entry, cache, now) -> str` builds the Rich markup, `schema_copy_text(entry,
  cache, now) -> str` builds the plain copy.
- Both are made from one list of `(label, value)` pairs and table blocks, so the copy equals
  the screen (as `copy-text` does with `_remember_info`); only the markup differs.

### 7.1 Layout (labels right aligned and dim, as the table General tab)

```text
 sales (schema)                                        read 14:02:11

 Schema
   Character set  utf8mb4
        Collation  utf8mb4_0900_ai_ci
       Encryption  NO                 (only with the column)
        Read only  no                 (only with the column)

 Size  (estimates)
        Data size     7.4 GB
       Index size     1.6 GB
       Total size     9.0 GB
       Free space    12.3 MB
    Fragmentation     0.1%
      Rows (approx)   12,969,863
  Share of server    98.7%

 Objects
   Tables 8   Views 1   Procedures 0   Functions 0   Events 0   Triggers 0
   Partitioned tables 1

 Storage engines
   Engine   Tables   Total size
   InnoDB        8       9.0 GB

 Largest tables
   Table                     Engine   Rows (approx)  Data  Index  Total  Share
   bookmaker_notifications   InnoDB     12,969,854   7.4G  1.6G   9.0G   99.9%
   ... 7 more tables not listed

 Facts to look at
   Tables whose collation differs from the schema:   3
   Fragmented tables (over 30 % and 100 MB free):    0
   Oldest table created   2026-10-11   Newest   2026-11-17   Last update   -
   Auto increment columns above 80 % of their range:  1
     Table                       Column  Type              Next value     Maximum  Usage
     orders                      id      int unsigned   3,900,000,000  4,294,967,295  90.8%

 Grants
   User            Level    Privileges
   ...
```

- Numbers and unit columns are right-aligned by the existing rule of `grid-alignment`
  (`renderers/table.py` alignment helpers). The tables are drawn with the shared text table
  helper (`table_rich`, setting `result_format`), so the Object Browser pages and the grids
  look alike.
- Sizes use `_format_bytes` (moved from `main_workspace.py` to `utils/format.py`, imported in
  both places, so the page builder can use it without importing the screen).
- Usage marks: 95 % or more `[bold red]` with the word `critical`; 80 to under 95 %
  `[yellow]` with `warning`; the words, not only colour, as in the other views. Colours are
  theme names, no hex.
- A section is left out when it has nothing to say (no encryption column, no engines because
  the statement failed, `largest is None`, no auto increment columns). A failed soft section is
  replaced by one dim line with the error label and "Press R to read again".
- "Schema with no tables" prints `No tables.` under Size and omits the table sections.
- A system schema prints the same page; its zero sizes are not hidden (decision 9). The line
  "Share of server" is left out when the server total is zero.
- The title line shows `read HH:MM:SS` from `cache.read_at` so a stale page is visible.

### 7.2 Copy text

`G` copies `info_document("schema <name>", body)`. `body` has the same sections as plain text,
with the tables from `table_text` (bordered or simple, as `result_format`). Tables carry plain
byte counts next to the readable units in the largest tables and the auto increment list
(requirement R4.3): the data size cell reads `7.4 GB (7936720896)`.

`copy_doc()` of the screen returns `_cp_schema_doc` when `_sd_shown` is set, else the tab docs
as today. `copy_loads()` returns `[self._sd_load]` while a schema page is shown, so a copy
while the cache is loading waits for it (`CopyMixin` already waits for the listed loads).
`copy_missing()` says "Nothing to copy: select an object first." as today.

## 8. Help and docs

- `help/browser/schema.md`: `What it is`, `Using this view`, `DBA notes`. The notes cover how to
  read size estimates, `information_schema_stats_expiry`, what a collation mismatch means for
  joins and foreign keys, why `utf8mb4_0900_ai_ci` and `utf8mb4_general_ci` differences cause
  index loss, fragmentation and `OPTIMIZE TABLE` or `ALTER TABLE ... ENGINE=InnoDB` costs,
  auto increment exhaustion (inserts fail with a duplicate key at the limit, how to move to
  `BIGINT`), and why grants are shown with patterns. Callout words as in
  `docs/help-content-guide.md`.
- The schema page is not a tab, so `MainWorkspaceScreen` declares `browser/schema` in a new
  small view class `_SchemaPage(Static)` that is mounted for a schema and declared with
  `@help_topic("browser/schema", fallback="browser/panel")`; `F1` on the page gives the topic,
  as for the object tabs. The coverage test sees the declaration.
- `help/browser/panel.md`: the tree level table gets "select a schema to see its details" and
  the `R` bullet says it also reads the schema details again.
- `docs/object-browser.md`: a new section "Schema View" (what it shows, the cache and its
  life cycle, the statements). The Navigation text "Selecting an object opens its metadata view"
  includes the schema.
- At the end: `README.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/21-project-status.md`, and a
  decision-log entry for the cache decision (MDBA, next number in `docs/decision-log.md`).
  `docs/key-reference.md` does not change (no new key).

## 9. Cost, timing and risks

| Topic | Expectation |
|---|---|
| Local server (376 tables) | the five statements in well under 0.5 s together (statement 3.1 measured 0.14 s cold) |
| Aurora over SSH (330 ms per round trip) | about 1.7 s in the background at connect; the first Monitoring tick waits that long behind the guard |
| Big server (100,000 tables) | 3.1, 3.2 and 3.3 read all of `information_schema.tables` three times; 3.4 reads `columns`. To be measured in the verification task before the design is called done |
| UI thread | no statement, no wait |

Risks and what is done about them:

1. **Heavy on a server with very many tables or columns.** Mitigation: background, one pass
   per statement, results cut on the server (top 10, 80 %), soft sections that fail alone.
   If the measurement on a big server is bad, the follow-up is a merge of 3.2 and 3.3 into one
   pass (a window function over `(schema, engine)` plus the top 10), not a user setting. This is
   recorded as the open point of the verification task.
2. **Stale statistics.** `information_schema_stats_expiry` (default 86400 s) can show old
   sizes and rows. The page says "estimates" and shows the read time; this spec does not set
   `information_schema_stats_expiry` for the session or run `ANALYZE TABLE`.
3. **The guard delays Monitoring at connect on a slow link** (about 1.7 s). Accepted; the graph
   build already does the same. If it is a problem in the real test, the load can run after the
   first Monitoring tick (one line, an `after` in `_refresh_on_show`).
4. **Textual reserved names.** All new attributes carry `_sd_` or `_cp_` prefixes and are
   grepped against Textual before use; no `on_*` handler is added to a mixin; no import of
   `mydba_tui.logging` from `config/` (project notes).
5. **Pattern grants differ from the table tab.** The schema page shows grants that match a
   pattern (`app\_%`); the table tab shows only exact matches. This is stated in the help
   topic; aligning the table tab is a candidate for `small-improvements`.
6. **Aurora and RDS** may not allow `SELECT` on `mysql.user` or `mysql.db`: the Grants section
   shows the error text like the table tab; the rest is unaffected. To be checked on Aurora in
   the verification task.

## 10. Test plan

| Test | What |
|---|---|
| `tests/services/test_schema_details.py` | Reader with a fake connection: several schemas in one result, empty schema, no tables, `schemata_extensions` missing (fallback runs and is remembered), window functions missing, failing grants, failing autoinc, rows indexed by position |
| `tests/services/test_schema_grants_match.py` | Pattern match: exact, `%`, `_`, `\_`, `\%`, case with `lower_case_table_names`, GLOBAL once |
| `tests/ui/test_schema_view.py` | Pure page builder: sections present and absent, alignment, usage marks (80 and 95 %), unit and byte counts in the copy, `No tables.`, long names |
| `tests/ui/test_schema_details_screen.py` | `run_test`: select while loading, after loading, after a failed load, after `R`, a schema not in the cache; selecting sends no statement; `G` copy while loading waits; the page redraws when the load ends |
| `tests/ui/test_help_coverage.py` | stays green with the new topic |
| `tests/ui/test_grants_layout.py` | Table tab and schema page use the same grants helper (same rows give the same table) |

A smoke run against the local server (read only) is part of the verification task, with the
statement count and the duration from `app.log`.

## 11. Build order (becomes `tasks.md`)

1. Statements: six `.sql` files; run each on the local server, check column order.
2. Reader and data model with tests; the fallbacks.
3. Grants helper shared with the table tab; pattern matching with tests.
4. Page builder and copy text with tests (including `_format_bytes` move).
5. Screen life cycle: state, start at connect, `R`, done and fail, selection, copy waiting.
6. Help topic, `panel` update, `docs/object-browser.md`, decision log.
7. Verification: `make format lint typecheck test`, a local run, a measurement on a bigger
   data set (and Aurora over SSH if the user runs it), the user tries the app.
8. Docs aligned (README, ROADMAP, CHANGELOG, status, spec marked done) and one commit message.

## 12. Open points for the user

1. **Pattern grants.** The schema page matches `mysql.db` patterns (`app\_%`); the table tab
   does not. OK to ship the schema page this way and leave the table tab to `small-improvements`?
2. **Load order at connect.** The load starts together with the dependency graph build on the
   Monitoring connection (about 1.7 s on Aurora). Fine, or should it wait for the first
   Monitoring tick?
3. **Aurora check.** Can you run the verification on your Aurora cluster (grants and timing),
   as you did for `remote-connection-speed`?

## 13. Results and changes while building

### 13.1 Check on the local server (2026-12-16, MySQL 8.4.10, 16 schemas, 376 tables, one 8 GB table)

| Measure | Result |
|---|---|
| Statements per load | 5 (`statements=5` in the load line) |
| Time, first load / second load | 270 ms / 31 ms (first includes cold statistics) |
| Memory of the cache | 50 KiB for 16 schemas |
| Soft errors | none (grants, engines, auto increment, largest tables all read) |
| Grants of schema `test` | 4 GLOBAL rows once, then the 2 SCHEMA rows |

Not measured yet: a server with very many tables or columns, and Aurora over SSH (tasks 12 and 13).

### 13.2 Changes while building

- `R` reloads the tree, which resets the content panel as it does for an object; a schema page is gone
  after `R` and the user selects the schema again. The cache is read again in the background.
- Selecting a schema still expands it (decision 5), and the expansion reads that schema's object counts for
  the tree as before. The schema page itself sends nothing; the test checks that no details statement is sent.
- Selecting a schema clears the selected object, so a table read still in flight is dropped instead of
  replacing the schema page.
- The page builds its tables itself (aligned markup like the Grants tab) instead of `table_rich`, which
  does not right-align unit strings; the copy uses `table_text` with `result_format`.
- `F4` moves focus to the schema page's scroll area when no object tabs are shown.
- New constants `FRAGMENT_FREE_BYTES`, `FRAGMENT_SHARE` in the reader keep the page text in step with the
  statement. `checkpoint` and `lower_case_names` are arguments of the reader because the service layer does
  not import the UI.

### 13.3 Amendment 1 (2026-12-16): look, finding lists, object grants

- `sql/browser/schema_top_tables.sql` became `schema_table_lists.sql`: one statement, three kinds of rows
  (`large` 10 per schema, `collation` and `fragmented` 20 per schema, from window functions), so the number
  of statements stays five. `LargeTable` gained `data_free` and `collation`; `SchemaDetails` gained
  `other_collation` and `fragmented_tables` (None without window functions).
- `schema_grants.sql` returns four levels (GLOBAL, SCHEMA, TABLE, COLUMN) with an `object_name` column;
  the columns of one table and privilege are folded into one row with `GROUP_CONCAT`.
  `SchemaDetailsCache.object_grants_for(schema)` returns the TABLE and COLUMN rows of one schema.
- `ui/schema_view.py`: titles use `$text-primary`, `$text-accent`, `$text-secondary`, `$text-warning`,
  `$text-success`, `$text-error` (the plain `$primary` family was hard to read on the dark theme);
  `LEVEL_STYLE` colours the grant levels and is used by the table Grants tab too. Checked in an SVG
  screenshot on `textual-dark` and `textual-light`.

### 13.4 Amendment 2 (2026-12-16): no primary key, checked on local test schema `sd_demo`

- Header statements get a `no_primary_key` count (last column, index 21): a `LEFT JOIN` of
  `table_constraints` (`constraint_type = 'PRIMARY KEY'`) in the tables aggregate; the table list statement
  gets a fourth kind `nopk` (20 per schema, biggest first). Still five statements.
- Measured on the local server: `table_constraints` anti-join and the `columns` form both take about
  0.1 s for 376 tables. The `columns` form is not used because it misses tables with only a unique
  `NOT NULL` key (`test_filter.key_test` and `sd_demo.uniq_only` on the local server).
- Test schema `sd_demo` (created by the agent on the local server, kept for the user's own test) has: two
  tables without a primary key (one with only a unique key), two tables with another collation, a table
  with 200 MB free (94.5 % of its file), a `TINYINT UNSIGNED` at 255/255 and a `SMALLINT` at 99.2 %, and
  users `sd_schema` (schema grant), `sd_table` (table grant), `sd_column` (column grants) on `no_pk_log`.
  The page text read from this data shows all findings and grants as intended. Drop it with
  `DROP DATABASE sd_demo; DROP USER 'sd_schema'@'%', 'sd_table'@'%', 'sd_column'@'%';`.

### 13.5 Amendment 3 (2026-12-16): free of file, focus frame

- Size block: a `Free of file` line (free / (data + index + free)) next to Fragmentation, warning-coloured
  when fragmentation is at 30 % or more.
- Focus frame: `#browser-tree` and `#schema-scroll` get `border: tall $border-blurred` and
  `:focus { border: tall $border }` (the SQL Workspace pattern); checked in SVG screenshots with focus on
  the tree and on the page. Applying the principle to the whole app is the new spec `app-look-and-focus`
  (11c); the look for the object tabs is `object-tabs-look` (11b); both have notes in `.kiro/specs/`.

### 13.6 Amendment 4 (2026-12-16): grants on routines

- `schema_grants.sql` gained a `mysql.procs_priv` branch (level `PROCEDURE` or `FUNCTION`, object = routine
  name) and the longer privilege list for GLOBAL and SCHEMA rows. Checked on the local server with
  `sd_demo.sd_proc` and `sd_demo.sd_fn` (grants to `sd_table` and `sd_column`, `EXECUTE` and `CREATE VIEW`
  to `sd_schema`). `OBJECT_LEVELS` in the reader names the object levels; the page title of the list is
  "Grants on objects of this schema (tables, views, columns, procedures, functions)".

### 13.7 Amendment 5 (2026-12-16): accounts and privileges

- `account()` returns a `Styled` cell (plain text plus markup); `_Page.table` accepts multi-line cells and
  `Styled` cells. `display_privileges()` collapses a full set (18 schema privileges, plus `PROCESS`,
  `RELOAD`, `FILE`, `SUPER`, `SHUTDOWN` for GLOBAL; the grant option is separate) and `wrap_privileges()` cuts
  at commas outside parentheses. The grants statement reads those five extra global privileges.
  Checked on the local server: `root` and `perica` show as ALL PRIVILEGES WITH GRANT OPTION, `sd_dba` (schema
  `ALL`) too, `sd_many` wraps. Dynamic privileges (`mysql.global_grants`) are not read, so a global account
  with all static privileges but not all dynamic ones is still shown as ALL PRIVILEGES.
