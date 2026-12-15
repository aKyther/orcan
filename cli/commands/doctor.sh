#!/usr/bin/env bash
# shellcheck shell=bash

orcan_cmd_doctor() {
    local fail=0
    local pass=0
    local blocker='' repair='' pending=''
    local launch_command command config="${CONFIG:-${ORCAN_CONFIG_FILE}}"
    [[ "${ORCAN_HOME}" == /* ]] || ORCAN_HOME="${PWD}/${ORCAN_HOME}"
    [[ "${config}" == /* ]] || config="${PWD}/${config}"
    launch_command="$(orcan_launch_command)"
    command="$(orcan_configured_command "${config}" "${launch_command}")"

    check() {
        local label="$1"
        local ok="$2"
        local detail="${3:-}"
        local kind="${4:-optional}" next="${5:-}"
        if [[ "${ok}" == "1" ]]; then
            printf '  %s%-4s%s %s' "${ORCAN_CLR_GREEN}" "ok" "${ORCAN_CLR_RESET}" "${label}"
            ((pass++)) || true
        else
            local badge=FAIL
            case "${kind}" in
                blocked) blocker="${blocker:-${next}}" ;;
                repair) repair="${repair:-${next}}" ;;
                pending) badge=TODO; pending="${pending:-${next}}" ;;
                optional) badge=WARN ;;
            esac
            printf '  %s%-4s%s %s' "${ORCAN_CLR_RED}" "${badge}" "${ORCAN_CLR_RESET}" "${label}"
            ((fail++)) || true
        fi
        if [[ -n "${detail}" ]]; then
            printf ' %s(%s)%s' "${ORCAN_CLR_DIM}" "${detail}" "${ORCAN_CLR_RESET}"
        fi
        printf '\n'
    }

    printf '%s%sorcan doctor%s\n\n' "${ORCAN_CLR_BOLD}" "" "${ORCAN_CLR_RESET}"
    local config_status=0 runtime_invalid=0 exports
    local init_next="${launch_command} init"
    if [[ "${config}" != "${ORCAN_HOME}/orcan.config.json" ]]; then
        init_next="Restore the selected configuration or run: env -u CONFIG -u ORCAN_CONFIG_FILE ${launch_command} init"
    fi
    if orcan_have python3; then
        if exports="$(
            orcan_host_python "${ORCAN_SCRIPTS}/runtime-settings.py" --setup-report \
                --home "${ORCAN_HOME}" --config "${config}" 2>/dev/null
        )"; then
            # Read the report in a subshell so launch selectors and runtime
            # exports from the normal loader stay intact.
            if ( eval "${exports}"; [[ "${ORCAN_SETUP_RUNTIME_VALID}" != 1 ]] ); then
                runtime_invalid=1
            fi
        fi
        orcan_load_config || config_status=$?
        if (( config_status != 0 && runtime_invalid )); then
            eval "${exports}"
        fi
    fi
    printf 'Paths\n'
    check "ORCAN_ROOT" "$([[ -d ${ORCAN_ROOT} && -f ${ORCAN_ROOT}/cli/orcan.sh ]] && echo 1 || echo 0)" "${ORCAN_ROOT}" blocked "Repair the Orcan installation, then run: ${command} doctor"
    check "ORCAN_HOME" "$([[ -d ${ORCAN_HOME} ]] && echo 1 || echo 0)" "${ORCAN_HOME}"
    check "ORCAN_DATA" "$([[ -d ${ORCAN_DATA:-} ]] && echo 1 || echo 0)" "${ORCAN_DATA:-}"
    check "config file" "$([[ -f ${config} ]] && echo 1 || echo 0)" "${config}" pending "${init_next}"
    if (( config_status != 0 && ! runtime_invalid )); then
        check "configuration load" 0 "${config}" blocked "Repair the configuration, then run: ${command} doctor"
    fi

    printf '\nDependencies\n'
    check "bash" "$(orcan_have bash && echo 1 || echo 0)" "${BASH_VERSION:-}" blocked "Install Bash, then run: ${command} doctor"
    check "git" "$(orcan_have git && echo 1 || echo 0)" "" blocked "Install Git, then run: ${command} doctor"
    check "python3" "$(orcan_have python3 && echo 1 || echo 0)" "" blocked "Install Python 3, then run: ${command} doctor"
    check "docker" "$(orcan_have docker && echo 1 || echo 0)" "" blocked "Install Docker, then run: ${command} doctor"
    if orcan_have docker && docker compose version >/dev/null 2>&1; then
        check "docker compose" "1" "$(docker compose version --short 2>/dev/null || true)"
    else
        check "docker compose" "0" "" blocked "Install Docker Compose v2, then run: ${command} doctor"
    fi

    printf '\nEnvironment\n'
    if (( runtime_invalid )); then
        check "runtime config" 0 "generated configuration unreadable or invalid" repair "${command} sync"
    elif [[ -f "${config}" ]] && (( config_status == 0 )); then
        local projects="${ORCAN_COMPOSE_PROJECTS:-${ORCAN_RUNTIME_DIR:-${ORCAN_HOME}/mounts}/compose-projects.generated.yml}"
        local runtime="${ORCAN_CONFIG_HOST:-${ORCAN_RUNTIME_DIR:-${ORCAN_HOME}/mounts}/runtime-config.json}"
        check "compose mounts" "$([[ -f ${projects} ]] && echo 1 || echo 0)" "${projects}" pending "${command} sync"
        local git_name="${GIT_AUTHOR_NAME:-}"
        local git_email="${GIT_AUTHOR_EMAIL:-}"
        if [[ -n "${git_name}" && -n "${git_email}" ]]; then
            check "git identity" "1" "${git_name} <${git_email}>"
        else
            check "git identity" "0" "set host git user.name/email, then: orcan sync"
        fi
        local git_overlay="${ORCAN_COMPOSE_GIT:-${ORCAN_RUNTIME_DIR:-${ORCAN_HOME}/mounts}/compose-git.generated.yml}"
        if [[ -f "${git_overlay}" ]]; then
            check "git overlay (up --ssh)" "1" "${git_overlay}"
        else
            check "git overlay (up --ssh)" "1" "created on demand by: orcan up --ssh"
        fi
        if [[ -d "${HOME}/.ssh" ]]; then
            check "host ~/.ssh" "1" "${HOME}/.ssh"
        else
            check "host ~/.ssh" "0" "needed for: orcan up --ssh"
        fi
        check "runtime config" "$([[ -f ${runtime} ]] && echo 1 || echo 0)" "${runtime}" pending "${command} sync"
        if [[ -f "${runtime}" ]]; then
            if [[ "${config}" -nt "${runtime}" || "${config}" -nt "${projects}" ]]; then
                check "config freshness" "0" "orcan.config.json newer than mounts/* — run: orcan sync (no rebuild needed)" repair "${command} sync"
            else
                check "config freshness" "1"
            fi
        fi
    else
        check "generated runtime" "0" "configuration required before sync" pending "${init_next}"
    fi

    # v2.0 renamed space/ → sandbox/. If JSON still points at space/, the next
    # `orcan up` bind-mounts a missing host path and Docker creates it root:root.
    local data="${ORCAN_DATA:-${ORCAN_HOME}}"
    local space_dir="${data%/}/space"
    local migration_next
    printf -v migration_next 'bash %q' "${ORCAN_ROOT}/scripts/migrations/rename-space-to-sandbox.sh"
    local space_stat="" space_uid="" space_owner=""
    local projects_root="${ORCAN_PROJECTS_ROOT:-}"
    if [[ -d "${space_dir}" ]]; then
        if space_stat="$(stat -c '%u %U:%G' "${space_dir}" 2>/dev/null)"; then
            :
        else
            space_stat="$(stat -f '%u %Su:%Sg' "${space_dir}" 2>/dev/null || printf 'unknown unknown')"
        fi
        space_uid="${space_stat%% *}"
        space_owner="${space_stat#* }"
        if [[ "${space_uid}" == "0" ]]; then
            check "legacy space/ dir" "0" \
                "${space_dir} is ${space_owner} — Docker recreated a missing bind after space→sandbox. orcan down; empty: sudo rmdir; else: bash ${ORCAN_ROOT}/scripts/migrations/rename-space-to-sandbox.sh" repair "${migration_next}"
        else
            check "legacy space/ dir" "0" \
                "${space_dir} leftover (owner ${space_owner}) — bash ${ORCAN_ROOT}/scripts/migrations/rename-space-to-sandbox.sh" repair "${migration_next}"
        fi
    elif [[ -n "${projects_root}" && "${projects_root}" == "${space_dir}" ]]; then
        check "legacy space/ path" "0" \
            "ORCAN_PROJECTS_ROOT still ${projects_root} — next orcan up recreates it as root:root. Set projects_root in orcan.config.json to ${ORCAN_DATA%/}/sandbox; bash ${ORCAN_ROOT}/scripts/migrations/rename-space-to-sandbox.sh" repair "${migration_next}"
    else
        check "legacy space/ dir" "1" "absent (v2 default is sandbox/)"
    fi

    printf '\nRuntime\n'
    local docker_ready=0 running=0 image_next=''
    if orcan_have docker && docker info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
        docker_ready=1
        check "docker daemon" 1
        local cname image_local
        cname="$(orcan_container_name)"
        if (( config_status != 0 )); then
            printf '  skip container inspection (configuration load failed)\n'
        elif orcan_container_is_running "${cname}"; then
            running=1
            check "container ${cname}" "1" "running"
            check "last up flags" "1" "$(orcan_up_state_summary)"
            if orcan_ttyd_is_active; then
                check "browser terminal (ttyd)" "1" "$(orcan_terminal_url | tr -d '\n')"
                local renderer="${TTYD_RENDERER:-webgl}"
                check "browser renderer" "1" \
                    "${renderer}; diagnostics: $(orcan_terminal_url | tr -d '\n')?orcanDiagnostics=1"
            else
                check "browser terminal (ttyd)" "1" "off — orcan up --web-terminal (local: orcan enter)"
            fi
            # Supervisord (post rebuild): status line + whether durable log dir exists.
            local sup_line=""
            sup_line="$(docker exec -u developer "${cname}" bash -lc '
                if command -v supervisorctl >/dev/null 2>&1 \
                    && [[ -f ~/.local/share/orcan/history/supervisor/supervisord.conf ]]; then
                    supervisorctl -c ~/.local/share/orcan/history/supervisor/supervisord.conf status 2>/dev/null \
                        | tr "\n" "; " | head -c 200
                elif command -v orcan-supervisord >/dev/null 2>&1; then
                    echo "image has orcan-supervisord but process not running — recreate after build"
                else
                    echo "image predates supervisord — orcan build && orcan down && orcan up"
                fi
            ' 2>/dev/null || true)"
            if [[ -n "${sup_line}" ]]; then
                if [[ "${sup_line}" == *"RUNNING"* ]]; then
                    check "supervisord" "1" "${sup_line}"
                elif [[ "${sup_line}" == *"predates"* ]] || [[ "${sup_line}" == *"not running"* ]]; then
                    check "supervisord" "1" "${sup_line}"
                else
                    check "supervisord" "1" "${sup_line}"
                fi
            fi
        else
            check "container ${cname}" "0" "not running" pending
        fi
        image_local="${IMAGE_LOCAL:-orcan:latest}"
        if docker image inspect "${image_local}" >/dev/null 2>&1; then
            check "image ${image_local}" "1"
            local agents_manifest
            agents_manifest="$(docker run --rm --entrypoint cat "${image_local}" /etc/orcan/agents.json 2>/dev/null || true)"
            if [[ -n "${agents_manifest}" ]]; then
                check "image agents" "1" "${agents_manifest}"
            else
                check "image agents" "0" "agent manifest unavailable" pending
                image_next="${command} setup"
            fi
        else
            check "image ${image_local}" "0" "local image missing — run setup for the build command" pending
            image_next="${command} setup"
        fi
    else
        check "docker daemon" "0" "Docker is stopped or inaccessible" blocked "Start Docker or restore daemon access, then run: ${command} doctor"
    fi

    printf '\nWorkspace mapping\n'
    local runtime_cfg="${ORCAN_CONFIG_HOST:-${ORCAN_RUNTIME_DIR:-${ORCAN_HOME}/mounts}/runtime-config.json}"
    if [[ -f "${runtime_cfg}" ]]; then
        local audit_container="" audit_level audit_label audit_detail
        if (( docker_ready && config_status == 0 )); then
            local audit_cname
            audit_cname="$(orcan_container_name 2>/dev/null || true)"
            if [[ -n "${audit_cname}" ]] && orcan_container_is_running "${audit_cname}"; then
                audit_container="${audit_cname}"
            fi
        fi
        while IFS=$'\t' read -r audit_level audit_label audit_detail; do
            [[ -z "${audit_level}" ]] && continue
            case "${audit_level}" in
                ok) check "${audit_label}" "1" "${audit_detail}" ;;
                warn) check "${audit_label}" "1" "WARN: ${audit_detail}" ;;
                fail) check "${audit_label}" "0" "${audit_detail}" repair "${command} sync" ;;
            esac
        done < <(
            ORCAN_HOME="${ORCAN_HOME}" \
                ORCAN_DATA="${ORCAN_DATA:-}" \
                ORCAN_PROJECTS_ROOT="${ORCAN_PROJECTS_ROOT:-}" \
                ORCAN_COMPOSE_PROJECTS="${ORCAN_COMPOSE_PROJECTS:-${ORCAN_RUNTIME_DIR:-${ORCAN_HOME}/mounts}/compose-projects.generated.yml}" \
                orcan_host_python "${ORCAN_SCRIPTS}/workspace-audit.py" \
                    --home "${ORCAN_HOME}" \
                    --container "${audit_container}" \
                    --format doctor 2>/dev/null
        )
    else
        check "workspace mapping" "1" "no runtime config — run: orcan sync"
    fi

    if [[ -S /var/run/docker.sock ]]; then
        check "docker.sock" "1" "/var/run/docker.sock"
    else
        check "docker.sock" "0" "needed for: orcan up --docker-socket"
    fi

    local local_bin="${HOME}/.local/bin"
    if [[ ":${PATH}:" == *":${local_bin}:"* ]]; then
        check "~/.local/bin on PATH" "1"
    else
        check "~/.local/bin on PATH" "0" "open a new shell or: export PATH=\"\$HOME/.local/bin:\$PATH\" (install.sh updates shell rc)"
    fi
    if orcan_have orcan; then
        check "orcan on PATH" "1" "$(command -v orcan)"
    else
        check "orcan on PATH" "0" "run install.sh or link bin/orcan"
    fi

    printf '\n'
    if [[ -n "${blocker}" ]]; then
        printf 'Readiness: Blocked\nNext step: %s\n' "${blocker}"
    elif [[ -n "${repair}" ]]; then
        printf 'Readiness: Repair needed\nNext step: %s\n' "${repair}"
    elif [[ -n "${pending}" ]]; then
        printf 'Readiness: Ready for setup\nNext step: %s\n' "${pending}"
    elif (( running )); then
        printf 'Readiness: Ready to enter\nNext step: %s enter\n' "${command}"
    else
        printf 'Readiness: Ready for setup\nNext step: %s\n' "${image_next:-${command} up}"
    fi
    orcan_maybe_hint_upgrade

    if (( config_status != 0 )); then
        return "${config_status}"
    fi

    if (( fail > 0 )); then
        orcan_error "${fail} check(s) failed, ${pass} passed"
        return 1
    fi
    orcan_ok "all ${pass} checks passed"
    return 0
}
