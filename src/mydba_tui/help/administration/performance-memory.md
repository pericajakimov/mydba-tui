---
summary: "Current memory by allocation type."
order: 200
keywords: [memory, memory_global_by_current_bytes, allocation, instruments, buffer pool]
related: [administration/performance-tables, administration/variables]
parent: administration/performance
keys: administration:table
---
# Performance: Memory

## What it is

Memory the server uses now, by type of allocation, largest first. It comes from `sys.memory_global_by_current_bytes`.

## Using this view

Source: `sys.memory_global_by_current_bytes`. Memory in use now, by allocation type, largest first.

- **Do:** `Enter` shows current memory by user and by thread.

{keys}

## DBA notes

- **Why it matters:** shows where memory goes besides the buffer pool: per-connection buffers, caches, the data dictionary.
- **Watch for:** one allocation type that keeps growing between reads.
- **Note:** needs the memory instruments of `performance_schema`. Few or no rows can mean they are off.
