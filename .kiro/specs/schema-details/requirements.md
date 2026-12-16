# Schema Details Requirements

Status: **Done 2026-12-16** (built, tested and confirmed by the user in the real app; amendments 1 to 4 at the end). Backlog item 9, version 0.10.0 Insight.
Draft 1 read the details on selection; the user changed this to **one cached read for all
schemas after connect** (decisions 1 to 3). Grants added (decision 8).
Draft 3: questions answered (10 largest tables, GLOBAL and SCHEMA grants, the three facts kept) and the
auto increment usage fact added (decision 11, R2, R8).

## Goal

Selecting a schema (a database) in the Object Browser shows what a DBA wants to know
about it at a glance: how big it is, its character set and collation, what it contains,
where the space is, and who has access. Today selecting a schema only expands it and the
content panel says "Expand to browse objects."

The Object Browser stays **metadata first**: the data comes from `information_schema` and
the `mysql` grant tables only, never from table data, and no expensive operation starts by
itself.

## Findings (checked in the code on 2026-12-16)

- `MainWorkspaceScreen.on_tree_node_selected` (`ui/screens/main_workspace.py`) handles a
  `schema` node by showing a static placeholder. Expanding a schema loads the six category
  counts on a worker (`get_object_counts`, one statement per schema).
- Objects use `_OBJECT_KINDS`: a worker reads a bundle per selection and mounts tabs.
  Schemas will not work that way (see decision 1).
- The tree and the dependency graph are loaded in the background per connection set
  (`_refresh_on_show`, `_full_reload`, `_graph_load` over the Monitoring connection with a
  UI-connection fallback on `R`, `_graph_epoch`). `R` (`action_refresh`) reloads the tree
  and rebuilds the graph. The schema details will follow the same life cycle.
- The table Grants tab (`_render_grants_tab`, `sql/browser/table_grants.sql`,
  `get_table_grants`) shows User, Level and Privileges rows from `mysql.user` (GLOBAL) and
  `mysql.db` (SCHEMA), with an error text when the grant tables cannot be read.
- The schema list comes from `information_schema.schemata` (`schema_names.sql`), names only.
- `_format_bytes`, the fragmentation formula, `_remember_info` and `CopyDoc` exist for the
  table General tab and are reused.
- No new key is needed: select with `Enter` or `Space`, `R` refresh, `G` copy, `F` save,
  `F1` help.

## Decisions

1. **Details are read once for all schemas, not on selection.** Right after the connection
   is up, a background load reads the details of every schema and keeps them in memory
   (the schema details cache). Selecting a schema never sends a statement: it draws from
   the cache.
2. **Aggregated reads for all schemas at once.** The load is a few aggregate statements
   over `information_schema` and `mysql` for all schemas (grouped by schema), not one read
   per schema. The number of statements does not grow with the number of schemas
   (SQL Round Trips rule, MDBA-0030). The design fixes the statements; the target is at most
   five.
3. **Refresh with `R`**, like the rest of the Object Browser: `R` reloads the tree, rebuilds
   the dependency graph and reads the schema details again. There is no other refresh and no
   timer. The view says when the details were read (time of day).
4. **Runs where the dependency graph runs**: on a worker over the Monitoring connection at
   connect, with the UI connection as fallback on `R` (no Monitoring connection, single
   connection mode). The UI thread never sends a statement (`ui-thread-free`).
5. **Select and expand stay together.** `Enter` on a schema still expands it and also shows
   the view. A schema selected again shows the view again.
6. **The view of a schema is one scrollable page**, not tabs, in sections (R2), like the table
   General tab.
7. **Sizes are the statistics MySQL keeps**, like the table General tab. The view says they
   are estimates (MySQL 8.0 can cache them for `information_schema_stats_expiry` seconds,
   default 86400) and that rows are approximate.
