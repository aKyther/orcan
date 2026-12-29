---
description: Public orcan CLI — commands, flags, and maintainer vs end-user boundary.
tags:
  - reference
---

# CLI reference

Look up commands you can run in your computer's terminal. For a first setup, follow [First session](../getting-started/quickstart.md).

## Install

Follow [Installation](../getting-started/installation.md) to install and check Orcan.

| Path | Role |
| --- | --- |
| `~/.local/share/orcan` | Git clone (`ORCAN_ROOT`) |
| `~/.local/bin/orcan` | Launcher |
| `~/.config/orcan` | User configuration and dotfiles |
| `~/.orcan` | Default data root on new installations. Contains generated workspace and runtime files, caches, managed projects, and agent and plugin data |

Override only if needed: `ORCAN_HOME=/path` or `ORCAN_USE_CWD=1` (use `./orcan.config.json` in the current directory).

## Host dependencies

The `orcan` command is **Bash**, but config work on the host uses **Python 3** (stdlib only — no pip/venv):

| Need | Used by |
| --- | --- |
| Bash, Git | CLI, install, `orcan update`/`upgrade`/`downgrade` |
| **Python 3** | `orcan sync`, `init`, `context` (show / add / hook) |
| Docker Compose v2 | `orcan build`, `up`, `down`, … |

Check with `orcan doctor`. Details: [Installation](../getting-started/installation.md).

## Select an instance

Use `orcan --instance NAME COMMAND` for every command targeting a named
instance. If you set `ORCAN_INSTANCES_ROOT` to change where named instances
are stored, keep that value for each command. For the default instance, keep
any custom `ORCAN_HOME` you used to locate its configuration. Preserve an
explicit `CONFIG` file selection when using `settings`, `sync`, `build` or
`up`. To edit workspaces in an existing file selected by `CONFIG`, use
**Workspaces and projects** in Settings. `init --cli` selects its file from
the active configuration home. Apply the same selectors to next steps shown
by `orcan setup` or Settings.

## Commands

