# Spec-Driven Development

## Purpose

This document explains how new work on `mydba` is planned and built using
Kiro Specs, and how to resume work after a long break or a new chat session.

**Chat history is disposable. These documents are the memory.** Anything
important (goals, decisions, open questions) must be written into a spec file or
into `ROADMAP.md` (plan, status, open questions), never left only in a conversation.

---

# What a Spec Is

A spec is a small folder describing one feature, kept in the repository:

```
.kiro/specs/<feature-name>/
├── requirements.md   WHAT we build and how we know it is done
├── design.md         HOW we build it (files, classes, SQL, UI, risks)
└── tasks.md          Ordered checklist the agent executes one task at a time
```

The three files are written in order. Each one is reviewed and approved by you
before the next is started. This is the main value: you catch wrong
assumptions while they are cheap to fix.

| File | Contains | You review for |
|---|---|---|
| `requirements.md` | User stories and acceptance criteria (`WHEN ... THEN the system SHALL ...`) | Is this what I actually want? Is anything missing or out of scope? |
| `design.md` | Architecture fit, affected modules, SQL, UI layout, keybindings, error handling, test approach | Does it match existing patterns (`docs/architecture.md`, `docs/coding-standards.md`)? |
| `tasks.md` | Small numbered tasks, each traceable to a requirement | Is each task small enough to test by hand? |

---

# When to Use a Spec (and When Not To)

Use a spec for **a feature**: a new Administration tab, a new Monitoring
sub-tab, saved queries, a command palette, an exporter family.

Skip the spec for **small changes**: a bug fix, a keybinding tweak, a typo, a
colour. Just ask for it in a normal chat and follow the usual workflow below.

Rule of thumb: if it needs more than one new file or more than one decision,
write a spec.

---

# Step-by-Step: Your First Spec

1. **Pick a feature** from the next planned (⬜) rows in `ROADMAP.md`.
2. **Start a new Spec session** in Kiro (choose the *Spec* session type rather
   than *Vibe*).
3. **Describe the feature in a few sentences** and tell Kiro to read the
   relevant doc first. Example prompt:

   > Create a spec for "InnoDB Status" in Administration. Read
   > `docs/administration.md` (section InnoDB Status) and
   > `ROADMAP.md` first. Follow the existing Administration tab
   > patterns.

4. **Review `requirements.md`.** Edit it directly in the file, or tell Kiro
   what to change. Approve when it matches your intent. Do not rush this step.
5. **Review `design.md`.** Look especially at: which existing view/base class is
   reused, the exact SQL, the keybindings, and what happens on best-effort
   servers (MySQL 5.7, MariaDB). Approve.
6. **Review `tasks.md`.** Approve.
7. **Execute tasks one at a time.** Open `tasks.md` and click *Start task* next
   to a task (or ask Kiro "do task 2"). One task per run keeps changes small
   and reviewable.
8. **Test by hand** against a real server after each meaningful task.
9. **Close out** using the project workflow below (docs, then commit message).

You can stop after any step. Everything is on disk, so a restarted session loses
nothing.

---

# Resuming After a Break or New Session

A new chat knows nothing. Open it and say:

> Read `ROADMAP.md` and `.kiro/specs/<feature>/tasks.md`, then
> continue with the next unchecked task.

Always-on steering (`.kiro/steering/spec-context.md`) already points Kiro at the
roadmap, so a plain "where are we?" also works.

Rules that keep this reliable:

- **Update `tasks.md` checkboxes** as tasks finish. They are the progress
  record.
- **Record decisions in the spec**, in a `## Decisions` section at the bottom of
  `design.md` (or `requirements.md` for scope decisions). Architecture-level
  decisions also go to `docs/decision-log.md` (append-only).
- **Record open questions** in `ROADMAP.md` under *Open Questions*, not in chat.
- **Changing your mind mid-way:** edit the spec file first, then ask Kiro to
  re-plan the remaining tasks. The file stays the source of truth.

