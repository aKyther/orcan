#!/usr/bin/env bash
# Validate repository layout and shell script syntax.
# Host-only: do not copy this into the Docker image.

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT_DIR}"

fail=0

require_file() {
    local path="$1"
    if [[ ! -e "${path}" ]]; then
        printf 'Missing: %s\n' "${path}" >&2
        fail=1
    fi
}

require_file "Dockerfile"
require_file "docker-compose.yml"
require_file "plugins/docker/compose.yml"
require_file "plugins/ttyd/compose.yml"
for part in plugin.json compose.yml supervisor.sh supervisor.d/desktop.conf service.py runtime.sh index.html desktop.js; do
    require_file "plugins/desktop/${part}"
done
require_file "plugins/redis/compose.yml"
require_file "plugins/redis/supervisor.sh"
require_file "plugins/redis/supervisor.py"
require_file "plugins/redis/supervisor.d/executor-worker.conf"
require_file "plugins/redis/uv.lock"
require_file "Makefile"
require_file "install.sh"
require_file "bin/orcan"
require_file "cli/orcan.sh"
require_file "cli/lib/common.sh"
require_file "cli/lib/log.sh"
require_file "cli/lib/paths.sh"
require_file "cli/lib/deps.sh"
require_file "cli/lib/compose.sh"
require_file "cli/lib/git.sh"
require_file "cli/lib/image.sh"
require_file "cli/lib/plugins.sh"
require_file "scripts/repository/plugin-plan.py"
require_file "cli/commands/init.sh"
require_file "cli/commands/sync.sh"
require_file "cli/commands/migrate.sh"
require_file "scripts/repository/migrate_projects.py"
require_file "cli/commands/up.sh"
require_file "cli/commands/build.sh"
require_file "scripts/repository/image-profile.py"
require_file "docker/rootfs/usr/local/bin/orcan-agent-enabled"
require_file "cli/commands/pull.sh"
require_file "cli/commands/publish.sh"
require_file "cli/commands/doctor.sh"
require_file "cli/commands/update.sh"
require_file "cli/commands/downgrade.sh"
require_file "cli/commands/uninstall.sh"
require_file "scripts/repository/uninstall_data.py"
require_file "cli/commands/context.sh"
require_file "cli/commands/enter.sh"
require_file "cli/commands/attach.sh"
require_file "cli/commands/attention.sh"
require_file "docker/rootfs/usr/local/bin/orcan-attention"
require_file "docker/rootfs/usr/local/bin/orcan-attention-hook"
require_file "docker/rootfs/etc/codex/hooks.json"
require_file "docker/rootfs/opt/orcan/attention-claude/hooks/hooks.json"
require_file "VERSION"
require_file "plugins/cockpit/pyproject.toml"
require_file "plugins/cockpit/uv.lock"
require_file "CHANGELOG.md"
require_file "requirements-docs.txt"
require_file "CONTRIBUTING.md"
require_file "SECURITY.md"
require_file "AGENTS.md"
require_file "CLAUDE.md"
if ! diff -q AGENTS.md CLAUDE.md >/dev/null; then
    printf 'AGENTS.md and CLAUDE.md must be identical (Cursor vs Claude Code)\n' >&2
    exit 1
