---
description: Orcan's command-line tools, saved configuration and local pane API.
---

# Host and container interface

Use `orcan` in your computer's terminal to configure and start Orcan.
Inside Orcan, the selected assistant and workspace helpers run in their own
terminal. Saved settings live in `orcan.config.json`.

## Host commands

For the setup steps, see [First session](getting-started/quickstart.md).
For command options, see the [CLI reference](reference/cli.md).

## Maintainer Make

The git checkout also ships a **Makefile** for docs, tests, and release — not for day-to-day use. See [Makefile reference](reference/makefile.md) and [Development overview](development/overview.md).

## Container helpers

| Command | Role |
| --- | --- |
| `agent` / `ag` | Cursor CLI (when selected at build time) |
| `claude` / `cc` | Claude Code |
| `codex`, `gemini`, `copilot` | Other assistants when included in the image |
| `orcan-workspaces` | List workspaces |
| `orcan-supervisord` / `orcan-supervisor-status` | Container process supervisor + status helper |
| `orcan-init-projects` | Optional: seed project templates (advanced) |
| `orcan-session-brief` | Optional session handoff file |
| `orcan-ai-statusline` | Optional AI usage in tmux status |

Interactive enter path: [Workflows — local terminal](guides/workflows.md#local-terminal).

## Pane API

The [optional Codex worker](guides/workflows.md#headless-codex-through-the-pane-api)
accepts requests through the pane API's local Unix socket.

## Config surface

See [Configuration reference](reference/configuration.md) and [Environment variables](reference/environment.md).

Machine-readable schema: [`orcan.config.schema.json`](https://github.com/aKyther/orcan/blob/main/orcan.config.schema.json) (next to `orcan.config.example.json`).

## See also

- [Architecture](architecture.md)
- [User guide — workflows](guides/workflows.md)
- [Source on GitHub](https://github.com/aKyther/orcan)
