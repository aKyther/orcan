# GitHub

Provide authentication for the selected GitHub hostname.

## Configuration and activation

Configuration: `orcan.config.json` → `plugins.github`. The package's
`plugin.json` defines its fields, defaults, aliases and conflicts. Use
`orcan settings` to choose defaults; CLI flags override only one start.

Flags: `--github`, `--with-github`.

## Operating rules

Disabled by default. Validate hostname, resolve authentication before stopping the current container, and generate an overlay containing variable references only.

## Authentication and data

Matching process token, then gh auth token for exactly the selected hostname. No token is saved to JSON or logs.

### Persist logins inside Orcan

In Settings, enable GitHub and **Persist a private file-backed gh login for
this instance**, or set `"file_profile": true` in `plugins.github`. Save,
Sync, and recreate the container with an Orcan image that supports this mode.
Choose an image built for the host user's UID. On WSL, keep the instance home
on the selected distribution's Linux filesystem so private modes are enforced.

Inside Orcan, sign in once for each hostname you use:

```bash
gh auth login --hostname github.com --insecure-storage --git-protocol ssh --skip-ssh-key
gh auth login --hostname github.example.com --insecure-storage --git-protocol ssh --skip-ssh-key
```

GitHub CLI stores tokens as plaintext in a private directory under the
selected instance home (`auth/github`). Orcan mounts that directory writable
into the container. Treat its files as credentials when making backups.
The profile survives normal container recreation. An existing container-only
or host login stays in its own store. Reauthenticate in the new profile to
start using it. One account per hostname is active at a time.

The file profile clears the inherited GitHub token aliases and hostname
default for its `gh` commands. `gh` selects a host from the repository or
an explicit hostname. The GitHub hostname setting applies to legacy host
injection. Profile invocations use a temporary global Git configuration.
Use the SSH plugin separately for Git transport. These login examples
leave SSH keys and HTTPS Git credential helpers alone.

On the Linux host or selected WSL distribution, use
`orcan --instance NAME gh …` with gh 2.96.0 to use that same profile
explicitly. The command isolates the Linux credential backend and uses a
temporary global Git configuration. Ordinary host `gh` uses its own profile.

## Lifecycle and diagnostics

`runtime.sh` owns this package's host hooks. The shared lifecycle resolves,
validates, prepares, starts, verifies and reports. Sourcing a package performs no
external actions. `orcan plugins doctor --plugin github` reports bounded runtime
facts; it does not prove remote authentication or invoke an agent.
