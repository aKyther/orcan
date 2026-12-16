#!/usr/bin/env bash
# shellcheck shell=bash
orcan_cmd_plugins() {
    case "${1:-list}" in
        help)
            ORCAN_PLUGIN_CATALOG="${ORCAN_ROOT}/plugins" python3 "${ORCAN_ROOT}/docker/rootfs/usr/local/bin/orcan-plugins" "$@"
            ;;
        run)
            shift
            orcan_host_python "${ORCAN_SCRIPTS}/plugin-run.py" \
                "${CONFIG:-${ORCAN_CONFIG_FILE}}" "${ORCAN_HOME}" "$@"
            ;;
        --help|-h|list|validate|schema)
            ORCAN_PLUGIN_CATALOG="${ORCAN_ROOT}/plugins" python3 "${ORCAN_ROOT}/docker/rootfs/usr/local/bin/orcan-plugins" "$@"
            ;;
        doctor|diagnostics)
            local container
            container="$(orcan_require_running_container)" || return
            docker exec -i "${container}" orcan-plugins "$@"
            ;;
        *) orcan_usage_error 'usage: orcan plugins list|validate|doctor|diagnostics|help [--plugin NAME], or: orcan plugins schema, or: orcan plugins run NAME [ARG ...]' ;;
    esac
}
