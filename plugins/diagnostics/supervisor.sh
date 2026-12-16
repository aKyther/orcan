#!/usr/bin/env bash
# shellcheck shell=bash

orcan_plugin_diagnostics_supervisor() {
    [[ "${ORCAN_DIAGNOSTICS_ENABLED:-0}" == 1 ]] || return 0
    local package
    package="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    install_program "${package}/diagnostics.conf"
    if [[ "${ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE:-0}" == 1 ]]; then
        install_program "${package}/collector.conf"
    fi
}
