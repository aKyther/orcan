# shellcheck shell=bash
orcan_cmd_gh() {
    if [[ $# == 0 || "$1" == "--help" || "$1" == "-h" ]]; then
        printf 'Usage: orcan [--instance NAME] gh ARG ...\n'
        printf 'Run Linux GitHub CLI using the explicitly selected Orcan file profile.\n'
        return
    fi
    exec "${ORCAN_SCRIPTS}/python.sh" "${ORCAN_SCRIPTS}/github-cli.py" \
        "${ORCAN_HOME}/orcan.config.json" "${ORCAN_HOME}" "$@"
}
