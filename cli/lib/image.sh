#!/usr/bin/env bash
# Image pull / build / publish helpers (manual registry; CI does not publish).
#
# Every build uses the standard local tags. Its installed clients are recorded
# in /etc/orcan/agents.json; that manifest, not a tag suffix, is the contract.
#
# shellcheck shell=bash

orcan_image_version() {
    tr -d '[:space:]' < "${ORCAN_ROOT}/VERSION" 2>/dev/null || printf 'dev'
}

orcan_image_load_registry_env() {
    orcan_load_config
    IMAGE_REGISTRY="${IMAGE_REGISTRY:-ghcr.io}"
    IMAGE_REPOSITORY="${IMAGE_REPOSITORY:-akyther/orcan}"
    if [[ -z "${IMAGE_TAG:-}" ]]; then
        IMAGE_TAG="$(orcan_image_version)"
    fi
    IMAGE_LOCAL="${IMAGE_LOCAL:-orcan:latest}"
    export IMAGE_REGISTRY IMAGE_REPOSITORY IMAGE_TAG IMAGE_LOCAL
}

orcan_image_remote() {
    local tag="${1:-${IMAGE_TAG}}"
    printf '%s/%s:%s\n' "${IMAGE_REGISTRY}" "${IMAGE_REPOSITORY}" "${tag}"
}

orcan_image_registry_configured() {
    orcan_image_load_registry_env
    [[ -n "${IMAGE_REPOSITORY:-}" && -n "${IMAGE_REGISTRY:-}" ]]
}

# Read the baked agent selection without starting the image's entrypoint.
orcan_image_agents_manifest() {
    local image="$1"
    docker run --pull=never --rm --entrypoint cat "${image}" /etc/orcan/agents.json 2>/dev/null || true
}

# Host context needs agent flags only. Supported images also declare them as
# labels, allowing sync to skip starting a temporary container.
orcan_image_context_agents() {
    local image="$1" labels agents
    if labels="$(docker image inspect --format '{{json .Config.Labels}}' "${image}" 2>/dev/null)" &&
        agents="$(orcan_host_python "${ORCAN_SCRIPTS}/runtime-settings.py" --image-agent-labels <<<"${labels}")"; then
        printf '%s\n' "${agents}"
    else
        orcan_image_agents_manifest "${image}"
    fi
}

# A registry image is a portable baseline only when it contains every client.
orcan_image_has_all_agents() {
    local image="$1" manifest
    manifest="$(orcan_image_agents_manifest "${image}")"
    [[ -n "${manifest}" ]] || return 1
    python3 -c '
import json, sys
try:
    agents = json.load(sys.stdin)["agents"]
except (json.JSONDecodeError, KeyError, TypeError):
    raise SystemExit(1)
raise SystemExit(not all(agents.get(name) is True for name in ("cursor", "claude", "codex", "gemini", "copilot")))
' <<<"${manifest}"
}

# Pull the portable all-agents registry image → orcan:latest + orcan:<VERSION>.
orcan_image_try_pull() {
    local local_image remote tag ver

    orcan_image_load_registry_env
    ver="$(orcan_image_version)"
    if [[ "${ver}" == "dev" ]]; then
        orcan_warn "VERSION is 'dev' — skipping registry pull"
        return 1
    fi

    if ! orcan_image_registry_configured; then
        orcan_warn "registry not configured — skipping pull"
        return 1
    fi

    tag="${IMAGE_TAG}"
    local_image="${IMAGE_LOCAL:-orcan:latest}"
    remote="$(orcan_image_remote "${tag}")"

    orcan_info "trying pull ${remote}"
    if ! docker pull "${remote}"; then
        orcan_warn "pull failed: ${remote}"
        return 1
    fi

    if ! orcan_image_has_all_agents "${remote}"; then
        orcan_warn "registry image is missing the all-agents manifest: ${remote}"
        return 1
    fi

    docker tag "${remote}" "${local_image}"
    docker tag "${local_image}" "orcan:${ver}" 2>/dev/null || true
    orcan_ok "using registry image as ${local_image} (also orcan:${ver})"
    return 0
}