fi
require_file "orcan.config.example.json"
require_file "orcan.config.schema.json"
require_file "docs/STYLE_GUIDE.md"
require_file "tests/host/run.sh"
require_file "tests/integration/test-runtime-reconcile.sh"
require_file "tests/host/test_config_io.py"
require_file "tests/host/test_apply_config.py"
require_file "tests/host/test_version.py"
require_file "scripts/repository/config-scaffold.py"
require_file "scripts/repository/config-show.py"
require_file "scripts/repository/config-wizard.py"
require_file "scripts/repository/context_tui.py"
require_file "scripts/repository/wizard_ui.py"
require_file "scripts/repository/settings-wizard.py"
require_file "cli/commands/settings.sh"
require_file "cli/commands/studio.sh"
require_file "tests/host/test_config_wizard.py"
require_file "tests/host/test_wizard_ui.py"
require_file "tests/host/test_settings_wizard.py"
require_file "scripts/repository/config_io.py"
require_file "scripts/repository/studio-probe.py"
require_file "scripts/repository/studio-parent.py"
require_file "scripts/repository/defaults.py"
require_file "scripts/repository/git_worktrees.py"
require_file "scripts/repository/path_guards.py"
require_file "scripts/repository/managed_workspace.py"
require_file "scripts/repository/reconcile-host.py"
require_file "scripts/repository/workspace-audit.py"
require_file "tests/host/test_reconcile_host.py"
require_file "tests/host/test_workspace_audit.py"
require_file "scripts/repository/history.py"
require_file "tests/host/test_git_worktrees.py"
require_file "scripts/repository/python.sh"
require_file "scripts/repository/release.sh"
require_file "scripts/repository/check-product-name.sh"
require_file "scripts/repository/docs-mike.sh"
require_file "scripts/repository/generate-llms-txt.py"
require_file "docs/en/llms.txt"
require_file "docs/en/assets/stylesheets/orcan.css"
require_file "docs/en/change-map.md"
require_file "scripts/migrations/README.md"
require_file "scripts/migrations/flatten-orcan-home.sh"
require_file "docker/rootfs/opt/cursor-defaults/cli-config.json"
require_file "docker/rootfs/opt/cursor-defaults/rules/operating-principles.mdc"
require_file "docker/rootfs/opt/cursor-defaults/rules/karpathy-guidelines.mdc"
require_file "docker/rootfs/opt/cursor-defaults/rules/planning-and-execution.mdc"
require_file "docker/rootfs/opt/cursor-defaults/rules/code-quality.mdc"
require_file "docker/rootfs/opt/cursor-defaults/rules/documentation-discipline.mdc"
require_file "docker/rootfs/opt/cursor-defaults/rules/container-safety.mdc"
require_file "docker/rootfs/opt/cursor-defaults/skills/repository-analysis/SKILL.md"
require_file "docker/rootfs/opt/cursor-defaults/skills/focused-implementation/SKILL.md"
require_file "docker/rootfs/opt/cursor-defaults/skills/final-review/SKILL.md"
require_file "docker/rootfs/usr/local/bin/docker-entrypoint"
require_file "docker/rootfs/usr/local/bin/init-cursor-home"
require_file "docker/rootfs/usr/local/bin/init-claude-home"
require_file "docker/rootfs/usr/local/bin/orcan-prompt-clean"
require_file "docker/rootfs/opt/claude-defaults/agents/prompt-refiner.md"
require_file "docker/rootfs/opt/claude-defaults/commands/do.md"
require_file "docker/rootfs/opt/claude-defaults/skills/docker-review/SKILL.md"
require_file "docker/rootfs/opt/claude-defaults/skills/final-review/SKILL.md"
require_file "docker/rootfs/opt/claude-defaults/skills/focused-implementation/SKILL.md"
require_file "docker/rootfs/opt/claude-defaults/skills/karpathy-guidelines/SKILL.md"
require_file "docker/rootfs/opt/claude-defaults/skills/project-bootstrap/SKILL.md"
require_file "docker/rootfs/opt/claude-defaults/skills/repository-analysis/SKILL.md"
require_file "docker/rootfs/usr/local/bin/init-ai-statusline"
require_file "docker/rootfs/usr/local/bin/orcan-ai-statusline"
require_file "docker/rootfs/usr/local/bin/cursor-init-project"
require_file "docker/rootfs/usr/local/bin/orcan-init-projects"
require_file "docker/rootfs/usr/local/bin/orcan-session-brief"
require_file "docker/rootfs/usr/local/bin/orcan-workspaces"
require_file "docker/rootfs/usr/local/bin/orcan-context-status"
require_file "docker/rootfs/usr/local/lib/orcan/workspaces.py"
require_file "docker/rootfs/opt/cursor-defaults/templates/workspace/session-brief.md"
require_file "docker/rootfs/etc/skel/.zshrc"
require_file "docker/rootfs/etc/skel/.zshrc.d/50-orcan-shell.zsh"
require_file "docker/rootfs/etc/skel/.zshrc.d/55-orcan-devtools.zsh"
require_file "docker/rootfs/etc/skel/.zshrc.d/70-plugins.zsh"
require_file "docker/rootfs/etc/skel/.zshrc.d/80-starship.zsh"
require_file "docker/rootfs/opt/orcan/gitconfig"
require_file "docker/rootfs/opt/orcan/starship.toml"
require_file "docker/rootfs/opt/orcan/lazygit-config.yml"
require_file "docs/en/guides/terminal-ui.md"
require_file "scripts/dev/orcan-preview"
require_file "scripts/dev/terminal-ui-preview"
require_file "tests/host/test_orcan_preview.py"
require_file "tests/host/test_terminal_ui_preview.py"
require_file "tests/host/test_llms_txt.py"
require_file "tests/host/test_agents_claude_sync.py"
require_file "tests/integration/test-dev-ux.sh"
require_file "plugins/cockpit/smoke/test-cockpit-tui.py"
require_file "tests/browser/run-dev-ux.sh"
require_file "tests/browser/dev-ux.spec.js"
require_file "tests/browser/dev-a11y.spec.js"
require_file "tests/browser/playwright.config.js"
require_file "docker/rootfs/etc/orcan/shell/aliases.sh"
require_file "docker/rootfs/etc/orcan/shell/devtools-env.sh"
require_file "docker/rootfs/etc/orcan/shell/workspace-history.sh"
require_file "tests/host/test_workspace_history.py"
require_file "docker/rootfs/etc/profile.d/orcan-devtools.sh"
require_file "docker/rootfs/usr/local/bin/cursor-ttyd"
require_file "docker/rootfs/usr/local/bin/agent-launcher"
require_file "docker/rootfs/usr/local/bin/orcan-role-launch"
require_file "docker/rootfs/usr/local/bin/orcan-tmux-role"
require_file "docker/rootfs/opt/orcan/roles/reviewer.md"
require_file "docker/rootfs/opt/orcan/roles/coder.md"
require_file "docker/rootfs/usr/local/bin/cursor-tmux-workspace-attach"
require_file "docker/rootfs/usr/local/bin/cursor-tmux-bootstrap-workspaces"
require_file "docker/rootfs/usr/local/bin/orcan-tmux-reconcile-sessions"
require_file "docker/rootfs/usr/local/bin/orcan-tmux-ensure"
require_file "docker/rootfs/usr/local/bin/init-workspace"
require_file "docker/rootfs/usr/local/bin/orcan-runtime-reconcile"
require_file "docker/rootfs/usr/local/bin/orcan-runtime-status"
require_file "docker/rootfs/usr/local/lib/orcan/reconcile.py"
require_file "docker/rootfs/usr/local/lib/orcan/compact.py"
require_file "docker/rootfs/usr/local/lib/orcan/actions.py"
require_file "docker/rootfs/usr/local/bin/orcan-actions"
require_file "requirements-actions.txt"
require_file "cli/commands/actions.sh"
require_file "docker/rootfs/usr/local/bin/orcan-compact"
require_file "cli/commands/compact.sh"
require_file "docker/rootfs/usr/local/lib/orcan/agent_inbox.py"
require_file "docker/rootfs/usr/local/lib/orcan/agent_executor.py"
require_file "docker/rootfs/usr/local/bin/orcan-supervisord"
require_file "docker/rootfs/usr/local/bin/orcan-supervisor-status"
require_file "docker/rootfs/etc/orcan/supervisord.conf"
require_file "docker/rootfs/etc/orcan/supervisor.d/cache-maintenance.conf"
require_file "docker/rootfs/usr/local/lib/orcan/cache_maintenance.py"
require_file "docker/rootfs/etc/orcan/supervisor.d/keepalive.conf"
require_file "docker/rootfs/etc/orcan/supervisor.d/ttyd.conf"
require_file "plugins/cockpit/pyproject.toml"
require_file "plugins/cockpit/uv.lock"
require_file "plugins/cockpit/src/orcan_cockpit/__init__.py"
require_file "plugins/cockpit/src/orcan_cockpit/cli.py"
require_file "plugins/cockpit/src/orcan_cockpit/picker.py"
require_file "plugins/cockpit/src/orcan_cockpit/pty_terminal.py"
require_file "plugins/cockpit/src/orcan_cockpit/pty_colors.py"
require_file "plugins/cockpit/src/orcan_cockpit/pty_keys.py"
require_file "plugins/cockpit/src/orcan_cockpit/pty_mouse.py"
require_file "plugins/cockpit/src/orcan_cockpit/app.py"
require_file "plugins/cockpit/src/orcan_cockpit/rail.py"
require_file "plugins/cockpit/src/orcan_cockpit/status.py"
require_file "plugins/cockpit/src/orcan_cockpit/status_bar.py"
require_file "plugins/cockpit/src/orcan_cockpit/top_bar.py"
require_file "plugins/cockpit/src/orcan_cockpit/shortcuts.py"
require_file "plugins/cockpit/src/orcan_cockpit/shortcuts_modal.py"
require_file "plugins/cockpit/src/orcan_cockpit/shortcuts_cli.py"
require_file "plugins/cockpit/src/orcan_cockpit/commands.py"
require_file "docker/rootfs/usr/local/bin/orcan-inbox"
require_file "docker/rootfs/etc/tmux/tmux.conf"
require_file "docker/rootfs/etc/tmux/scripts/pane-label.sh"
require_file "docker/rootfs/etc/tmux/scripts/ai-usage.sh"
require_file "docker/rootfs/etc/skel/.tmux.conf"
require_file "docker/rootfs/etc/skel/.vimrc"
require_file "docker/rootfs/etc/skel/.bashrc.d/50-orcan-shell.sh"
require_file "docker/rootfs/etc/skel/.bashrc.d/55-orcan-devtools.sh"
require_file "docker/rootfs/etc/skel/.bashrc.d/60-orcan-aliases.sh"
require_file "docker/rootfs/etc/orcan/shell/aliases.sh"
require_file "docker/rootfs/opt/cursor-defaults/templates/cursorignore"
require_file "docker/rootfs/opt/cursor-defaults/templates/cursorindexingignore"
require_file "docker/rootfs/opt/cursor-defaults/templates/claudeignore"
require_file "docker/rootfs/opt/cursor-defaults/templates/claude/settings.json"
require_file "docker/rootfs/opt/cursor-defaults/templates/AGENTS.md"
require_file "docker/rootfs/opt/cursor-defaults/templates/CLAUDE.md"
require_file "docker/rootfs/opt/cursor-defaults/templates/workspace/.cursor/rules/workspace-context.mdc"

