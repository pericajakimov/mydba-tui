# Object Browser

## Purpose

The Object Browser provides fast, keyboard-driven access to MySQL database objects and their metadata.

Its primary objective is to eliminate repetitive metadata queries while preserving complete transparency about the information being presented.

The Object Browser is intended for inspection, understanding and navigation of database objects. It is **not** intended for browsing table data by default.

---

# Design Goals

The Object Browser should:

- Be metadata-first.
- Load information quickly.
- Avoid unnecessary SQL.
- Require minimal typing.
- Present information in a consistent layout.
- Support large databases.
- Never execute expensive operations automatically.

---

# Supported Object Types

The Browser supports:

- Schemas
- Tables
- Views
- Stored Procedures
- Functions
- Events
- Triggers

Future object types may be added without changing the navigation model.

---

# Layout

The Object Browser uses a split-pane layout:

```
+------------------------------------------------------------------+
| Header                                                           |
+------------------------------------------------------------------+
| Status Bar (connection info)                                     |
+------------------------------------------------------------------+
|              |                                                    |
| Browser Tree |          Content / Working Area                   |
| (schemas,    |                                                    |
|  objects)    |   (metadata, DDL, SQL results)                    |
|              |                                                    |
|              |                                                    |
+------------------------------------------------------------------+
| Footer (key bindings)                                            |
+------------------------------------------------------------------+
```

The left panel contains the tree-style object browser (always visible).
The right panel shows metadata for the selected object or SQL workspace.

The browser panel remains visible while navigating between objects
and while using the SQL workspace.

---

# Navigation

The Browser follows a hierarchical tree structure.

```
Schemas

    sales
        Tables (42)
        Views (3)
        Procedures (7)
        Functions (2)
        Events (1)
        Triggers (5)

    reporting
        ...

    mysql
        ...

    sys
        ...
```

Selecting an object opens its metadata view; selecting a schema opens the schema page (see Schema View).

No table data is loaded automatically.

Object counts are displayed next to each category name (the schema page lists them with the other schema facts). Schema contents
are loaded lazily — only when a schema node is expanded for the first time.
Individual objects within a category are also loaded lazily on expansion.

---

# Schema View

Selecting a schema node shows the **schema page**: what a DBA wants to know about a
database before opening any table. It is one scrollable page, not tabs, in these sections:

- **Schema**: default character set and collation; default encryption and read-only flag (MySQL 8.0 and later).
- **Size**: data, index and total size, free space, fragmentation, free of file (free space as a share of data plus index plus free; it is the figure to read when fragmentation is high), approximate rows, and the share of all schemas on the server. These are the table statistics MySQL keeps, so they are estimates (MySQL 8.0 caches them for `information_schema_stats_expiry` seconds).
- **Objects**: counts of tables, views, procedures, functions, events, triggers, and partitioned tables.
- **Storage engines**: tables and size per engine.
- **Largest tables**: the 10 biggest base tables by data plus index, with their share of the schema (MySQL 8.0 and later).
- **Facts to look at**: the findings, each naming what it is about. Base tables without a primary key (read from `table_constraints`, so a table with only a unique `NOT NULL` key is listed too; the system schemas are not checked), tables whose collation differs from the schema default (with both collations), fragmented tables (over 100 MB free and free space over 30 % of the table size, with size, free space and the free share of the file), auto increment columns at 80 % or more of their range (warning from 80 %, critical from 95 %); then the oldest and newest table creation and the latest update. At most 20 tables are listed per finding (the count in the title is complete). The block title is warning-coloured with findings and success-coloured without. The table names need window functions (MySQL 8.0); older servers show counts only.
- **Grants**: the GLOBAL rows (once per user) and the SCHEMA rows that apply to the schema, laid out like the table Grants tab. A `mysql.db` grant on a pattern (`app\_%`) is listed with its pattern. Below them, the grants on single objects of this schema, at most 50 lines: tables and views (`mysql.tables_priv`), columns (`mysql.columns_priv`, the columns of one table and privilege on one line), procedures and functions (`mysql.procs_priv`). The global and schema lists include the routine, view, event, temporary table and lock privileges (`EXECUTE`, `CREATE ROUTINE`, `ALTER ROUTINE`, `CREATE VIEW`, `SHOW VIEW`, `EVENT`, ...).

Privileges: an account with every privilege we read (the grant option aside) is shown as `ALL PRIVILEGES [WITH GRANT OPTION]`; the global list includes `PROCESS`, `RELOAD`, `FILE`, `SUPER` and `SHUTDOWN` for that test, dynamic privileges are not read. Longer lists wrap at a comma, and the next line starts under the Privileges column (56 characters wide). The account is drawn in three colours (name bold, `@` dim, host accent, a host with `%` bold red).

Look: every block has a coloured title and a thin rule above it, the grant levels have one colour each (`GLOBAL`, `SCHEMA`, `TABLE`, `COLUMN`, `PROCEDURE`, `FUNCTION`; the table Grants tab uses the same colours), and the colours are theme variables, so they follow the light and the dark theme.

## The schema details cache

