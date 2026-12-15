#!/usr/bin/env bash
# shellcheck shell=bash

orcan_sync_cache_parent() {
    local requested="${XDG_RUNTIME_DIR:-/tmp}" canonical directory unsafe
    [[ "${requested}" == /* ]] || return 1
    if [[ -n "${XDG_RUNTIME_DIR:-}" ]]; then
        [[ -d "${requested}" && ! -L "${requested}" && -O "${requested}" ]] || return 1
        [[ -n "$(find -P "${requested}" -prune -perm 0700 -print 2>/dev/null)" ]] || return 1
    fi
    canonical="$(cd -P -- "${requested}" && pwd -P)" || return 1
    local -a ancestors=("${canonical}")
    directory="${canonical}"
    while [[ "${directory}" != / ]]; do
        directory="${directory%/*}"
        directory="${directory:-/}"
        ancestors+=("${directory}")
    done
    # A writable parent needs sticky-bit protection (as in /tmp) to keep
    # another user from replacing a path we will later import bytecode from.
    unsafe="$(find -P "${ancestors[@]}" -prune \
        \( \( ! -uid 0 ! -uid "${EUID}" \) -o \( \( -perm -020 -o -perm -002 \) ! -perm -1000 \) \) \
        -print 2>/dev/null)" || return 1
    [[ -z "${unsafe}" ]] || return 1
    printf '%s\n' "${canonical}"
}

orcan_sync_python_cache() {
    if [[ "${ORCAN_READ_ONLY:-0}" == 1 ]]; then
        export PYTHONDONTWRITEBYTECODE=1
        return
    fi
    local no_bytecode="${PYTHONDONTWRITEBYTECODE:-}"
    local zero=$'^[ \t\n\r\v\f]*[+-]?0+$'
    # CPython treats an explicitly empty value or numeric zero as enabled.
    if [[ ( -n "${no_bytecode}" && ! "${no_bytecode}" =~ ${zero} ) ||
        ( -n "${PYTHONPYCACHEPREFIX:-}" && "${PYTHONPYCACHEPREFIX}" != /var/lib/orcan/pycache ) ]]; then
        return
    fi

    local parent cache checkout workdir
    if ! parent="$(orcan_sync_cache_parent)"; then
        export PYTHONDONTWRITEBYTECODE=1
        return
    fi
    checkout="$(cd -P -- "${ORCAN_ROOT}" && pwd -P)" || checkout="${ORCAN_ROOT}"
    workdir="$(pwd -P)"
    cache="${parent%/}/orcan-python-${EUID}"
    if [[ "${cache}" == "${checkout}" || "${cache}" == "${checkout%/}/"* ||
        "${cache}" == "${workdir}" || ( "${workdir}" != / && "${cache}" == "${workdir%/}/"* ) ]]; then
        export PYTHONDONTWRITEBYTECODE=1
        return
    fi
    if [[ ! -e "${cache}" && ! -L "${cache}" ]]; then
        mkdir -m 700 -- "${cache}" 2>/dev/null || true
    fi
    if [[ -d "${cache}" && ! -L "${cache}" && -O "${cache}" && -w "${cache}" ]] &&
        [[ -n "$(find -P "${cache}" -prune -perm 0700 -print 2>/dev/null)" ]]; then
        export PYTHONPYCACHEPREFIX="${cache}"
    else
        export PYTHONDONTWRITEBYTECODE=1
    fi
}

orcan_cmd_sync() {
    local prune_orphans=0 timings=0 sync_stage_started=''
    local -a timing_args=()
    local arg
    local -a ownership_args=()

    while [[ $# -gt 0 ]]; do
        arg="$1"
        shift
        case "${arg}" in
            --prune-orphans) prune_orphans=1 ;;
            --timings) timings=1 ;;
            --no-chown)
                [[ $# -gt 0 && -n "$1" && "$1" != --* && "$1" != */* ]] || {
                    orcan_usage_error "orcan sync: --no-chown requires a directory name or glob without slashes"
                    return 2
                }
                ownership_args+=(--no-chown "$1")
                shift
                ;;
            --chown-exclude)
                [[ $# -gt 0 && "$1" == /* ]] || {
                    orcan_usage_error "orcan sync: --chown-exclude requires an absolute directory path"
                    return 2
                }
                ownership_args+=(--chown-exclude "$1")
                shift
                ;;
            *) orcan_usage_error "orcan sync: unknown argument: ${arg}" ;;
        esac
    done

    orcan_require_python
    local inherited_python_cache="${PYTHONPYCACHEPREFIX:-}"
    orcan_sync_python_cache
    if [[ -n "${PYTHONPYCACHEPREFIX:-}" && "${PYTHONPYCACHEPREFIX}" != "${inherited_python_cache}" ]]; then
        ownership_args+=(--chown-exclude "${PYTHONPYCACHEPREFIX}")
    fi
    mkdir -p "${ORCAN_HOME}"

    local cfg=""
    if cfg="$(orcan_config_path)"; then
        :
    else
        cfg=""
    fi

    if (( timings )); then
        # shellcheck source=/dev/null
        source "${ORCAN_SCRIPTS}/sync-timing.sh" || return
        timing_args=(--timings)
    fi

    orcan_info "syncing config → ${ORCAN_HOME}"
    CONFIG="${cfg}" \
        PROJECT_DIR="${PROJECT_DIR:-${ORCAN_HOME}}" \
        ORCAN_HOME="${ORCAN_HOME}" \
        ORCAN_ROOT="${ORCAN_ROOT}" \
        "${ORCAN_SCRIPTS}/sync-runtime.sh" "${ownership_args[@]}" "${timing_args[@]}" || return

    if (( timings )); then sync_stage_started="$(orcan_sync_clock_ms)"; fi
    _ORCAN_CONFIG_LOADED=0
    orcan_load_config || return
    orcan_sync_reconcile_host || return
    if (( timings )); then orcan_sync_timing "host workspace reconcile"; fi
    orcan_sync_reconcile_running_container "${prune_orphans}" || return
    if (( timings )); then orcan_sync_timing "container check and live reconcile"; fi

    orcan_ok "sync complete — runtime files and workspace metadata prepared"
    orcan_info "check startup changes with: orcan up --plan"
    orcan_info "run orcan up only if the container needs starting or recreation; wait for active jobs first"
    orcan_info "orcan build if the local image is missing or its contents changed; sync does not build, pull or restart"
}

