---
name: auto-git-commits
description: Manage Git automatically while Codex changes a repository. Use whenever Codex implements, fixes, refactors, tests, documents, or otherwise modifies project files; when a logically complete change should be committed with Conventional Commits; and when an active Goal task needs an isolated branch that is offered for merging only after the goal is complete.
---

# Automatic Git Management

Keep repository history reviewable without taking ownership of unrelated user work.

## Establish the Git baseline

Before the first mutation:

1. Run `git status --short --branch` and record the current branch as the original branch.
2. Inspect existing staged, unstaged, and untracked changes.
3. Treat every pre-existing change as user-owned. Never discard, rewrite, stage, or commit it unless the user explicitly includes it in the task.
4. If task edits overlap user-owned edits in the same file and cannot be isolated safely, stop before staging and ask the user how to proceed.

## Isolate Goal work on a branch

When the system indicates that an active persistent Goal is being pursued:

1. Before the first task mutation, create and switch to `codex/goal-<short-slug>` from the original branch.
2. Derive `<short-slug>` from the goal using lowercase ASCII letters, digits, and hyphens. Keep the branch concise and add a numeric suffix if it already exists.
3. Reuse the current branch when it is already the branch created for that same goal.
4. Keep all goal changes and automatic commits on the goal branch.
5. Remember the original and goal branch names in the working context.

After the entire goal is implemented and verified, report the goal branch and commit summary, then ask whether to merge it into the original branch. Do not switch branches, merge, rebase, squash, delete the goal branch, or push until the user explicitly approves the corresponding action.

For ordinary non-Goal tasks, remain on the current branch unless the user requests a branch.

## Commit each logical change

Treat a change as logically complete when it has one coherent purpose, its affected call sites and tests are updated, and it can be reviewed independently.

For each such change:

1. Run the narrowest relevant verification first. Run broader checks when the change affects shared behavior.
2. Do not commit a known new regression. A confirmed pre-existing failure may remain only when relevant verification passes; report it explicitly.
3. Review `git diff` and identify only files or hunks belonging to the completed change.
4. Stage explicit task paths with `git add -- <path>`. Never use `git add .`, `git add -A`, or another broad staging command when unrelated changes exist.
5. Inspect `git diff --cached --stat` and `git diff --cached` before committing. Unstage anything outside the intended logical change.
6. Create the commit immediately after the logical change is complete.
7. Confirm the resulting status and continue with the next logical change.

Never amend, rewrite history, force-push, or push automatically. Perform those actions only when explicitly requested.

## Write Conventional Commit messages

Use this format:

```text
<type>(<scope>): <description>
```

- Use imperative mood and keep the subject concise.
- Prefer `feat`, `fix`, `refactor`, `docs`, `test`, `perf`, `build`, `ci`, or `chore`.
- Infer a short stable scope from the affected subsystem. Omit the scope only when no meaningful scope exists.
- Add a short body only when it explains why the change was made or records an important constraint.
- Use real newlines in bodies. Invoke `git commit` with multiple `-m` arguments; never put literal `\n` characters in a commit message.

Examples:

```text
refactor(typeflow): extract summary effect handling
test(codegen): accept opaque pointer IR syntax
docs(git): document goal branch workflow
```

## Report progress

After every automatic commit, tell the user the commit hash, subject, verification performed, and any known pre-existing failure. At Goal completion, include the ordered commit list before asking whether to merge into the original branch.
