#!/usr/bin/env bash
# shellcheck shell=bash

orcan_plugin_desktop_supervisor() {
    [[ "${ORCAN_DESKTOP_ENABLED:-0}" == 1 ]] || return 0
    local package
    package="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    install_program "${package}/supervisor.d/desktop.conf"
}
