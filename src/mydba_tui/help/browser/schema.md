---
summary: "A schema at a glance: size, collation, objects, largest tables, risks and grants."
order: 5
keywords: [schema, database, size, collation, character set, auto increment, fragmentation, engines, grants, largest tables, encryption, read only]
related: [browser/panel, browser/table-general, browser/table-grants]
parent: browser/panel
keys: browser
---
# Schema
## What it is
The page of one **schema** (database). It shows what a DBA wants to know before opening any table: how big it is, which character set and collation it uses, what it contains, where the space is, what looks risky and who can access it.
The details of **all schemas are read once**, in the background, right after the connection is up, and kept in memory. Selecting a schema only draws from that copy: it sends nothing to the server. The page header says when the copy was read.
## Using this view
Select a schema in the tree. `R` reads the details again (and reloads the tree).
| Section | Shows |
|---|---|
| **Schema** | Default character set and collation; default encryption and read-only flag on MySQL 8.0 and later |
| **Size** | Data, index and total size, free space, fragmentation, **free of file** (the share of the table files that is free space), approximate rows, share of the whole server |
| **Objects** | Counts of tables, views, procedures, functions, events and triggers; partitioned tables |
| **Storage engines** | Tables and size per engine |
| **Largest tables** | The 10 biggest tables by data plus index, with their share of the schema (MySQL 8.0 and later) |
| **Facts to look at** | The findings, each with the tables or columns concerned: **tables without a primary key**, tables with another collation than the schema (with both collations), fragmented tables (size, free space, free share of the file), auto increment columns at 80% or more of their range; then the oldest and newest table and the latest update. The title is **orange** with findings and **green** without |
| **Grants** | Global and schema level privileges that apply to this schema, laid out like the table **Grants** tab; below them the grants on single objects of this schema: **tables and views**, **columns**, **procedures** and **functions** |
- **Do:** `F4` moves focus between the tree and the page. The one with focus has a bright frame; scroll the page with the arrow keys and `PageUp` / `PageDown` when it has focus.
- **Note:** an account that has every privilege is shown as `ALL PRIVILEGES` (with `WITH GRANT OPTION` when it can grant). Other long privilege lists wrap at a comma, and the next line starts under the **Privileges** column. The account is drawn as **user**`@`host; a host with `%` (any machine) is **red**.
- **Note:** each block has its own colour and a line above it. Grant levels have one colour each: `GLOBAL` orange, `SCHEMA` blue, `TABLE` green, `COLUMN` and the routine levels purple (the colours follow the theme).
- **Note:** lists are cut (20 tables per finding, 50 grants); a line says how many more there are. The counts are always complete.
- **Note:** the table names in the findings need MySQL 8.0; on older servers only the counts show.
- **Note:** sizes and rows are the **statistics MySQL keeps**, so they are estimates. MySQL 8.0 can cache them for `information_schema_stats_expiry` seconds (default 86400).
- **Note:** a schema created after the details were read shows "Not in the schema details". Press `R`.
- **Note:** if a section could not be read (for example no access to `mysql.user`), it says why and the rest of the page still shows.
{keys}
## DBA notes
- **Why it matters:** a quick check of a schema you do not know: how much space it uses, what dominates it, and what could hurt soon.
- **Watch for:** **auto increment** columns marked `warning` (80%) or `critical` (95%). When the type is full, inserts fail with a duplicate key error. Plan a change to a larger type (`BIGINT UNSIGNED`) before it happens.
- **Watch for:** **tables without a primary key**. They cannot be replicated efficiently with row-based replication (every change scans the table on the replica), they are hard to deduplicate or repair, and online schema tools and Group Replication need a key. A table with only a `UNIQUE` key on `NOT NULL` columns is listed too: it works as the clustered key, but it is not a primary key. The system schemas (`mysql`, `sys`, `information_schema`, `performance_schema`) are not checked.
- **Watch for:** tables whose collation differs from the schema default. Joins and foreign keys between columns of different collations can stop using indexes. The list shows each table's collation next to the schema default.
- **Watch for:** a user with only **table**, **column** or **routine** grants does not show in the schema level list; look in the list below it.
- **Watch for:** **fragmented** tables (over 100 MB free and free space over 30% of the table size; the list shows the share of the file that is free). `OPTIMIZE TABLE` or `ALTER TABLE ... ENGINE=InnoDB` reclaims space but rebuilds the table.
- **Note:** a grant on a pattern such as `app\_%` is listed with its pattern. `%` matches any run of characters and `_` one character; `\_` is a literal underscore. The table **Grants** tab does not list pattern grants.
- **Tip:** `G` copies the page as text (sizes also as exact byte counts) and `F` saves it to a file.
