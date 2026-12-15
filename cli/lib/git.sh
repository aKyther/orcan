#!/usr/bin/env bash
# Git helpers for orcan update (dev/main) / upgrade / downgrade (release
# channel) + soft upgrade hints.
# shellcheck shell=bash

# Release tags are vX.Y.Z only — never -rc / -beta or checkpoint/ tags.
# Used unquoted in [[ =~ ]] (shellcheck SC2076) and quoted for grep -E.
_ORCAN_RELEASE_TAG_RE='^v[0-9]+\.[0-9]+\.[0-9]+$'
_ORCAN_SEMVER_RE='^[0-9]+\.[0-9]+\.[0-9]+$'

# Latest SemVer release tag locally (vX.Y.Z only — no -rc / -beta).
orcan_git_latest_release_tag() {
    git -C "${ORCAN_ROOT}" tag -l 'v*' --sort=-v:refname \
        | grep -E "${_ORCAN_RELEASE_TAG_RE}" \
        | head -1
}

# What this install currently is: only an exact public release tag counts.
# `VERSION` on main is the next development version, not proof of a release.
orcan_git_local_release_tag() {
    local tag
    if [[ -d "${ORCAN_ROOT}/.git" ]]; then
        tag="$(git -C "${ORCAN_ROOT}" describe --tags --exact-match 2>/dev/null || true)"
        if [[ "${tag}" =~ $_ORCAN_RELEASE_TAG_RE ]]; then
            printf '%s\n' "${tag}"
            return 0
        fi
    fi
    return 1
}

# Newest vX.Y.Z on origin (network). Empty on failure.
orcan_git_remote_latest_release_tag() {
    local out
    if ! command -v git >/dev/null 2>&1; then
        return 1
    fi
    if [[ ! -d "${ORCAN_ROOT}/.git" ]]; then
        return 1
    fi
    if command -v timeout >/dev/null 2>&1; then
        out="$(timeout 4 git -C "${ORCAN_ROOT}" ls-remote --tags --refs origin 'v*' 2>/dev/null || true)"
    else
        out="$(git -C "${ORCAN_ROOT}" ls-remote --tags --refs origin 'v*' 2>/dev/null || true)"
    fi
    [[ -n "${out}" ]] || return 1
    printf '%s\n' "${out}" \
        | awk '{print $2}' \
        | sed 's#refs/tags/##' \
        | grep -E "${_ORCAN_RELEASE_TAG_RE}" \
        | sort -V \
        | tail -1
}

# True if $2 is a newer SemVer tag than $1 (both vX.Y.Z).
orcan_git_tag_newer() {
    local a="$1" b="$2" newest
    [[ -n "${a}" && -n "${b}" ]] || return 1
    [[ "${a}" == "${b}" ]] && return 1
    newest="$(printf '%s\n%s\n' "${a}" "${b}" | sort -V | tail -1)"
    [[ "${newest}" == "${b}" ]]
}

# Accept vX.Y.Z or X.Y.Z → normalized vX.Y.Z.
orcan_git_normalize_release_tag() {
    local raw="${1:-}"
    if [[ "${raw}" =~ $_ORCAN_RELEASE_TAG_RE ]]; then
        printf '%s\n' "${raw}"
        return 0
    fi
    if [[ "${raw}" =~ $_ORCAN_SEMVER_RE ]]; then
        printf 'v%s\n' "${raw}"
        return 0
    fi
    orcan_die "invalid release tag '${raw}' — expected vX.Y.Z (or X.Y.Z)"
}

# Local SemVer tags newest-first (vX.Y.Z only).
orcan_git_list_release_tags() {
    git -C "${ORCAN_ROOT}" tag -l 'v*' --sort=-v:refname \
        | grep -E "${_ORCAN_RELEASE_TAG_RE}" || true
}

