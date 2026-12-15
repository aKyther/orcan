---
description: Mental model for Orcan — workspaces describe relations, projects describe repos, context describes the environment.
tags:
  - concept
---

# Mental Model

[Core Ideas](core-ideas.md) explains projects, workspaces and shared
instructions. This page shows where Orcan connects project folders and what
happens when you open them from different workspaces.

## Two ways to see the same projects

Orcan exposes each project in two complementary ways:

| View | Role |
| --- | --- |
| Symlink under `/home/developer/workspaces/<name>/` | Human and agent navigation (“cd backend”) |
| Bind mount at the **same absolute path** as the host | Path parity for Docker-from-Docker |

The short name makes the folder easier to find in Orcan. The same full path
lets [Docker find it](../concepts/path-parity.md) on your computer.

```mermaid
flowchart LR
  hostPath["Host /abs/path/to/api"] --> mount["Container mount /abs/path/to/api"]
  hostPath --> link["Symlink .../workspaces/customer-a/backend"]
```

Both paths open the same project files.

## Sandbox as the stable anchor

Managed project checkouts and Orcan worktrees live under
`$ORCAN_PROJECTS_ROOT` (default `~/.orcan/sandbox` for new installations). That directory is
**one always-mounted bind** in Compose.

| Piece | Role |
| --- | --- |
| `sandbox/<project>/` | Managed clones “parked” under one root |
| `sandbox/.worktrees/<workspace>/<project>/` | Managed branch checkouts (leading dot = not a live project listing) |
| Projects outside sandbox | Still path-parity binds — usually need recreate when the mount list changes |

The sandbox is already connected to Orcan, so you can add or remove a
managed project with `orcan sync`. See [Runtime reconcile](runtime-reconcile.md)
for how changes reach a running container.

## Cross-workspace visibility (by design)

Workspaces organize terminal sessions. An assistant can still access other
project folders connected to the same running Orcan environment.
See [Security](../reference/security.md) for what the environment can access.

## Next

- [Architecture](../architecture.md) — why the layers look like this  
- [Security](../reference/security.md) — capability ladder and mount tradeoffs  
- [Quick Start](../getting-started/quickstart.md)  
- [Typical workflows](../guides/workflows.md)
