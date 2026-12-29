#!/usr/bin/env bash
# shellcheck shell=bash

orcan_plugin_desktop_prepare() {
    local supported current publications container
    supported="$(docker image inspect --format '{{ index .Config.Labels "org.orcan.desktop" }}' "${IMAGE_LOCAL:-orcan:latest}")" || return
    if [[ "${supported}" != 1 ]]; then
        orcan_warn 'Virtual Desktop requires a compatible local image. Run orcan build first.'
        return 1
    fi
    export ORCAN_DESKTOP_NAMESPACE="unnamed"
    if [[ -n "${ORCAN_NAMED_INSTANCE:-}" ]]; then
        export ORCAN_DESKTOP_NAMESPACE="named-${ORCAN_NAMED_INSTANCE}"
    fi
    # A repeat up can reuse the selected container's existing publication.
    container="$(orcan_container_name)" || return
    # Docker can reserve ports through NAT without a listening userland proxy.
    publications="$(docker ps --format '{{.Names}} {{.Ports}}')" || return
    if awk -v owner="${container}" -v port="${ORCAN_DESKTOP_PORT}" '
        $1 != owner && $0 ~ ("(127[.]0[.]0[.]1|0[.]0[.]0[.]0):" port "->[0-9]+/tcp") { used=1 }
        END { exit !used }
    ' <<<"${publications}"; then
        orcan_warn 'Virtual Desktop port published by another container. Choose a free port in Settings.'
        return 1
    fi
    current="$(docker port "${container}" 2>/dev/null || true)"
    if ! grep -Eq -- " -> (127\.0\.0\.1|0\.0\.0\.0):${ORCAN_DESKTOP_PORT}$" <<<"${current}"; then
        orcan_host_python -c '
import socket, sys
with socket.socket() as sock:
    try:
        sock.bind(("127.0.0.1", int(sys.argv[1])))
    except OSError:
        sys.exit("Virtual Desktop loopback port unavailable. Choose a free port in Settings.")
' "${ORCAN_DESKTOP_PORT}" || return
    fi
}

orcan_plugin_desktop_verify() {
    local _attempt
    for _attempt in {1..25}; do
        if orcan_run_selected exec -T orcan /usr/bin/python3 -IB /opt/orcan/plugins/desktop/service.py check >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    orcan_warn 'Virtual Desktop unavailable. Run orcan plugins doctor --plugin desktop.'
    return 1
}

orcan_plugin_desktop_report() {
    printf 'Virtual Desktop: http://127.0.0.1:%s/ (user orcan). Private terminal: orcan %surl --desktop --password\n' \
        "${ORCAN_DESKTOP_PORT}" "${ORCAN_NAMED_INSTANCE:+--instance ${ORCAN_NAMED_INSTANCE} }"
}