# Newest local tag strictly older than $1 (vX.Y.Z). Empty if none.
orcan_git_previous_release_tag() {
    local current="${1:-}" tag
    [[ -n "${current}" ]] || return 1
    while IFS= read -r tag; do
        [[ -n "${tag}" ]] || continue
        if orcan_git_tag_newer "${tag}" "${current}"; then
            printf '%s\n' "${tag}"
            return 0
        fi
    done < <(orcan_git_list_release_tags)
    return 1
}

orcan_git_fetch_origin() {
    orcan_require_git
    if [[ ! -d "${ORCAN_ROOT}/.git" ]]; then
        orcan_die "ORCAN_ROOT is not a git checkout: ${ORCAN_ROOT}"
    fi
    orcan_info "fetching origin (tags + branches)…"
    # Prune deleted public release tags too. Otherwise an install that once
    # fetched a retracted tag can keep offering it to upgrade/downgrade even
    # after it no longer exists on origin.
    git -C "${ORCAN_ROOT}" fetch --tags --prune --prune-tags origin
}

orcan_git_clear_update_hint_cache() {
    orcan_load_config 2>/dev/null || true
    rm -f "${ORCAN_CACHE_DIR:-${ORCAN_DATA:-${HOME}/.orcan}/.cache}/update-check" 2>/dev/null || true
}

# Detach HEAD on an existing local release tag (after fetch).
orcan_git_checkout_release_tag() {
    local raw="${1:-}" tag current
    tag="$(orcan_git_normalize_release_tag "${raw}")"
    if ! git -C "${ORCAN_ROOT}" rev-parse -q --verify "refs/tags/${tag}" >/dev/null; then
        orcan_die "release tag not found: ${tag} (fetched from origin?)"
    fi
    current="$(git -C "${ORCAN_ROOT}" describe --tags --exact-match 2>/dev/null || true)"
    if [[ "${current}" == "${tag}" ]]; then
        orcan_ok "already on ${tag}"
        return 0
    fi
    orcan_info "checking out ${tag}"
    git -C "${ORCAN_ROOT}" checkout --detach "${tag}"
    orcan_ok "now on ${tag} ($(git -C "${ORCAN_ROOT}" rev-parse --short HEAD))"
}

# Soft check used by orcan up (and similar) — hints at a newer *release*,
# not at origin/main. Never fails the command. Env var names/cache file
# kept as ORCAN_*UPDATE_CHECK*/update-check (unchanged) even though the
# hint now points at `orcan upgrade` — renaming them would break anyone's
# existing env config for no functional gain.
# Skip: ORCAN_NO_UPDATE_CHECK=1
# Force: ORCAN_UPDATE_CHECK=1 (ignore cache)
# Cache TTL hours: ORCAN_UPDATE_CHECK_HOURS (default 12)
orcan_maybe_hint_upgrade() {
    local cache_dir cache_file now ttl last local_tag remote_tag

    if [[ -n "${ORCAN_NO_UPDATE_CHECK:-}" ]]; then
        return 0
    fi
    if ! command -v git >/dev/null 2>&1; then
        return 0
    fi
    if [[ ! -d "${ORCAN_ROOT}/.git" ]]; then
        return 0
    fi

    cache_dir="${ORCAN_CACHE_DIR:-${ORCAN_DATA:-${HOME}/.orcan}/.cache}"
    cache_file="${cache_dir}/update-check"
    mkdir -p "${cache_dir}" 2>/dev/null || true
    now="$(date +%s 2>/dev/null || echo 0)"
    ttl=$(( ${ORCAN_UPDATE_CHECK_HOURS:-12} * 3600 ))

    if [[ -z "${ORCAN_UPDATE_CHECK:-}" && -f "${cache_file}" ]]; then
        last="$(awk -F= '/^checked_at=/{print $2}' "${cache_file}" 2>/dev/null || true)"
        if [[ -n "${last}" && "${now}" -gt 0 && $((now - last)) -lt ${ttl} ]]; then
            remote_tag="$(awk -F= '/^remote=/{print $2}' "${cache_file}" 2>/dev/null || true)"
            local_tag="$(awk -F= '/^local=/{print $2}' "${cache_file}" 2>/dev/null || true)"
            if [[ -n "${remote_tag}" && -n "${local_tag}" ]] \
                && orcan_git_tag_newer "${local_tag}" "${remote_tag}"; then
                orcan_warn "upgrade available: ${remote_tag} (you have ${local_tag}) — run: orcan upgrade"
            fi
            return 0
        fi
    fi

    local_tag="$(orcan_git_local_release_tag 2>/dev/null || true)"
    remote_tag="$(orcan_git_remote_latest_release_tag 2>/dev/null || true)"

    if [[ -n "${local_tag}" || -n "${remote_tag}" ]]; then
        printf 'checked_at=%s\nlocal=%s\nremote=%s\n' \
            "${now}" "${local_tag}" "${remote_tag}" > "${cache_file}" 2>/dev/null || true
    fi

    if [[ -z "${local_tag}" || -z "${remote_tag}" ]]; then
        return 0
    fi
    if orcan_git_tag_newer "${local_tag}" "${remote_tag}"; then
        orcan_warn "upgrade available: ${remote_tag} (you have ${local_tag}) — run: orcan upgrade"
    fi
}

