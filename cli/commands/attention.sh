#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_attention() {
    local arg container value=0
    for arg in "$@"; do
        if (( value )); then
            value=0
            continue
        fi
        case "${arg}" in
            -h|--help)
                cat <<'HELP'
usage: orcan attention [--history | --agents | --resources | --usage] [--filter TEXT] [--json]

Show tasks, managed reviews and recent agent signals across workspaces.
  --usage    Retained token observations. Options:
             --period today|yesterday|7d|30d   --timezone IANA_NAME
             --group-by workspace|role|session|day
  --resources  Sample CPU, memory and process counts once.
  --agents   Show last observed interactive agent signals on live tmux panes.
  --history  Include tasks, current and archived briefs, decisions, reviews and panes.
  --filter TEXT  Match all words in displayed metadata, ignoring case.
  --json     Emit a machine-readable snapshot with warnings.

Requires a running container. In tmux press Ctrl+Space, then A to navigate.
HELP
                return 0 ;;
            --filter|--period|--timezone|--group-by) value=1 ;;
            --agents|--history|--resources|--usage|--period=*|--timezone=*|--group-by=*|--json|--filter=*) ;;
            *) orcan_usage_error "usage: orcan attention [--history | --agents | --resources | --usage] [--filter TEXT] [--json]" ;;
        esac
    done
    if (( value )); then orcan_usage_error "Missing value for attention option"; fi
    orcan_require_docker
    orcan_load_config
    container="$(orcan_running_container_name)"
    docker exec "${container}" orcan-attention "$@" </dev/null
}
