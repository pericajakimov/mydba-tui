# Object Tabs Look Requirements

Status: **Notes only (2026-12-16)**, not yet a requirements document. Backlog item 11b, version 0.10.0.
Written while building `schema-details`; to be turned into requirements, design and tasks when the
spec starts, with the user's further notes (together with `small-improvements`, 11a, which has the
auto increment usage in the General tab).

## Goal

The information tabs of the other Object Browser objects (table, view, procedure, function, trigger,
event) get the look and the kind of information of the schema page of `schema-details`
(`ui/schema_view.py`, `docs/06-object-browser.md` "Schema View"), which the user likes.

## Principles to apply (from the schema page)

1. **Blocks.** Every block has a coloured title with a thin rule above it, so blocks are visibly
   separated. Different block, different title colour (theme variables, see `app-look-and-focus`).
2. **Findings name things.** A DBA wants to know which tables, columns, indexes or users are concerned,
   not how many. Counts stay in the title; lists are cut with a "N more not listed" line.
3. **Colour means something.** A findings block is warning-coloured with findings and success-coloured
   without (`✔ nothing to report`); `critical` and `warning` are words as well as colours; grant levels
   (`GLOBAL`, `SCHEMA`, `TABLE`, `COLUMN`) have one colour each (`LEVEL_STYLE`).
4. **One source for screen and copy.** Each tab builds the page and the copy text from one list of
   blocks (`_Page`), with byte counts next to sizes in the copy.
5. **Read once, draw from the cache** where the data is cheap to read for all objects of a schema
   (as the schema details cache); tabs that read per object stay as they are.
6. **Shared code.** The page builder (`_Page`, `grants_table_markup`, `LEVEL_STYLE`, the size helpers)
   moves from `ui/schema_view.py` to a shared module when the second user arrives.

## Details agreed while building the schema page (apply to the tabs too)

- **Accounts** are drawn as `user@host` in three colours (name bold, `@` dim, host accent, a host
  with `%` bold red): `account()` and the `Styled` table cell in `ui/schema_view.py`. Use it wherever
  a user is listed (Grants, definers, dependencies on users).
- **Privileges**: keywords upper case, one space after every comma; a full set is `ALL PRIVILEGES
  [WITH GRANT OPTION]`; long lists wrap at a comma and continue under the Privileges column
  (`display_privileges`, `wrap_privileges`, multi-line table cells).
- **Free of file** next to fragmentation wherever fragmentation is shown (the table General tab).
- **Grants on all objects**, including procedures and functions (`mysql.procs_priv`); the table Grants
  tab already shares the account, level and wrapping helpers.
- **Not yet done on the tabs**: pattern grants (`mysql.db`) on the table Grants tab.

## Per tab: candidate information (to confirm with the user)

| Tab | Candidate additions |
|---|---|
| Table General | Auto increment usage with warning and critical marks (reuse `AutoIncUsage`); free of file next to fragmentation; "no primary key" and "another collation than the schema" as findings; share of the schema size |
| Table Columns | Columns with another collation than the table; auto increment column marked |
| Table Indexes | Duplicate and redundant indexes (`sys.schema_redundant_indexes`, as the Administration panel does), unused indexes if available, low selectivity as a finding |
| Table Foreign Keys | Foreign keys without a supporting index as a finding |
| Table Grants | Pattern grants of `mysql.db` that cover the schema (the schema page already lists them); levels coloured as on the schema page (done in `schema-details`) |
| View, routine, trigger, event | Definer, security type, status, last altered; findings such as a definer that no longer exists |

## Rules that stay

Metadata first, no table data; the UI thread sends no statement; every statement is logged; each
change includes its help topic (`.kiro/steering/help-content.md`); keys that work in any terminal.

## Open questions

1. Which of the candidate additions are wanted, and in which order?
2. Should the object tabs also become one scrolling page per object (like the schema page) or stay
   tabs? Proposal: stay tabs, same look inside each tab.
