---
description: Typical Orcan workflows — day scenarios first, then the orcan CLI commands that support them.
---

# Advanced workflows

For opening your project, returning tomorrow and stopping Orcan, start with
[Daily use](daily-use.md). This page covers additional setups and maintenance.
Commands run on your computer (the **host**) unless marked **container**.
See [Core Ideas](../ideas/core-ideas.md) for workspace and context terms.

## Use a local terminal { #local-terminal }

[Daily use](daily-use.md) covers opening Orcan on the computer running it.
To open a specific workspace by name, run `orcan attach my-workspace` with
your workspace name. Use `orcan enter --scratch` to open a terminal without a
project, or [start from scratch](../getting-started/quickstart.md#start-without-a-project)
if you are setting up Orcan for the first time.

For a terminal in your browser, see [Browser access](#browser-access).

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

## Browser access

On the computer running Orcan, open `orcan settings`. Choose **Optional
services → Browser terminal** and turn it on. To use the browser on that
computer, set **Bind** to `127.0.0.1`. For access from another device, follow
[Browser terminal security](../reference/security.md#browser-terminal).

Save, follow the commands shown by Settings, then run `orcan url`. Open the
address it shows on the computer running Orcan. Press **F1** in Cockpit, the
terminal menu, to see available shortcuts. If the connection drops, see
[Browser reconnects](troubleshooting.md#frequent-reconnecting-on-phone-mobile-network).

To enable browser access for one start, see
[One-start overrides](plugins.md#one-start-overrides).

## Build a React, Vite, or TypeScript project

Use the project's own Node packages and build commands. Install the packages
in a [separate project view](#gradle-sbt-and-node-in-managed-projects) to keep
`node_modules` out of the connected checkout. Follow the project's lockfile
when choosing npm, pnpm or Yarn.

## Switch to another workspace

Follow [Daily use](daily-use.md#switch-workspaces-or-open-another-project) to
open an existing workspace. To change which folders are connected, follow
[Configuration](../getting-started/configuration.md#change-settings-without-editing-files).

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

## Connect a separate Git working copy { #scenario-optional-git-worktree }

To work on a branch in its own folder, choose **Worktree** in the
[workspace editor](settings.md#workspace-editor). Orcan suggests a branch name
and saves the new working copy under the managed projects folder. You can
also [connect an existing worktree](../concepts/workspaces.md#git-worktrees).

Use the actual project folder when connecting a project. The directories under
Orcan's `workspaces/` folder are for navigation and generated settings. If
`orcan sync` reports a project stored there, correct its path in
[Configuration](../getting-started/configuration.md#change-settings-without-editing-files).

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

## Inside the container

See [Host and container interface](../interface.md#container-helpers) for Orcan's
commands inside the working environment. The sections below cover where project
tools store downloads and build files.

### Python in managed projects

Run `uv run` from the project directory inside Orcan. Each workspace and project
gets its own Python environment and tool caches under `/var/lib/orcan/runtime`.
The host's checkout and Python environment stay independent. Downloaded uv
packages remain in the shared `~/.cache/uv`.
Managed Python commands store compiled bytecode in each project's runtime
cache. Set `PYTHONDONTWRITEBYTECODE=1` to skip writing bytecode, or set
`PYTHONPYCACHEPREFIX` to use a different cache location.

Detaching from tmux preserves the environment. After removing a workspace, run
`orcan sync` again once its sessions and managed tool commands have ended to reclaim
its runtime files. Removing the container also reclaims them. The shared uv
cache survives container removal.

### Background builds and checks

If a build makes your terminal less responsive, open **Resources** in
`orcan settings`. On **Performance profile**, press Space or Enter to cycle
through the choices. Press **r**, review the change, save it and run
`orcan sync` for the same instance. The sequential wizard also offers this
choice. A compatible runtime picks it up on the next managed command.
Older images need a rebuild and recreation to get the updated wrapper.

| Instance profile | Linux nice value | Cargo thread defaults |
| --- | --- | --- |
| Normal (default) | Unchanged | Unchanged |
| Balanced | At least 5 | 2 |
| Interactive | At least 10 | 1 |

A higher nice value gives a process lower CPU priority. Existing processes
keep their priority. The profile only applies to new commands in configured
projects through Orcan’s tool shims or `orcan-project-tool`.

- Cargo applies both columns to `build`, `test`, `check`, `bench` and the
  short forms `b`, `t` and `c`. This includes `cargo +stable test` and
  `rustup run stable cargo build`. Before the subcommand the wrapper accepts
  an optional toolchain and quiet, verbose, locked, offline or frozen flags.
  Other leading options, help, version, metadata and `cargo run` keep the
  normal behavior.
- Gradle and `orcan-project-tool ./gradlew` change priority only when every
  argument is one of `build`, `assemble`, `check`, `test`, `classes`,
  `compileJava` or `compileScala`. For sbt the corresponding tasks are
  `compile`, `test`, `package`, `assembly` and `Test/compile`.
- Shells, agents, Python tools, interactive sbt, mixed task lists with
  unrecognized arguments and direct calls bypassing the wrapper receive
  no automatic adjustment.

The Cargo defaults cover `CARGO_BUILD_JOBS`, `RUST_TEST_THREADS` and
`RAYON_NUM_THREADS`. Explicit environment values and tool arguments take
precedence. With `-j`, `--jobs` or Make flags, Cargo keeps its own job
selection. With `--config` or a Cargo configuration file in Cargo home or
along the working directory’s ancestor chain, only nice changes. This protects
both job limits and variables set in Cargo’s `[env]` section. Orcan checks file
names without reading the configuration. These defaults can slow down builds.
They do not impose a CPU or memory quota.

For a single command, put an override **before** the tool name.

```bash
orcan-project-tool --profile default cargo build --profile release
```

Here `default` skips the automatic adjustment and Cargo receives
`--profile release`. Choose `background` to explicitly lower priority even
for other supported commands.

```bash
orcan-project-tool --profile background cargo test
orcan-project-tool --profile background uv run pytest -q
orcan-project-tool --profile background ./gradlew check
```

The explicit `background` override retains its original behavior. It sets
nice to at least 10 and defaults the three Cargo variables to one when unset.
Children inherit the priority. Neither override changes the saved profile.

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

Run the command that matches the version you want.

| Goal | Command |
| --- | --- |
| Install the latest version tag | `orcan upgrade` |
| Return to the previous release from a release installation | `orcan downgrade` |
| Choose a specific release | Run `orcan upgrade --to` followed by the version tag from [Releases](https://github.com/aKyther/orcan/releases). |
| Follow development changes on the main branch | `orcan update` |

A version tag may be available before its GitHub Release is published. To move
from the main branch to a published release, choose a specific version from
[Releases](https://github.com/aKyther/orcan/releases).

Read the release notes for any changes to settings or installed tools. If you
changed settings, run `orcan sync`. If the release needs a new image, follow
[Image profiles](image-profiles.md#build-once-start-when-ready). Finish active
work before [stopping and reopening Orcan](daily-use.md#stop-orcan).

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
