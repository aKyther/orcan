---
description: Typical Orcan workflows — day scenarios first, then the orcan CLI commands that support them.
---

# Advanced workflows

For opening your project, returning tomorrow and stopping Orcan, start with
[Daily use](daily-use.md). This page covers additional setups and maintenance.
Commands run on your computer (the **host**) unless marked **container**.
See [Core Ideas](../ideas/core-ideas.md) for workspace and context terms.

## Scenario: start the day in one context

Follow [Daily use](daily-use.md#return-to-your-work) for the normal startup
sequence. The sections below cover additional access methods.

## Scenario: local terminal (not only the browser) { #local-terminal }

**When:** you are on the same machine as the container (laptop), and you want a native terminal — or a second client alongside `--web-terminal`.

Plain `orcan up` is local-only (no published port). **`orcan enter`** is the default path on the same machine. Add **`--web-terminal`** when you need the browser (remote / phone).

```bash
orcan enter
orcan attach my-workspace
orcan enter --launcher
```

With a single workspace, `orcan enter` opens it directly. With more than one,
it resumes the last workspace used on the running tmux server. If no remembered
workspace is available, choose by number. Use `orcan enter --choose` to show the
list again, or `orcan attach WORKSPACE` to select by name.

Inside tmux, press **Ctrl+Space**, then **s**, to switch sessions. The menu shows
configured workspaces and live sessions. Choosing a workspace marked **(new)**
starts its session. The active workspace appears on the left of the tmux status bar.

For a first setup without projects, start with `orcan init --scratch`, then
follow the [first-session steps](../getting-started/quickstart.md#2-apply-your-choices).
Use `orcan enter --scratch` for a project-free shell in a running container.
Orcan also uses it when the running configuration lists no workspaces. Files live
in `.orcan-scratch` under the managed projects root and survive container
recreation. The session itself lasts until it exits or the container stops.

Alias: `orcan go-in` (same as `enter`). Default container name is `orcan-1` (`ORCAN_INSTANCE`). Detach tmux with prefix + `d` — the session keeps running for ttyd and other clients.

## Scenario: remote native terminal

**When:** Orcan runs on another machine and you want the native terminal's
shortcuts, clipboard, and scrollback rather than a browser terminal.

Connect to the machine over SSH and attach the configured workspace by name:

```bash
ssh -tt my-enclave 'orcan attach orcan-dev'
```

`orcan attach` creates the workspace's tmux session when needed, then resumes
it. It uses the same session as local clients, so detach with the tmux prefix
plus `d` without stopping agents. Configure `my-enclave` as an SSH host alias
in `~/.ssh/config`. This needs SSH access to the **host** running Orcan — it
does not publish ttyd or add an SSH server to the container.

If ttyd disconnects or the browser page is refreshed, the new cockpit process
automatically reattaches to its last workspace. tmux restores that session's
active window and pane. This reconnect hint lives only in `/tmp`, so restarting
the container may return to the workspace picker; tmux sessions remain intact.

| Keys | Action |
| --- | --- |
| **F4** / workspace pill | Open or close the workspace picker overlay |
| **F5** | Peek the current workspace session brief |
| **Click `🌀 orcan`** | About (name, version, docs; close with **Enter** or the visible **Close** button) |
| **Exit** (top bar) | Close Cockpit and return to the host terminal; container and tmux sessions keep running |
| **Click current workspace** | Open/close the workspace browser |
| **F1** (always) · **?** (outside terminal) / rail ? | Shortcuts overlay (not About). With terminal focused, use **F1** — **?** goes to the shell |
| **Ctrl+P** | Command palette (when focus is not in the terminal) |
| **i** | Expand/collapse workspace details — root + repos (list focused) |
| arrows + Enter | Navigate / attach workspace (workspaces list focused) |

Inside the center terminal, **tmux shortcuts still apply** (prefix **C-Space**;
**Alt+1**…**Alt+9** select windows; **prefix ?** opens the standalone tmux
shortcuts popup). The cockpit must forward those keys and resize events to tmux —
see [Terminal UI — Cockpit + browser](terminal-ui.md#cockpit-browser). Press **F1**
for the in-app map when the terminal has focus (footer: embedded tmux ≠ native
attach). Full map: `plugins/cockpit/…/shortcuts.py` (kept in sync with `keybindings.conf`
by host tests).

!!! tip
    Browser + local terminal can share one session: edit in iTerm/Windows Terminal, keep ttyd open on a phone or second screen.

## Scenario: build a React, Vite, or TypeScript frontend

**Idea:** the image provides Node.js 22, npm 10, pnpm, and Corepack. TypeScript
belongs to the frontend's own dependency graph, so its `tsc` is available after
installing that project's dependencies rather than from a global, potentially
incompatible package.

```bash
# container
uv sync --locked
cd frontend
npm ci                 # use npm install when the project has no lockfile
npm run lint
npm run build
cd ..
uv run pytest
```

For a pnpm or Yarn repository, use its lockfile's package manager (`pnpm
install --frozen-lockfile` or `corepack yarn install --immutable`) before
`npm run lint` and its build command. npm, pnpm, and Yarn caches persist under
`$ORCAN_DATA/cache`.

For Python projects that need a specific runtime, use `python3.11` or
`python3.13` when selected in `build.python`; choose project runtimes in settings.

## Scenario: switch customer or product line

**Problem:** another set of repos is today’s context.  
**Approach:** edit the workspace list (or enable another workspace), apply config, recreate the container.

```bash
orcan init    # or edit orcan.config.json
orcan sync
orcan down
orcan up
```

## Scenario: safer terminal without host Docker socket

**Trade-off:** no Docker-from-Docker; smaller blast radius. This is the **default**.

```bash
orcan up
```

## Scenario: terminal with host Docker socket (DinD)

**When:** nested Compose / Docker from inside the container.

```bash
orcan up --docker-socket
```

**Tradeoff:** the socket ≈ control of the host Docker engine. The flag is a
deliberate opt-in (warning on start). There is no “full host Docker but
sandboxed” mode. If you only need to reach other containers, prefer
`--network`. Details: [Security](../reference/security.md).

## Scenario: reach containers on an existing Docker network

**When:** the container needs to reach another container by name/IP (e.g. a
project's own `docker compose` stack) but doesn't need to control the host
Docker engine. Lower-risk than `--docker-socket` — no socket mounted.

```bash
docker network create my-net   # if it doesn't exist yet
orcan up --network my-net
```

## Scenario: git push/pull from inside the container

**When:** commits already match the host identity (via `orcan sync`); you also need SSH keys or an agent for remotes.

```bash
orcan up --ssh
# with DinD:
orcan up --docker-socket --ssh
```

## Scenario: optional git worktree

You can attach several worktrees of the same repository to one workspace.
Existing linked worktrees added through `orcan context add` use
`repo--branch` as their workspace directory name (for example `api--feature-login`).
Branch slashes become hyphens. If labels collide, a numeric suffix is added.
Attaching the same checkout again preserves its existing name. The original
checkout keeps its name; each workspace directory links to its checkout path.

Project checkouts must live outside Orcan's `workspaces/` metadata directory.
Adding a project resolves navigation symlinks to their real checkout paths;
adding a workspace directory itself is rejected before configuration is saved.
Worktree creation also rejects destinations inside workspace metadata before
creating a directory or branch. If `sync` reports an existing invalid entry,
check the indicated `workspaces[i].projects[j].path` in `orcan.config.json` and
set it to the real checkout path. Renaming its workspace label does not fix its
checkout location.

**When:** you want a second checkout without changing the clone you use for `main` / pulls.

In the wizard, select **new worktree** for a separate checkout, or **mount as-is** for the selected folder. The suggested branch includes the project and workspace names.

Or non-interactively:

```bash
orcan context worktree create --repo /absolute/path/to/repo \
  --branch topic --workspace my-ws --project backend
orcan sync && orcan down && orcan up
```

Managed paths live under `$ORCAN_PROJECTS_ROOT/.worktrees/`. Clean up: wizard → **clean**, or `orcan context worktree remove --workspace my-ws`.

## Scenario: refresh parent repositories while working in worktrees

Task worktrees let you keep local changes independent, while new worktrees often
start from the parent checkout's HEAD. If several parent clones are stale, use
one sandbox command instead of pulling each parent manually.

`orcan sandbox pull` scans the sandbox and nested project groups. It stops at Git
repository boundaries and updates only clean parent checkouts. Each pull follows
the currently checked-out branch's configured upstream and permits fast-forward
only. It never switches branches, rebases, resets, stashes, merges divergent
history or changes an agent's linked worktree. Shared remote-tracking refs are
updated by Git as usual; task branches and worktree files stay in place.

```sh
orcan sandbox pull --dry-run
orcan sandbox pull
orcan sandbox pull --root /absolute/projects --exclude 'external*'
orcan sandbox pull --json
```

Root selection is `--root`, then exported `ORCAN_PROJECTS_ROOT`, then
`projects_root` in the selected `orcan.config.json`, then `$ORCAN_DATA/sandbox`.
The command does not source runtime environment files or require Docker. A named
instance uses its selected configuration and the shared sandbox by default.

Hidden directories (including `.worktrees`), `node_modules`, `__pycache__` and
symlink directories are not scanned. `--exclude` accepts repeatable directory-name
globs and prunes them before inspecting their type; it is independent of ownership
exclusions. Nested submodules inside a discovered repository are not visited.
Bare repositories and visible linked worktrees are reported as skipped.

Uncommitted/untracked changes, detached HEAD, missing upstream, an active Git
operation or a busy bulk-update lock also cause a skip. A failed pull or timeout
is reported without raw remote diagnostics; other projects continue. Exit status
is 1 for any error, 0 when all discovered repositories update or safely skip,
and 2 for invalid arguments or root configuration. Successful Git output stays
out of the report. `--json` includes per-repository outcomes and before/after SHAs.
A dry-run makes no network request and cannot say whether an upstream has newer
commits. `--timeout` limits each pull to 120 seconds by default (range 1..600);
interactive credential prompts are disabled.

This updates parents on disk; it does not restart services, deploy code, or update
linked task worktrees. Existing local Git hooks and configuration still belong to
the repository. Keep active agents in their own worktrees; Git's locks and the
bulk command's per-repository lock do not coordinate arbitrary external editors.

## Scenario: install only one agent

**Idea:** install only the clients needed for this workspace. The image retains
the standard tags; its manifest records the selection.

```bash
orcan build --agent claude --agent codex
orcan up
# or install every supported client
orcan build --all-agents
```

## Scenario: rebuild after Dockerfile or rootfs changes

**Idea:** context description stayed the same; the **tooling image** changed.

```bash
orcan build --agent codex --force
orcan down
orcan up
```

## Scenario: verify path parity

**Why:** nested Docker only works if absolute paths match.

```bash
orcan context show
```

## Inside the container

| Need | Command |
| --- | --- |
| List workspaces | `orcan-workspaces` |
| Seed all projects | `orcan-init-projects` |
| Session brief | `orcan-session-brief` |
| AI status line helper | `orcan-ai-statusline` |
| Cursor CLI | `agent` / `ag` |
| Claude Code | `claude` / `cc` |

Launcher keys: workspace number, `s` = status, `i` = init hint, `q` = quit.

### Python in managed projects

Run `uv run` from the project directory inside Orcan. Each workspace and project
gets its own Python environment and tool caches under `/var/lib/orcan/runtime`.
The host's checkout and Python environment stay independent. Downloaded uv
packages remain in the shared `~/.cache/uv`.

Detaching from tmux preserves the environment. After removing a workspace, run
`orcan sync` again once its sessions and managed tool commands have ended to reclaim
its runtime files. Removing the container also reclaims them. The shared uv
cache survives container removal.

### Gradle, sbt and Node in managed projects

Use `gradle` for the installed toolchain or `orcan-project-tool ./gradlew` for a
project wrapper. Orcan sets Gradle's project cache and module build directories
under the project runtime. The first successful build with downloaded modules
can seed `~/.cache/gradle/readonly`. Later builds read that snapshot using
`GRADLE_RO_DEP_CACHE` and keep cache misses in their own Gradle home. To refresh
the shared seed, supply a new snapshot when no build is using it.

Run `sbt` through Orcan for a managed Git project. It copies current tracked and
unignored source files into the project runtime for each launch. This keeps sbt's
early meta-build writes outside the worktree. Restart sbt to pick up source edits.
Commands that need Git metadata, ignored inputs or paths outside the checkout
need a project-specific profile. Coursier and the Ivy dependency cache persist
under `~/.cache`.

npm uses `~/.cache/npm` and pnpm uses `~/.cache/pnpm/store`. Their download caches
do not relocate `node_modules`. Use a separately isolated project view for
`npm install`, `npm ci` or `pnpm install`. Orcan does not mount an overlay over
the host's checkout or reuse host-installed Node dependencies.

### Rust in managed projects

Run `cargo build`, `cargo test` or `rustup run <toolchain> cargo …` from the
project in Orcan. Cargo keeps downloaded packages in `~/.cache/cargo`.
The image's Rust toolchain stays in `/usr/local/rustup`. If you installed Rust
in an Orcan image without the Rust toolchain, use `orcan-project-tool cargo` or
`orcan-project-tool rustup`. The resolver then defaults to `~/.cache/rustup`.

Orcan sets `CARGO_TARGET_DIR` to `rust/target` under the container-local
workspace/project runtime. Cargo workspace members share this build directory.
Final artifacts and incremental compiler state stay outside the host worktree,
so the host can use its own `target/` independently.

## Stop, clean, uninstall

To finish work for now, follow [Stop Orcan](daily-use.md#stop-orcan).
To remove Orcan from your computer, use the options below.

## Uninstall { #uninstall }

Choose the option that matches what you want to remove. Run it in your
computer's terminal. Orcan asks you to type `yes` before proceeding.

| Goal | Command | What it keeps |
| --- | --- | --- |
| Remove Orcan and stop its running environment | `orcan uninstall` | Projects, settings, logins, caches and downloaded images |
| Remove only the Orcan command and its installer files | `orcan uninstall --cli-only` | Running environment, projects, settings, logins, caches and images |
| Also remove settings, logins and caches | `orcan uninstall --purge-data` | The managed projects folder and project folders listed in your settings |
| Also remove local Orcan images | `orcan uninstall --purge-images` | Projects, settings, logins and caches. Images in use by another container are kept. |

Both purge options can be used together. Run `orcan uninstall --help` for the
available options. If you are working from a development checkout, Orcan keeps
that checkout on disk.

!!! warning

    Before using `--purge-data`, check any files stored under Orcan's data
    folder. Orcan protects the managed projects folder and paths it can read
    from your saved configuration. Move other files you want to keep out of
    the data folder first. Orcan stops the purge if it detects an unsafe target
    or invalid JSON.

## Upgrade / downgrade Orcan

```bash
orcan upgrade                # newest GitHub Release tag (vX.Y.Z)
# orcan upgrade --to v0.2.0  # pin a specific release (up or down)
# orcan update               # dev channel: follow main instead
orcan downgrade              # one SemVer step back (bad release escape hatch)
# orcan downgrade --to v0.1.0
orcan sync                   # if config schema changed
orcan build --agent codex --force # if Dockerfile/rootfs changed
orcan down && orcan up
```

## See also

- [Quick Start](../getting-started/quickstart.md)  
- [Troubleshooting](troubleshooting.md)  
- [CLI reference](../reference/cli.md)  
- [FAQ](../faq.md)

## Headless Codex through the pane API

Use `orcan-agent-api` inside the Orcan container to discover configured
workspaces and live tmux panes, then run Codex without a terminal client.
Start the worker from a shell in the target pane after entering the project
directory and exporting any environment variables Codex needs:

```bash
cd /path/to/project
orcan-agent-api worker
```

The worker occupies that pane and runs one Codex turn at a time with the
shell's current directory and exported environment. Use a dedicated pane
if you also want an interactive agent. Ctrl+C stops the worker.

Supervisor starts the API with the container in both terminal modes.
It listens on a private Unix socket under
`~/.local/share/orcan/history/agent-api/default.sock` inside the container.
For named instances, use `i<instance>.sock` instead.
Filesystem permissions authorize access to the managed socket. It does
not open a TCP port or require a bearer token. From inside the container:

```bash
curl --unix-socket ~/.local/share/orcan/history/agent-api/default.sock \
  http://localhost/inventory
```

On the VPS the same socket is under `$ORCAN_DATA/history/agent-api/`.
To reuse it from the phone, forward a local TCP port over SSH:

```bash
ssh -N -L 127.0.0.1:8765:/absolute/orcan-data/history/agent-api/default.sock user@vps
```

The client can now call `http://127.0.0.1:8765/inventory`. The SSH user
on the VPS needs permission to open the socket. For manual development,
`orcan-agent-api serve` still supports a loopback listener or a custom
socket with an explicit bearer token.

| Request | Result |
| --- | --- |
| `GET /inventory` | Configured workspaces and live tmux sessions, including windows and panes. The workspace's `session` is the tmux session name. A non-null `worker_id` marks a pane that accepts jobs. |
| `POST /sessions/%240/panes/%257/runs` | Queue a run for session `$0`, pane `%7`. Send JSON with `prompt` and an optional Codex `thread_id` from an earlier run in the same project. Returns `202` and `run_id`. Supply a client-generated `request_id` UUID to safely retry a submission to the same worker. |
| `GET /runs/<run_id>/events?after=0` | Streams NDJSON records containing `seq` and the original Codex event. Use the last received sequence number as `after` when reconnecting. |

The stream closes at completion or after 25 seconds of waiting. Reconnect
until you receive `orcan.finished`, which reports the process exit code.
A phone disconnect leaves the run in progress. A stopped worker ends outstanding
runs with a worker-stopped error. Orcan stores requests, events and stderr
locally under `~/.local/share/orcan/agent-api/`. This preview provides CLI
execution and event streaming. It has no automatic retention or live
approval interface.
