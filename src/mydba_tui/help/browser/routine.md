---
summary: "A procedure or function: type, returns, definer, determinism, parameters, source."
order: 100
keywords: [procedure, function, routine, returns, definer, deterministic, data access, parameters, source]
related: [browser/dependencies, browser/ddl]
parent: browser/panel
keys: browser
---
# Procedure or function

## What it is

The properties of a stored procedure or function, and its source code. The Parameters tab lists its parameters.

## Using this view

| Field | Meaning |
|---|---|
| `Type` | `PROCEDURE` or `FUNCTION` |
| `Returns` | Return type (functions only) |
| `Definer`, `Security` | Account it runs as, `DEFINER` or `INVOKER` |
| `Deterministic` | Declared to give the same result for the same input |
| `Data Access` | `CONTAINS SQL`, `NO SQL`, `READS SQL DATA` or `MODIFIES SQL DATA` |
| `Created`, `Modified` | Timestamps |
| `Comment` | The routine comment |

The source is shown below, highlighted. The **Parameters** tab lists each parameter with its mode (`IN`, `OUT`, `INOUT`), name and type.

{keys}

## DBA notes

- **Watch for:** `DETERMINISTIC` declared on a function that is not: with binary logging it can make replicas differ.
- **Watch for:** `MODIFIES SQL DATA` called from a trigger or a view: it can fail or surprise.
- **Note:** a stored routine is compiled on first use in each session, so the first call is slower.