# orcan update — dev channel: fast-forward the checkout to origin/main.
# No release/tag involved; use `orcan upgrade` for that.
orcan_git_update() {
    local current
    orcan_git_fetch_origin
    (
        cd "${ORCAN_ROOT}"
        orcan_info "fast-forward origin/main"
        git checkout main 2>/dev/null || git checkout -B main origin/main
        git pull --ff-only origin main
        current="$(git rev-parse --short HEAD)"
        orcan_ok "on main @ ${current}"
    )
    orcan_git_clear_update_hint_cache
}

# orcan upgrade — release channel: newest release tag (default), or an
# explicit --to VERSION pin (up or down).
orcan_git_upgrade() {
    local channel="${1:-release}"
    local target="${2:-}"
    local tag

    orcan_git_fetch_origin

    (
        cd "${ORCAN_ROOT}"

        if [[ "${channel}" == "to" ]]; then
            orcan_git_checkout_release_tag "${target}"
            return 0
        fi

        tag="$(orcan_git_latest_release_tag || true)"
        if [[ -z "${tag}" ]]; then
            orcan_die "no release tags (vX.Y.Z) found — try: orcan update (dev/main)"
        fi
        orcan_git_checkout_release_tag "${tag}"
    )
    orcan_git_clear_update_hint_cache
}

# One step older than the current release, or an explicit older --to tag.
orcan_git_downgrade() {
    local target="${1:-}"
    local current tag

    orcan_git_fetch_origin

    (
        cd "${ORCAN_ROOT}"

        if [[ -n "${target}" ]]; then
            tag="$(orcan_git_normalize_release_tag "${target}")"
            current="$(orcan_git_local_release_tag 2>/dev/null || true)"
            if [[ -n "${current}" ]] && orcan_git_tag_newer "${current}" "${tag}"; then
                orcan_die "${tag} is newer than ${current} — use: orcan upgrade --to ${tag}"
            fi
            orcan_git_checkout_release_tag "${tag}"
            return 0
        fi

        current="$(orcan_git_local_release_tag 2>/dev/null || true)"
        if [[ -z "${current}" ]]; then
            orcan_die "not on a release tag — use: orcan downgrade --to vX.Y.Z"
        fi
        tag="$(orcan_git_previous_release_tag "${current}" || true)"
        if [[ -z "${tag}" ]]; then
            orcan_die "no older release than ${current}"
        fi
        orcan_info "downgrade ${current} → ${tag}"
        orcan_git_checkout_release_tag "${tag}"
    )
    orcan_git_clear_update_hint_cache
}

orcan_git_print_update_steps() {
    orcan_info "Run orcan sync if the update changes settings."
    orcan_info "Run orcan build if installed tools or image files changed."
    orcan_info "Update guide: https://akyther.github.io/orcan/latest/guides/workflows/#upgrade-downgrade-orcan"
}
