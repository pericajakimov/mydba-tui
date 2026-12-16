# InnoDB Status Requirements

## Goal

A DBA troubleshooting a busy server repeatedly runs `SHOW ENGINE INNODB STATUS`
and scrolls through several thousand characters to find three things: how far
purge is behind (history list length), whether long transactions are open, and
what the last deadlock was. The InnoDB Status tab in Administration shows those
answers on one screen, without the full status dump, and stays consistent with
the other Administration tabs (load once, `R` to refresh, opt-in live updates,
transparent SQL).

Source of truth: `docs/07-administration.md`, section *InnoDB Status*.

## Terminology

- **History list length (HLL):** number of undo log records not yet purged.
  A growing HLL usually means a long-running transaction or a lagging purge.
- **Deadlock section:** the `LATEST DETECTED DEADLOCK` part of
  `SHOW ENGINE INNODB STATUS`. InnoDB keeps only the most recent deadlock.

## User Stories and Acceptance Criteria

### 1. See InnoDB health at a glance

As a DBA, I want a single InnoDB Status tab with a concise summary, so that I
can judge InnoDB health without reading the full status output.

- WHEN the Administration screen is shown THEN the system SHALL list an
  "InnoDB Status" tab after "Metadata Locks" and before "Users".
- WHEN the tab is first activated THEN the system SHALL load the data once and
  SHALL NOT poll the server on its own.
- WHEN the tab is re-activated after being loaded THEN the system SHALL
  re-render from cached data without querying, consistent with the Replication
  tab. (`R` is the way to get fresh data.)
- WHEN data has loaded THEN the system SHALL show a summary containing History
  List Length, Active Transactions, and Latest Deadlock, and SHALL show the
  time of the last refresh.
- The system SHALL NOT show the complete `SHOW ENGINE INNODB STATUS` text in
  the main view.

### 2. History list length

As a DBA, I want the current history list length with a health hint, so that I
can spot purge lag early.

- WHEN the history list length can be read THEN the system SHALL show it as a
  number with thousands separators.
- WHEN the history list length is at or above a warning threshold THEN the
  system SHALL highlight it as a warning, and above a higher threshold as an
  error. Default thresholds: warn at 100,000, error at 1,000,000. (Values to be
  confirmed in design.)
- WHEN the value cannot be read (counter disabled, no privilege, unsupported
  server) THEN the system SHALL show "unavailable" with the reason, not `0`.
- WHEN live updates are on THEN the system SHALL keep a rolling in-session
  trend of the history list length and show it as a compact graph, reusing the
  shared time-series renderer.

### 3. Active transactions summary

As a DBA, I want a short summary of open InnoDB transactions, so that I can see
whether something long-running is holding purge back.

- The system SHALL show: total active transactions, how many are in LOCK WAIT,
  and the age and connection id of the oldest transaction.
- WHEN there are no active transactions THEN the system SHALL say so plainly
  (the healthy default).
- WHEN the oldest transaction age is at or above a warning threshold THEN the
  system SHALL highlight it. Default: warn at 60 seconds, error at 600 seconds.
  (To be confirmed in design.)
- The summary SHALL point to the Transactions tab for the full list rather than
  duplicating it.

### 4. Latest deadlock

As a DBA, I want to read the latest detected deadlock, so that I can diagnose
which statements and locks were involved.

- WHEN a deadlock section exists THEN the system SHALL show a short summary:
  the detection timestamp (as reported by InnoDB) and the number of
  transactions involved, plus which one was rolled back when it can be
  determined.
- WHEN the user presses `Enter` or `D` THEN the system SHALL open a detail
  modal with the full deadlock text, scrollable, with SQL statements
  syntax-highlighted where practical.
- WHEN no deadlock has been detected since startup THEN the system SHALL say
  "No deadlock recorded" (the healthy default).
- WHEN the status output cannot be read (missing `PROCESS` privilege) THEN the
  system SHALL show a clear message naming the missing privilege and SHALL
  still show the other sections that did load.
- WHEN the deadlock text cannot be parsed THEN the system SHALL fall back to
  showing the raw section text rather than an empty result.
- WHEN the server reports a cumulative deadlock count (for example the
  `lock_deadlocks` InnoDB metric) THEN the system SHALL show it as context
  ("N since startup"). This is best-effort and omitted when unavailable.

### 5. Refresh and live updates

As a DBA, I want the same refresh controls as the other tabs, so that I do not
have to learn anything new.

