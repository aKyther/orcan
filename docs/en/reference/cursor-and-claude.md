# Cursor and Claude defaults

Orcan copies missing assistant defaults into your Orcan home when it starts.
The installed assistants determine which workspace instructions are generated.
See [Files follow the installed agents](../guides/image-profiles.md#files-follow-the-installed-agents).

## CLI permissions

Active Cursor CLI permissions file: `cli-config.json` (seeded from defaults).

The bundled Claude templates and status-line setup use `Read(path)` and
`Edit(path)` deny rules for files such as environment settings.

## Status line

Optional AI usage in tmux status: `init-ai-statusline` + `orcan-ai-statusline` (hooks for Claude/Cursor). Thin by design.

## Related

- [Workspace and project folders](../concepts/workspaces.md)
- [Agent context for developing Orcan](../ai/project-context.md)
