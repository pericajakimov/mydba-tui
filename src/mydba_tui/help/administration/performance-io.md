---
summary: "Files with the most I/O, by bytes."
order: 160
keywords: [io, file io, io_global_by_file_by_bytes, disk, ibd, binlog, redo, read, write]
related: [administration/performance-waits, administration/performance-tables]
parent: administration/performance
keys: administration:table
---
# Performance: I/O

## What it is

The files with the most I/O, by bytes read and written. It comes from `sys.io_global_by_file_by_bytes`.

## Using this view

Source: `sys.io_global_by_file_by_bytes`. One row per file with bytes read and written.

- **Do:** `Enter` shows server-wide I/O by wait type and by thread, as context.

{keys}

## DBA notes

- **Why it matters:** finds the files behind disk load: table files (`.ibd`), the redo log, binary logs, temporary files.
- **Watch for:** a temporary file near the top: queries spill sorts or joins to disk.
- **Tip:** map a table file name to the table, then see it in **Tables**.
