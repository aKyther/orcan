---
description: Deep dive on Orcan workspaces — why they exist, layout, and how they map to config.
---

# Workspaces

A **workspace** groups related project folders. This page shows how to find
those folders inside Orcan and when to make a separate Git working copy.
See [Core Ideas](../ideas/core-ideas.md) for the basic terms.

## How it works

Each workspace becomes:

- a folder under `/home/developer/workspaces/<name>`
- one **tmux** session with the same name
- a **context pack** at that root (manifest, shared instructions, ignores)

Each project has a short folder name inside Orcan and is available at its full
path on your computer. Open `README.workspace.md` in the workspace folder to
see those locations side by side.

## Example layout

```text
/home/developer/workspaces/myapp/     # workspace root
  .manifest.json
  README.workspace.md
  AGENTS.md
  backend  → symlink to /absolute/path/to/backend
  frontend → symlink to /absolute/path/to/frontend
```

## Configuration

See [Configuration](../getting-started/configuration.md) for the saved
project paths and how to change them. Orcan uses the first enabled workspace in
the launch environment to set `WORKSPACE_ROOT` and `CONTAINER_PROJECT_DIR`.

## Git worktrees

A **Git worktree** is a separate working copy in another folder. Choose
**Worktree** to work on a branch in its own folder, or **Mount as-is** to work
in the folder you selected. The first-run prompts offer a worktree by default
for a Git project. Orcan creates those under `$ORCAN_PROJECTS_ROOT/.worktrees/<workspace>/<project>/` (default `~/.orcan/sandbox/.worktrees/...`) and records them in `registry.json`. Because that path sits under the stable projects-root bind, adding a worktree does **not** require recreating the container.

```bash
orcan init   # mount paths; optionally create/pick a worktree per project

# Non-interactive (one repo):
orcan context worktree create --repo /abs/repo --branch topic --workspace my-ws --project backend
orcan context worktree remove --workspace my-ws   # or --path /abs/managed/checkout
```

### Worktree from a GitHub fork

In the workspace editor, choose **Worktree** and enter `owner:branch` in the
branch field, for example `alice:fix/login`. Keep **Mount as-is** when you want
to use the original checkout directly.

On **Save changes**, Orcan looks up the owner's fork on GitHub, including forks
with a different repository name, and fetches the exact branch. This needs the
GitHub CLI (`gh`) on the host, API access, and Git access to the fork. Both
`github.com` and company GitHub Enterprise hosts are supported. Orcan reads the
repository and hostname from `origin`, then sends API requests to that hostname.
SSH remotes keep their SSH user and port; HTTPS remotes keep their host and port.
An SSH port is used for Git only, not for API requests.

For a company remote such as `git@github.company.example:team/app.git`, log in
on the host when needed:

```bash
gh auth login --hostname github.company.example
```

This selects a GitHub instance; it does not add GitLab or Bitbucket support.
SSH aliases must also resolve as a reachable GitHub API hostname.

Orcan creates the local branch `fork/alice/fix/login` and a remote named
`orcan-fork-alice`. The branch tracks the fetched fork branch. It preserves the
original checkout, its local changes and `origin`; it does not push anything.
An existing remote pointing elsewhere is never overwritten. Missing, inaccessible
or ambiguous forks and missing branches stop the save; Orcan never substitutes
`HEAD` for an explicit fork source. An existing local fork branch must be mounted
as-is or renamed before creating another checkout.

The same source syntax works from the CLI:

```bash
orcan context worktree create --repo /abs/repo --branch alice:fix/login --workspace review --project backend
```

Plain branch names keep the existing behavior. Fork lookup and fetching happen
only during creation, so editing or discarding a workspace draft makes no remote
changes. A failed fetch may leave the new fork remote configured for retry.

Example after a managed worktree create:

```json
{
  "name": "my-ws",
  "projects": [
    { "name": "backend", "path": "/home/you/.orcan/sandbox/.worktrees/my-ws/backend" },
    { "name": "frontend", "path": "/home/you/.orcan/sandbox/.worktrees/my-ws/frontend" }
  ]
}
```

## Related

- [Mental Model](../ideas/mental-model.md)  
- [Path parity](path-parity.md)  
- [Architecture](../architecture.md)  
- [Configuration](../getting-started/configuration.md)
