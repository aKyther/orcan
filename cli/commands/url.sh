#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_url() {
    if [[ "${1:-}" == --desktop ]]; then
        shift
        if (( $# > 1 )) || [[ $# == 1 && "$1" != --password ]]; then
            orcan_usage_error 'usage: orcan url --desktop [--password]'
            return 2
        fi
        local container mapping
        orcan_require_docker || return
        orcan_load_config || return
        container="$(orcan_running_container_name)" || return
        mapping="$(docker port "${container}" 6080/tcp)" || return
        if [[ ! "${mapping}" =~ ^127\.0\.0\.1:([0-9]+)$ ]]; then
            orcan_die 'No loopback desktop publication. Enable Virtual Desktop and run orcan up.'
            return 1
        fi
        local port="${BASH_REMATCH[1]}"
        docker exec "${container}" /usr/bin/python3 -IB /opt/orcan/plugins/desktop/service.py check || return
        if (( $# )); then
            [[ -t 1 ]] || { orcan_warn 'Use a private terminal for the desktop password.'; return 1; }
            docker exec "${container}" /usr/bin/python3 -IB /opt/orcan/plugins/desktop/service.py password
        else
            printf 'http://127.0.0.1:%s/\n' "${port}"
        fi
        return
    fi
    orcan_require_generated
    orcan_load_config
    orcan_require_ttyd_for_url
    orcan_terminal_url
}
