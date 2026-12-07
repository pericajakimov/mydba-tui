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
   CHANGELOG, project status, ADRs, spec folder and whether the spec is marked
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

Docs: docs/06, docs/07, docs/02, README, ROADMAP, CHANGELOG, project status;
spec workspace-exit-speed marked done.
750 tests; make format lint typecheck test pass.
```

## Resume prompts for a new session

When the user will continue in a new session (or asks how to resume), give a **resume
prompt in a fenced code block**, never as quoted text, bold text, or inline file links:
pasted links lose their file names and the new session cannot tell which file is meant.

- Use plain repository-relative paths written out in full
  (`.kiro/specs/<spec-name>/requirements.md`, `docs/21-project-status.md`), never a bare
  `requirements.md` or `design.md`.
- Name the project and the spec, say what to read first, and say the next step.
- Include what only the user can do when it matters (for example, "tell me when to run
  the Aurora session").

Example:

```
Continue the spec "remote-connection-speed" for the mydba-tui project.

First read docs/21-project-status.md (current state and Active Spec), then
.kiro/specs/remote-connection-speed/requirements.md (approved, with decisions).

Next step: write .kiro/specs/remote-connection-speed/design.md.
```
