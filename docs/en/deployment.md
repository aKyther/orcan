# Deployment

For installing Orcan on your computer, follow [Installation](getting-started/installation.md).
This page describes how maintainers publish the documentation site.

## Documentation site (versioned, mike)

Docs use [mike](https://github.com/jimporter/mike) + Material’s version selector.

| Alias / version | Meaning | Typical URL |
| --- | --- | --- |
| `latest` | Rolling tip of `main` — default landing page | https://akyther.github.io/orcan/latest/ |
| `X.Y.Z` | Documentation snapshot published for a release | `/X.Y.Z/` |
| Legacy calendar alias | Existing alias kept for older documentation | `/26.3/` |
| `/` | Redirects to default alias (`latest`) | https://akyther.github.io/orcan/ |

The `latest` alias follows documentation changes on `main`. Release snapshots
are published separately through the [Release process](development/release.md).

### What publishes what

| Git event | Docs action |
| --- | --- |
| Run the Release workflow for `vX.Y.Z` | Publish the `X.Y.Z` snapshot |
| Push documentation changes to `main` | Update `latest` and set it as the default |
| Pull request with documentation changes | Build and check the docs |

CI `docs-dev` and Release share concurrency group `docs-gh-pages` so they do not push the branch at the same time. `docs-mike.sh` also re-fetches `gh-pages` before each deploy and retries on push rejection.

### Local mike helpers

```bash
DOCS_MIKE_PUSH=0 make docs-mike-release   # VERSION → local gh-pages only
DOCS_MIKE_PUSH=0 make docs-mike-latest
./scripts/repository/docs-mike.sh list
```

Use `DOCS_MIKE_PUSH=1` (default in CI) to push `gh-pages`.

### Pages settings

GitHub → Settings → Pages → Deploy from branch → **`gh-pages`** / `(root)`.

Do **not** use orphan wipe deploys; mike keeps all versions on that branch.

### Version navigation

- **Docs version dropdown** — lists `latest`, SemVer folders, and their `YY.Q` aliases from
  [versions.json](https://akyther.github.io/orcan/versions.json). Works on
  GitHub Pages **and** on local `mkdocs serve` (fetches the published JSON).
  Keeps the current page path when switching (e.g. Installation → same page on `2.0.0`).
- **`vX.Y.Z` chip** — product SemVer from `extra.orcan_version`; links to Changelog.

Nested pages keep their relative links under `/latest/` and `/X.Y.Z/`.

If a page is missing in an older version, you may land on a 404 or that version’s home — there is no smart cross-version remap.

## See also

- [Quick start](getting-started/quickstart.md)
- [Release process](development/release.md)
- [Docker reference](reference/docker.md)
- [Releases on GitHub](https://github.com/aKyther/orcan/releases)