- `R` SHALL refresh now.
- `L` SHALL start and stop live updates; live updates are off by default and
  never auto-start.
- `I` SHALL cycle the shared refresh interval (5, 10, 30, 60 seconds) and
  persist it to `refresh_interval`, exactly as the other live tabs do.
- WHILE live is on THEN the system SHALL query only while this tab is the
  active tab.
- WHILE a fetch is running THEN the system SHALL NOT start a second one.
- The footer SHALL show these bindings only when the InnoDB Status tab is
  focused.

### 6. Open in SQL Workspace

As a DBA, I want to copy the full status statement into the workspace, so that
I can run it or keep the output.

- WHEN the user presses `W` THEN the system SHALL send `SHOW ENGINE INNODB
  STATUS` to the SQL Workspace, following the Process List "Open in SQL
  Workspace" behavior (append when the editor has content, replace when empty).
  The statement is sent untagged because it is user-visible SQL.

### 7. SQL transparency

- All SQL the tab executes SHALL be tagged with `/* mydba */` and written to
  the SQL log under an `administration.innodb_status` source name.
- Substantial queries SHALL live in `src/mydba_tui/sql/admin/` as `.sql` files;
  trivial one-liners MAY stay inline, as the Status tab does.

### 8. Compatibility and graceful degradation

- The tab SHALL work on the first-class targets (MDBA-0024): Oracle MySQL 8.0,
  8.4, 9.7 and later (including the future 26.x series), with Percona Server,
  PXC, and Aurora MySQL variants. Version checks SHALL NOT assume a maximum
  major version.
- On best-effort servers (MySQL 5.7 and earlier, MariaDB) the tab SHALL NOT
  crash or show a traceback; parts that cannot be read are labeled
  unavailable. No code or tests are written solely to make those servers work.
- WHEN any single data source fails THEN the system SHALL show that part as
  unavailable with a short reason and SHALL still render the remaining parts.
- The tab SHALL be read-only. It SHALL NOT change any server setting (for
  example it SHALL NOT enable `innodb_print_all_deadlocks` or InnoDB metric
  counters).
- The tab SHALL NOT crash or show a traceback for any server error.

### 9. Documentation and tests

- `docs/07-administration.md`, `README.md`, `ROADMAP.md`, and `CHANGELOG.md`
  SHALL be updated to describe the tab, and `docs/21-project-status.md` SHALL
  mark Administration complete.
- The service layer (parsing, thresholds, fallbacks) and the view bindings
  SHALL have tests, following the existing `tests/services` and
  `tests/ui/test_administration.py` style.

## Out of Scope

- Displaying or searching the full `SHOW ENGINE INNODB STATUS` output in-app
  (use `W` and the SQL Workspace).
- Other InnoDB status sections: semaphores, file I/O, insert buffer, log
  sequence numbers, buffer pool, row operations. The Monitoring > InnoDB tab
  already covers buffer pool and log metrics.
- Deadlock history beyond the single latest deadlock InnoDB keeps. No
  persistence of deadlocks across sessions.
- Killing transactions from this tab (use the Transactions tab).
- Changing `innodb_print_all_deadlocks` or any other setting.
- Background sampling when the tab is not visible (see backlog item
  `monitoring-background-sampling`).

## Open Questions

Answer by editing this file; the design is written after they are settled.

1. **Deadlock source.** The latest deadlock is only available from
   `SHOW ENGINE INNODB STATUS`, which requires the `PROCESS` privilege and is
   returned as one large text value that must be parsed. Is relying on that
   acceptable? (Recommended: yes, with the raw-text fallback in story 4.)
   Answer: yes
2. **History list length source.** Proposed order: `information_schema.
   innodb_metrics` (`trx_rseg_history_len`, already used by Monitoring), then
   the `History list length` line of `SHOW ENGINE INNODB STATUS` as a
   fallback. Fine?
   Answer: yes
3. **Thresholds.** Are the default warn/error thresholds (HLL 100,000 /
   1,000,000; oldest transaction 60 s / 600 s) reasonable, and should they be
   fixed constants for now rather than configurable? (Recommended: constants,
   configurability deferred to `themes-and-config-polish`.)
4. **HLL trend graph.** Keep it in this spec, or drop it to keep the first
   version small? (Recommended: keep; it reuses the Replication lag chart
   approach and is the most useful live view of purge lag.)
   Answer: keep
5. **Tab position.** After "Metadata Locks" and before "Users", matching the
   order in `docs/07-administration.md`. Fine?
    Answer: yes