| Command | Role |
| --- | --- |
| `orcan setup` | Show effective paths, setup status and the next step. Use it before the first start or to check a configured instance. |
| `orcan init` | Manage workspaces, project folders and worktrees. Run `orcan sync` after saving. Use `--cli` for the sequential wizard. |
| `orcan init --scratch` | Prepare a first setup without workspaces or project folders. Continue with [First session](../getting-started/quickstart.md#2-apply-your-choices). |
| `orcan init /absolute/path` | Connect a project in the saved configuration and print a summary. Run `orcan sync` separately. |
| `orcan sync [--timings] [--prune-orphans] [--no-chown PATTERN] [--chown-exclude PATH]` | Apply saved settings and update workspace metadata, including in a running container. `--timings` reports runtime preparation, ownership, host reconcile and the container check and live reconcile on stderr. `--prune-orphans` also stops sessions for removed workspaces. The ownership flags add exclusions for that run. See [Persistent ownership exclusions](configuration.md#persistent-ownership-exclusions). |
| `orcan migrate [--yes] [--no-symlink]` | Move configured projects under the managed root (`ORCAN_PROJECTS_ROOT`); dry-run unless `--yes` — fewer future container recreates |
| `orcan settings [--cli]` | Terminal UI for startup plugins, agent/image selection, container and tmux settings, with review/save and a workspace-manager entry. `--cli` retains the sequential wizard. |
| `orcan sandbox pull [--dry-run] [--root /absolute/path] [--exclude PATTERN] [--timeout SECONDS] [--json]` | Recursively discover parent Git checkouts and pull their current upstream with `--ff-only`, without rebase, autostash or submodule recursion. Skip dirty parents, worktrees, bare repos, detached HEAD, ongoing Git operations and missing upstreams. Continue after errors; return 1 if any repository fails. Dry-run does not fetch or change refs. |
| `orcan context task --workspace NAME --project NAME (--id TASK_ID \| --query TEXT) [--json]` | [Select task context](../guides/terminal-ui.md#select-task-context) on demand in the running container. |
| `orcan context show` | List workspaces + path-parity summary |
| `orcan context export WORKSPACE [--container]` | Export a VS Code workspace from the prepared configuration. Defaults to host paths. |
| `orcan context add PATH` | Add a project (`--workspace`, `--force`) |
| `orcan context tui` | Vertical workspace editor: create an empty workspace draft, add several projects, then edit each project's name, mount as-is/worktree mode and individual branch. Up/Down and Enter expose every action. **Save changes** validates the whole draft, creates worktrees and writes JSON; Escape returns to the list, where closing can discard the draft. Sync is separate unless explicitly requested with `--sync`. Non-interactive `--yes --dir ... --select ... [--branch ...]` remains available. |
| `orcan context add --from-worktree REPO SELECTOR` | Add an existing git worktree (selector: branch, index, or path) |
| `orcan context worktrees [REPO]` | List git worktrees (`git worktree list`) |
| `orcan context worktree create …` | Create a worktree (managed under `$ORCAN_PROJECTS_ROOT/.worktrees` when `--workspace` is set) and pin it. If `--branch NAME` doesn't exist locally, a safe `git fetch origin NAME` is tried first (never prompts for credentials, 5s timeout) — found on the remote → worktree from that; not found/unreachable → new branch from `--start-point` (default `HEAD`), same as before |
| `orcan context worktree remove --path PATH` | Remove one managed worktree |
| `orcan context worktree remove --workspace NAME` | Remove all managed worktrees for a workspace (and unpin from config) |
| `orcan context worktree prune [--force] [--no-config]` | Reconcile `$ORCAN_PROJECTS_ROOT/.worktrees/registry.json` against disk (and `orcan.config.json`); dry-run by default, `--force` cleans up |
| `orcan studio probe --json` | Read-only, versioned host/runtime capability report for the separate Orcan Studio desktop application. It is designed for local, SSH, and WSL transports; it does not change config, images, or containers. |
| `orcan --instance NAME studio target register --yes` | Explicitly initialize host/container UUID metadata for an existing configuration; leaves its role and runtime unchanged. |
| `orcan studio target clone --yes` | Allocate a new host UUID on a cloned host. Then register each cloned instance with `register --new-target --yes`; original enclave references remain unchanged. |
| `orcan --instance NAME studio target verify --expected-host-id UUID --expected-id UUID` | Read-only UUID check used before native enclave Attach. |
| `orcan --instance NAME studio target replace-plan --expected-id UUID` | Preview archiving a named instance after Down. `replace-apply --expected-id UUID --yes` applies the archive; it never stops a runtime or deletes shared projects/data. |
| `orcan bundle create --output DIR [--image IMAGE]` | Create a clean, offline-installable host CLI kit. It excludes profiles, configuration, projects, sandbox data, and secrets; an optional local Docker image is saved alongside it. |
| `orcan studio parent plan --path PATH --branch BRANCH` | Read-only plan for updating a parent checkout; reports branch, dirty state, HEAD and `origin` head. |
| `orcan studio parent apply --path PATH --branch BRANCH --expected-head SHA --yes` | Apply an approved parent update with `git pull --ff-only`; refuses a stale, dirty, or wrong-branch checkout. |
| *(in-container)* `orcan-inbox` | Agent task handoff queue under `.orcan/tasks/` (`propose`, `approve`, `claim`, `complete`, `list`, `watch`). See [Agent inbox](../ideas/agent-inbox.md) |
| `orcan up [--web-terminal \| --web-terminal-auth USER:PASS] [--docker-socket \| --network NAME] [--ssh] [--github [--github-hostname HOST]] [--gitlab [--gitlab-hostname HOST]]` | Start container (`orcan enter` locally; pick **one** browser mode: `--web-terminal` or `--web-terminal-auth`); optional socket **or** network join (pick one) + SSH; hints if a newer release exists |
| `orcan down` | Stop containers |
| `orcan build [--agent NAME [...] \| --all-agents] [--force] [--no-cache] [--prune] [--remove-previous]` | Build `orcan:latest` + `orcan:<VERSION>` with explicit clients. `--prune` removes dangling Orcan images. `--remove-previous` asks `[y/n]` before removing previous local `orcan` tags/images after success; images used by containers are kept. Neither option deletes containers, sandbox data, workspaces, or BuildKit cache. Never publishes. |
| `orcan status` | Product version, installation (`ORCAN_ROOT`), configuration home (`ORCAN_HOME`), data (`ORCAN_DATA`), config file, container running state, and the agent manifest of the current local image tag |
| `orcan pull` | Pull portable all-agents `orcan:<VERSION>` → `orcan:latest` |
| `orcan publish` | Push an all-agents `orcan:latest` (**manual**; partial images are refused) |
| `orcan url --desktop [--password]` | Show the running [Virtual Desktop](../guides/plugins.md#virtual-desktop) loopback address or reveal the password in a private terminal. |
| `orcan url` | Print the browser terminal URL when the current startup enables it through saved settings or startup flags. See [Browser terminal address](#browser-terminal-address). |
| `orcan enter` / `orcan go-in` | Resume the last workspace used on the tmux server, or select one with `--choose`. Use `--launcher` for Cockpit, `--scratch` for a project-free tmux session, `--shell` for zsh, or `--tmux [SESSION]` to attach to an existing session. |
| `orcan attention [--history \| --agents \| --resources \| --usage] [--filter TEXT] [--json]` | Read [Orcan Attention](../guides/terminal-ui.md#orcan-attention) in the running container. Use [`--usage`](../guides/terminal-ui.md#inspect-token-usage) for retained tokens, `--resources` for a one-time resource sample, `--agents` for interactive signals, `--history` for [work and decisions](../guides/terminal-ui.md#search-work-history), `--filter TEXT` to match all words and `--json` for structured output. |
| `orcan attach WORKSPACE` | Create or resume a workspace's tmux session in the current terminal. Pass the configured workspace name. Over SSH, allocate a terminal with `ssh -tt HOST 'orcan attach WORKSPACE'`. |
| `orcan update` | Dev channel: fast-forward this checkout to `origin/main` |
| `orcan upgrade [--to VERSION]` | Release channel: newest release tag `vX.Y.Z` (default), or `--to` pins one (up or down) |
| `orcan downgrade [--to VERSION]` | Previous SemVer release, or pin an older `--to` (refuses newer targets) |
| `orcan uninstall [--cli-only] [--purge-data] [--purge-images]` | Stop/remove Orcan runtime and CLI. `--cli-only` keeps containers, images and data; it cannot be combined with purge flags. Data/images are opt-in; `ORCAN_PROJECTS_ROOT` and configured projects are preserved |
| `orcan version` / `orcan help` | Version / help |

### Studio terminal layout

The v1 Studio probe can include `context.configuration.terminal_layout` for
the selected authored configuration. It reports `mode` (`count` or `named`),
the effective ordered `initial_window_names`, and `activation` with
`requires_sync: true` and `scope: "new_workspace_sessions"`. This describes
the saved layout and its activation rule. Existing tmux sessions have their
own window state. Clients can treat an absent field as unavailable.

Orcan reports `context.configuration.terminal_layout_editor.revision` when
it supports planning and saving this layout. Use that opaque revision with
`orcan studio settings terminal-layout-plan --revision=REV --layout-json=JSON`.
The draft is `{"mode":"preset"}`, `{"mode":"named","names":[...]}` or
`{"mode":"count"}`. Count mode restores the saved count and prefix.
Apply the exact reviewed draft with `terminal-layout-apply`, the same
revision, the returned `--review=TOKEN`, and `--yes`. A structured
`conflict` requires a fresh read and review. Saving changes authored
settings only. Use Sync to prepare the layout for fresh sessions.

### Browser terminal address

`orcan url` derives the address and port from the current settings. If you
changed the bind address or port since starting the container, or resumed a
startup with older settings, check the published address and port with
`docker port CONTAINER`. Use the container name printed by `orcan status`.

### Optional

See [Agent review](../guides/settings.md#agent-review) for `orcan settings review`
and its in-container counterpart, `orcan-review`.

| Command | Role |
| --- | --- |
| `orcan seed [--all] [--dry-run]` | Copy ignore/templates into git checkouts — **rarely needed**; the workspace context pack is enough |
| `orcan compact [--check]` | Report workspace brief size and revision hash; see [Brief compaction](#brief-compaction) |
| `orcan actions` | Experimental offline action recognition and confirmed scripts; see [Offline actions](../guides/offline-actions.md) |

## Brief compaction

A session brief keeps the current goal and handoff state in
`.orcan/session-brief.md`. Old progress reports can make each new agent read
more than it needs. Orcan recommends a brief within **800 words and 8000 UTF-8
bytes**. These are size limits, not a model token count.

Run `orcan compact` on the host, or `orcan-compact` inside the container.
Both accept the same options and return a small JSON result. They use the
explicit `--workspace PATH`, then `$ORCAN_WORKSPACE_ROOT`, then the nearest
parent with `.manifest.json`. Checks do not change files.

```bash
orcan compact --check --workspace /absolute/path/to/workspace
```

For manual compaction, if `needs_compact` is true, write
`.orcan/session-brief.next.md`, preserving the current goal, constraints,
decisions, verified state, open issues, and next steps. Completed history can
move out of the active brief. The agent then applies the candidate with the
`sha256` returned by the check:

```bash
orcan compact --apply .orcan/session-brief.next.md --expected-sha256 HASH
```

The candidate must be non-empty, smaller than the original, and within both
limits. Orcan archives the exact original in `.orcan/brief-history/` before
replacing it. A stale hash refuses the write; the agent must reread and prepare
a fresh summary. Compaction commands serialize their writes. Other editors
should avoid editing the brief during an apply. No archive is deleted automatically.

The active agent writes the summary; Orcan does not call a model or require an
API key. This is instruction-driven upkeep, not a background job or a guarantee
that every agent will follow the request. Archives are read only when historical
detail is needed. The candidate can be removed after a successful apply.
Compaction does not clear the agent's open conversation history.

The host command needs an updated CLI; the container helper needs a rebuilt
image. Updated generated instructions reach existing workspaces on reconcile
(for example, `orcan sync`). Existing briefs are preserved.

## Apply configuration changes

For a fresh setup, follow [First session](../getting-started/quickstart.md).
For changes to an existing setup, see [Configuration](../getting-started/configuration.md).
`orcan sync` prepares runtime JSON and mounts, updates workspace metadata
and repairs ownership using the saved exclusions and any exclusions passed
for that run. See [Persistent ownership exclusions](configuration.md#persistent-ownership-exclusions).

`sync` reports runtime-file preparation, host workspace reconciliation and live
reconciliation separately. A failed host/live reconcile returns nonzero and shows
bounded diagnostics; it does not report full success or restart the container.
If Docker/Compose is unavailable, the live stage is explicitly marked unchecked.
The installed-agent metadata probe uses local images only and never pulls one;
unavailable metadata is reported without claiming that clients were confirmed.
Tmux session listing, ownership inspection and requested orphan removal also
preserve their error status.
An absent tmux server is an empty state only when no configured sessions were
expected; a server disappearing after session creation is an error.
Use `orcan up --plan` to review startup changes rather than routinely running
`down && up` after every sync.

Cancelling the interactive `init` editor is a clean no-op; editor errors retain
their nonzero status. Direct `context tui` cancellation uses exit code 130.

`orcan build` prepares the image. It reuses a completed build when its source,
profile and image ID still match. Use `--force` or `--no-cache` deliberately.
It does not synchronize workspaces.

`orcan up` checks the prepared files, validates Compose, starts the existing local
image and verifies readiness. Missing/stale generated files fail with an explicit
`orcan sync` instruction. An unavailable image fails with an explicit
`orcan build` / `orcan pull` instruction. It does not generate project manifests,
reconcile host workspaces, repair ownership, build or pull images. Startup plugin
hooks still prepare launch overlays and authentication needed for the selected
integrations. Plugin recreate retries also disable building and pulling.
The container entrypoint checks only top-level writable runtime directories;
it no longer scans their contents or recursively changes owners. Repair bind
mount permissions through explicit host sync with exclusions; custom Docker
named volumes require separate explicit maintenance.

Compose convergence keeps an unchanged instance running; changed container
settings or image IDs can recreate it and interrupt attached sessions. Finish
active jobs before applying those changes. `orcan status` records the latest
startup stage: `preflight`, `start`, `verify`, `ready`. A non-ready stage identifies
where that attempt stopped, not the health of an older running instance.

### Build storage check

`orcan build --check-space` reports source filesystem capacity, Docker image and
container usage, reclaimable estimates, and the selected builder's cache totals.
It needs no agent selection or generated configuration. It does not build, pull,
start containers, prune cache or remove anything.

An actual `orcan build` runs the same check after confirming that an image rebuild
is needed. `orcan up` never builds an image and does not run the build storage
check. Reusing an already completed build skips it. `build --plan` remains a configuration-only
preview and makes no Docker calls.

Less than 2 GiB available on a recognized local Docker filesystem produces a
warning and **continues** the build. This threshold is not a build-size estimate;
large selections can require much more. Low source-disk space is reported
separately. `--force` controls image reuse, not storage measurement. An unreachable
Docker daemon stops the attempt because a build cannot run without it.

Orcan measures Docker Root Dir only for a native Linux Docker daemon recognized
on the same host, using a local Unix socket and the default Docker builder for
that context. In containers, Docker Desktop, remote contexts, custom builders,
or inaccessible daemon directories, it reports free space as **unknown**. It
never substitutes source-disk capacity for daemon capacity. Other containerd
filesystems and free inodes are not checked. Image/cache usage can overlap, and
Docker's reclaimable figures do not promise an equivalent amount of freed space.
Inspect storage before deciding whether to clean anything; this command performs
no cleanup and does not inspect or print credentials. Docker CLI uses its normal
connection configuration.

### `orcan up` flags

| Flag | Effect |
| --- | --- |
| *(none)* | Use saved startup settings. The browser terminal is disabled by default. Use `orcan enter` for local access. |
| `--web-terminal` \| `--web-terminal-auth USER:PASS` | **Pick one.** `--web-terminal`: browser terminal, no password. `--web-terminal-auth USER:PASS`: same browser terminal **with** HTTP basic auth. Do not pass both. (`TTYD_BIND` defaults to `0.0.0.0`.) |
| `--docker-socket` \| `--network NAME` | **Pick one.** `--docker-socket`: mount `/var/run/docker.sock` (Docker-from-Docker). `--network NAME`: join an existing Docker network (no socket) |
| `--resume` | Restart with the flags of the last `orcan up` (kept across `orcan down`, stored in `mounts/last-up.json`, never the ttyd password). A previous `--web-terminal-auth` start must pass `--web-terminal-auth USER:PASS` again. Orcan Studio Start/Restart use this. |
| `--github` | Provide a token to GitHub CLI in the selected container. Default host: `github.com`. |
| `--github-hostname HOST` | Select a GitHub hostname; requires `--github`. Use a hostname without a URL, path or port. |
| `--gitlab` | Provide a token to GitLab CLI in the selected container. Default host: `gitlab.com`. |
| `--gitlab-hostname HOST` | Select a GitLab hostname; requires `--gitlab`. Use a hostname without a URL, path or port. |
| `--ssh` | Mount host `~/.ssh` read-only (+ SSH agent when `SSH_AUTH_SOCK` is set) for push/pull |

The old names remain aliases: `--with-git` → `--ssh`, `--with-docker` →
`--docker-socket`, `--with-network` → `--network`, `--with-ttyd` →
`--web-terminal`, and `--with-ttyd-auth` → `--web-terminal-auth`.

### GitHub access

Authenticate on the host/VM that runs Orcan, then enable access explicitly:

```bash
gh auth login --hostname github.com
orcan up --github

# A company GitHub Enterprise Server
gh auth login --hostname github.company.example
orcan up --github --github-hostname github.company.example
```

See [GitHub authentication variables](environment.md#optional-github-access)
for the order Orcan uses to look up a token. The same startup option works with
named instances, for example `orcan --instance reviewer up --github`.

To keep a login created inside Orcan, open **Settings → Access plugins →
GitHub**, enable GitHub and select its **private file-backed gh login** option
(`plugins.github.file_profile`). Save and Sync, then recreate the selected
instance with an image supporting the profile. Orcan keeps the profile under
`auth/github` in the instance home. Tokens are plaintext in user-only files
and readable by processes with access to the profile in the container.

Enter the instance and run `gh auth login --hostname HOST --insecure-storage
--git-protocol ssh --skip-ssh-key` for each GitHub hostname you use. This
creates new logins for the profile. The profile keeps concurrent per-host
logins across recreation, and the saved injection hostname is ignored in
this mode. Use the SSH plugin separately for Git transport.

On the Linux host running Orcan, including the selected WSL distribution,
use GitHub CLI 2.96.0 with the explicit instance selector:

```bash
orcan --instance NAME gh api --hostname github.com /user
```

This uses that instance's existing file profile, even while its container
is stopped. The selected instance's saved settings govern access. Complete
sign-in inside Orcan first. A regular host `gh` command
continues to use its usual configuration and credential backend.

### GitLab access

The image includes `glab` (GitLab CLI). Authenticate on the host/VM that runs
Orcan, then enable access explicitly:

```bash
glab auth login --hostname gitlab.com
orcan up --gitlab

# A company GitLab instance
glab auth login --hostname gitlab.company.example
orcan up --gitlab --gitlab-hostname gitlab.company.example

# Both services in one container
orcan up --github --gitlab --gitlab-hostname gitlab.company.example
```

See [GitLab authentication variables](environment.md#optional-gitlab-access)
for the token lookup order. If `glab` is missing inside Orcan, update or rebuild
the image before using it.

### Access tokens at startup

Orcan prepares the selected login before stopping any existing container. It
passes the token in the container environment. Agent processes in the
container and Docker administrators can access it. Use access limited to the
projects and operations you need.

`orcan up --resume` remembers enabled services and hostnames and looks up the
tokens again. To turn access off for one start, use `orcan up --without github`
or `orcan up --without gitlab`. To turn it off by default, change **Optional
services** in [Settings](../guides/settings.md).

These integrations give the assistant access to the hosting APIs. To connect
to Git remotes over SSH, see [Git access](../guides/workflows.md#scenario-git-pushpull-from-inside-the-container).

Git identity is synced by `orcan sync` from host `user.name` / `user.email` and applied as container Git defaults on startup. Repository settings can override it. SSH keys are only attached with `--ssh`. Optional flags print a security warning — agents inside can use the mounted socket or keys. Capability ladder and mount tradeoffs: [Security](security.md), [Workflows](../guides/workflows.md).

## Maintainer Make

From a git checkout: `make validate`, `make test-host`, `make docs*`, `make release*`, `make registry-*`. See [Development](../development/overview.md).

Claude executor delivery uses only `submit --notify-tmux` from a registered
`claude-tmux` / `claude-tmux-yolo` process. Confirm consumption with
`ack JOB --tmux-instance "$ORCAN_AGENT_INSTANCE_ID"`. See
[Claude terminal delivery](../guides/background-executor.md#deliver-compact-results-to-a-claude-code-session).

## Plugin defaults

`orcan settings` contains a grouped list of startup plugins and their fields.
Use **Host paths** to review directory groups and **Artifact storage** to review
its host mount. For SSH host setup, open **Optional services** → **SSH** →
**Setup help and examples**.

`orcan up` starts the saved selection; existing flags and `--with NAME` /
`--without NAME` override one start. See [Startup plugins](../guides/plugins.md)
for package rules, credential sources and compatibility.

## Read-only startup plan

`orcan up --plan [--json]` previews configured image contents, enabled plugins,
ports, managed/project/plugin mounts and required startup checks. Existing
selection flags can be included. It does not create files, inspect Docker or
resolve credentials. See [Settings TUI and startup plan](../guides/settings.md).


### Storage maintenance

- `orcan storage` reports executor storage and cache ownership.
- `orcan storage audit [--category NAME]` inventories runtime and cache allocations, counting hardlinks once per scan. Use `--category project_runtime` to focus on project tools.
- `orcan storage plan` estimates potential runtime savings by workspace in JSON, including active and protected entries. Read-only, no Redis required.
- `orcan storage clean [--apply] [--archived-reports]` previews or applies completed
  artifact expiry. The optional report cleanup removes only declared untracked
  JUnit files with identical archived evidence.
- `orcan storage docker` reports Docker storage without removing anything.

See [Executor storage budgets](../guides/background-executor.md#disk-budgets-and-bounded-output)
for limits, preservation rules and pre-build Studio cleanup.
