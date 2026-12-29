# AGENTS.md

This Orcan starter applies until the repository records its own map and commands.
Fill in those details from the repository's existing configuration when asked to
tailor these instructions. Keep shared rules aligned in `CLAUDE.md` when present.

## Project Layout

- List the main source, test, configuration and documentation directories, one
  line per directory. Identify the entry point when it helps locate the code.
- Never read or search `.git/`, `node_modules/`, `.venv*/`, `venv/`, `dist/`,
  `build/`, `coverage/`, `__pycache__/`, lockfiles, raw log files, `.env*`, keys
  or credentials. Respect repository and agent ignore files.
- Record project-specific generated outputs and other directories to exclude.
  Read migrations and fixtures only by exact path when directly relevant to the task.

## Fast Code Navigation

- Use `rg` with the narrowest relevant path. Start with the affected command,
  symbol, module or error.
- Find the matching line with `rg -n` and read only the relevant range with
  `sed -n`. Read an entire long file only when necessary.
- Follow imports, callers, direct test references and stack traces. Open files
  that the evidence points to and skip speculative reading.

## Test & Verification Rules

- Detect the test runner and lint or type checker from project configuration
  such as `package.json`, `pyproject.toml`, `Makefile` or CI workflows. Record
  the actual commands for a single test file, one test by name and a check of
  changed files only. Use the repository's configured tools and dependencies.
- Select one-shot mode and concise output with flags the runner supports.
  Include a file path even when filtering by name.
- Run the full suite only for changes to shared libraries or core code, build or
  CI configuration, database schemas, or on explicit user request.

## Orcan project environments

- For Python projects, use `uv run` through Orcan's configured tool entry point.
- Use the container venv selected by `UV_PROJECT_ENVIRONMENT`. Ignore host
  `.venv` directories and preserve their contents.
- Keep installed dependencies, build outputs and tool caches out of worktrees.
- Use Orcan's workspace/project paths and isolate outputs of parallel runs.
- Use Orcan's `gradle`, `orcan-project-tool ./gradlew`, or `sbt` for JVM builds.
- Use Orcan's `cargo`. Keep `CARGO_TARGET_DIR` under the project runtime.
- Install local npm/pnpm dependencies only in an isolated project view.
- Leave shared package cache maintenance to Orcan.
- If a tool still writes into the worktree, report the unsupported invocation.

## Execution Discipline

- Share a brief plan of 3–5 points before editing. Work inside the target repo
  and preserve user changes.
- Keep secret material out of Git. Avoid note files such as `PLAN.md`,
  `TODO.md` and `SUMMARY.md` unless requested.
- Get approval before destructive Docker cleanup, user config overwrites or
  Git history rewrites. Host tools and paths may be unavailable in the container.

## Parallel Execution Safety

- Edit only files directly assigned to the task. If you need an unassigned
  shared file such as global config, a router, core types or a lockfile, stop
  before editing it and flag the dependency in the handoff.
- Isolate test processes, ports, databases and per-task `tmp/` or coverage
  paths as applicable. Avoid fixed shared ports, global database resets and
  shared output directories.
- Keep formatting and refactors within the changed code. Preserve other
  worktrees and concurrent edits.

## Fast Handoff

- Done means the unit or integration test for the changed module passes and the
  configured lint or type check passes for the modified files only.
- Review `git status --short`, `git diff` and `git diff --cached`. Leave only
  task-related changes of your own. Remove your temporary files and commented-out
  code, and preserve pre-existing or concurrent edits.
- Give a handoff summary in at most four short bullets covering changed files,
  exact focused verification commands and results, and dependencies or risks for
  parallel work. Mark skipped or blocked checks explicitly.
- Use the workspace session brief for handoff notes when applicable.

## Authorship and publication

Never add your own AI attribution to commits or to GitHub, GitHub Enterprise
(GHE) or GitLab PRs, MRs, issues, work items, comments, reviews or replies.
This includes model Co-Authored-By trailers, generated-by or assistance
footers, signature emoji and session URLs. Before committing or publishing,
check your own additions for attribution, including edits to someone else's
text. Preserve existing signatures, attribution, authorship, trailers and
cryptographic signatures exactly. Never strip them with regexes or rewrite
prior content to remove attribution. Keep Git signing enabled where configured.