---

# Per-Task Workflow (Project Rule)

This is the existing rule in `.kiro/steering/workflow.md`, applied to specs:

1. Kiro builds the task.
2. You test it.
3. You confirm it works.
4. Kiro aligns docs: `README.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/`, ADRs,
   and the spec's `tasks.md`.
5. Kiro proposes **one commit message** for code and docs. You commit.

Quality gates before any commit (all must pass):

```
make lint        # ruff check
make typecheck   # mypy src
make test        # pytest, in parallel (JOBS=6, about 1 minute)
make test-serial # pytest, one test after the other (about 6 minutes)
make test-spec FILES="tests/ui/test_x.py tests/services/test_y.py"   # chosen files only
```

One feature may span several commits (for example one per task or group of
tasks). Do not leave a half-working feature as the last commit on `main`.

---

# Conventions for This Project

Specs must respect the existing principles. Reviewers (you) should reject a
spec that violates them:

- **SQL-first and transparent** (ADR-0004, ADR-0007): application SQL lives in
  `src/mydba_tui/sql/*.sql`, is tagged `/* mydba */`, and is written to the SQL
  log.
- **Metadata-first** (ADR-0003) and **keyboard-first** (ADR-0005).
- **One server per process** (ADR-0002, ADR-0008: three connections to it),
  one endpoint per profile (ADR-0006).
- **Read-only by default.** Destructive actions (kill, drop) need confirmation.
- **Target MySQL 8.0, 8.4, 9.7 and later (including 26.x), with Percona and
  Aurora variants** (MDBA-0024). Never assume a maximum major version. Compare
  (major, minor) tuples.
- **Degrade gracefully** (no tracebacks, labeled "unavailable") on best-effort
  servers (MySQL 5.7, MariaDB) and when `sys` or `performance_schema` is
  unavailable. Do not write code or tests solely to make those servers work.
- **Reuse existing bases** (for example `LiveTableView`, `KeyValueView`, the
  shared time-series renderer) rather than building parallel code.
- Scope check from `ROADMAP.md`: *does this make a professional MySQL DBA
  faster and more effective in day-to-day work?*

---

# Spec Naming and Layout

- Folder names are kebab-case: `innodb-status`, `saved-queries`.
- One spec per feature. Do not grow a spec into a catch-all.
- Documents in `docs/` are named by topic, without numbers; `docs/README.md` is
  the index. A new document is added to that index in the same change.
- Active and planned specs live flat in `.kiro/specs/<name>/`.
- A finished spec is marked done at the top of `tasks.md` (`Status: Done, <date>`)
  and in its row in `ROADMAP.md` (✅, date, MDBA number).
- Finished specs stay in the repository as history, but out of the way: when a
  version is released, its spec folders move to `.kiro/specs/_archive/<version>/`
  (use `git mv`, then fix the links with a search for `.kiro/specs/<name>/`).
  `ROADMAP.md` then drops the section of the version before the one just released.
  The history stays in `CHANGELOG.md`, the decision log and the archived specs.

# Release Process

When a release is cut:

1. Rename `[Unreleased]` in `CHANGELOG.md` to the version and add the compare links.
2. Bump the version in `pyproject.toml` and `src/mydba_tui/__init__.py`.
3. Update `ROADMAP.md` (**Now** block, version status) and prune it as described
   in its last section *Keeping This File Short*.
4. Archive the spec folders of the released version (see above).
5. The user creates the git tag `v<version>` on the release commit.

---

# Optional: Spec Templates for Manual Writing

If you prefer to draft by hand, use this skeleton for `requirements.md`:

```
# <Feature> Requirements

## Goal
One paragraph: the DBA problem this solves.

## User Stories and Acceptance Criteria
### 1. <story>
As a DBA, I want ..., so that ...
- WHEN ... THEN the system SHALL ...

## Out of Scope
- ...

## Open Questions
- ...
```
