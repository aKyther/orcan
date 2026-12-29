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
if ! rows="$(tmux display-message -p $'signals\t#{@orcan_valid}\t#{@orcan_tabs_permission_requested}\t#{@orcan_tabs_turn_error}\t#{@orcan_tabs_interrupted}\t#{@orcan_tabs_working}\t#{@orcan_tabs_turn_ended}' \; \
    list-clients -F $'#{client_name}\t#{client_height}\t#{session_id}' \; \
    list-sessions -F $'#{session_id}\t#{session_created}\t#{s/[\r\n\t]/?/:session_name}\t#{s/[\r\n\t]/?/:ORCAN_QUICK_REVIEW}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_NAME}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_ROOT}\t#{W:#{window_id}|}' |
    orcan-workspaces bootstrap-menu "$client" "$mode" "$query")"; then
    [[ "$mode" != preview ]] || exit 1
    exec tmux choose-tree -Zs -t "$(tmux display-message -c "$client" -p '#{pane_id}')"
fi

labels=() commands=()
reviews_at=-1
reserve=6
{
    IFS=$'\t' read -r height client_arg
    [[ "$height" =~ ^[0-9]+$ && "$client_arg" =~ ^[A-Za-z0-9+/]+=*$ ]] || exit 1
    while IFS=$'\t' read -r kind target label; do
        if [[ "$kind" == review && "$reviews_at" == -1 ]]; then
            reviews_at=${#labels[@]}
            reserve=8
        fi
        if [[ "$mode" == preview ]]; then
            [[ "$target" =~ ^[A-Za-z0-9+/]+=*$ ]] || exit 1
            commands+=("display-popup -E -w 90% -h 80% 'orcan-workspaces preview $target'")
        elif [[ "$kind" == new && "$target" =~ ^[A-Za-z0-9+/]+=*$ ]]; then
            commands+=("run-shell '$script $client_arg open $target'")
        elif [[ "$target" =~ ^\$[0-9]+$ ]]; then
            commands+=("switch-client -t $target")
        else
            exit 1
        fi
        labels+=(" $label")
    done
} <<< "$rows"

page_size=$((height > reserve ? height - reserve : 1))
offset="${action:-0}"
[[ "${offset}" =~ ^[0-9]+$ ]] || exit 1
title="Workspace sessions"
toggle=" Preview Project / Next"
next_mode=preview
if [[ "$mode" == preview ]]; then
    title="Preview only - choose workspace"
    toggle=" Return to switching"
    next_mode=switch
fi
[[ -z "$query" ]] || title+=" (filtered)"
menu=(-c "${client}" -T "$title" -x C -y C)
if (( offset > 0 )); then
    menu+=(" Previous page" p "run-shell '${script} ${client_arg} $((offset - page_size < 0 ? 0 : offset - page_size)) $mode $query'")
fi
for ((i=offset; i<offset+page_size && i<${#labels[@]}; i++)); do
    # Empty menu names are separators. A leading dash disables the heading.
    if (( reviews_at >= 0 && (i == reviews_at || (i == offset && i > reviews_at)) )); then
        menu+=("" "- Reviews" "" "")
    fi
    key=$((i-offset+1))
    (( key < 10 )) || key=
    menu+=("${labels[i]//#/##}" "${key}" "${commands[i]}")
done
if (( offset + page_size < ${#labels[@]} )); then
    menu+=(" Next page" n "run-shell '${script} ${client_arg} $((offset + page_size)) $mode $query'")
fi
menu+=("$toggle" i "run-shell '$script $client_arg $offset $next_mode $query'")
if (( ${#labels[@]} == 0 )); then
    menu+=("- No matches" "" "")
fi
menu+=(" Search names" / "run-shell '$script $client_arg search $mode'")
exec tmux display-menu "${menu[@]}"
