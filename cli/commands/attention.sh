#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_attention() {
    local arg container
    for arg in "$@"; do
        case "${arg}" in
            -h|--help)
                cat <<'HELP'
usage: orcan attention [--history] [--json]

Show saved inbox and managed review items across configured workspaces.
  --history  Include recent tasks, briefs, reviews and live tmux panes instead.
  --json     Emit a machine-readable snapshot with warnings.

Requires a running container. In tmux press Ctrl+Space, then A to navigate.
HELP
                return 0 ;;
            --history|--json) ;;
            *) orcan_usage_error "usage: orcan attention [--history] [--json]" ;;
        esac
    done
    orcan_require_docker
    orcan_load_config
    container="$(orcan_running_container_name)"
    docker exec "${container}" orcan-attention "$@" </dev/null
}
