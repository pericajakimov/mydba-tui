---
summary: "Read the latest InnoDB deadlock and decide how to prevent it."
order: 40
keywords: [deadlock, innodb, rollback, victim, lock order, 1213, show engine innodb status]
related: [administration/innodb-status, administration/deadlock-detail, administration/innodb-locks, administration/transactions]
---
# Read an InnoDB deadlock

## What it is

InnoDB rolled back a transaction because of a deadlock. This guide shows how to read the report and how to prevent the next one.

## Using this view

1. **Do:** open **Administration**, then **InnoDB Status** (`A`).
2. **Do:** look at **Latest Deadlock**: when it happened, how many transactions, which one was rolled back (the victim).
3. **Do:** press `D` or `Enter` to read the full text. Statements are highlighted.
4. **Do:** for each transaction note the statement it ran, the lock it **held** and the lock it **waited for**.
5. **Do:** find the cycle: transaction 1 waits for what transaction 2 holds, and the reverse.
6. **Do:** press `T` to send the statements to the SQL Workspace and `EXPLAIN` them.

- **Note:** "No deadlock recorded" means none since the server started.
- **Tip:** the table and index in the lock lines say where the conflict is.

## DBA notes

- **Why it matters:** a deadlock is not a bug in MySQL. InnoDB rolls back one transaction, and the application gets error 1213 and must retry.
- **Do:** the usual fixes: touch tables and rows in the same order everywhere, keep transactions short, commit sooner, and add an index so a statement locks fewer rows.
- **Note:** `REPEATABLE READ` takes gap locks; `READ COMMITTED` takes far fewer and can remove some deadlocks.
- **Note:** InnoDB keeps only the **latest** deadlock. Set `innodb_print_all_deadlocks` to write every one to the error log.
- **Watch for:** a high deadlock count since startup that grows: a pattern, not an accident.
