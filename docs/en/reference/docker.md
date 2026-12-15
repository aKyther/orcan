# Docker and Compose

Use this page for image tags, Compose overlays, and `$ORCAN_DATA` binds. For **why** the split exists, see [Architecture](../architecture.md).

## Image

- Base: Debian Bookworm Slim
- Multi-stage tool fetch (Node, Go, Rust, uv)
- tmux **3.6a** from `tmux/tmux-builds` (not the bookworm 3.3a package)
- OpenSSH client and `sshpass` for explicitly password-authenticated SSH automation
- GitHub CLI (`gh`) and GitLab CLI (`glab`) on PATH for amd64 and arm64.
  Sign in inside the container with `gh auth login` or `glab auth login`;
  credentials are not built into the image. GitLab Self-Managed is also supported.
- Non-root user `developer`
- sbt includes only the native client for the image's Linux architecture;
  tool documentation is retained.
- Entry: `docker-entrypoint`

| Tag | Role |
| --- | --- |
| `orcan:latest` | Standard Orcan image used by Compose |
| `orcan:<VERSION>` | Versioned tag of that same image |

For available clients and build options, see [Choose an assistant](../guides/image-profiles.md#choose-an-assistant).
`/etc/orcan/agents.json` records the installed clients, shown by `orcan status`
and `orcan doctor`.

Build-args: `INSTALL_CURSOR` / `INSTALL_CLAUDE` / `INSTALL_CODEX` /
`INSTALL_GEMINI` / `INSTALL_COPILOT`.
Version label: `ORCAN_VERSION` / `/etc/orcan/version`.

## Compose files

| File | Role |
| --- | --- |
| `docker-compose.yml` | Base service, `$ORCAN_DATA` binds, no Docker socket |
| `docker-compose.keepalive.yml` | `orcan-supervisord` with `ORCAN_SUPERVISOR_MODE=keepalive` — default `orcan up` (local-only; use `orcan enter`) |
| `plugins/docker/compose.yml` | Host Docker socket + `DOCKER_GID` |
| `plugins/ttyd/compose.yml` | `orcan-supervisord` with `ORCAN_SUPERVISOR_MODE=ttyd` when `orcan up --web-terminal`; published port (`TTYD_BIND`, default `0.0.0.0`), optional `TTYD_CREDENTIAL`, healthcheck |
| `mounts/compose-projects.generated.yml` | Path-parity project mounts (generated) |

Overlays for `orcan up --web-terminal` / `--docker-socket` / `--ssh` /
`--network` are opt-in. Capability ladder and risks: [Security](security.md).

ttyd: default publish is all interfaces (`TTYD_BIND=0.0.0.0`). **Recommended
remote access** is Tailscale (or another private VPN) plus
`TTYD_CREDENTIAL` / `--web-terminal-auth`. Set `TTYD_BIND=127.0.0.1` for
host-local only. `orcan url` prints `http://localhost:<port>` for wildcard
binds.

## Process layout (supervisord) { #process-layout-supervisord }

Both startup modes use `orcan-supervisord`. It selects the applicable programs
and runs `supervisord -n`.

| `ORCAN_SUPERVISOR_MODE` | Foreground program | Typical access |
| --- | --- | --- |
| `keepalive` (default) | `sleep infinity` | `orcan enter` |
| `ttyd` | `cursor-ttyd` | Browser terminal |

**Logs** (durable on the history bind — survive recreate):

| Path (container) | Host |
| --- | --- |
| `~/.local/share/orcan/history/supervisor/` | `$ORCAN_DATA/history/supervisor/` |

| File | What |
| --- | --- |
| `supervisord.log` | Supervisor + startup banner |
| `childlog/ttyd.*.log` | Browser terminal (ttyd mode) |

## `$ORCAN_DATA` binds

The default data folder is `~/.orcan` on new installations. See
[Configuration and data directories](../getting-started/configuration.md#configuration-and-data-directories)
for the default location of settings, logins and caches.

| Host path | Container path |
| --- | --- |
| Data folder's `cursor/` | `~/.cursor` |
| Data folder's `cursor-app/` | `~/.config/cursor` |
| Data folder's `claude/` | `~/.claude` |
| Data folder's `codex/` | `~/.codex` |
| Configured cache folder | `~/.cache` |
| Data folder's `history/` | `~/.local/share/orcan/history` |
| Configured dotfiles folder | `~/.config/orcan/dotfiles` |

At startup, Orcan mounts the agent directories for the clients installed in the
selected image. Older images without an agent manifest keep the full set of
binds. Changing image profiles keeps the host data for every agent.

Upgrading from an older `$ORCAN_DATA` layout (flat `npm/` / `shell-history/`
or nested `cache/cache/`): run
`bash scripts/migrations/consolidate-container-data.sh` on the host before
`orcan sync && orcan up`.

## Optional private registry

CI does **not** publish images. For your own registry use `orcan pull` / `orcan publish` (see [CLI reference](cli.md)). Maintainer helpers: [Makefile — optional registry](makefile.md#optional-private-registry).

### GitLab CLI

The image includes a pinned `glab` release for amd64 and arm64. Use
`orcan up --gitlab [--gitlab-hostname HOST]` to supply host authentication only
when requested. See [GitLab access](cli.md#gitlab-access). Existing images need
an update/rebuild to include the new tool; enabling access does not install it
inside a running container.
