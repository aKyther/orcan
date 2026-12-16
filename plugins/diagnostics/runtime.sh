#!/usr/bin/env bash
# shellcheck shell=bash

orcan_plugin_diagnostics_prepare() {
    local supported
    supported="$(docker image inspect --format '{{ index .Config.Labels "org.orcan.diagnostics" }}' "${IMAGE_LOCAL:-orcan:latest}")" || return
    if [[ "${supported}" != "1" ]]; then
        orcan_warn 'Diagnostics require an image built with dashboard support.'
        return 1
    fi
    export ORCAN_DIAGNOSTICS_HOST_STATE="${ORCAN_DATA}/instances/${ORCAN_NAMED_INSTANCE:-default}/diagnostics"
    orcan_host_python "${ORCAN_ROOT}/plugins/diagnostics/prepare.py" "${ORCAN_DIAGNOSTICS_HOST_STATE}"
}

orcan_plugin_diagnostics_verify() {
    local attempt
    for attempt in {1..15}; do
        if orcan_run_selected exec -T orcan orcan-plugins doctor --plugin diagnostics >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    orcan_warn 'Diagnostics unavailable; inspect: orcan plugins doctor --plugin diagnostics'
    return 1
}

orcan_plugin_diagnostics_report() {
    printf 'Diagnostics dashboard: http://127.0.0.1:%s/\n' "${ORCAN_DIAGNOSTICS_PORT}"
}
