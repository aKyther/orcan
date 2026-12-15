---
description: Agent orientation for developing the Orcan repository — goals, non-goals, where to change what.
tags:
  - develop
---

# AI project context

Single **docs** orientation page for coding agents working **on the Orcan repository**.

**In-repo SoT:** root [`AGENTS.md`](https://github.com/aKyther/orcan/blob/main/AGENTS.md) / [`CLAUDE.md`](https://github.com/aKyther/orcan/blob/main/CLAUDE.md) (keep identical) and `.cursor/rules/agents.mdc` (always on). Do not invent a second conflicting ritual. Public care/non-goals index: [`docs/en/llms.txt`](https://akyther.github.io/orcan/latest/llms.txt) (`make docs-llms`).

When you are inside an orcan workspace (e.g. `orcan-dev`), read the workspace context pack first, then `cd` into the `orcan` project and follow **that** repo’s `AGENTS.md`.

## Product identity

- Official name: **Orcan** (display). Technical ids: `orcan`, `ORCAN_*`.
- **Cursor** means the Cursor editor / CLI — not the product name.
- Orcan is a **context orchestrator**, not a model manager.

| Piece | Meaning |
| --- | --- |
| Workspace | Named set of projects = one daily job |
| Path parity | Same absolute paths host ↔ container |
| Access | Local `orcan enter` by default; optional `orcan up --web-terminal` |
| Cockpit | Top bar + workspaces + embedded tmux; see [Terminal UI](../guides/terminal-ui.md) |

## Non-goals

- Model selection UI / provider abstraction / auto-routing between CLIs
- Publishing images from CI; treating Orcan as a registry product
- YAML user config / host-deps
- Auto-modifying mounted git repos on every container start
- Confusing `make dev-*` with the public `orcan` CLI
- Cockpit F3/Git shortcut — use shell **`lg`** (lazygit) inside the terminal
- “Fixing” browser **Alt+arrows** by restoring Ctrl=split in cockpit — many terminals deliver Alt as Ctrl; cockpit nav mix is intentional (`pty_tmux_nav.py` / `BROWSER_KEY_LIMIT`); see [Terminal UI — nav mix](../guides/terminal-ui.md#cockpit-nav-mix)

## Where to start

- [Change map](../change-map.md) points to the source files and docs for each area.
- [First session](../getting-started/quickstart.md) is the user setup path.
- [Runtime reconcile](../ideas/runtime-reconcile.md) explains how saved settings reach a running container.
- [Testing](../development/testing.md) covers focused host checks and the isolated terminal preview.

## Definition of done

Incomplete without matching English docs when behaviour or interface changes. Prefer `make dev-restart` for plugins/cockpit/ttyd UX checks; use `make dev-smoke` / `dev-a11y` / `dev-visual` (see `make dev-checklist`) when layout or browser chrome changed. Before claiming done: `make validate`, `make test-host`, and `make docs-check` when docs/public surface changed.
