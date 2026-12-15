# Keep tool caches and bytecode out of mounted project trees.
# Caches go under $HOME/.cache (Compose bind: $ORCAN_DATA/cache).
# Sourced by docker-entrypoint and /etc/profile.d/orcan-devtools.sh.
# Override any variable explicitly if you need the default tool behaviour.

# Login shells may reset the image PATH before loading this snippet.
if [[ -x /opt/orcan/project-tools/uv && "${PATH}" != /opt/orcan/project-tools:* ]]; then
    export PATH="/opt/orcan/project-tools:${PATH}"
fi

# Use the developer's cache only in shells owned by that account. The image
# prefix remains private to root for raw privileged execs.
if [[ "${PYTHONPYCACHEPREFIX:-}" == /var/lib/orcan/pycache &&
    -d /var/lib/orcan/user-pycache && ! -L /var/lib/orcan/user-pycache &&
    -O /var/lib/orcan/user-pycache ]]; then
    export PYTHONPYCACHEPREFIX=/var/lib/orcan/user-pycache
fi
# Keep bytecode out of source trees even when sourced outside the image.
if [[ -z "${PYTHONDONTWRITEBYTECODE+x}" && -z "${PYTHONPYCACHEPREFIX:-}" ]]; then
    export PYTHONDONTWRITEBYTECODE=1
fi
if [[ -z "${PYTHONUNBUFFERED+x}" ]]; then
    export PYTHONUNBUFFERED=1
fi

export XDG_CACHE_HOME="${XDG_CACHE_HOME:-${HOME}/.cache}"

# Linters / typecheckers / package managers → shared host cache volume
export RUFF_CACHE_DIR="${RUFF_CACHE_DIR:-${XDG_CACHE_HOME}/ruff}"
export MYPY_CACHE_DIR="${MYPY_CACHE_DIR:-${XDG_CACHE_HOME}/mypy}"
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-${XDG_CACHE_HOME}/pip}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-${XDG_CACHE_HOME}/uv}"
export PRE_COMMIT_HOME="${PRE_COMMIT_HOME:-${XDG_CACHE_HOME}/pre-commit}"
export YARN_CACHE_FOLDER="${YARN_CACHE_FOLDER:-${XDG_CACHE_HOME}/yarn}"
export npm_config_cache="${npm_config_cache:-${XDG_CACHE_HOME}/npm}"
export PNPM_HOME="${PNPM_HOME:-${XDG_CACHE_HOME}/pnpm}"
export PNPM_STORE_DIR="${PNPM_STORE_DIR:-${XDG_CACHE_HOME}/pnpm/store}"
export npm_config_store_dir="${PNPM_STORE_DIR}"
export CARGO_HOME="${CARGO_HOME:-${XDG_CACHE_HOME}/cargo}"
# Stable Cargo >=1.88 checks its native age-based GC during normal tool use.
# This changes check frequency, not the retention age or project target directories.
if [[ -e "${XDG_CACHE_HOME}/orcan-maintenance.disabled" ]]; then
    export CARGO_CACHE_AUTO_CLEAN_FREQUENCY="${CARGO_CACHE_AUTO_CLEAN_FREQUENCY:-never}"
else
    export CARGO_CACHE_AUTO_CLEAN_FREQUENCY="${CARGO_CACHE_AUTO_CLEAN_FREQUENCY:-1 hour}"
fi
export GOPATH="${GOPATH:-${XDG_CACHE_HOME}/go}"
export GOCACHE="${GOCACHE:-${XDG_CACHE_HOME}/go-build}"
export GOMODCACHE="${GOMODCACHE:-${GOPATH}/pkg/mod}"
export TURBO_CACHE_DIR="${TURBO_CACHE_DIR:-${XDG_CACHE_HOME}/turbo}"

# Shell history under $HOME (Compose bind: $ORCAN_DATA/history).
# Per-workspace files when ORCAN_WORKSPACE_NAME / WORKSPACE_NAME is set —
# see workspace-history.sh (tmux session attach sets both).
_orcan_hist_root="${HOME}/.local/share/orcan/history"
if [[ -f /etc/orcan/shell/workspace-history.sh ]]; then
    # shellcheck source=/etc/orcan/shell/workspace-history.sh
    . /etc/orcan/shell/workspace-history.sh
fi
if declare -F orcan_apply_workspace_histfile >/dev/null 2>&1; then
    orcan_apply_workspace_histfile || export HISTFILE="${HISTFILE:-${_orcan_hist_root}/.zsh_history}"
else
    export HISTFILE="${HISTFILE:-${_orcan_hist_root}/.zsh_history}"
fi
unset _orcan_hist_root

# pytest: do not create .pytest_cache/ inside repos (append if user already set opts)
_orcan_pytest_no_cache="-p no:cacheprovider"
if [[ -z "${PYTEST_ADDOPTS:-}" ]]; then
    export PYTEST_ADDOPTS="${_orcan_pytest_no_cache}"
elif [[ "${PYTEST_ADDOPTS}" != *no:cacheprovider* ]]; then
    export PYTEST_ADDOPTS="${PYTEST_ADDOPTS} ${_orcan_pytest_no_cache}"
fi
unset _orcan_pytest_no_cache
