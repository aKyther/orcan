#!/usr/bin/env bash
# List configured workspaces and live sessions without starting extra shells.
set -Eeuo pipefail

client="$1"
action="${2:-}"
script=/etc/tmux/scripts/session-switch.sh
if [[ -n "${action}" ]]; then
    client="$(printf '%s' "${client}" | base64 -d)"
fi

if [[ "${action}" == open ]]; then
    row="$(printf '%s' "$3" | base64 -d)"
    IFS=$'\t' read -r name root session <<< "${row}"
    if ! ORCAN_TMUX_SWITCH_CLIENT="${client}" cursor-tmux-workspace-attach "${session}" "${root}" "${name}"; then
        tmux display-message -c "${client}" 'Could not open workspace'
        exit 1
    fi
    exit 0
fi

if ! rows="$(orcan-workspaces bootstrap-menu)"; then
    exec tmux choose-tree -Zs -t "$(tmux display-message -c "${client}" -p '#{pane_id}')"
fi
live="$(tmux display-message -c "${client}" -p '#{client_height}' \; list-sessions -F $'#{session_id}\t#{s/[\r\n\t]/?/:session_name}\tkey=#{s/[\r\n\t]/?/:ORCAN_QUICK_REVIEW}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_NAME}')"
labels=() commands=() review_labels=() review_commands=() standard=()
height="${live%%$'\n'*}"
[[ "$height" =~ ^[0-9]+$ ]] || exit 1
client_arg=
encode_client() {
    if [[ -z "$client_arg" ]]; then
        client_arg="$(printf '%s' "$client" | base64 -w0)"
    fi
}

while IFS=$'\t' read -r id session marker name; do
    [[ "${id}" =~ ^\$[0-9]+$ ]] || continue
    if [[ "${marker}" =~ ^key=[0-9a-f]{64}$ ]]; then
        review_labels+=(" ${name:-${session}}")
        review_commands+=("switch-client -t ${id}")
    else
        standard+=("${name}")
        labels+=(" ${name:-${session}}")
        commands+=("switch-client -t ${id}")
    fi
done <<< "${live}"

while IFS=$'\t' read -r name root session encoded; do
    [[ -n "${name}" && -n "${root}" && -n "${session}" ]] || continue
    for live_name in "${standard[@]}"; do
        [[ "${live_name}" != "${name}" ]] || continue 2
    done
    encode_client
    if [[ "$encoded" =~ ^[A-Za-z0-9+/]+=*$ ]]; then
        row="$encoded"
    else
        row="$(printf '%s\t%s\t%s' "$name" "$root" "$session" | base64 -w0)"
    fi
    labels+=(" ${name}  (new)")
    commands+=("run-shell '${script} ${client_arg} open ${row}'")
done <<< "${rows}"


reviews_at=${#labels[@]}
reserve=6
if (( ${#review_labels[@]} )); then
    labels+=("${review_labels[@]}")
    commands+=("${review_commands[@]}")
    reserve=8
fi
page_size=$((height > reserve ? height - reserve : 1))
offset="${action:-0}"
[[ "${offset}" =~ ^[0-9]+$ ]] || exit 1
menu=(-c "${client}" -T "Workspace sessions" -x C -y C)
if (( offset > 0 )); then
    encode_client
    menu+=(" Previous page" p "run-shell '${script} ${client_arg} $((offset - page_size < 0 ? 0 : offset - page_size))'")
fi
for ((i=offset; i<offset+page_size && i<${#labels[@]}; i++)); do
    # Empty menu names are separators. A leading dash disables the heading.
    if (( i == reviews_at || (i == offset && i > reviews_at) )); then
        menu+=("" "- Reviews" "" "")
    fi
    key=$((i-offset+1))
    (( key < 10 )) || key=
    menu+=("${labels[i]//#/##}" "${key}" "${commands[i]}")
done
if (( offset + page_size < ${#labels[@]} )); then
    encode_client
    menu+=(" Next page" n "run-shell '${script} ${client_arg} $((offset + page_size))'")
fi
exec tmux display-menu "${menu[@]}"
