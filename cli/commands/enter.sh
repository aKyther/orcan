#!/usr/bin/env bash
# shellcheck shell=bash
# Enter the running container from a local host terminal (alongside ttyd).

orcan_enter_exec() {
    local cname
    cname="$(orcan_require_running_container)"
    orcan_exec_in_container "${cname}" "$@"
}

orcan_exec_in_container() {
    local cname="$1" flags=()
    shift
    if [[ -t 0 && -t 1 ]]; then
        flags=(-it)
    else
        flags=(-i)
    fi
    docker exec "${flags[@]}" "${cname}" "$@"
}

# Best-effort recent/history row for `orcan context recent` — never blocks
# or fails the actual enter. See scripts/repository/history.py. Workspace
# granularity only (no --project-path).
orcan_record_workspace_use() {
    local workspace="$1" data
    orcan_require_python 2>/dev/null || return 0
    orcan_load_config || return 0
    data="${ORCAN_DATA:-${HOME}/.config/orcan}"
    orcan_host_python "${ORCAN_SCRIPTS}/history.py" --data "${data}" \
        record --workspace "${workspace}" >/dev/null 2>&1
}

orcan_enter_scratch() {
    # Expand the managed path and tmux settings inside the container.
    # shellcheck disable=SC2016
    orcan_enter_exec sh -ec '
        root="${ORCAN_PROJECTS_ROOT:?Orcan managed project root is missing}/.orcan-scratch"
        mkdir -p -- "$root"
        exec tmux -f "${TMUX_CONF:-$HOME/.tmux.conf}" new-session -A \
            -s "orcan scratch" -n shell -c "$root"
    '
}

orcan_enter_workspace() {
    local choose="$1" rows row name root session selected='' last=''
    local workspaces=() workspace_rows=()
    rows="$(orcan_enter_exec orcan-workspaces bootstrap)" \
        || orcan_die "could not read workspaces from the running container"
    while IFS= read -r row; do
        [[ -n "${row}" ]] || continue
        workspaces+=("${row%%$'\t'*}")
        workspace_rows+=("${row}")
    done <<< "${rows}"

    if [[ "${choose}" == 0 && "${#workspaces[@]}" -gt 1 ]]; then
        last="$(orcan_enter_exec tmux show-options -gqv @orcan-last-workspace 2>/dev/null)" || last=
    fi
    if [[ -n "${last}" ]]; then
        for row in "${workspace_rows[@]}"; do
            if [[ "${row%%$'\t'*}" == "${last}" ]]; then
                selected="${last}"
                break
            fi
        done
    fi

    if [[ -z "${selected}" ]]; then
        case "${#workspaces[@]}" in
            0) orcan_enter_scratch; return $? ;;
            1) row="${workspace_rows[0]}" ;;
            *)
                if [[ ! -t 0 ]]; then
                    printf '  %s\n' "${workspaces[@]}" >&2
                    orcan_die "pick a workspace: orcan attach WORKSPACE"
                fi
                local PS3="Workspace number: "
                select selected in "${workspaces[@]}"; do
                    [[ -n "${selected}" ]] || continue
                    for row in "${workspace_rows[@]}"; do
                        [[ "${row%%$'\t'*}" == "${selected}" ]] && break
                    done
                    break
                done
                [[ -n "${selected:-}" ]] || return 1
                ;;
        esac
    fi

    IFS=$'\t' read -r name root session <<< "${row}"
    orcan_record_workspace_use "${name}" || true
    orcan_enter_exec cursor-tmux-workspace-attach "${session}" "${root}" "${name}"
}

orcan_cmd_enter() {
    local mode="workspace"
    local session="" choose=0

    while [[ $# -gt 0 ]]; do
        case "$1" in
            -s | --shell)
                mode="shell"
                shift
                ;;
            -l | --launcher)
                mode="launcher"
                shift
                ;;
            --choose)
                mode="workspace"
                choose=1
                shift
                ;;
            --scratch)
                mode="scratch"
                shift
                ;;
            -t | --tmux)
                mode="tmux"
                session="${2:-}"
                if [[ -n "${session}" && "${session}" != -* ]]; then
                    shift 2
                else
                    shift
                    session=""
                fi
                ;;
            -h | --help)
                cat <<'EOF'
usage: orcan enter [--choose|--launcher|--scratch|--shell|--tmux [SESSION]]

  Enter the running Orcan container from a local terminal (same stack as ttyd).

  (default)                create or resume the last workspace tmux session
  --choose                 choose a workspace by number when there are several
  --launcher / -l          open Cockpit (agent-launcher)
  --scratch                create or resume tmux in a project-free folder
  --shell / -s             interactive zsh (not in tmux)
  --tmux / -t [SESSION]    attach tmux; omit SESSION to list / auto-attach if one

Also accepted: orcan go-in … (alias)

Examples:
  orcan enter
  orcan enter --shell
  orcan enter --tmux my-workspace
EOF
                return 0
                ;;
            *)
                orcan_usage_error "unknown argument: $1 (try: orcan enter --help)"
                ;;
        esac
    done

    orcan_require_docker

    case "${mode}" in
        workspace)
            orcan_enter_workspace "${choose}"
            ;;
        scratch)
            orcan_enter_scratch
            ;;
        shell)
            orcan_enter_exec zsh -l
            ;;
        launcher)
            orcan_enter_exec agent-launcher
            ;;
        tmux)
            if [[ -z "${session}" ]]; then
                local list count
                list="$(orcan_enter_exec tmux ls 2>/dev/null || true)"
                if [[ -z "${list}" ]]; then
                    orcan_die "no tmux sessions — run: orcan enter   # creates a workspace session"
                fi
                count="$(printf '%s\n' "${list}" | grep -c . || true)"
                if [[ "${count}" -eq 1 ]]; then
                    session="${list%%:*}"
                    orcan_info "attaching to sole session: ${session}"
                else
                    printf '%s\n' "${list}"
                    orcan_die "pick a session: orcan enter --tmux NAME"
                fi
            fi
            orcan_enter_exec tmux attach -t "${session}"
            ;;
    esac
}

# Alias used by orcan.sh dispatch
orcan_cmd_go_in() {
    orcan_cmd_enter "$@"
}