The page is not read when it is selected. Right after a connection is up, a background load (Monitoring connection, the UI connection as fallback on `R`) reads the details of **all schemas at once** with five aggregate statements (`sql/browser/schema_*.sql`: header, engines, table lists, auto increment, grants) and keeps them in memory. Selecting a schema draws from that copy and sends no statement. The page header shows the time of the read.

- `R` reloads the tree, rebuilds the dependency graph and reads the schema details again.
- Until the first read ends the page says `Loading schema details`; it fills in by itself.
- If the read fails, the page shows the error and `R` reads again. A section that fails alone (engines, auto increment, grants, largest tables) says why and the rest of the page is shown.
- A schema created after the read shows "Not in the schema details" until `R`.
- Servers without the MySQL 8.0 columns (5.7, MariaDB) use a second form of the header statement and leave out encryption, read-only and, without window functions, the largest tables; this is remembered per connection.
- `G` copies the page as plain text (sizes also as exact byte counts) and `F` saves it.

Focus: the tree and the schema page each have a frame that is bright when they have focus and dim when they have not (`F4` switches), as the SQL Workspace results panel does. The same principle for the whole app is the planned spec `app-look-and-focus`; the same look for the object tabs is `object-tabs-look`.

Decision: MDBA-0036. Spec: `.kiro/specs/schema-details/`.

---

# Metadata-First Philosophy

Selecting an object should answer:

> "What is this object?"

rather than

> "What data does it contain?"

Sample data is always an explicit user action.

---

# Table View

The Table View provides quick access to the most useful administrative information.

A persistent header showing `schema.table` is displayed above the tabs, visible regardless of which tab is active.

Available tabs:

- General
- Columns
- Indexes
- Partitions
- Foreign Keys
- Triggers
- Grants
- Dependencies
- DDL
- Sample Data

---

# General Information

General Information provides a concise overview of the table.

Displayed fields include:

- Storage engine
- Row format
- Row count (approximate)
- Average row length
- Data size
- Index size
- Total size
- Free space
- Fragmentation percentage
- Auto increment value
- Collation
- Create options
- Creation time
- Last update time
- Last checked time
- Comment

The goal is to quickly determine the overall state of the table without reading the DDL.

---

# DDL

The DDL view displays the output of `SHOW CREATE TABLE`.

Requirements:

- Proper indentation.
- Scrollable.
- Easy to read.

The displayed SQL should closely resemble the output produced by `mysqldump`.

Syntax highlighting will be added in a future iteration as a unified feature across all SQL-displaying views.

---

# Columns

The Columns view displays:

- Position
- Column name
- Data type
- Nullable
- Key type (PRI, UNI, MUL)
- Default value
- Extra (auto_increment, etc.)

Information already obvious from the DDL is intentionally omitted from the default view.

Examples of omitted fields:

- Character set
- Collation
- Comments

These remain available in the DDL when needed.

---

# Indexes

The Indexes view displays:

- Index name (PRIMARY highlighted, UNIQUE indicated)
- Columns (including functional expressions)
- Index type (BTREE, HASH, FULLTEXT, SPATIAL)
- Cardinality with selectivity percentage
- Low selectivity warning for non-primary indexes
- Visibility (INVISIBLE flag when applicable)
- Size per index (from `mysql.innodb_index_stats`, when available)
- Comment

Indexes are grouped by name with PRIMARY listed first. The purpose is to provide a quick overview of index design and usefulness.

---

# Partitions

The Partitions view displays information obtained from `information_schema.partitions`.

Non-partitioned tables display "Table is not partitioned."

For partitioned tables, the view shows:

Header (table-level):

- Partition method (RANGE, LIST, HASH, KEY)
- Partition expression

Tabular per-partition details:

- Partition name
- Description (range boundary or list values)
- Row count
- Data size
- Index size
- Total size

This view should provide enough information for operational troubleshooting without requiring manual metadata queries.

---

# Foreign Keys

The Foreign Keys view displays two sections:

**References** (outgoing): FK constraints defined on this table pointing to other tables.

**Referenced By** (incoming): FK constraints from other tables pointing to this table.

Each foreign key is displayed as:

- Arrow summary line showing column mapping (e.g., `customer_id → customers(id)`)
- Dimmed multi-line DDL-style declaration (CONSTRAINT, FOREIGN KEY, REFERENCES, ON DELETE/UPDATE rules)

Multi-column foreign keys show all columns on one line.

Note: MySQL does not support cross-schema foreign keys, so schema names are omitted.

---

# Triggers

Displays all triggers defined for the table.

For each trigger:

- Name (bold cyan)
- Event (INSERT, UPDATE, DELETE)
- Timing (BEFORE, AFTER)
- Definer
- Creation timestamp
- SQL body (raw text)

Multiple triggers are separated by a horizontal line.

Syntax highlighting for the body will be added in a future iteration.

---

# Grants

Displays the effective privileges on the selected table by combining all grant levels:

- **GLOBAL** — privileges from `mysql.user` (apply to all tables)
- **SCHEMA** — privileges from `mysql.db` (apply to all tables in the schema)
- **TABLE** — privileges from `mysql.tables_priv` (specific to this table)
- **COLUMN** — privileges from `mysql.columns_priv` (specific columns on this table)

