---
description: Where to change what in Orcan — repo paths and matching docs for humans and agents.
tags:
  - guide
  - develop
---

# Change map

Short index for **finding the right place to edit** — and the doc that explains it. For agent orientation on this repository, also see [AI project context](ai/project-context.md) and root [`AGENTS.md`](https://github.com/aKyther/orcan/blob/main/AGENTS.md).

## Source and documentation by topic

| You want to change… | Edit here | Read |
| --- | --- | --- |
| Host UX / Make targets | `Makefile`, `scripts/repository/` | [Makefile](reference/makefile.md) |
| Studio host bridge | `cli/commands/studio.sh`, `scripts/repository/studio-*.py`; host tests in `tests/host/` | [Testing](development/testing.md) |
| Studio desktop application | Separate repository: `orcan-studio` (Tauri, frontend, native and browser tests) | [Studio](ideas/orcan-studio.md) |
| Host context selection / presentation | `scripts/repository/context_selection.py`, `context_presenters.py`, `context_mutations.py`; `context_tui.py` for terminal interaction | [Testing](development/testing.md) |
| Cockpit TUI (`agent-launcher`) | `plugins/cockpit/src/orcan_cockpit/` (`shortcuts.py`, `top_bar.py`, `rail.py`) | [Workflows — local terminal](guides/workflows.md#local-terminal), [Terminal UI](guides/terminal-ui.md) |
| Isolated UX / tmux preview (checkout) | `make dev-*`, `scripts/dev/` | [Testing](development/testing.md), [Makefile](reference/makefile.md) |
| Config schema / wizard | `scripts/repository/config-*.py`, `apply-config.py` | [Config reference](reference/configuration.md), [Config guide](getting-started/configuration.md) |
| Managed workspaces / worktrees | `scripts/repository/managed_workspace.py`, `git_worktrees.py` | [Workspaces](concepts/workspaces.md), [Runtime reconcile](ideas/runtime-reconcile.md) |
| Host workspace reconcile / doctor audit | `scripts/repository/reconcile-host.py`, `workspace-audit.py`; `docker/rootfs/usr/local/lib/orcan/reconcile.py` | [Runtime reconcile](ideas/runtime-reconcile.md), [CLI](reference/cli.md) |
| Container runtime binaries | `docker/rootfs/usr/local/bin/` | [Docker](reference/docker.md), [Interface](interface.md) |
| Image packages / agents | `Dockerfile` | [Docker](reference/docker.md), [Deployment](deployment.md) |
| Terminal look (ttyd / tmux / zsh / …) | `docker/rootfs/` (see Terminal UI map) | [Terminal UI](guides/terminal-ui.md) |
| Global agent defaults in image | `docker/rootfs/opt/cursor-defaults/` | [Cursor and Claude](reference/cursor-and-claude.md) |
| Rules while developing Orcan | `.cursor/rules/`, `AGENTS.md` / `CLAUDE.md` | [AI project context](ai/project-context.md) |
| User-facing docs / site theme | `docs/`, `mkdocs.yml`, `overrides/` | [STYLE_GUIDE](https://github.com/aKyther/orcan/blob/main/docs/STYLE_GUIDE.md), this site |
| Docs palette / favicon | `docs/en/assets/stylesheets/orcan.css`, `docs/en/assets/images/favicon.svg` | [Terminal UI](guides/terminal-ui.md) (product colours) |
| Public agent docs index | `scripts/repository/generate-llms-txt.py` | [llms.txt](https://akyther.github.io/orcan/latest/llms.txt) |

For the product concepts, see [Core Ideas](ideas/core-ideas.md) and
[Architecture](architecture.md). For setup commands, see
[First session](getting-started/quickstart.md).
