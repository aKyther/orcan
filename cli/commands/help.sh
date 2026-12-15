#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_help() {
    cat <<'EOF'
orcan — work-context orchestrator for coding agents

Usage:
  orcan <command> [arguments]

Commands:
  init [PATH|--scratch]    No PATH: TUI to create/edit workspaces (default)
                           --cli: old sequential prompt wizard instead
                           --scratch: prepare a setup without projects
                           PATH: non-interactive scaffold (scripts/CI)
                           Saves configuration; run orcan sync separately
                           Pass --no-chown / --chown-exclude to sync as needed
  storage [report|clean|docker]  Inspect disk usage; clean previews, --apply executes
  sync [--prune-orphans]   Materialise runtime JSON + mounts/* for Compose; live
                           reconcile into a running container. --prune-orphans
                           also kills orphaned tmux sessions (default: report
                           only, never kill one that might have an active agent)
                           --chown-exclude /absolute/path skips ownership changes
                           for that subtree; repeat for multiple directories
                           --no-chown 'external*' matches names at any depth
                           (ownership only); repeat for multiple patterns
                           Exclusions persist in orcan.config.json ownership;
                           edit its excluded_names/excluded_paths to remove them
  sandbox pull            Fast-forward clean parent repositories under the sandbox
                           --dry-run previews; linked worktrees stay untouched
  migrate [--yes]          Move projects under managed root (dry-run by default)
  settings [--cli]         TUI for plugins, agents/image, container and tmux;
                           review/save JSON; --cli keeps the sequential wizard
  context show             List workspaces
  context export WORKSPACE [--container]
                           Write a VS Code workspace for host or container paths
  up --plan [--json]        Read-only preview; no Docker, credentials or file changes
  plugins list|doctor      Built-in plugin catalog and runtime checks
  executor                 Background checks; see executor --help (requires --with-redis)
  actions                  Experimental offline actions; see actions --help
  memory                   Explicit notes, relevant excerpts and handoff recaps
  compact [--check]        Report brief size/hash; --apply FILE with
                           --expected-sha256 HASH archives and replaces it
  context add PATH         Add a project (optional --workspace NAME)
  context add --from-worktree REPO SELECTOR
                           Add an existing git worktree as a project
  context tui              TUI: pick folder → multi-select repos → workspace
                           (+ optional shared-branch worktrees); see --help
  context worktrees [REPO] List git worktrees for a repo (default: cwd)
  context worktree create  Create a worktree (+ optional managed path) and pin it
  context worktree remove  Remove a managed worktree (--path or --workspace)
  context worktree prune   Reconcile worktrees/registry.json against disk
                           (+ config); dry-run by default, --force to clean
  studio probe --json      Machine-readable host/runtime capabilities for Orcan Studio
  studio instances --json List default and configured named runtimes on this host
  --instance NAME <cmd>    Named container/config/Compose project; shared sandbox/cache
  studio parent plan       Read-only parent update plan (Git fast-forward safety checks)
  studio parent apply      Apply an approved parent update (--expected-head SHA --yes)

  up [--with-redis] [--web-terminal | --web-terminal-auth USER:PASS] [--docker-socket | --network NAME] [--with-ssh] [--github [--github-hostname HOST]] [--gitlab [--gitlab-hostname HOST]]
                           Start container (local: orcan enter; browser: pick ttyd or ttyd-auth)
                           | = pick one (ttyd vs ttyd-auth; docker vs network)
                           Old --with-* flags remain accepted; see orcan up --help
  down                     Stop containers
  build [--plan] [--agent NAME ... | --all-agents] [--force]
                           Uses JSON build profile, or explicit CLI agents.
                           NAME is cursor, claude,
                           codex, gemini, or copilot. Always tags standard Orcan.
  pull                     Pull all-agents orcan:<VERSION> → orcan:latest
  publish                  Manual push of all-agents orcan:latest (maintainers)
  url                      Print http://localhost:<port>
  logs [docker|supervisor]
                           Follow container logs (default) or show durable supervisord / scanner logs
  enter [--choose|--launcher|--scratch|--shell|--tmux [SESSION]]
                           Local terminal into the running container
                           (default: workspace tmux; --launcher opens Cockpit; alias: go-in)
  attach WORKSPACE         Create or resume a workspace tmux session
                           (works through SSH: ssh -tt HOST 'orcan attach WORKSPACE')
  update                   Dev channel: fast-forward to origin/main
  upgrade [--to VERSION]   Release channel: newest release tag (default), or pin VERSION
  downgrade [--to VERSION] Previous SemVer release, or pin an older VERSION
  doctor                   Host / config / container health
  status                   Version, installation/config/data paths, runtime, and agents
  uninstall [--cli-only] [--purge-data] [--purge-images]
                           Remove Orcan; data/images are opt-in, projects are always kept
  version                  Print version
  help                     Show this help

Optional:
  seed [--all] [--dry-run] Copy templates into git checkouts (rarely needed;
                           workspace pack is enough — see docs)

Ritual:
  orcan init                 # interactive wizard (or: orcan init /path/to/repo)
  orcan build --agent codex && orcan up
  # after config edits: orcan init && orcan down && orcan up

Install home:  ORCAN_ROOT (clone)
User config:   ORCAN_HOME (default ~/.config/orcan)
Tool data:     ORCAN_DATA (default ~/.orcan on new installations)

Host deps:     bash, git, python3 (sync/wizard), docker compose
               (orcan doctor checks these)
EOF
}
