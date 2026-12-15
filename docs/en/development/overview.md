# Development overview

Use this page when you want to contribute to the Orcan source or documentation.

## Local setup

Clone the [Orcan repository](https://github.com/aKyther/orcan) and open it in
your terminal. [Testing](testing.md) lists the tools to install and the checks
for different changes.

```bash
git clone https://github.com/aKyther/orcan.git
cd orcan
make validate
```

For documentation, run `make docs-check`. Run `make docs-serve` to preview the
site locally. To test Cockpit or the browser terminal, use the [isolated developer
preview](testing.md#maintainer-previews-scriptsdev).

## Find the source

Use the [change map](../change-map.md) to find implementation files and their
documentation. Root `AGENTS.md` and `CLAUDE.md` are the instructions for
editing this repository. [AI project context](../ai/project-context.md) links
the relevant guides for assistants.

## Prepare a change

Keep the diff focused and run the checks relevant to the behavior you changed.
Update the English guides for user-visible changes and record those changes
under `[Unreleased]` in `CHANGELOG.md`. Follow the
[documentation style guide](https://github.com/aKyther/orcan/blob/main/docs/STYLE_GUIDE.md).

See [Version tags and releases](release.md) for the release workflow.