8. **Grants are shown as for a table**: a User, Level, Privileges table, with the levels
   GLOBAL (`mysql.user`) and SCHEMA (`mysql.db`). No TABLE and COLUMN levels (they belong to
   a table). Same error text when the grant tables cannot be read; the rest of the view
   still shows.
9. **System schemas are shown too** with the same view. Sizes of `information_schema`,
   `performance_schema` and `sys` can be 0 or not meaningful; shown as they are.
10. **Version differences are shown, not hidden.** A fact the server does not have (default
    encryption before MySQL 8.0.16, the read-only option before 8.0.22, window functions
    before 8.0 for the largest-tables list) is left out of the page, not shown as an error.
    MySQL 5.7 and MariaDB are best-effort.

## Requirements

### R1. Loading and the cache

- R1.1 After a connection set is up (first show, connect, reconnect) the screen starts one
  background load of the schema details, next to the schema list and the dependency graph
  loads. The load is tied to the connection set (epoch): an answer for a connection that is
  gone is dropped.
- R1.2 While the load runs, selecting a schema shows `Loading schema details ...`; when the
  load ends and a schema is still selected, the view is drawn without another selection.
- R1.3 If the load fails, selecting a schema shows the shared error text (classified error,
  reconnect hint) and the load can be started again with `R`. The tree keeps working. A
  failed grants statement only affects the Grants section (decision 8).
- R1.4 `R` clears the cache and reads again. (`R` also reloads the tree, which resets the content panel, so the user selects the schema again; see design section 13.2.)
- R1.5 Returning to the browser from another module does not read again (as the dependency
  graph is not rebuilt). A schema created later shows "Not in the details cache, press R."
  until `R`.
- R1.6 The load is logged like the other loads: duration, rows, `statements=N`, and the SQL
  log shows each statement.
- R1.7 Memory is bounded: the largest-tables list is cut to 10 per schema on the server, so
  the cache does not hold every table.

### R2. What the view shows

Sections, in this order. Labels are right-aligned and dimmed like the table General tab.

**Schema**
- Name; time the details were read.
- Default character set and default collation.
- Default encryption (when the server has it).
- Read-only flag (when the server has it).

**Size**
- Data size, index size and total size (sum over the tables of the schema).
- Free space (`data_free`) and fragmentation percentage, as in the table General tab.
- Approximate total rows.
- Share of the server total (all schemas) in percent.
- A note that the numbers are estimates.

**Objects**
- Counts of tables, views, procedures, functions, events and triggers (the same numbers as
  the tree categories).
- Partitioned tables (count).

**Storage engines**
- A table: engine, number of tables, total size; largest first.

**Largest tables**
- The top 10 base tables by total size: name, engine, approximate rows, data size, index
  size, total size and share of the schema total in percent.
- If there are more tables, a line says how many are not listed.

**Facts to look at** (counts, only lines that apply; plain facts, not advice)
- Tables whose collation differs from the schema default.
- Tables with fragmentation above 30 % and free space above 100 MB.
- Oldest and newest table `create_time`; latest table `update_time` (left out when empty).
- **Auto increment columns above 80 % of their range** (see R8): the count in the facts, and a
  list below with schema-qualified table, column, column type, next value, maximum and usage.
- A schema with no tables says "No tables."

**Grants**
- The table of decision 8: User (`user@host`), Level, Privileges, GLOBAL first then SCHEMA.
  Same column layout, same colours and same "No grants." text as the table Grants tab.

### R3. Look and alignment

- R3.1 Same look as the table General tab and the table Grants tab: bold name at the top,
  dimmed labels, numbers right-aligned (rule of `grid-alignment`).
- R3.2 Works on the light and the dark theme; no hard-coded colours.
- R3.3 A long table, engine or user name does not break the layout.

### R4. Copy and save

- R4.1 `G` copies the whole view as plain text (information view, no SQL comments), `F` saves
  it, titled `schema <name>`.
- R4.2 A copy while the cache is still loading waits for it, as for other views
  (`copy-text` decision 14).