# agents: '+'-joined cursor | claude | codex | gemini | copilot
orcan_image_build_local() {
    local agents="$1"
    local no_cache="${2:-0}"
    local prune="${3:-0}"
    local remove_previous="${4:-0}" previous_images="" answer="" old_tag old_id current_id new_id
    local ver build_args image install_cursor=0 install_claude=0 install_codex=0 install_gemini=0 install_copilot=0 agent

    ver="$(orcan_image_version)"
    image="${IMAGE_LOCAL:-orcan:latest}"
    if (( remove_previous )); then
        previous_images="$(docker image ls --no-trunc --format '{{.Repository}}:{{.Tag}} {{.ID}}' orcan)" || return
        if [[ -n "${previous_images}" ]]; then
            printf 'Previous local Orcan images:\n%s\nRemove these after a successful build? [y/n] ' "${previous_images}"
            read -r answer || answer=n
            case "${answer}" in y|Y|yes|YES) ;; *) remove_previous=0 ;; esac
        fi
    fi
    build_args=(build)
    if (( no_cache )); then
        build_args+=(--no-cache)
    fi

    IFS='+' read -r -a selected_agents <<<"${agents}"
    for agent in "${selected_agents[@]}"; do
        case "${agent}" in
            cursor) install_cursor=1 ;; claude) install_claude=1 ;; codex) install_codex=1 ;;
            gemini) install_gemini=1 ;; copilot) install_copilot=1 ;;
            *) orcan_die "unknown agent selection: ${agent}" ;;
        esac
    done
    orcan_info "building ${image} (agents: ${agents})"

    ORCAN_VERSION="${ver}" IMAGE_LOCAL="${image}" \
        INSTALL_CURSOR="${install_cursor}" INSTALL_CLAUDE="${install_claude}" \
        GO_IMAGE="${GO_IMAGE:-golang:1.27-bookworm}" RUST_IMAGE="${RUST_IMAGE:-rust:1-bookworm}" \
        ORCAN_BUILD_PROFILE_JSON="${ORCAN_BUILD_PROFILE_JSON:-}" \
        INSTALL_GO="${INSTALL_GO:-1}" INSTALL_RUST="${INSTALL_RUST:-1}" \
        INSTALL_CODEX="${install_codex}" INSTALL_GEMINI="${install_gemini}" INSTALL_COPILOT="${install_copilot}" \
        orcan_compose_build "${build_args[@]}" || return
    docker tag "${image}" "orcan:${ver}" 2>/dev/null || true
    docker tag "${image}" orcan:latest 2>/dev/null || true
    orcan_ok "built ${image} (manifest: /etc/orcan/agents.json)"
    if (( remove_previous )) && [[ -n "${previous_images}" ]]; then
        new_id="$(docker image inspect --format '{{.Id}}' "${image}")" || return
        while read -r old_tag old_id; do
            [[ "${old_id}" != "${new_id}" ]] || continue
            if [[ -n "$(docker container ls -aq --filter "ancestor=${old_id}")" ]]; then
                orcan_warn "kept ${old_id}: used by a container"
                continue
            fi
            # Do not remove tags replaced by this build or by another process.
            if [[ "${old_tag}" != 'orcan:<none>' ]]; then
                current_id="$(docker image inspect --format '{{.Id}}' "${old_tag}" 2>/dev/null)" || current_id=""
                [[ "${current_id}" == "${old_id}" ]] || old_tag="${old_id}"
            else
                old_tag="${old_id}"
            fi
            docker image rm "${old_tag}" || orcan_warn "kept ${old_tag}: still in use or referenced (no forced removal)"
        done <<<"${previous_images}"
    fi
    if (( prune )); then
        orcan_image_prune_dangling
    fi
}

# Remove only untagged images built by Orcan. This deliberately excludes
# BuildKit cache and images from other projects; a normal Orcan build must
# never act like a host-wide `docker system prune`.
orcan_image_prune_dangling() {
    local source="https://github.com/aKyther/orcan"
    orcan_info "removing dangling Orcan images"
    if ! docker image prune --force --filter "label=org.opencontainers.image.source=${source}"; then
        orcan_warn "could not prune dangling Orcan images"
    fi
}

# Push the all-agents local image (orcan:latest / orcan:VERSION) to registry.
orcan_image_publish() {
    local local_image remote tag ver versioned

    if ! orcan_image_registry_configured; then
        orcan_die "set IMAGE_REPOSITORY (and optional IMAGE_REGISTRY) in orcan.config.json registry settings"
    fi

    orcan_image_load_registry_env
    ver="$(orcan_image_version)"
    versioned="orcan:${ver}"
    local_image="orcan:latest"
    if ! docker image inspect "${local_image}" >/dev/null 2>&1; then
        local_image="${versioned}"
    fi
    if ! docker image inspect "${local_image}" >/dev/null 2>&1; then
        orcan_die "local all-agents image missing — run: orcan build --all-agents --force"
    fi

    if ! orcan_image_has_all_agents "${local_image}"; then
        orcan_die "refusing to publish a partial or legacy image — rebuild with: orcan build --all-agents"
    fi

    remote="$(orcan_image_remote "${tag}")"
    orcan_info "publishing ${local_image} → ${remote}"
    docker tag "${local_image}" "${remote}"
    docker push "${remote}"
    local latest_remote
    latest_remote="$(orcan_image_remote latest)"
    docker tag "${local_image}" "${latest_remote}"
    docker push "${latest_remote}" || orcan_warn "could not push :latest (version tag is published)"
    orcan_ok "published ${remote}"
}

orcan_image_build_fingerprint() {
    orcan_host_python "${ORCAN_SCRIPTS}/startup-state.py" fingerprint \
        --root "${ORCAN_ROOT}" --profile "$1" \
        --identity "${USER_UID:-$(id -u)}:${USER_GID:-$(id -g)}:${DOCKER_GID:-999}:${INSTALL_ACTIONS_ML:-0}"
}

orcan_image_build_is_current() {
    local fingerprint image_id
    fingerprint="$(orcan_image_build_fingerprint "$1")" || return
    image_id="$(docker image inspect --format '{{.Id}}' "${IMAGE_LOCAL:-orcan:latest}" 2>/dev/null)" || return 1
    orcan_host_python "${ORCAN_SCRIPTS}/startup-state.py" matches \
        --file "${ORCAN_RUNTIME_DIR}/image-ready.json" --fingerprint "${fingerprint}" --image-id "${image_id}"
}

# Explicit builds record their completed image for later build reuse.
orcan_image_record_build() {
    local profile="$1" fingerprint image_id
    fingerprint="$(orcan_image_build_fingerprint "${profile}")" || return
    image_id="$(docker image inspect --format '{{.Id}}' "${IMAGE_LOCAL:-orcan:latest}")" || return
    orcan_host_python "${ORCAN_SCRIPTS}/startup-state.py" record \
        --file "${ORCAN_RUNTIME_DIR}/image-ready.json" --fingerprint "${fingerprint}" --image-id "${image_id}"
}

# Diagnostics run only before an actual build (or on explicit request).
orcan_build_storage_check() {
    orcan_host_python "${ORCAN_SCRIPTS}/build-storage.py" --root "${ORCAN_ROOT}"
}
