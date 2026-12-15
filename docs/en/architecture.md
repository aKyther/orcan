---
description: Why Orcan’s architecture looks this way — host orchestration, path parity, context pack, and session entry (local or browser).
tags:
  - concept
  - reference
---

# Architecture

This page explains **why** the pieces exist. For Make targets and Compose file names, see [Reference](reference/makefile.md).

## Design problem

Orcan must:

1. Describe multi-repo **context** on the host (JSON config).
2. Run agents in an isolated **container** with heavy toolchains.
3. Keep **absolute paths** identical when the host Docker daemon resolves binds.
4. Give humans and agents a clear **entry** — locally (`orcan enter`) or optionally in the browser (`orcan up --web-terminal` → session → shell).

Those constraints force a split between **host orchestration** and **container runtime**.

## Layers

```mermaid
flowchart TB
  subgraph host [Host]
    cfg["orcan.config.json"]
    sync["orcan sync"]
    gen["runtime JSON + mounts/ generated files"]
    enter["orcan enter"]
  end
  subgraph container [Container]
    entry["entrypoint"]
    session["tmux → zsh"]
    ttyd["ttyd (--web-terminal)"]
    pack["workspace context pack"]
    clis["Installed assistants"]
  end
  cfg --> sync
  sync --> gen
  gen --> entry
  enter --> session
  entry --> session
  entry --> ttyd
  ttyd --> session
  entry --> pack
  session --> clis
  pack --> clis
```

**Caption:** The host turns config into mounts and env. Default access is `orcan enter` into the same session stack; `--web-terminal` adds a browser path. Models stay inside each CLI.

### Why the host owns config

Config must run without the image (wizard, CI host tests, `orcan sync`). Stdlib JSON keeps the host side thin. Compose YAML remains for Docker only.

### Why the image owns the toolchain

Cursor CLI, Claude Code, language toolchains, and shell defaults are large and shared. Baking them into the image avoids polluting every developer laptop — while project **source** stays on the host via mounts.

## Path parity and workspace links

Each project folder appears at its original path and has a short name in its
workspace. See [Path parity](concepts/path-parity.md) for why Docker needs that
original path to stay available.

## Entry path

See [Daily use](guides/daily-use.md) to open the local terminal and
[Browser access](guides/workflows.md#browser-access) to open it from a browser.

```mermaid
flowchart LR
  enter["orcan enter (host)"] --> tmux
  cockpit["orcan enter --launcher"] --> launcher[Cockpit]
  browser[Browser] --> ttyd[ttyd]
  ttyd --> launcher
  launcher --> tmux[tmux session per workspace]
  tmux --> zsh[zsh]
  zsh --> agent[Installed assistant]
```

**Caption:** Local and browser clients share the same tmux server. tmux keeps one session per workspace.

## Context pack vs project seeds

At the **workspace root**, Orcan maintains a small pack (manifest, shared `AGENTS.md` / `CLAUDE.md`, ignores). That answers: “what is this context?”

Mounted **git checkouts** are not rewritten on every start. Seeding files into each `projects[].path` is explicit (`orcan seed --all`). That protects customer repos from surprise diffs while still allowing shared context above them.

## Product boundary

Orcan prepares the working environment. Your assistant controls model choice,
account access and its conversation. The optional [background executor](guides/background-executor.md)
runs project checks in the environment. The [change map](change-map.md) points
to the source for each part of Orcan.

## Next

- [Core Ideas](ideas/core-ideas.md)  
- [Typical workflows](guides/workflows.md)  
- [Host and container interface](interface.md)