# Host-side reconcile: $ORCAN_HOME/workspaces/<name>/ symlinks are written here
# (meta_path), bind-mounted as /home/developer/workspaces/<name>/ in the
# container. Runs even when the container is down.
orcan_sync_reconcile_host() {
    orcan_info "reconciling workspace meta on host"
    local host_out manifest
    orcan_load_config || return
    manifest="$(orcan_image_context_agents "${IMAGE_LOCAL:-orcan:latest}")"
    if [[ -z "${manifest}" ]]; then
        orcan_info "local image agent metadata unavailable — installed clients were not confirmed"
    fi
    host_out="$(ORCAN_CONTEXT_AGENTS_JSON="${manifest}" ORCAN_HOME="${ORCAN_HOME}" ORCAN_ROOT="${ORCAN_ROOT}" \
        orcan_host_python "${ORCAN_SCRIPTS}/reconcile-host.py" 2>&1)" || {
        local status=$?
        printf '%s\n' "${host_out}" | tail -n 20 >&2
        orcan_warn "runtime files prepared, but host workspace reconcile failed; fix the error and rerun orcan sync"
        return "${status}"
    }
    printf '%s\n' "${host_out}"
    orcan_sync_reconcile_report_warnings "${host_out}" 0
    orcan_ok "host workspace reconcile complete"
}

orcan_sync_reconcile_report_warnings() {
    local reconcile_out="$1"
    local in_container="${2:-0}"
    if grep -q 'skip missing repo mount' <<<"${reconcile_out}"; then
        if [[ "${in_container}" == "1" ]]; then
            orcan_warn "some project paths are not visible in the container — run: orcan down && orcan up"
        else
            orcan_warn "some project paths are not visible on this machine — check paths and mounts"
        fi
    fi
    if grep -q 'replaced real directory with backup' <<<"${reconcile_out}"; then
        orcan_info "relocated stale checkout dirs that blocked symlinks (see *.orcan-reconcile-bak)"
    fi
    if grep -q 'skip: could not relocate blocking directory' <<<"${reconcile_out}"; then
        orcan_warn "reconcile could not fix every blocking directory — check logs above"
    fi
}

# If a container is already running, push the freshly-synced desired state
# into it immediately (same reconcile mechanism container boot uses) instead
# of telling the user to `orcan down && orcan up`. A brand-new project path
# outside the managed root still needs a recreate to get its own bind mount
# (docker compose up -d would pick that up on its own next run) — this only
# covers the common case: everything already visible under an existing
# mount (managed root, workspaces parent, or single-file runtime-config.json)
# becomes live without touching the container at all.
orcan_sync_reconcile_running_container() {
    local prune_orphans="${1:-0}"
    local cname
    if ! (orcan_require_docker) 2>/dev/null; then
        orcan_info "live reconcile not checked — Docker/Compose unavailable; host metadata is prepared"
        return 0
    fi
    orcan_load_config || return
    cname="$(orcan_container_name)" || return
    local running
    if ! running="$(docker ps -q -f "name=^${cname}$" 2>/dev/null)"; then
        orcan_warn "host metadata prepared, but Docker state could not be checked; rerun sync when Docker is available"
        return 1
    fi
    if [[ -z "${running}" ]]; then
        orcan_info "container not running — host workspace meta reconciled; run orcan up for tmux/runtime"
        return 0
    fi
    orcan_info "container is running — reconciling live (no restart)"
    local -a reconcile_cmd=(orcan-runtime-reconcile)
    if [[ "${prune_orphans}" == "1" ]]; then
        reconcile_cmd+=(--prune-orphans)
    fi
    local reconcile_out
    reconcile_out="$(docker exec -i "${cname}" "${reconcile_cmd[@]}" 2>&1)" || {
        local status=$?
        printf '%s\n' "${reconcile_out}" | tail -n 20 >&2
        orcan_warn "runtime files and host metadata prepared, but live reconcile failed; fix the error and rerun orcan sync"
        return "${status}"
    }
    printf '%s\n' "${reconcile_out}"
    orcan_sync_reconcile_report_warnings "${reconcile_out}" 1
    orcan_ok "live reconcile complete"
}
