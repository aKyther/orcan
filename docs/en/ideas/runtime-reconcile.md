---
description: How Orcan applies workspace changes while it is running.
---

# Runtime reconcile

When you add a project folder, `orcan sync` updates the workspace files.
It can also update a running workspace when the project folder is already
available to the container.

## When to restart

Projects under the managed projects folder are already available through one
Docker mount. The same applies to the folder that holds generated workspaces.
A new project outside those locations may need a new Docker mount. If
`orcan sync` reports a missing project mount, finish active work, then follow
[Stop Orcan](../guides/daily-use.md#stop-orcan) and reopen it.

See [Configuration and data directories](../getting-started/configuration.md#configuration-and-data-directories)
to find those folders on your computer.

## What sync updates

```mermaid
flowchart LR
  sync["orcan sync"] --> host["Workspace files on your computer"]
  sync -->|Container running| live["Workspace files and terminal sessions in Orcan"]
  boot["Container startup"] --> live
```

Host reconciliation runs even if Orcan is stopped. The host and container both
use `orcan.reconcile.apply_workspaces()` to update project links, manifests and
workspace instructions. The function rewrites generated files when their
contents change.

In a running container, the session step also creates any missing workspace
sessions. When a workspace is removed or renamed, Orcan reports its old session
and leaves it running. `orcan sync --prune-orphans` explicitly closes sessions
managed by Orcan that no longer belong to a configured workspace.

## Example

Add another project to a running workspace named `demo`.

```bash
orcan context add /absolute/path/to/another-repo --workspace demo
orcan sync
```

If the folder is already available in Orcan, it appears under
`/home/developer/workspaces/demo/` without restarting the current terminal.
Use `orcan-runtime-status` inside Orcan to compare the saved workspace layout
with the running file and session state.

See [CLI reference](../reference/cli.md#apply-configuration-changes) for sync
feedback and [Mental Model](mental-model.md) for the shared mount layout.
