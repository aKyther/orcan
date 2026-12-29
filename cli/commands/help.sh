#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_help() {
    cat <<'EOF'
Orcan opens project folders in a local environment for AI coding assistants.

Usage:
  orcan COMMAND [arguments]
  orcan --instance NAME COMMAND [arguments]

Set up Orcan:
  setup     Show setup status, effective paths and the next step
  doctor    Check whether your computer and Orcan are ready
  init      Manage workspaces and projects (--cli for questions, --scratch without projects)
  settings  Change installed assistants, optional services and other settings
  sync      Apply saved settings and update workspace files
  build     Prepare an image with your selected assistants and tools

Open or stop a session:
  up        Start Orcan (--plan previews startup)
  enter     Open a workspace terminal (--choose to pick, --launcher for Cockpit)
  attach    Open a workspace by name
  down      Stop Orcan and its running sessions

Find information:
  attention Show tasks, decisions and agent signals (--agents, --history, --resources, --usage, --filter, --json)
  status    Show version, file locations, running state and installed assistants
  logs      Follow container logs
  url       Print the browser terminal address or use --desktop [--password]
  version   Print the Orcan version
  help      Show this help

Other tools:
  context   Manage workspaces and Git worktrees, find task context
  plugins   List plugins, run host commands or check service status
  gh        Run Linux GitHub CLI with this instance's explicit file profile
  executor  Run reviewed project checks in the background
  actions   Try experimental local action suggestions
  memory    Save project notes or a short session handoff
  compact   Check or shorten a session handoff
  storage   Inspect disk usage and preview cleanup
  sandbox   Update clean parent Git checkouts with sandbox pull
  migrate   Move projects into Orcan's managed projects folder
  seed      Copy assistant instruction templates into a project
  studio    Inspect Orcan from the separate Studio application
  bundle    Prepare an offline Orcan installer
  pull      Download an image from a configured registry
  publish   Publish to a configured image registry
  upgrade   Install a tagged version
  downgrade Return to an older release
  update    Follow changes on the main branch
  uninstall Remove Orcan

First session: https://akyther.github.io/orcan/latest/getting-started/quickstart/
Command reference: https://akyther.github.io/orcan/latest/reference/cli/
EOF
}
