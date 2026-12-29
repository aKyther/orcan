# Process environment

Persistent configuration lives in `orcan.config.json`. Orcan does not read or write
`.env`. The host CLI resolves JSON settings and passes process variables to Compose;
Compose's automatic dotenv loading is disabled. Workspace manifests describe the
resolved context for agents and tools.

See [Configuration reference](configuration.md) for the corresponding JSON fields.

## Host locations and authentication

| Variable | Role |
| --- | --- |
| `ORCAN_HOME` | Locate the configuration directory; default `~/.config/orcan` |
| `ORCAN_CONFIG_FILE` | Select a JSON configuration file |
| `ORCAN_DATA` / `ORCAN_PROJECTS_ROOT` | Fallback paths when `data_root` / `projects_root` are absent in JSON |
| `COMPOSE_PROJECT_NAME` / `ORCAN_INSTANCE` | Internal runtime naming; prefer `orcan --instance NAME` |
| `TTYD_CREDENTIAL` | Temporary process-only browser authentication; never persisted |
| `SSH_AUTH_SOCK` | Optional host SSH agent forwarded with `--with-ssh` |

Host `orcan sync` uses a private bytecode cache in the user's runtime directory
or the system temporary directory. The cache is separate from project trees.
Set `PYTHONDONTWRITEBYTECODE=1` to disable writes, or set
`PYTHONPYCACHEPREFIX` to select an existing trusted location. Read-only setup
and startup previews disable writes.

UID/GID, the Docker socket group and global Git identity are detected from the host.
Resource, ttyd and executor variables are internal translations of JSON fields;
setting a stale `CPUS` or `TTYD_HOST_PORT` in the shell cannot override JSON.

The managed project root defaults to the data root's `sandbox/`. Changing its JSON
path does not move repositories. `orcan uninstall --purge-data` preserves project
checkouts. Review paths before moving existing data.

For the experimental offline classifier, `INSTALL_ACTIONS_ML=1` is an image build
argument. It does not configure coding-agent models. See [Offline actions](../guides/offline-actions.md).

## Optional GitHub access

`orcan up --github [--github-hostname HOST]` reads host authentication only when
requested. `GH_TOKEN` takes precedence over `GITHUB_TOKEN` for `github.com` and
`*.ghe.com`. `GH_ENTERPRISE_TOKEN` takes precedence over `GITHUB_ENTERPRISE_TOKEN`
for a GitHub Enterprise Server hostname. A saved `gh auth login` for the selected
host is the fallback (`gh auth token --hostname HOST`). The container receives `GH_HOST` and the selected token
variable; the other token variables are cleared. `ORCAN_GITHUB_TOKEN` is an
internal, temporary Compose interpolation variable, not a persisted setting.
See [GitHub access](cli.md#github-access) for examples and token visibility.

With the optional file-backed profile, `gh` uses an instance-specific
`GH_CONFIG_DIR` and Linux file storage. Orcan clears the token aliases and
hostname override for that invocation. Sign in to each hostname inside
Orcan to populate the profile.

## Optional GitLab access

`orcan up --gitlab [--gitlab-hostname HOST]` defaults to `gitlab.com`.
`GITLAB_TOKEN` takes precedence over `GITLAB_ACCESS_TOKEN`, then `OAUTH_TOKEN`.
The saved login for the hostname is the fallback (`glab config get token --host HOST`). The container
receives `GITLAB_HOST` and `GITLAB_TOKEN`; alternative token variables and
`CI_JOB_TOKEN` are cleared, and `GLAB_ENABLE_CI_AUTOLOGIN` is disabled for this
access mode. `ORCAN_GITLAB_TOKEN` is internal and temporary, not persisted.
See [GitLab access](cli.md#gitlab-access).

## Host tool config mounts

Open **Tool config mounts** in `orcan settings` to edit the selected
instance's list. For example:

```json
{
  "tool_config_mounts": [
    {"source": "~/.config/polarion-test", "tool": "polarion-test"},
    {"source": "~/.config/confluence-test", "tool": "confluence-test", "access": "rw"}
  ]
}
```

Each destination is one subdirectory under `/home/developer/.config`.
The source must already exist on the Linux host running Orcan. Under WSL,
`~/` refers to the selected distribution's home. The Docker daemon must
be able to see the same Linux path. Whole home or `.config` mounts,
symlinked paths, and destinations overlapping Orcan, an agent, or another
mount are rejected.

**Add mount** in `orcan settings` defaults to `"access": "rw"`, allowing
changes to the original files on the host. Select `ro` for read-only access.
JSON entries without `access` remain read-only. Read-only applies to that bind.
The same files can still be writable through another mount, such as a
managed project directory. The startup plan warns when its listed writable
sources overlap a read-only tool source. A bind hides files already present
at the container destination until the mount is removed. A tool can read
its own files, including its `.env`, through the bind. Orcan only passes
mount metadata to Compose.

Save and Sync, then inspect `orcan up --plan`. Start or recreate the
selected instance to apply a changed bind. The host directory persists
across image rebuilds and container recreation.

The optional v1 Studio probe field `context.configuration.tool_config_mounts`
contains authored mount metadata and Sync/recreation guidance. It does not
enumerate files or report live mounts. An empty entries list means there
are no authored mounts. An absent field means the host did not report them.

If the probe includes `tool_config_mounts_editor.revision`, Studio can request
`orcan studio settings tool-mounts-plan` with that revision and a draft of
source, tool, and access entries. The plan reports effective destinations
and host warnings. Apply requires the same draft, revision, review token,
and explicit confirmation. Orcan rechecks paths before saving. A concurrent
configuration edit requires a fresh probe and review. Sync and recreation
remain separate.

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
