#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_setup() {
    case "${1:-}" in
        --help|-h)
            printf 'usage: orcan [--instance NAME] setup\n'
            printf '  Show effective paths, setup status and the next step without applying changes.\n'
            return 0 ;;
    esac
    if (( $# )); then
        orcan_usage_error 'usage: orcan [--instance NAME] setup'
        return 2
    fi

    orcan_require_python
    [[ "${ORCAN_HOME}" == /* ]] || ORCAN_HOME="${PWD}/${ORCAN_HOME}"
    local config="${CONFIG:-${ORCAN_CONFIG_FILE}}" instance="${ORCAN_NAMED_INSTANCE:-${ORCAN_INSTANCE:-default}}"
    if [[ "${config}" != /* ]]; then
        config="${PWD}/${config}"
    fi
    # Keep launch inputs before the report exports the resolved runtime paths.
    local prefix='' key value
    local -a launch_paths=(
        XDG_CONFIG_HOME ORCAN_DATA ORCAN_CACHE_DIR ORCAN_PROJECTS_ROOT
        ORCAN_WORKSPACES_DIR ORCAN_RUNTIME_DIR ORCAN_DOTFILES_DIR ORCAN_PLUGINS_DIR
    )
    if [[ -n "${ORCAN_NAMED_INSTANCE:-}" ]]; then
        launch_paths+=(ORCAN_INSTANCES_ROOT)
    elif [[ "${ORCAN_HOME}" != "${XDG_CONFIG_HOME:-${HOME}/.config}/orcan" ]]; then
        launch_paths+=(ORCAN_HOME)
    fi
    for key in "${launch_paths[@]}"; do
        value="${!key:-}"
        [[ -n "${value}" ]] || continue
        [[ "${value}" == /* ]] || value="${PWD}/${value}"
        printf -v prefix '%s%s=%q ' "${prefix}" "${key}" "${value}"
    done
    local exports
    exports="$(
        orcan_host_python "${ORCAN_SCRIPTS}/runtime-settings.py" --setup-report --home "${ORCAN_HOME}" --config "${config}"
    )" || return
    eval "${exports}"
    local command="${prefix}orcan"
    if [[ -n "${ORCAN_NAMED_INSTANCE:-}" ]]; then
        command+=" --instance ${ORCAN_NAMED_INSTANCE}"
    fi
    local default_config="${ORCAN_HOME}/orcan.config.json"
    local workspace_label='Manage workspaces' workspace_editor="${command} init"
    local configured_command="${command}"
    if [[ "${default_config}" != /* ]]; then
        default_config="${PWD}/${default_config}"
    fi
    if [[ "${config}" != "${default_config}" ]]; then
        printf -v configured_command 'CONFIG=%q %s' "${config}" "${command}"
        workspace_label='Workspaces menu'
        workspace_editor="${configured_command} settings"
    fi

    local docker_state="not installed" compose_state="not checked"
    local image_state="not checked" container_state="not checked"
    local image_agents="not checked" missing_agents=""
    local container worktrees labels
    container="$(ORCAN_INSTANCE="${ORCAN_NAMED_INSTANCE:-${ORCAN_INSTANCE:-1}}" orcan_container_name)"
    worktrees="$(
        PYTHONPATH="${ORCAN_SCRIPTS}" orcan_host_python -c 'from git_worktrees import managed_root; print(managed_root())'
    )" || return
    if orcan_have docker; then
        docker_state="unavailable"
        if docker info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
            docker_state="available"
            compose_state="unavailable"
            if docker compose version >/dev/null 2>&1; then
                compose_state="available"
            fi
            image_state="missing"
            if labels="$(docker image inspect --format '{{json .Config.Labels}}' "${IMAGE_LOCAL}" 2>/dev/null)"; then
                image_state="present"
                exports="$(
                    orcan_host_python "${ORCAN_SCRIPTS}/runtime-settings.py" --setup-image-agents \
                        --home "${ORCAN_HOME}" --config "${config}" <<<"${labels}"
                )" || return
                eval "${exports}"
            fi
            case "$(docker inspect --type container --format '{{.State.Status}}' "${container}" 2>/dev/null)" in
                running) container_state="running" ;;
                paused) container_state="paused" ;;
                restarting) container_state="restarting" ;;
                *) container_state="stopped" ;;
            esac
        fi
    fi

    local state next
    if [[ ! -f "${config}" ]]; then
        state="Configuration file missing"
        next="${command} init"
        if [[ "${config}" != "${default_config}" ]]; then
            next="Restore the selected file, or clear the config override and run ${command} init"
        fi
    elif [[ ! -f "${ORCAN_CONFIG_HOST}" || ! -f "${ORCAN_COMPOSE_PROJECTS}" ]]; then
        state="Configuration saved; runtime files missing"
        next="${configured_command} sync"
    elif [[ "${ORCAN_SETUP_RUNTIME_VALID}" != 1 ]]; then
        state="Runtime configuration unreadable or invalid"
        next="${configured_command} sync"
    elif [[ "${config}" -nt "${ORCAN_CONFIG_HOST}" || "${config}" -nt "${ORCAN_COMPOSE_PROJECTS}" ]]; then
        state="Configuration changed since the last sync"
        next="${configured_command} sync"
    elif [[ "${docker_state}" != available ]]; then
        state="Runtime prepared; Docker unavailable"
        next="${configured_command} doctor"
    elif [[ "${compose_state}" != available ]]; then
        state="Runtime prepared; Docker Compose unavailable"
        next="${configured_command} doctor"
    elif [[ "${container_state}" == running ]]; then
        state="Configured and running"
        next="${configured_command} enter"
    elif [[ "${container_state}" == paused ]]; then
        state="Configured; container paused"
        printf -v next 'docker unpause %q' "${container}"
    elif [[ "${container_state}" == restarting ]]; then
        state="Configured; container restarting"
        next="Check progress with ${configured_command} status"
    elif [[ "${image_state}" == missing ]]; then
        state="Runtime prepared; image missing"
        next="${configured_command} build"
        if [[ -n "${ORCAN_SETUP_DEFAULT_AGENT}" ]]; then
            next+=" --agent ${ORCAN_SETUP_DEFAULT_AGENT}"
        fi
    elif [[ -n "${missing_agents}" ]]; then
        state="Runtime prepared; image missing configured agents"
        next="${configured_command} build"
    else
        state="Configured; container stopped"
        next="${configured_command} up"
    fi

    printf 'Orcan setup\n\n'
    printf '  %-17s %s\n' \
        'Instance' "${instance}" \
        'Configuration' "${config}" \
        'Config directory' "${ORCAN_HOME}" \
        'Data' "${ORCAN_DATA}" \
        'Workspaces' "${ORCAN_WORKSPACES_DIR}" \
        'Managed projects' "${ORCAN_PROJECTS_ROOT}" \
        'Managed worktrees' "${worktrees}" \
        'Cache' "${ORCAN_CACHE_DIR}" \
        'Runtime files' "${ORCAN_RUNTIME_DIR}"
    printf '\n'
    printf '  %-17s %s\n' \
        'Docker' "${docker_state}" \
        'Docker Compose' "${compose_state}" \
        'Image' "${IMAGE_LOCAL} (${image_state})" \
        'Image agents' "${image_agents}" \
        'Container' "${container} (${container_state})" \
        'Setup status' "${state}" \
        'Next step' "${next}"
    if [[ -f "${config}" ]]; then
        printf '  %-17s %s\n' 'Change settings' "${configured_command} settings" "${workspace_label}" "${workspace_editor}"
    fi
}
