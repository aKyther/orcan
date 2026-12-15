# shellcheck shell=bash
# Used only by explicit sync --timings.
orcan_sync_clock_ms() {
    local stamp="${EPOCHREALTIME:-}"
    local seconds fraction
    if [[ -z "${stamp}" ]]; then
        printf '%s\n' "$((SECONDS * 1000))"
        return
    fi
    # Bash uses the active locale's decimal separator.
    seconds="${stamp%%[.,]*}"
    fraction="${stamp#*[.,]}"
    printf '%s\n' "$((10#${seconds} * 1000 + 10#${fraction:0:3}))"
}

orcan_sync_timing() {
    local now
    now="$(orcan_sync_clock_ms)"
    printf 'sync timing: %s %d ms\n' "$1" "$((now - sync_stage_started))" >&2
    sync_stage_started="${now}"
}