- R4.3 In the copy, sizes have units and the tables also carry plain byte counts, so the text
  can be pasted into a ticket or a spreadsheet.

### R5. Rules that must still hold

- R5.1 The UI thread never sends a statement.
- R5.2 The new SQL lives in `src/mydba_tui/sql/browser/` as `.sql` files with the usual header
  comment; no multi-statement mode; a fallback for servers without a feature (window
  functions, optional columns) is remembered per connection as in `remote-connection-speed`.
- R5.3 The reads need no privilege beyond what the Object Browser already uses, except the
  grants section (`mysql.user`, `mysql.db`), which fails softly (decision 8).
- R5.4 The cost on a big server is stated in the design (statements, rows, time) and
  checked on a real server, local and Aurora over an SSH tunnel. Slow links must not make
  the connect noticeably slower: the load is in the background.

### R6. Help and docs

- R6.1 New help topic `browser/schema` (What it is, Using this view, DBA notes); the schema
  node declares it. `browser/panel` is updated (tree level table, `R` also refreshes the
  schema details).
- R6.2 `docs/06-object-browser.md` gets a "Schema View" section and the life cycle of the
  cache; `README.md`, `ROADMAP.md`, `CHANGELOG.md` and `docs/21-project-status.md` are
  aligned when the spec is done. `docs/23-key-reference.md` changes only if a key is added.

### R7. Tests

- R7.1 The readers (rows to plain data objects) with a fake connection: several schemas in
  one result, an empty schema, a schema with no tables, a server without the optional
  columns, a failing grants statement.
- R7.2 A UI test: select a schema while loading, after loading, after a failed load, after
  `R`; the copy text.
- R7.3 A test that selecting a schema sends no statement.
- R7.4 The help coverage tests pass with the new topic.

### R8. Auto increment usage

- R8.1 For every column with `auto_increment` in `EXTRA`, the usage is the next value
  (`information_schema.tables.auto_increment`) divided by the largest value the column type
  can hold. The maximum comes from the type in `column_type`: `tinyint` 127 (255 unsigned),
  `smallint` 32767 (65535), `mediumint` 8388607 (16777215), `int` 2147483647 (4294967295),
  `bigint` 9223372036854775807 (18446744073709551615). Float and double columns are not
  rated.
- R8.2 The percentage is calculated on the server in the statement (a `CASE` on the type and
  `unsigned`), so the cache only holds the columns at or above the **80 %** threshold, and
  the load does not move every auto increment column of the server.
- R8.3 The schema view lists them, highest usage first: table, column, column type, next
  value, maximum, usage in percent. Usage at 95 % or more is marked as critical, 80 % to 95 %
  as a warning (colour words as in the other views).
- R8.4 A table with no next value (empty statistics) is not listed. A table that is
  a view or a system table is not listed.
- R8.5 Read in the same background load (decision 2). The design should fold it into
  another statement when the row shapes allow it; if not, it is its own statement, still
  within the target of five.
- R8.6 The threshold is fixed at 80 % (a setting comes with the settings editor, 0.11.0).
- R8.7 The same fact in the table General tab is a separate, later item: spec
  `small-improvements` (0.10.0). The reader of this spec is written so that the General tab
  can reuse the calculation.

## Not in this spec

- Tabs for a schema (dependencies of the whole schema, events list).
- Tables without a primary key, tables without indexes, foreign key counts, duplicate
  indexes. They need `statistics` or `key_column_usage` over all schemas, which is heavy on
  a big server. Candidate for a later "health" spec.
- Table names in the "Facts to look at" lines (counts only; the largest-tables list names the
  big ones).
- Real row counts, `ANALYZE TABLE`, `CHECK TABLE`, or any write.
- Comparing schemas, history of sizes over time.
- Exporting the page (copy and save only; export of grids is `grid-export`).
- A setting for the number of largest tables (fixed at 10; settings editor is 0.11.0).

## Decisions from the review (2026-12-16)

