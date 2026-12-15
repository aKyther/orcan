#!/usr/bin/env bash
# shellcheck shell=bash
# Attach a native terminal to one configured workspace tmux session.

# Reuse Docker exec and workspace-history helpers from the local entry command.
# shellcheck source=enter.sh
source "${ORCAN_CLI_DIR}/commands/enter.sh"

orcan_cmd_attach() {
    local workspace="" container rows name root session _repos

    case "${1:-}" in
        -h|--help)
            cat <<'EOF'
usage: orcan attach WORKSPACE

Create or resume the tmux session for one configured workspace and attach this
terminal to it. WORKSPACE is the configured workspace name, not the tmux name.

Examples:
  orcan attach orcan-dev
  ssh -tt my-enclave 'orcan attach orcan-dev'
EOF
            return 0
            ;;
    esac

    [[ $# -eq 1 ]] || orcan_usage_error "usage: orcan attach WORKSPACE"
    workspace="$1"
    [[ -n "${workspace}" ]] || orcan_usage_error "workspace name must not be empty"

    orcan_require_docker
    orcan_load_config
    container="$(orcan_running_container_name)"
    rows="$(docker exec "${container}" orcan-workspaces list </dev/null)" \
        || orcan_die "could not read workspaces from the running container"

    name=""
    root=""
    session=""
    while IFS=$'\t' read -r name root session _repos; do
        if [[ "${name}" == "${workspace}" ]]; then
            break
        fi
    done <<< "${rows}"

    if [[ "${name}" != "${workspace}" || -z "${root}" || -z "${session}" ]]; then
        orcan_die "workspace not found: ${workspace} (run: orcan context show)"
    fi

    orcan_record_workspace_use "${name}" || true
    orcan_info "attaching workspace: ${workspace}"
    # Keep the caller's terminal on stdin when starting tmux.
    orcan_exec_in_container "${container}" cursor-tmux-workspace-attach "${session}" "${root}" "${name}"
}
