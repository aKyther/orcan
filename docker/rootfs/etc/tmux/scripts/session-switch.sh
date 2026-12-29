#!/usr/bin/env bash
# List configured workspaces and live sessions without starting extra shells.
set -Eeuo pipefail

client="$1"
action="${2:-}"
mode="${3:-switch}"
query="${4:-}"
script=/etc/tmux/scripts/session-switch.sh
if [[ -n "${action}" ]]; then
    client="$(printf '%s' "${client}" | base64 -d)"
fi

if [[ "${action}" == open ]]; then
    row="$(printf '%s' "$3" | base64 -d)"
    IFS=$'\t' read -r name root session <<< "${row}"
    ORCAN_TMUX_SWITCH_CLIENT="${client}" cursor-tmux-workspace-attach "${session}" "${root}" "${name}" || {
        if [[ $? == 73 ]]; then
            message='Session name in use. Choose a different tmux session name.'
        else
            message='Could not open workspace'
        fi
        tmux display-message -c "${client}" "$message"
        exit 1
    }
    exit 0
fi

[[ "$mode" == switch || "$mode" == preview ]] || exit 1
if [[ "$action" == search ]]; then
    # Keep input out of tmux format strings and command parsing.
    tmp="$(mktemp -d /tmp/orcan-find.XXXXXXXX)"
    trap 'rm -f -- "$tmp/query"; rmdir -- "$tmp"' EXIT
    tmux display-popup -c "$client" -E -w 90% -h 5 "orcan-workspaces search $tmp/query"
    [[ -f "$tmp/query" ]] || exit 0
    query="$(<"$tmp/query")"
    rm -- "$tmp/query"
    rmdir -- "$tmp"
    trap - EXIT
    action=0
fi
[[ -z "$query" || "$query" =~ ^[A-Za-z0-9+/]+=*$ ]] || exit 1
if ! tmux display-message -p $'signals\t#{@orcan_valid}\t#{@orcan_tabs_permission_requested}\t#{@orcan_tabs_turn_error}\t#{@orcan_tabs_interrupted}\t#{@orcan_tabs_working}\t#{@orcan_tabs_turn_ended}' \; \
    list-clients -F $'#{client_name}\t#{client_height}\t#{session_id}' \; \
    list-sessions -F $'#{session_id}\t#{session_created}\t#{s/[\r\n\t]/?/:session_name}\t#{s/[\r\n\t]/?/:ORCAN_QUICK_REVIEW}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_NAME}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_ROOT}\t#{W:#{window_id}|}' |
    orcan-workspaces bootstrap-menu "$client" "$mode" "$query" "${action:-0}" "$script"; then
    [[ "$mode" != preview ]] || exit 1
    exec tmux choose-tree -Zs -t "$(tmux display-message -c "$client" -p '#{pane_id}')"
fi
