---
description: Change project folders and Orcan settings, then apply your changes.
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

## Edit the settings file directly

Orcan saves your choices in `orcan.config.json`. To edit the file from the menu,
choose **Edit all settings as JSON**, then review and save your changes.
See the [Configuration reference](../reference/configuration.md) for field names
and [Settings](../guides/settings.md) for saving and applying changes.

This example connects two project folders to a workspace named `myapp`.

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
  ]
}
```

For adding projects from a script or working with separate Git checkouts,
see the [CLI reference](../reference/cli.md#commands).

## What `orcan sync` writes

`orcan sync` prepares the files Docker needs from your saved configuration and
your user and group IDs.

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

## Host artifact storage

To store background job reports on another drive or mount, follow
[Artifact storage and temporary files](../guides/settings.md#artifact-storage-and-temporary-files).
