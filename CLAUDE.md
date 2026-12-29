# Orcan

## Project Layout

Orcan manages work context and local processes for coding agents in Docker.
In a live workspace, read its `.manifest.json` and optional session brief first.
Keep this repository's `AGENTS.md` and `CLAUDE.md` identical.

- `bin/` — public `orcan` entry point.
- `cli/` — shell commands and shared CLI helpers.
- `docker/rootfs/` — image binaries, configuration, agent templates and runtime Python; see root `Dockerfile` and Compose files.
- `plugins/` — plugin metadata, hooks and overlays, including Cockpit (Textual) and the Redis executor.
- `scripts/repository/` — host configuration, workspace reconciliation, validation and release tools.
- `scripts/dev/` — isolated UX preview and development checks.
- `tests/` — host pytest suite and container smoke tests; plugins can have their own tests.
- `docs/` — English MkDocs sources, with `mkdocs.yml` and theme overrides in `overrides/`.
- `examples/` — sample configurations and workflows.
- `.github/` — CI and release workflows.
- `.cursor/rules/` — repository rules for Cursor.

Never read or search `.git/`, `node_modules/`, `.venv*/`, `venv/`, `dist/`,
`build/`, `site/`, `coverage/`, `__pycache__/`, lockfiles, raw log files,
`.orcan-test.*/`, `.env*`, keys or credentials. Use Git commands for repository
metadata and bounded command diagnostics for failures. Respect agent ignore files.
Open fixtures only by explicit path when the affected test depends on them.

## Fast Code Navigation

- Start from the changed command, module, or error and scope `rg` to its directory.
  Example: `rg -n 'install_templates' docker/rootfs/usr/local/bin/cursor-init-project`.
- Find the relevant line with `rg -n` and read a short range with
  `sed -n '120,150p' path`. Read a long file in full only when required.
- Follow actual imports, callers, test references or stack traces. Skip speculative reads.
- For a cross-layer change, use `docs/en/change-map.md` to identify the owning code.
- For project seeding, start at `docker/rootfs/usr/local/bin/cursor-init-project` and
  `docker/rootfs/opt/cursor-defaults/templates/`. Workspace-root guidance comes from
  `docker/rootfs/usr/local/lib/orcan/reconcile.py`.
- Settings live in `scripts/repository/` (`settings_model.py`, `settings_tui.py`, `up-plan.py`). Cockpit shortcuts live in `plugins/cockpit/src/orcan_cockpit/shortcuts.py` and tmux keybindings.

## Test & Verification Rules

Host and Cockpit tests use pytest via `make test-host`. The wrapper uses uv with
`requirements-test.txt` and already passes `-q`. Pytest runs once without watch.
Always pass a test path and `--tb=short`. Use uv-managed dependencies.

- One test file: `make test-host TEST_ARGS="tests/host/test_agent_context.py --tb=short"`
- One test by name: `make test-host TEST_ARGS="tests/host/test_agent_context.py -k test_switch_removes_owned_defaults_but_preserves_custom_rules --tb=short"`
- Python lint for changed files: `uv run --no-project --with-requirements requirements-test.txt python -m ruff check scripts/repository/reconcile-host.py` (replace the example path with changed paths).
- Shell syntax for a changed Bash script: `bash -n docker/rootfs/usr/local/bin/cursor-init-project` (replace the example path).
- Executor test file: `uv run --project plugins/redis --python 3.12 --locked --group dev python -m pytest -q --tb=short plugins/redis/tests/test_admission.py`.

Run the full suite only for changes to shared libraries or core code, build or
CI configuration, database schemas, or on explicit user request.
For UI or image checks, see `docs/en/development/testing.md`. Use the isolated
`orcan:dev-ux` preview and smoke fixtures. Never restart live Orcan to verify a change.

## Execution Discipline

- Share a short plan of 3–5 points before editing.
- Make the smallest change that satisfies the request and preserve unrelated edits.
- For agent behavior, start with concise workspace or role instructions.
  Use existing project, client and platform features where they meet the need.
  Add custom tooling only for a demonstrated gap, such as enforcing isolation
  or resource limits. State the expected benefit and how to verify it.
- Keep the public CLI under `orcan`. Use `orcan sync` to reconcile and `orcan up` to start the prepared runtime.
- Use `orcan settings` to edit and review user configuration, including host
  paths and plugin values. Keep one authored JSON configuration for each instance.
- Keep user configuration and dotfiles under `ORCAN_HOME` (default
  `~/.config/orcan`). On new installations use `ORCAN_DATA` (default `~/.orcan`)
  for cache (`.cache/`), generated workspace and runtime files (`workspaces/`
  and `mounts/`), and managed projects and scratch (`sandbox/`). Preserve
  existing installs and migrate explicitly.
