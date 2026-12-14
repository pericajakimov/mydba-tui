---
summary: "One statement digest: normalized text and a real sample."
order: 121
keywords: [digest, statement, normalized, sample, executions, first seen, last seen]
related: [administration/performance-top-queries, administration/performance-full-scans]
parent: administration/performance-top-queries
keys: dialog:detail
---
# Statement details

## What it is

A window with one statement digest: the normalized statement, a real sample, and when it was seen.

## Using this view

Opens with `Enter` on a Top Queries or Full Scans row.

| Part | Meaning |
|---|---|
| `Digest` | Hash of the normalized statement |
| `Schema`, `Executions` | From the captured sample |
| `First seen`, `Last seen` | When the digest was first and last recorded |
| **Normalized statement** | The statement with values replaced by `?` |
| **Sample statement** | One real statement with its values |

- **Note:** the sample is read when the window opens. "No sample captured" is possible.
- **Tip:** `G` copies the details as comments and the statements as SQL; `T` is on the grid, to send the statement to the Workspace.

{keys}

## DBA notes

- **Why it matters:** run `EXPLAIN` on the **sample**, not on the normalized text, so the optimizer sees real values.
- **Note:** the sample text can be cut at the server's digest length limit.