1. Largest tables: 10 per schema.
2. Grants: GLOBAL rows once per user, then SCHEMA rows, as the table Grants tab.
3. Facts to look at: the three counts stay, and auto increment usage above 80 % is added.
4. The auto increment fact in the table General tab is not in this spec; it is part of the
   later spec `small-improvements` in 0.10.0.

## Open questions for the user

1. **Auto increment threshold and marks.** 80 % warning and 95 % critical; right?
2. **Tables with an auto increment column of a float or double type** are not rated (rare).
   Acceptable?

## Amendment 1 (2026-12-16, after the user looked at the page)

1. **Look.** Every block has a coloured title and a thin rule above it. "Facts to look at" has a
   warning-coloured title with findings and a success-coloured title without. Grant levels have one
   colour each (`GLOBAL`, `SCHEMA`, `TABLE`, `COLUMN`), in the schema page and in the table Grants tab.
   Colours are theme variables, so they work on the light and the dark theme. The same look is meant for
   the object tabs later.
2. **Findings name the tables.** The facts are lists, not counts: tables with another collation than the
   schema (table collation next to the schema default), fragmented tables (size, free space, free share),
   auto increment columns (as before). The count stays in the title; the list is cut at 20 tables per
   finding with a "N more not listed" line. Older servers without window functions show the counts only.
3. **Grants on objects.** The Grants block also lists the grants on single tables and columns of the
   schema (`mysql.tables_priv`, `mysql.columns_priv`), as the table Grants tab does for one table, at most
   50 lines. A user with only object grants is therefore visible.
4. Not changed: the five statements (the table list statement carries the three lists, the grants
   statement carries the four levels), the cache, `R`, copy and save.

## Amendment 2 (2026-12-16): tables without a primary key

5. **Tables without a primary key** are a finding of "Facts to look at", listed first, with table, engine,
   approximate rows and size (20 per schema, biggest first; the count in the title is complete). The check
   reads `information_schema.table_constraints` (no `PRIMARY KEY` constraint), not
   `columns.column_key = 'PRI'`: MySQL also reports `PRI` for the first column of a unique `NOT NULL` key
   when the table has no primary key, so the column method misses such tables (checked on a local table).
   The system schemas (`mysql`, `sys`, `information_schema`, `performance_schema`) are not checked.
6. **Duplicate and redundant indexes** stay out of this spec (the Administration panel can read the `sys`
   views for them); the schema page does not repeat that.
7. The fragmented list shows the free share **of the file** (free / (data + index + free)), because
   `data_free` is free tablespace and can be larger than the data (a ratio over data would read 1733 %).
   The finding rule is unchanged (over 100 MB free and free space over 30 % of data plus index).
8. Privileges of table and column grants: keywords in upper case, column names as written.

## Amendment 3 (2026-12-16): grants on all objects

9. The object grants list covers **all objects of the schema**: tables and views (`mysql.tables_priv`),
   columns (`mysql.columns_priv`), procedures and functions (`mysql.procs_priv`, levels `PROCEDURE` and
   `FUNCTION`). Events and triggers have no grant tables of their own (the `EVENT` and `TRIGGER` privileges
   are at schema level). The GLOBAL and SCHEMA privilege lists now include `CREATE TEMPORARY TABLES`,
   `LOCK TABLES`, `CREATE VIEW`, `SHOW VIEW`, `CREATE ROUTINE`, `ALTER ROUTINE`, `EXECUTE` and `EVENT`, so a
   schema grant of `EXECUTE` is visible. The table Grants tab is unchanged.

## Amendment 4 (2026-12-16): readable accounts and privileges

10. The account is drawn as `user@host` in three colours (name bold, `@` dim, host accent; a host with `%`
    bold red) in both grants tables.
11. An account with every privilege is shown as `ALL PRIVILEGES` (`WITH GRANT OPTION` when it has `GRANT`).
    Other long privilege lists wrap at a comma (56 characters) and continue under the Privileges column.
    The copy text keeps each list on one line.