bash_scripts=(
    docker/rootfs/usr/local/bin/docker-entrypoint
    docker/rootfs/usr/local/bin/ssh
    docker/rootfs/usr/local/bin/init-cursor-home
    docker/rootfs/usr/local/bin/cursor-init-project
    docker/rootfs/usr/local/bin/orcan-init-projects
    docker/rootfs/usr/local/bin/orcan-session-brief
    docker/rootfs/usr/local/bin/orcan-actions
    docker/rootfs/usr/local/bin/cursor-ttyd
    docker/rootfs/usr/local/bin/orcan-supervisord
    docker/rootfs/usr/local/bin/orcan-supervisor-status
    docker/rootfs/usr/local/bin/agent-launcher
    docker/rootfs/usr/local/bin/cursor-tmux-workspace-attach
    docker/rootfs/usr/local/bin/cursor-tmux-bootstrap-workspaces
    docker/rootfs/usr/local/bin/orcan-tmux-reconcile-sessions
    docker/rootfs/usr/local/bin/orcan-tmux-ensure
    docker/rootfs/usr/local/bin/init-workspace
    docker/rootfs/usr/local/bin/init-claude-home
    docker/rootfs/etc/tmux/scripts/pane-label.sh
    docker/rootfs/etc/tmux/scripts/copy-path.sh
    docker/rootfs/etc/tmux/scripts/session-switch.sh
    docker/rootfs/etc/tmux/scripts/pick-url.sh
    docker/installers/install-jvm.sh
    scripts/repository/sync-runtime.sh
    scripts/repository/python.sh
    scripts/repository/validate-project-dir.sh
    scripts/repository/require-generated.sh
    scripts/repository/print-workspace-manifest.sh
    scripts/repository/registry.sh
    scripts/repository/release.sh
    scripts/repository/check-product-name.sh
    scripts/repository/docs-mike.sh
    scripts/repository/validate.sh
    scripts/migrations/flatten-orcan-home.sh
    install.sh
    bin/orcan
    cli/orcan.sh
    cli/lib/image.sh
    cli/commands/build.sh
    cli/commands/pull.sh
    cli/commands/publish.sh
    cli/commands/context.sh
    cli/commands/actions.sh
    cli/commands/enter.sh
    cli/commands/attach.sh
    cli/commands/attention.sh
    cli/commands/settings.sh
    cli/commands/migrate.sh
    cli/commands/update.sh
    cli/commands/downgrade.sh
    tests/smoke/test-container.sh
    tests/integration/test-path-parity.sh
    tests/integration/test-runtime-reconcile.sh
)

