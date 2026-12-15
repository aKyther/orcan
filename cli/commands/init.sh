#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_init() {
    local project_dir=""
    local workspace="${WORKSPACE:-}"
    local cli_mode="" scratch=""

    while [[ $# -gt 0 ]]; do
        case "$1" in
            -h | --help)
                printf 'usage: orcan init [PATH | --scratch] [--cli]\n'
                printf '  No PATH: TUI to create/edit workspaces (default) — pick a folder,\n'
                printf '           multi-select repos, or manage what is already configured.\n'
                printf '           --cli: old sequential prompt wizard instead of the TUI.\n'
                printf '  --scratch: prepare a first setup with no workspaces or projects.\n'
                printf '  PATH:    non-interactive — connect one project from PATH (or confirm it is\n'
                printf '           already connected); useful for scripts/CI.\n'
                printf '  Saves configuration only. Run orcan sync separately to apply it.\n'
                printf '  Ownership flags belong to sync: --no-chown PATTERN / --chown-exclude /path.\n'
                printf '  Tool settings (tmux, ttyd): orcan settings (separate from this).\n'
                return 0
                ;;
            --no-chown | --chown-exclude)
                orcan_usage_error "orcan init: $1 belongs to orcan sync; run init first, then orcan sync $1 VALUE"
                return 2
                ;;
            --scratch)
                scratch=1
                shift
                ;;
            --cli)
                cli_mode=1
                shift
                ;;
            --*) orcan_usage_error "orcan init: unknown argument: $1"; return 2 ;;
            *)
                if [[ -n "${project_dir}" ]]; then
                    orcan_usage_error "unexpected argument: $1"
                fi
                project_dir="$1"
                shift
                ;;
        esac
    done

    if [[ -n "${scratch}" && -n "${project_dir}${cli_mode}" ]]; then
        orcan_usage_error "orcan init --scratch cannot be combined with PATH or --cli"
    fi

    orcan_require_python
    mkdir -p "${ORCAN_HOME}"

    if [[ -n "${scratch}" ]]; then
        orcan_host_python "${ORCAN_SCRIPTS}/config-scaffold.py" \
            --config "${ORCAN_CONFIG_FILE}" --scratch || return
    elif [[ -z "${project_dir}" ]]; then
        local editor=context_tui.py editor_status=0
        if [[ -n "${cli_mode}" ]]; then
            editor=config-wizard.py
        fi
        ORCAN_HOME="${ORCAN_HOME}" ORCAN_ROOT="${ORCAN_ROOT}" ORCAN_DATA="${ORCAN_DATA:-}" \
            orcan_host_python "${ORCAN_SCRIPTS}/${editor}" || editor_status=$?
        if [[ "${editor_status}" -eq 130 ]]; then
            orcan_info "cancelled — runtime was not applied"
            return 0
        elif [[ "${editor_status}" -ne 0 ]]; then
            orcan_warn "workspace editor failed; configuration was not confirmed saved"
            return "${editor_status}"
        fi
    else
        if [[ "${project_dir}" != /* ]]; then
            orcan_usage_error "path must be absolute: ${project_dir}"
        fi
        if [[ ! -d "${project_dir}" ]]; then
            orcan_die "not a directory: ${project_dir}"
        fi
        orcan_info "scaffolding workspace for ${project_dir}"
        local args=(--project-dir "${project_dir}" --config "${ORCAN_CONFIG_FILE}")
        if [[ -n "${workspace}" ]]; then
            args+=(--workspace "${workspace}")
        fi
        ORCAN_HOME="${ORCAN_HOME}" orcan_host_python \
            "${ORCAN_SCRIPTS}/config-scaffold.py" "${args[@]}" || return
    fi

    ORCAN_HOME="${ORCAN_HOME}" orcan_host_python "${ORCAN_SCRIPTS}/config-show.py" || true
    orcan_ok "init done — configuration saved; runtime not applied"
    orcan_info "next: orcan sync (use --no-chown / --chown-exclude as needed; saved exclusions still apply)"
    orcan_info "  then orcan up and orcan enter; use orcan build first if the image is missing"
}
