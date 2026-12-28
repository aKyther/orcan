#!/usr/bin/env bash
# orcan CLI entry — dispatch to cli/commands/<name>.sh
set -Eeuo pipefail

ORCAN_CLI_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORCAN_ROOT="$(cd -- "${ORCAN_CLI_DIR}/.." && pwd)"
export ORCAN_ROOT

# Select a named runtime before bootstrap resolves any paths or Compose files.
if [[ "${1:-}" == "--instance" ]]; then
    instance="${2:-}"
    if [[ ! "$instance" =~ ^[a-z][a-z0-9-]{0,47}$ ]]; then
        printf 'invalid instance name: use 1-48 lowercase letters, digits or hyphens, starting with a letter\n' >&2
        exit 2
    fi
    base_home="${ORCAN_INSTANCES_ROOT:-${XDG_CONFIG_HOME:-${HOME}/.config}/orcan}"
    if [[ -L "${base_home}/instances" || -L "${base_home}/instances/${instance}" ]]; then
        printf 'refusing a symlinked instance configuration directory\n' >&2
        exit 2
    fi
    export ORCAN_HOME="${base_home}/instances/${instance}"
    if [[ -n "${ORCAN_INSTANCES_ROOT:-}" && -z "${ORCAN_DATA:-}" ]]; then
        export ORCAN_DATA="${base_home}"
    fi
    export ORCAN_INSTANCE="${instance}"
    export ORCAN_NAMED_INSTANCE="${instance}"
    export COMPOSE_PROJECT_NAME="orcan-${instance}"
    export ORCAN_CONFIG_FILE="${ORCAN_HOME}/orcan.config.json"
    shift 2
fi

# Reports and startup previews must not create configuration directories.
if [[ "${1:-}" == studio && "${2:-}" == project && ( "${3:-}" == sources || "${3:-}" == plan ) ]]; then
    export ORCAN_READ_ONLY=1 PYTHONDONTWRITEBYTECODE=1
elif [[ "${1:-}" == setup || ( "${1:-}" == studio && "${2:-}" == settings && ( "${3:-}" == terminal-layout-* || "${3:-}" == tool-mounts-* ) ) ]]; then
    export ORCAN_READ_ONLY=1 PYTHONDONTWRITEBYTECODE=1
elif [[ "${1:-}" == up || "${1:-}" == build ]]; then
    for _orcan_argument in "${@:2}"; do
        if [[ "${_orcan_argument}" == --plan || ( "${1:-}" == build && "${_orcan_argument}" == --check-space ) ]]; then export ORCAN_READ_ONLY=1 PYTHONDONTWRITEBYTECODE=1; fi
    done
    unset _orcan_argument
fi

# shellcheck source=lib/common.sh
source "${ORCAN_CLI_DIR}/lib/common.sh"

main() {
    local cmd="${1:-help}"
    shift || true

    case "${cmd}" in
        -h | --help | help)
            # shellcheck source=commands/help.sh
            source "${ORCAN_CLI_DIR}/commands/help.sh"
            orcan_cmd_help "$@"
            ;;
        -V | --version | version)
            # shellcheck source=commands/version.sh
            source "${ORCAN_CLI_DIR}/commands/version.sh"
            orcan_cmd_version "$@"
            ;;
        setup | init | sync | sandbox | migrate | context | compact | memory | actions | executor | storage | plugins | settings | studio | gh | bundle | up | down | build | pull | publish | url | logs | seed | update | upgrade | downgrade | doctor | status | uninstall | enter | attention | attach | go-in)
            local script=""
            case "${cmd}" in
                go-in) script="${ORCAN_CLI_DIR}/commands/enter.sh" ;;
                *) script="${ORCAN_CLI_DIR}/commands/${cmd}.sh" ;;
            esac
            if [[ ! -f "${script}" ]]; then
                orcan_usage_error "command not implemented: ${cmd}"
            fi
            # shellcheck disable=SC1090
            source "${script}"
            if [[ "${cmd}" == "go-in" ]]; then
                orcan_cmd_enter "$@"
            else
                "orcan_cmd_${cmd}" "$@"
            fi
            ;;
        *)
            orcan_usage_error "unknown command: ${cmd} (try: orcan help)"
            ;;
    esac
}

main "$@"
