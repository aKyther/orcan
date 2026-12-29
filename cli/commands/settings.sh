#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_settings() {
    local script=settings_tui.py config="${CONFIG:-${ORCAN_CONFIG_FILE}}"
    if [[ -n "${config}" && "${config}" != /* ]]; then
        config="${PWD}/${config}"
    fi
    case "${1:-}" in
        --help|-h)
            printf 'usage: orcan settings [--cli]\n'
            printf '       orcan settings review {start,next,answer,close,memory,message,request,reply,status,retry,request-group,group-status} --help\n'
            printf '  TUI: workspaces, startup plugins, installed agent CLIs, container and tmux settings.\n'
            printf '  Desktop changes offer Save and sync. Other edits save JSON only. No build/start on save.\n'
            printf '  --cli: use the sequential settings wizard instead.\n'
            return 0 ;;
        review)
            shift
            orcan_require_python
            orcan_host_python "${ORCAN_SCRIPTS}/review-run.py" --config "${config}" "$@"
            return ;;
        --cli) script=settings-wizard.py; shift ;;
    esac
    [[ $# -eq 0 ]] || { orcan_usage_error 'usage: orcan settings [--cli]'; return 2; }
    orcan_require_python
    [[ -f "${config}" ]] || { orcan_die "no config found at ${config} — run 'orcan init' first"; return 1; }
    ORCAN_HOME="${ORCAN_HOME}" orcan_host_python "${ORCAN_SCRIPTS}/${script}" --config "${config}"
}
