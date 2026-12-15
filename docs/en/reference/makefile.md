# Makefile (maintainers)

Run `make help` in the Orcan source checkout for the list of targets. For
using Orcan with your projects, see the [CLI reference](cli.md).

| Task | Where to start |
| --- | --- |
| Check a source change | `make validate` and the focused targets in [Testing](../development/testing.md) |
| Write or preview docs | `make docs-check` and `make docs-serve` |
| Publish versioned docs | [Deployment](../deployment.md) |
| Prepare a version tag or release | [Version tags and releases](../development/release.md) |

## Developer environment

Use `make dev-*` targets to test the terminal and browser interface in an
[isolated preview](../development/testing.md#maintainer-previews-scriptsdev).
Run `make dev-checklist` for the checks to run before submitting a change.

## Optional private registry

Maintainers can use `make registry-show` to see image names and
`make registry-login` to sign in to a configured registry. See
[Docker and Compose](docker.md#optional-private-registry) for the image
commands. Configure the registry under `registry` in `orcan.config.json`.
