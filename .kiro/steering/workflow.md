# Development Workflow

## Feature and change workflow

Follow this sequence for every feature, fix, or change:

1. **Build** the feature or change.
2. **User tests** it (I wait for the user to try it).
3. **User confirms** it works as expected.
4. **Align all documentation before committing.** Update every doc affected by
   the change — `README.md`, `ROADMAP.md`, `CHANGELOG.md`, files under `docs/`,
   and any relevant ADRs. Docs must reflect reality before the commit is made.
5. **Provide one commit message** that covers the code and docs together.

## Rules

- Never leave docs stale. If a change alters behavior, keybindings, features,
  status, or configuration, the docs must be updated in the same commit as the
  code.
- Do not commit on the user's behalf unless explicitly asked. Provide the
  commit message and let the user commit.
- Before proposing a commit message, verify docs are aligned with the change.

## Quality gates before committing

- Run `make lint`, `make typecheck`, and `make test` (or `make format lint typecheck test`). All must pass.
- Add or update tests for new features and bug fixes (do not add tests unless
  the change warrants them or the user asks).

## Commit message format

Format taken from this repository's history (`feat(admin): add InnoDB Status
tab`, `feat(errors): ...`, `docs: ...`). Long and detailed is wanted; keep the
shape.

**Subject line:** `type(scope): subject`

- `type`: `feat` (new behavior), `fix` (bug fix, freeze, slowdown), `docs`
  (documentation or spec files only), `refactor`, `test`, `perf`, `chore`,
  `release`.
- `scope` (optional): the area, for example `logging`, `browser`, `admin`,
  `monitoring`, `connection`, `workspace`, `errors`, `specs`.
- Imperative, lower case after the colon, no trailing period, about 70
  characters or fewer. No capital "Add ..." or "Stop ..." subjects.
- Code, tests, docs, and spec files in one commit: use the type of the main
  change and say the rest in the body.

**Body** (blank line after the subject), in this order:

1. A short paragraph: what the change is and why it was needed, with the
   measured evidence when there is one (for example the numbers from a real run).
2. Bullet list of what changed, grouped by area when it is long (a plain heading
   line such as `Connections`, `SQL Workspace`, `Fixes found along the way`, then
   its bullets). Each bullet says what the user or the code does differently, and
   names files, helpers, or keys where that helps a later reader.
3. A `Docs:` line listing the documents updated (docs files, README, ROADMAP,
   CHANGELOG, ADRs, spec folder and whether the spec is marked
   done).
4. A last line with the test status, for example `750 tests; make format lint
   typecheck test pass.`

Example shape:

```
fix(browser): stop the UI freezing when returning to the Object Browser

On a slow link (Aurora over an SSH tunnel, about 330 ms per statement) ...

Object Browser
- A return keeps the tree and content and merges the schema list in the
  background ...

Connect
- Server detection runs on the connect worker (open_and_detect) ...

Docs: docs/object-browser.md, docs/administration.md, docs/architecture.md, README, ROADMAP, CHANGELOG;
spec workspace-exit-speed marked done.
750 tests; make format lint typecheck test pass.
```

## Resume prompts for a new session

When the user will continue in a new session (or asks how to resume), give a **resume
prompt in a fenced code block**, never as quoted text, bold text, or inline file links:
pasted links lose their file names and the new session cannot tell which file is meant.

- Use plain repository-relative paths written out in full
  (`.kiro/specs/<spec-name>/requirements.md`, `ROADMAP.md`), never a bare
  `requirements.md` or `design.md`.
- Name the project and the spec, say what to read first, and say the next step.
- Include what only the user can do when it matters (for example, "tell me when to run
  the Aurora session").

Example:

```
Continue the spec "object-tabs-look" for the mydba-tui project.

First read ROADMAP.md (the Now block and the 0.10.0 table), then
.kiro/specs/object-tabs-look/requirements.md (approved, with decisions).

Next step: write .kiro/specs/object-tabs-look/design.md.
```

## Building a spec: offer a Kiro workflow

A spec is built in this order: requirements, design, `tasks.md`, each reviewed and approved by
the user first. The spec files and the code are committed **together** at the end (one commit
message, see above); the spec files are not committed before the build starts.

When the tasks of an approved spec are ready to build, **ask the user whether to build them as
a Kiro workflow or in the chat session**. Say which one you recommend and why (a workflow suits
a large spec: it starts with a fresh context and ends with an independent review; the chat
session suits a small spec or a small fix). Start a workflow only after the user says yes. The
same question applies whenever another task is large enough to fill the session; for small
changes do the work in the chat session without asking.

If the user chooses a workflow:

- **Chat session:** specs, design talk, answering questions, starting and watching the workflow,
  the docs close-out (step 4 above) after the user has tested, and the commit message.
- **Workflow:** all code tasks of the spec in one run, in order, then an independent review step
  (a different agent that re-reads the spec and the diff), at most two fix passes. Tasks that
  share files do not run in parallel. Small fixes the user asks for after testing may be done in
  the chat session.

The brief for the workflow must be self-contained and carry:

- The absolute paths of `requirements.md`, `design.md` and `tasks.md`, the task numbers in scope
  and the tasks that are not (docs close-out and the user's real check).
- "Never commit, amend, push or stash; leave the changes in the working tree." (The user commits.)
- "Never run `make run`." Run tools through the Makefile: `make format lint typecheck test`,
  after each task that changes code. After `make format`, restore only the unrelated reformatted
  files (`git checkout -- .kiro/specs/_archive docs/coding-standards.md`), never anything else:
  a broader restore can drop the user's uncommitted edits (it once dropped this section).
- Read-only SQL only; the local MySQL may be probed with the `mysql` client (no `-u`).
  Nothing is ever run that changes data on any server.
- Confidentiality: no customer, profile or server name, and no real IP, UUID or account name
  from the user's environment, in code, tests, docs or spec files; the review greps the diff.
- The project's known pitfalls (Textual reserved attribute names, the UI thread sends no
  statement, rows read by position, theme variables for colours, no async test plugin,
  hidden widgets report size 0). Point the agent at the memory notes of the repository.
- The review step checks every requirement against code and tests, re-runs the quality gates,
  and greps the diff for confidential names.
- The final report lists files changed, test counts, deviations from the design, and anything
  that could not be verified.

**After the workflow:** the agent checks the result itself (gates, `git status`, confidential
strings), summarises it, tells the user what to try (`make all`), and waits. Real-server
findings go into the spec (`design.md` Decisions or an amendment), then the docs are aligned
and one commit message is given.