- Keep agent sessions and logins in separate agent-owned mounts. Keep generated
  plugin settings and plugin state under `plugins/<plugin>/<instance>/` in the
  data root. Cockpit, ttyd and the executor each own their plugin directory.
  The executor uses the `executor/` directory and keeps its public `redis`
  plugin ID and aliases.
- When adding a Git project, offer a separate worktree first with an editable
  `<project>-<workspace>` branch. Offer Mount as-is second and use it for non-Git
  directories and already selected managed checkouts.
- Preserve custom agent files and installed-client selection. Prune only unchanged,
  owned workspace defaults. See `docs/en/guides/image-profiles.md`.
- Keep SSH host mounts read-only and multiplexing sockets under `~/.cache/orcan/ssh/`.
- For Cockpit UX, headless tests can miss terminal rendering. Verify thin chrome
  in a real PTY, keep bordered cards above one row, and use `status on` for
  tmux live reload. See `docs/en/guides/terminal-ui.md`.
- For executor changes, read the relevant part of `docs/en/guides/background-executor.md`.
  Preserve test evidence and exit codes. Required JUnit reports must be fresh
  and meet the minimum test count. Cached receipts represent zero new tests.
  Read bounded diagnostics on failure. Protect active jobs and worktrees.
  Use fake notification transports in tests. Claude notifications require a
  registered tmux wrapper instance. Never retry ambiguous notification delivery.
- For user-visible behavior changes, update English docs and `CHANGELOG.md` under
  `[Unreleased]`. Follow `docs/STYLE_GUIDE.md`. Update the generated agent index
  via `make docs-llms` when its source changes.
- Version source is `plugins/cockpit/pyproject.toml`, with root `VERSION` as a mirror.
  Increment and synchronize patch metadata for an intended commit per maintainer rules.
  Keep tags immutable and release only the exact existing remote tag.
- Preserve worktrees. Use canonical paths for Docker mounts. Delegate only when
  requested.

## Authorship and publication

Never add your own AI attribution to commits or to GitHub, GitHub Enterprise
(GHE) or GitLab PRs, MRs, issues, work items, comments, reviews or replies.
This includes model Co-Authored-By trailers, generated-by or assistance
footers, signature emoji and session URLs. Before committing or publishing,
check your own additions for attribution, including edits to someone else's
text. Preserve existing signatures, attribution, authorship, trailers and
cryptographic signatures exactly. Never strip them with regexes or rewrite
prior content to remove attribution. Keep Git signing enabled where configured.

## Parallel Execution Safety

- Edit only files directly assigned to the task. If you need an unassigned
  shared file such as global config, a router, core types or a lockfile, stop
  before editing it and flag the dependency in the handoff.
- Isolate test processes, ports, databases and per-task `tmp/` or coverage
  paths as applicable. Avoid fixed shared ports, global database resets and
  shared output directories.
- Keep formatting and refactors within the changed code.

## Multi-Project Sandbox

- Use the existing sandbox. Never create Git worktrees or repository copies without explicit user authorization.
- Scope `rg` and edits to named projects. Update both sides of an in-scope cross-project contract change or report what the other project needs in Fast Handoff.
- Check `git status --short` in each project before editing. Preserve unrelated edits and never use `git checkout` or `git reset` to undo another contributor's changes.
- End each completed subtask with a small atomic commit or report readiness to commit.

## Orcan project environments

- Use Orcan's `uv run` for managed Python projects and ignore host `.venv` directories.
- Before the first build, check where the tool writes dependencies, build outputs and caches. If any would land in a mounted worktree, use an approved isolated profile or flag the missing profile in Fast Handoff. See [project workflows](docs/en/guides/workflows.md#inside-the-container).
- Reuse tool state under `/var/lib/orcan/runtime/<workspace-id>/<project-id>/`, including Cargo's `CARGO_TARGET_DIR` under `rust/target`.
- Use Orcan's `gradle`, `orcan-project-tool ./gradlew`, or `sbt`. Install local Node dependencies only in an isolated project view.
- Leave shared `~/.cache` maintenance to Orcan.

## Fast Handoff

- For authorized tab handoffs and managed review, follow [Agent review](docs/en/guides/settings.md#agent-review).
- Done means the unit or integration test for the changed module passes and the
  configured lint or type check passes for the modified files only.
- Review `git status --short`, `git diff` and `git diff --cached`. Keep your diff task-scoped and remove your temporary files and commented-out code.
- Give a handoff summary in at most four short bullets covering changed files,
  exact focused verification commands and results, and dependencies or risks for
  parallel work. Mark skipped or blocked checks explicitly.
