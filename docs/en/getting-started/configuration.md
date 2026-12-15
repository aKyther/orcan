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
| Existing `orcan.config.json` | Adds the [default ownership exclusion](../reference/configuration.md#persistent-ownership-exclusions) when `ownership.excluded_paths` is absent |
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

If your previous setup used a `.env` file, follow the
[configuration migration guide](../reference/environment.md#upgrade-from-dotenv-configuration).

## Seed into Git checkouts

To add assistant instructions inside a project folder, see
[Files follow the installed agents](../guides/image-profiles.md#files-follow-the-installed-agents).
Workspace-level instructions are prepared when you apply your configuration.

## Host artifact storage

To store background job reports on another drive or mount, follow
[Artifact storage and temporary files](../guides/settings.md#artifact-storage-and-temporary-files).