bash_scripts+=(plugins/*/runtime.sh plugins/*/supervisor.sh)

for script in "${bash_scripts[@]}"; do
    if [[ -f "${script}" ]]; then
        bash -n "${script}"
        printf 'Syntax OK: %s\n' "${script}"
    fi
done

if command -v shellcheck >/dev/null 2>&1; then
    # Report everything, but only fail validate on error-severity findings —
    # style/info/warning nits are surfaced without blocking on pre-existing
    # ones; new error-level bugs (e.g. broken quoting) still fail the build.
    shellcheck_fail=0
    for script in "${bash_scripts[@]}"; do
        if [[ -f "${script}" ]]; then
            shellcheck "${script}" || true
            if ! shellcheck --severity=error "${script}" >/dev/null; then
                fail=1
                shellcheck_fail=1
            fi
        fi
    done
    if (( ! shellcheck_fail )); then
        printf 'shellcheck OK (no error-severity findings)\n'
    fi
else
    printf 'Skip: shellcheck not installed on host\n'
fi

for script in \
    docker/rootfs/usr/local/bin/orcan-ai-statusline \
    docker/rootfs/usr/local/bin/init-ai-statusline \
    docker/rootfs/usr/local/bin/orcan-workspaces \
    docker/rootfs/usr/local/bin/orcan-context-status \
    docker/rootfs/usr/local/bin/orcan-prompt-clean \
    docker/rootfs/usr/local/bin/orcan-runtime-reconcile \
    docker/rootfs/usr/local/bin/orcan-runtime-status \
    docker/rootfs/usr/local/bin/orcan-role-launch \
    docker/rootfs/usr/local/bin/orcan-tmux-role \
    docker/rootfs/usr/local/lib/orcan/tab_roles.py \
    docker/rootfs/usr/local/lib/orcan/role_launch.py \
    docker/rootfs/usr/local/bin/orcan-inbox \
    docker/rootfs/usr/local/bin/orcan-attention \
    docker/rootfs/usr/local/bin/orcan-attention-hook \
    docker/rootfs/usr/local/lib/orcan/agent_signals.py \
    docker/rootfs/usr/local/lib/orcan/attention.py \
    docker/rootfs/usr/local/lib/orcan/attention_tmux.py \
    docker/rootfs/usr/local/lib/orcan/workspaces.py \
    docker/rootfs/usr/local/lib/orcan/reconcile.py \
    docker/rootfs/usr/local/lib/orcan/compact.py \
    docker/rootfs/usr/local/bin/orcan-compact \
    docker/rootfs/usr/local/lib/orcan/actions.py \
    docker/rootfs/usr/local/lib/orcan/agent_inbox.py \
    docker/rootfs/usr/local/lib/orcan/agent_executor.py \
    plugins/cockpit/src/orcan_cockpit/__init__.py \
    plugins/cockpit/src/orcan_cockpit/cli.py \
    plugins/cockpit/src/orcan_cockpit/picker.py \
    plugins/cockpit/src/orcan_cockpit/pty_terminal.py \
    plugins/cockpit/src/orcan_cockpit/pty_colors.py \
    plugins/cockpit/src/orcan_cockpit/pty_keys.py \
    plugins/cockpit/src/orcan_cockpit/pty_mouse.py \
    plugins/cockpit/src/orcan_cockpit/app.py \
    plugins/cockpit/src/orcan_cockpit/rail.py \
    plugins/cockpit/src/orcan_cockpit/status.py \
    plugins/cockpit/src/orcan_cockpit/status_bar.py \
    plugins/cockpit/src/orcan_cockpit/top_bar.py \
    plugins/cockpit/src/orcan_cockpit/shortcuts.py \
    plugins/cockpit/src/orcan_cockpit/shortcuts_modal.py \
    plugins/cockpit/src/orcan_cockpit/shortcuts_cli.py \
    plugins/cockpit/src/orcan_cockpit/commands.py \
    docker/rootfs/etc/tmux/scripts/ai-usage.sh \
    scripts/repository/config-scaffold.py \
    scripts/repository/config-show.py \
    scripts/repository/config-wizard.py \
    scripts/repository/uninstall_data.py \
    scripts/repository/context_tui.py \
    scripts/repository/terminal_dialog.py \
    scripts/repository/wizard_ui.py \
    scripts/repository/settings-wizard.py \
    scripts/repository/config_io.py \
    scripts/repository/defaults.py \
    scripts/repository/git_worktrees.py \
    scripts/repository/fork_worktrees.py \
    docker/rootfs/usr/local/lib/orcan/storage_config.py \
    plugins/desktop/service.py \
    scripts/repository/settings_sync.py \
    plugins/redis/supervisor.py \
    scripts/repository/managed_workspace.py \
    scripts/repository/migrate_projects.py \
    scripts/repository/history.py \
    scripts/repository/path_guards.py \
    scripts/repository/apply-config.py \
    scripts/repository/apply-config.py
