#!/usr/bin/env bash
# Run host-side unit tests (no Docker image build required).
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT_DIR}"

export PYTHONPATH="${ROOT_DIR}/scripts/repository:${ROOT_DIR}/docker/rootfs/usr/local/lib:${ROOT_DIR}/plugins/cockpit/src${PYTHONPATH:+:$PYTHONPATH}"

if ! command -v uv >/dev/null 2>&1; then
    printf 'Host tests require uv. Install uv, then rerun make test-host.\n' >&2
    exit 1
fi

coverage=0
if [[ "${1:-}" == --coverage ]]; then
    coverage=1
    shift
fi
targets=()
has_target=0
cockpit_target=0
for argument in "$@"; do
    target="${argument%%::*}"
    if [[ "${target}" == *.py || -d "${target}" ]]; then
        has_target=1
        target="${target%/}"
        case "${target#./}" in
            .|"${ROOT_DIR}"|plugins|"${ROOT_DIR}/plugins"|\
            plugins/cockpit|plugins/cockpit/*|"${ROOT_DIR}/plugins/cockpit"|"${ROOT_DIR}/plugins/cockpit/"*)
                cockpit_target=1
                ;;
        esac
    fi
done
if (( ! has_target )); then
    targets=(tests/host plugins/cockpit/tests)
    cockpit_target=1
fi
selection=()
case "${ORCAN_TEST_MODE:-all}" in
    all) ;;
    fast) selection=(-m 'not integration') ;;
    integration) selection=(-m integration) ;;
    *) printf 'Unknown ORCAN_TEST_MODE: use all, fast or integration\n' >&2; exit 2 ;;
esac
uv_python=(uv run --no-project --with-requirements requirements-test.txt)
if (( cockpit_target )); then
    uv_python+=(--with "${ROOT_DIR}/plugins/cockpit")
fi
uv_python+=(python -m)
pytest_args=("${selection[@]}" "${targets[@]}" "$@")
has_basetemp=0
for argument in "$@"; do
    case "${argument}" in
        --basetemp|--basetemp=*) has_basetemp=1; break ;;
        --) break ;;
    esac
done
if (( ! has_basetemp )); then
    # Orcan's uv sets TMPDIR under /var, where config validation rejects project fixtures.
    pytest_scratch="$(mktemp -d /tmp/orcan-host-tests.XXXXXX)"
    trap 'rm -rf -- "${pytest_scratch}"' EXIT
    pytest_args=(--basetemp "${pytest_scratch}/pytest" "${pytest_args[@]}")
fi
printf '==> host tests (%s, pytest via uv)\n' "${ORCAN_TEST_MODE:-all}"
if (( coverage )); then
    export COVERAGE_FILE="${ROOT_DIR}/.coverage"
    "${uv_python[@]}" coverage erase
    if [[ "${ORCAN_SUBPROCESS_COVERAGE:-0}" == 1 ]]; then
        printf 'Coverage: parent and compatible source-file subprocesses (slower diagnostic mode)\n'
        export COVERAGE_PROCESS_START="${ROOT_DIR}/.coveragerc"
        export ORCAN_COVERAGE_ROOT="${ROOT_DIR}"
        export PYTHONPATH="${ROOT_DIR}/tests/host/coverage_bootstrap:${PYTHONPATH}"
    else
        printf 'Coverage: test process only; use make test-coverage-subprocess for helper subprocesses\n'
        unset COVERAGE_PROCESS_START ORCAN_COVERAGE_ROOT
    fi
    "${uv_python[@]}" coverage run \
        -m pytest -q "${pytest_args[@]}"
    unset COVERAGE_PROCESS_START ORCAN_COVERAGE_ROOT
    "${uv_python[@]}" coverage combine
    "${uv_python[@]}" coverage report --show-missing --skip-empty
else
    "${uv_python[@]}" pytest -q "${pytest_args[@]}"
fi

printf '==> release.sh check\n'
./scripts/repository/release.sh check

printf 'Host tests OK\n'
