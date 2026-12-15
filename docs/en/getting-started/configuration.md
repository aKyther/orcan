---
description: Describe workspaces and projects in orcan.config.json — the story of your context, then how to apply it.
---

# Configuration

Use this page when you want to change connected project folders or Orcan's
settings. For initial setup, follow [Your first session](quickstart.md) instead.
A **workspace** is a named group of project folders.

## Change settings without editing files

Run these commands in your computer's terminal, outside Orcan:

| What you want to change | Command |
| --- | --- |
| Workspace names and project folders, with questions one at a time | `orcan init --cli` |
| Workspace names and project folders, with a keyboard-controlled picker | `orcan init` |
| Installed agents, tools, memory limits or terminal settings | `orcan settings` |
| See which folders are connected | `orcan context show` |

Save your choices, then apply them:

```bash
orcan sync
```

Read the result before continuing. Changes to installed agents or tools need
image preparation too; follow [Image profiles](../guides/image-profiles.md).
Some changes need the container to be recreated. Finish active work before
stopping it, and follow [Daily use](../guides/daily-use.md#stop-orcan).

## Why a config file

Orcan saves your choices in `orcan.config.json`, normally under
`~/.config/orcan/`. You can use the tools above without editing that file.
The sections below are for users who want to inspect or edit settings directly.

## Source of truth

The JSON configuration file is the saved source for Orcan settings.
`orcan sync` prepares runtime files from it. `orcan up` starts the prepared
setup; it does not apply configuration edits automatically.
For every field and its accepted values, see the
[Configuration reference](../reference/configuration.md).

## Shape (example)

```json
{
  "workspaces": [
    {
      "name": "myapp",
      "projects": [
        {
          "name": "backend",
          "path": "/absolute/path/to/myapp/backend"
        },
        {
          "name": "frontend",
          "path": "/absolute/path/to/myapp/frontend"
        }
      ]
    }
  ],
  "tmux": {
    "initial_windows": 1,
    "window_prefix": "tab"
  },
  "plugins": {
    "ttyd": {
      "enabled": false,
      "host_port": 7681,
      "font_size": 14,
      "renderer": "webgl"
    },
    "redis": { "enabled": false, "workers": 1 }
  },
  "resources": {
    "cpus": 2,
    "memory": "4g",
    "shm_size": "512m",
    "tmpfs_size": "512m"
  }
}
```

Defaults stay light on purpose (typical laptop). Raise them when the machine can spare more — see below.

### Field notes

| Field | Meaning |
| --- | --- |
| `workspaces[].name` | tmux session name and folder under `/home/developer/workspaces/` |
| `projects[].name` | Symlink name inside the workspace |
| `projects[].path` | Absolute host path (same path inside the container — path parity) |
| `plugins.<id>.enabled` | Default selection for `orcan up`; edit the grouped list in `orcan settings` |
| `tmux.*` | Windows created when a session starts |
| `plugins.ttyd.*` | Browser terminal port, look (`theme`: `dark`/`navy`, `mocha`, or raw JSON), renderer (`webgl` by default; `canvas` fallback), and `ping_interval` (WebSocket keepalive) |
| `resources.*` | Container CPU / memory / shm / tmpfs limits |

### Raising resources

Edit `resources` in `orcan.config.json` (for example `cpus: 8`, `memory: "16g"`), then:

```bash
orcan sync
orcan down && orcan up
```

JSON settings are authoritative. A legacy `.env` is ignored and left unchanged.

## Ways to edit

| Command | Use when |
| --- | --- |
| `orcan init` | Interactive workspace/project create/edit |
| `orcan settings` | TUI for plugin, agent/image, container and terminal settings; workspace-manager entry |
| `orcan context add /abs/path` | Add one project non-interactively |
| `orcan context tui` | TUI: empty workspace draft → multi-select projects → per-project mount/worktree and branch → Save changes |
| `orcan context add --from-worktree /abs/repo SELECTOR` | Add an existing git worktree |
| `orcan context worktrees [/abs/repo]` | List worktrees for a repo |
| `orcan context worktree create --repo … --branch …` | Create a worktree and pin it |
| `orcan init /abs/path` | First run |
| Hand-edit JSON | You know the schema |

Show current layout:

```bash
orcan context show
```

## What `orcan sync` writes

`orcan.config.json` is the story you edit (default under `~/.config/orcan/`). **`orcan sync`** prepares the files Docker needs from that JSON and your user/group IDs. Without it, workspace manifests and mounts stay stale or missing. Host settings are resolved directly from JSON when commands run.

| Output | Role |
| --- | --- |
| `mounts/runtime-config.json` | Mounted into the container as `/etc/orcan/config.json` |
| `mounts/compose-projects.generated.yml` | Extra bind mounts |
| `mounts/compose-git.generated.yml` | Written by `orcan up --ssh` (SSH mounts) |
| `mounts/compose-network.generated.yml` | Written by `orcan up --network NAME` (join an existing Docker network) |
| `workspaces/<name>/` | Host-backed workspace meta |
| `$ORCAN_DATA` tree | Persistent agent data, cache and history |

Do not edit or commit generated `mounts/` or `workspaces/` files.

For VS Code, run `orcan context export WORKSPACE` after sync. Add
`--container` for container paths. The command prints the generated
`.code-workspace` path. Normal sync leaves editor exports alone.

## Configuration and data directories

Orcan keeps `orcan.config.json` and user dotfiles in `~/.config/orcan` on new
installations. **Host paths** in `orcan settings` shows the resolved locations.
Use **Edit all settings as JSON** to change options without a dedicated form.

| Host path for new installs | Contents |
| --- | --- |
| `~/.config/orcan/orcan.config.json` | User settings, including plugin settings |
| `~/.config/orcan/dotfiles` | Custom tmux, Vim and shell options |
| `~/.orcan/.cache` | Tool caches mounted at the container user's `~/.cache` |
| `~/.orcan/workspaces` and `~/.orcan/mounts` | Generated workspaces, mounts and startup state |
| `~/.orcan/sandbox` | Managed projects, worktrees and the scratch folder |
| `~/.orcan/{codex,claude,cursor,cursor-app,gemini,copilot}` | Agent logins and session data at their usual paths in the container |
| `~/.orcan/history` | Shell and Orcan history |
| `~/.orcan/plugins/<plugin>/<instance>` | Generated settings and plugin-owned data, such as Cockpit reconnect state or executor jobs |

`orcan sync` regenerates plugin settings from the user's JSON, using
`plugins/executor` for the `redis` plugin. Named instances have separate
generated workspace and runtime directories. Existing installations retain
their detected paths. Changing a path in Settings prepares new mount sources on
sync. Move existing data separately if you want to use it at the new location.
Projects outside the managed root keep their host paths inside the container.

## Upgrade from dotenv configuration

Orcan no longer reads, writes or sources `.env`. Compose receives validated settings
in its process environment and is explicitly prevented from loading `.env` itself.
Existing `.env` files remain untouched; move non-secret custom settings into JSON
before recreating a container. Keep credentials out of JSON and manifests.

| Previous dotenv setting | JSON field |
| --- | --- |
| `CPUS`, `MEMORY`, `SHM_SIZE`, `TMPFS_SIZE` | `resources.cpus`, `resources.memory`, `resources.shm_size`, `resources.tmpfs_size` |
| `TTYD_HOST_PORT`, `TTYD_BIND`, `TTYD_FONT_SIZE` | `plugins.ttyd.host_port`, `plugins.ttyd.bind`, `plugins.ttyd.font_size` |
| Other `TTYD_*` display settings | Corresponding lowercase key under `plugins.ttyd` |
| `ORCAN_EXECUTOR_WORKERS`, `ORCAN_EXECUTOR_MAX_RUNNING` | `plugins.redis.workers`, `plugins.redis.max_running` |
| Other executor queue and timeout settings | Corresponding key under `plugins.redis` |
| `ORCAN_DATA`, `ORCAN_PROJECTS_ROOT` | `data_root`, `projects_root` |
| `IMAGE_LOCAL` | `image` |
| `IMAGE_REGISTRY`, `IMAGE_REPOSITORY`, `IMAGE_TAG` | `registry.host`, `registry.repository`, `registry.tag` |
| `TZ` | `timezone` |
| `ULIMIT_NOFILE`, `ULIMIT_NPROC` | `resources.nofile`, `resources.nproc` |
| `ORCAN_EXECUTOR_PORT` | `plugins.redis.port` |

Host UID, GID, socket group and Git identity are detected at command time.
`ORCAN_HOME`, `ORCAN_CONFIG_FILE` and named-instance CLI flags still locate the
configuration. `ORCAN_DATA` and `ORCAN_PROJECTS_ROOT` remain fallback locations
when the matching JSON field is absent. Other persistent settings come from JSON.
Authentication can use host CLI logins or temporary process variables, including
`TTYD_CREDENTIAL`; it is never copied into a generated configuration file.

Run `orcan sync`, finish active executor jobs, then recreate with your access flags.
The old shell-format launch record is not imported: use explicit flags for the first
start after this upgrade. Later `up --resume` uses `mounts/last-up.json`.


## Seed into git checkouts (optional, rarely needed)

The **workspace** already gets a context pack on container start (`AGENTS.md`, ignores, `.cursor/rules/`). You do **not** need `orcan seed` for that.

`orcan seed` only copies the same kind of files **into each mounted git repo**. Skip it unless you want those files inside the checkouts themselves (e.g. to commit them):

```bash
orcan seed --all
orcan seed --all --dry-run
```

Full field rules and rejected keys: [Configuration reference](../reference/configuration.md).

Choose default integrations in the [plugin list](../guides/plugins.md). Old
top-level `ttyd`/`executor` sections remain readable; a reviewed plugin save in
`orcan settings` groups them under `plugins`.


## Host artifact storage

`storage.path` selects an existing canonical host directory to bind at the same
absolute path inside Orcan. Configure it through **Artifact storage** in
`orcan settings`. For SSHFS, keep `storage.require_mount: true`; set
`storage.mount_path` to the expected host mountpoint when the path is a nested
folder. Orcan does not mount SSHFS or create a missing host storage root.

Executor payloads and `ORCAN_SCRATCH_DIR` use this storage; metadata/locks and
`/tmp` remain local. Save and sync, then recreate after active jobs finish.
See [mounted artifact storage](../guides/background-executor.md#optional-host-mounted-artifact-storage)
for layout, permission checks, retention and the separate `resources.tmpfs_size`
setting.
