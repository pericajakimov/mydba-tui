---
summary: "Results of your statements, new ones added below."
order: 20
keywords: [results, output, vertical, \G, row limit, export, copy, scroll, multiple result sets]
related: [workspace/panel, workspace/more-actions-menu]
parent: workspace/panel
keys: workspace
---
# Results

## What it is

The part of the Workspace that shows what your statements returned: a table for each result set, with a summary line.

## Using this view

Each statement adds a block: the statement, its table, and a summary line (rows, time). Several result sets show one after another.

- **Do:** `F4` moves focus here. Arrows and `PgUp`, `PgDn` scroll; the panel scrolls sideways for wide tables.
- **Do:** `G` copies the results and `F` saves them to a file, when this part has focus.
- **Tip:** end a statement with `\G` for vertical output, like the `mysql` client.
- **Tip:** `F8` shows the results full screen.
- **Note:** a table shows at most the **row limit** (default 1,000). `F2` then `R` cycles it: 100, 500, 1K, 5K, 10K, 50K, 100K, no limit.
- **Note:** the table style follows `result_format` in `settings.yaml` (`mysql` bordered, or `simple`).

{keys}

## DBA notes

- **Watch for:** a high row limit on a big result uses memory. For a large export use **Direct export** (`F2` then `D`): rows go to the file and never fill the screen.
- **Note:** `F2` then `E` exports the last result: CSV, CSV with `;`, TSV, JSON, JSONL, SQL INSERT, SQL INSERT batch, XML, HTML, Markdown.
- **Note:** `F9` cancels a running statement with `KILL QUERY` from the UI connection. The rest of the batch is skipped.