Displayed in tabular format with User, Level, and Privileges columns.

View-specific privileges (`CREATE VIEW`, `SHOW VIEW`) are excluded from the table context.
Empty table-level entries (created by column-only grants) are filtered out.

The goal is to provide an immediate understanding of who can access this table and through which privilege level.

---

# Dependencies

The Dependencies tab shows all database objects that reference the currently selected table.

Dependencies are discovered by parsing SQL definitions with sqlglot (MySQL dialect) and building an in-memory dependency graph. This provides accurate results based on actual SQL syntax rather than simple text matching.

The graph is built in the background, once per connection: right after connecting (and after a reconnect), on a worker thread over the Monitoring connection, so the interface never waits for it. Going to another screen and back does not rebuild it. The Refresh action (`R` key) rebuilds it and reloads the object browser tree. The graph covers all schemas visible in the browser and is cached in memory until the next refresh or reconnection. Without a Monitoring connection (single-connection mode) the graph is built only on `R`.

Displayed information:

- Objects grouped by type (VIEW, PROCEDURE, FUNCTION, TRIGGER, EVENT, TABLE)
- Count per type
- Fully-qualified names (schema.name) for each dependent object

Dependency sources:

- SQL parsing of view definitions, procedure/function bodies, trigger actions, and event definitions
- Foreign key relationships from metadata

While the graph is being built the tab says so and fills in when it is ready. If the build failed, the tab shows the error and "Press R to build again". If it was not started (no Monitoring connection), the tab displays a hint to use Refresh.

## Loading

Nothing in the Object Browser waits for the server on the UI thread. Expanding a node shows
`Loading …` under it and fills in when the read arrives (an error leaf says to collapse and
expand again to retry). Selecting an object shows `⟳ Loading schema.name…` in the content
panel and the tabs appear when the metadata has been read (a table takes 10 statements, so
about 3 s over a slow link); choosing another object meanwhile stops the first read at its
next statement. The sample-data buttons also load in the background.

## Returning to the browser

Leaving the Object Browser (to the SQL Workspace, Administration, or Monitoring) and coming back does not reset it: the tree, the expanded nodes, and the selected object stay as they were. On return the schema list is re-read in the background and merged into the tree (new schemas appear, dropped ones disappear). Objects created in the SQL Workspace show in the object lists after `R` (or a reconnect), which reloads the tree. A new connection reloads everything.

See `docs/19-dependencies.md` for the full design of the Dependency Analysis Engine.

---

# Sample Data

Sample Data is optional and never loaded automatically.

The tab provides two actions:

- **First rows** — executes `SELECT ... FROM table ORDER BY <pk> ASC LIMIT 5`
- **Last rows** — executes `SELECT ... FROM table ORDER BY <pk> DESC LIMIT 5`

Default limit: 5 rows. The limit will be configurable in a future iteration.

If no primary key exists, the query omits the ORDER BY clause.

Smart column handling based on column type:

- Binary columns > 16 bytes: displayed as `<binary>` (not transferred from server)
- Binary columns <= 16 bytes: displayed as hex (e.g., `0xA1B2C3...`)
- Text/varchar/json columns: truncated to 100 characters with `...` suffix
- Other columns: displayed as-is

Results are presented in vertical format (similar to MySQL's `\G` output) with right-aligned column names, one value per line. This handles tables with many columns without horizontal overflow. NULL values are dimmed.

The purpose is only to quickly verify how data inside the table looks. For advanced querying, the SQL Workspace module is available.

---

# View Browser

For Views, the Browser provides:

- SQL Definition
- Columns
- Grants
- Dependencies
- Updatable status

The SQL definition is syntax highlighted and formatted for readability.

Columns display the resolved data types, making the structure easier to understand than reading the SQL alone.

---

# Stored Procedures

For Stored Procedures, the Browser provides:

- Source code
- Grants
- Call hierarchy
- Dependencies

The source code is displayed with syntax highlighting and proper formatting.

Parameter information is intentionally omitted because it is already present in the DDL.

---

# Functions

The Function view behaves identically to the Procedure view.

Available sections:

- Source code
- Grants
- Call hierarchy
- Dependencies

---

# Events

For Events, the Browser provides:

- SQL definition
- General information
- Dependencies

General information is obtained from `SHOW EVENTS`.

---

# Triggers

When browsing triggers directly, the Browser displays:

- SQL definition
- Event
- Timing
- Target table

The SQL definition is syntax highlighted.

---

# Object Loading

Metadata should be loaded only when required.

Selecting one object should never trigger loading metadata for unrelated objects.

This keeps navigation responsive even on large servers.

---

# SQL Transparency

All metadata queries executed by the Browser are recorded in the SQL log.

The Browser never hides the SQL used to obtain its information.

---

# Design Principles

The Object Browser follows these principles:

- Metadata before data.
- Fast navigation.
- Readable presentation.
- Consistent layouts.
- Explicit loading of expensive operations.
- Familiar MySQL terminology.
- Complete SQL transparency.
