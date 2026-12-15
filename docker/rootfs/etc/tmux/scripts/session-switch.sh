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

if ! rows="$(orcan-workspaces bootstrap)"; then
    exec tmux choose-tree -Zs -t "$(tmux display-message -c "${client}" -p '#{pane_id}')"
fi
live="$(tmux list-sessions -F $'#{session_id}\t#{session_name}\t#{ORCAN_WORKSPACE_NAME}')"
labels=() commands=()
client_arg="$(printf '%s' "${client}" | base64 -w0)"

while IFS=$'\t' read -r id session name; do
    [[ -n "${id}" ]] || continue
    labels+=(" ${name:-${session}}")
    commands+=("switch-client -t ${id}")
done <<< "${live}"

while IFS=$'\t' read -r name root session; do
    [[ -n "${name}" && -n "${root}" && -n "${session}" ]] || continue
    while IFS=$'\t' read -r _id _session live_name; do
        [[ "${live_name}" != "${name}" ]] || continue 2
    done <<< "${live}"
    row="$(printf '%s\t%s\t%s' "${name}" "${root}" "${session}" | base64 -w0)"
    labels+=(" ${name}  (new)")
    commands+=("run-shell '${script} ${client_arg} open ${row}'")
done <<< "${rows}"

height="$(tmux display-message -c "${client}" -p '#{client_height}')"
page_size=$((height > 6 ? height - 6 : 1))
offset="${action:-0}"
[[ "${offset}" =~ ^[0-9]+$ ]] || exit 1
menu=(-c "${client}" -T "Workspace sessions" -x C -y C)
if (( offset > 0 )); then
    menu+=(" Previous page" p "run-shell '${script} ${client_arg} $((offset - page_size < 0 ? 0 : offset - page_size))'")
fi
for ((i=offset; i<offset+page_size && i<${#labels[@]}; i++)); do
    key=$((i-offset+1))
    (( key < 10 )) || key=
    menu+=("${labels[i]//#/##}" "${key}" "${commands[i]}")
done
if (( offset + page_size < ${#labels[@]} )); then
    menu+=(" Next page" n "run-shell '${script} ${client_arg} $((offset + page_size))'")
fi
exec tmux display-menu "${menu[@]}"
