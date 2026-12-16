# shellcheck shell=bash
orcan_cmd_gh() {
    if [[ $# == 0 || "$1" == "--help" || "$1" == "-h" ]]; then
        printf 'Usage: orcan [--instance NAME] gh ARG ...\n'
        printf 'Run Linux GitHub CLI using the explicitly selected Orcan file profile.\n'
        return
    fi
    orcan_host_python "${ORCAN_SCRIPTS}/github-cli.py" \
        "${CONFIG:-${ORCAN_CONFIG_FILE:-${ORCAN_HOME}/orcan.config.json}}" "${ORCAN_HOME}" "$@"
}