do
    if [[ -f "${script}" ]]; then
        PYTHONPATH="${ROOT_DIR}/docker/rootfs/usr/local/lib${PYTHONPATH:+:$PYTHONPATH}" \
            python3 -c "import ast, pathlib; ast.parse(pathlib.Path('${script}').read_text(encoding='utf-8'))"
        printf 'Syntax OK: %s\n' "${script}"
    fi
done

if [[ -f plugins/cockpit/pyproject.toml ]]; then
    ver="$(sed -nE 's/^version = "([0-9]+\.[0-9]+\.[0-9]+)"/\1/p' plugins/cockpit/pyproject.toml | head -n1)"
    if [[ ! "${ver}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        printf 'plugins/cockpit/pyproject.toml version must be SemVer X.Y.Z (got: %s)\n' "${ver:-empty}" >&2
        fail=1
    else
        printf 'VERSION OK: %s (plugins/cockpit/pyproject.toml)\n' "${ver}"
        if [[ -f VERSION ]]; then
            mirror="$(tr -d '[:space:]' < VERSION)"
            if [[ "${mirror}" != "${ver}" ]]; then
                printf 'VERSION mirror (%s) != pyproject (%s)\n' "${mirror}" "${ver}" >&2
                fail=1
            fi
        fi
    fi
fi

ORCAN_ROOT="${ROOT_DIR}" python3 docker/rootfs/usr/local/bin/orcan-plugins validate

if ! ./scripts/repository/check-product-name.sh; then
    fail=1
fi

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    validate_home="$(mktemp -d)"
    trap 'rm -rf -- "${validate_home}"' EXIT
    validate_data="${validate_home}/data"
    ORCAN_HOME="${validate_home}" ORCAN_DATA="${validate_data}" \
        ORCAN_PROJECTS_ROOT="${validate_data}/sandbox" PROJECT_DIR="${ROOT_DIR}" \
        ./scripts/repository/sync-runtime.sh >/dev/null
    generated_projects="${validate_home}/mounts/compose-projects.generated.yml"
    resolved_settings="$(ORCAN_HOME="${validate_home}" ORCAN_DATA="${validate_data}" \
        ORCAN_PROJECTS_ROOT="${validate_data}/sandbox" \
        ./scripts/repository/python.sh ./scripts/repository/runtime-settings.py --home "${validate_home}")"
    eval "${resolved_settings}"
    export COMPOSE_DISABLE_ENV_FILE=1
    compose_base=(docker compose --env-file /dev/null --project-name orcan)
    ORCAN_DESKTOP_NAMESPACE=validation ORCAN_DESKTOP_RESOLUTION=1280x720 ORCAN_DESKTOP_PORT=6080 \
        "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f docker-compose.keepalive.yml -f plugins/desktop/compose.yml config --quiet
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f plugins/redis/compose.yml config --quiet
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" config --quiet
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f plugins/docker/compose.yml config --quiet
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f plugins/ttyd/compose.yml config --quiet
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f plugins/ttyd/compose.yml -f plugins/docker/compose.yml config --quiet
    # Optional --with-git overlay (generated on demand; stub for config check)
    cat >"${validate_home}/compose-git.generated.yml" <<'YAML'
# validate stub — real overlay is written by: orcan up --with-git
services:
  orcan:
    environment:
      ORCAN_WITH_GIT_STUB: "1"
YAML
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f "${validate_home}/compose-git.generated.yml" -f plugins/ttyd/compose.yml config --quiet
    # Optional --with-network overlay (generated on demand; stub for config check)
    cat >"${validate_home}/compose-network.generated.yml" <<'YAML'
# validate stub — real overlay is written by: orcan up --with-network NAME
services:
  orcan:
    networks:
      - default
      - orcan_ext
networks:
  orcan_ext:
    name: orcan-validate-stub-net
    external: true
YAML
    "${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" -f "${validate_home}/compose-network.generated.yml" -f plugins/ttyd/compose.yml config --quiet
    resolved="$("${compose_base[@]}" -f docker-compose.yml -f "${generated_projects}" config)"
    if ! printf '%s\n' "${resolved}" | grep -qE 'container_name:[[:space:]]*orcan-1'; then
        printf 'Error: expected container_name orcan-1 in compose config\n' >&2
        fail=1
    else
        printf 'Compose config OK\n'
    fi
else
    printf 'Skip: Docker daemon not available for compose config\n'
fi

# One scan of tracked and non-ignored sources, never generated build trees.
stale_patterns=(
    'scripts/init-cursor-home.sh'
    'scripts/docker-entrypoint.sh'
    'scripts/init-project.sh'
    'cursor-home/'
    'cursor-sshd'
    'docker-compose.ssh.yml'
    'cursor-tmux-attach'
    'Named volumes'
    'cursor-cli-devcontainer'
    'TMUX_SESSION_NAME'
    'make terminal PROJECT_DIR='
    'cursor-app-config'
)
stale_args=()
for pattern in "${stale_patterns[@]}"; do
    stale_args+=(-e "${pattern}")
done
if git grep --untracked --exclude-standard -n -I -F "${stale_args[@]}" -- . \
    ':!scripts/repository/validate.sh' \
    ':(glob,exclude)**/target/**' ':(glob,exclude)**/node_modules/**' \
    ':(glob,exclude)**/dist/**' ':(glob,exclude)**/build/**' \
    ':(glob,exclude)site/**' ':(glob,exclude)**/.venv*/**' \
    ':(glob,exclude)**/venv/**' ':(glob,exclude)**/.env*' \
    ':(glob,exclude)**/secrets/**' ':(glob,exclude)**/.ssh/**' \
    ':(glob,exclude)**/keys/**' ':(glob,exclude)**/*.pem' ':(glob,exclude)**/*.key'; then
    printf 'Stale source references found\n' >&2
    fail=1
else
    stale_status=$?
    if (( stale_status != 1 )); then
        printf 'Source reference scan failed (status %s)\n' "${stale_status}" >&2
        fail=1
    fi
fi

if (( fail )); then
    printf 'Validation failed\n' >&2
    exit 1
fi

printf 'Repository validation passed\n'
