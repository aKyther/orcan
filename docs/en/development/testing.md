# Testing

## Local workflow

1. For an ordinary edit, run `uv run --no-project make test-fast` or the
   focused `make test-host TEST_ARGS="tests/host/TEST.py --tb=short"`.
   Add `make validate` for script and configuration checks. Neither builds an
   image. Some host integration tests use subprocesses or Docker Compose.
2. For cross-repo integration, record both `git rev-parse HEAD` values and run
   Studio's opt-in real bridge check with `--orcan /absolute/path/to/bin/orcan`
   selecting the intended Orcan checkout. It drives a disposable named
   instance without Docker or live configuration writes. For host-side
   contracts alone, run the focused `test_studio_probe.py` and
   `test_studio_settings.py` host tests.
3. For image or terminal changes, build and smoke a dedicated preview as
   described below. Keep the image tag and the revision in the verification
   report. A preview is an Orcan image with development settings and a
   checkout-mounted Cockpit. It does not certify the full default agent
   profile or prove the image's baked Cockpit matches the checkout.

### Build and smoke a selected preview

Run on Linux with Git, uv, Python, Docker with Compose, and a Docker daemon that
can bind the checkout's canonical path. Use a clean checkout at the intended
revision. The example uses a daemon-visible scratch directory and a tag scoped
to one run.

```bash
mkdir -p "$PWD/.orcan-dev-ux"
run_root=$(mktemp -d "$PWD/.orcan-dev-ux/workflow.XXXXXX")
run_id=$(printf '%s' "${run_root##*.}" | tr '[:upper:]' '[:lower:]')
export ORCAN_PREVIEW_ROOT="$run_root"
export ORCAN_PREVIEW_IMAGE="orcan:verify-$run_id"
export ORCAN_PREVIEW_INSTANCE="verify-$run_id"
export ORCAN_PREVIEW_PROJECT="orcan-verify-$run_id"
export ORCAN_PREVIEW_BIND=127.0.0.1
unset ORCAN_PREVIEW_PORT
export ORCAN_PREVIEW_INSTALL_CLAUDE=0   # Codex-only preview

uv run --no-project ./scripts/dev/orcan-preview --help
uv run --no-project ./scripts/dev/orcan-preview build
docker image inspect "$ORCAN_PREVIEW_IMAGE" --format '{{.Id}} {{json .Config.Labels}}'
uv run --no-project ./scripts/dev/orcan-preview start --port auto
make dev-doctor
make dev-smoke
make dev-stop
```

The preview fixture is kept under `$run_root` and the tagged image stays in Docker after
`dev-stop`. If interrupted after startup, run `make dev-stop` with the same
selectors. `dev-smoke` requires a healthy running preview and performs no
build, so a failed smoke can be rerun against the same image. Each run uses
its own temporary Cockpit restore state while testing reconnect.
`dev-test` is an
optional lifecycle test with its own named stack and a prerequisite on the
default `orcan:dev-ux` tag. If it reports SKIP, no real smoke ran.

| Intent | Preview | Public product builder |
| --- | --- | --- |
| Reuse an existing artifact | `orcan-preview start` starts the selected tag and builds only if missing | `orcan build` reuses a completed image on matching build inputs |
| Explicit rebuild with layer cache | `orcan-preview build` builds without starting or recreating a container | `orcan build --force` bypasses Orcan's reuse check |
| Rebuild without cached layers | `orcan-preview build --no-cache` | `orcan build --no-cache` |

Use the preview commands from `scripts/dev/`. The public builder also updates
the default and version tags, even when a custom image is selected. Use it on
a separate Docker daemon/context if those aliases must stay untouched.
`--no-cache` asks Docker to bypass cached build layers. It does not delete
cache data or guarantee new base image pulls.

For a terminal and runtime smoke without SDK coverage, use a fresh set of
the preview selectors above and build a Codex-only image with the optional
JVM, Go and Rust tools disabled. This still uses the repository Dockerfile.
The reduced profile leaves more room for image export on a constrained
worker. After the build, verify the tag in the current Docker context before
starting the preview.

```bash
revision=$(git rev-parse HEAD)
args=(--build-arg INSTALL_CODEX=1)
for component in CURSOR CLAUDE GEMINI COPILOT GO RUST JAVA GRADLE MAVEN KOTLIN SCALA SBT; do
    args+=(--build-arg "INSTALL_$component=0")
done
docker build --tag "$ORCAN_PREVIEW_IMAGE" \
    --label "dev.orcan.preview.commit=$revision" \
    --build-arg "ORCAN_VERSION=$(cat VERSION)" \
    --build-arg "USER_UID=$(id -u)" --build-arg "USER_GID=$(id -g)" \
    "${args[@]}" .
```

An interrupted export can leave a tag visible in `docker image inspect`.
Record the build exit status, then use the isolated startup and PTY smoke
to verify that the tagged artifact runs. If inspection fails, stop this lane.
The preview's normal missing-image fallback would build with the optional
SDKs enabled.

```bash
docker image inspect "$ORCAN_PREVIEW_IMAGE" --format '{{.Id}}' &&
    uv run --no-project ./scripts/dev/orcan-preview start --port auto
```

Once the preview is running, use the same `dev-doctor`, `dev-smoke` and
`dev-stop` commands as above.

### Verify a release before rollout

1. Record the Orcan and Studio revisions. Run the focused host checks and
   the [Studio bridge procedure](https://github.com/aKyther/orcan-studio/blob/main/docs/development.md#opt-in-check-against-the-real-orcan-bridge).
2. Run `orcan build --check-space`. Use the isolated preview above to check
   the source revision. To certify a production image, build and test the
   chosen production profile and tag on a worker with sufficient capacity.
   If your check uses a retained image with selected source files copied into
   a disposable container, record the base image and source revision separately.
   That evidence covers the exercised paths on the retained image.
3. On the disposable instance, save an ordered layout that includes
   `documenter-2` and Sync. Open a new session and check the tab order, then
   launch an agent in the documenter tab. Reattach to an existing session
   and check that its tabs retain their names and order.
4. Check the managed handoff rule in the regenerated workspace instructions.
   Use [exact tab delivery](../guides/settings.md#agent-review) in the
   disposable session, and verify any custom instructions are still present.
5. Exercise a tool mount using a synthetic file. Confirm its path and access
   with the startup plan and in the container, then check the v1 probe reports
   only authored metadata. A changed bind needs Sync and container recreation.
   Use a separate profile with synthetic hosts for any GitHub auth regression.
6. Record the actual platform and startup point. Track full/cold builds,
   native Studio, and Windows/WSL checks separately when they cannot run.
   Schedule any live regeneration or recreation after active work is saved.

### Roll out diagnostics and establish a pair baseline

Use this checklist on the Orcan host after approving the selected build and
scheduling time to recreate the instance.

1. Record the source revision, image tag and ID, platform, installed client
   versions, and tool profile. Keep the current image under a dedicated
   rollback tag before changing the configured image. Verify that both tags
   resolve to the recorded IDs. Keep evidence for cached, cold, and reduced
   builds with the profiles they actually exercised.
2. Save work and finish active jobs. Back up the authored configuration and
   the private state under `ORCAN_DATA/diagnostics/named/NAME` or
   `ORCAN_DATA/diagnostics/unnamed` for the unnamed instance. Stop the
   selected instance with `orcan --instance NAME down` before copying the
   whole state directory so the snapshot includes any SQLite sidecars.
   Keep the backup private. An older image may reject a newer diagnostics
   schema. Restore the matching state snapshot or give the rollback image a
   separate state directory.
3. Open `orcan --instance NAME settings`, choose the verified image, and
   enable **Diagnostics dashboard**. Enable **Collect local interactive
   agent usage** separately if needed. Save, run `orcan --instance NAME sync`,
   and inspect `orcan --instance NAME up --plan` for the image, instance and
   loopback port. After the stop, use `orcan --instance NAME up` to apply the
   selected settings. Use the same selector throughout. For the unnamed
   instance, omit `--instance NAME` throughout.
4. From the host, run
   `orcan --instance NAME plugins doctor --plugin diagnostics`.
   Verify the dashboard opens on its recorded loopback URL and shows a
   fresh sample and runtime marker. With interactive collection enabled,
   open **Messages and measured input** and check its interactive readiness.
   After an authorized user signs in with their own account, have them start
   one fresh or resumed terminal client for each enabled provider and run
   one small interaction. Check for an observed client, pane and conversation.
   Keep the isolated synthetic test results separate from these real-account
   observations.

Start the first baseline at the recorded deployment marker after the
readiness check. Use a seven-day UTC window for one configured workspace,
one coder and one reviewer. Keep the request mode and reviewer count fixed.
Record the start and end, runtime version and image, reviewed revisions,
result count, comparable time to first result, known time to delivery,
failed or pending attempts, and explicit retries. A manually confirmed
submission has unknown delivery time. Use the same filters and window
length for a later version, and retain sample counts so low-volume weeks
are visible.

Record which managed invocations reported usage and which interactive
launches produced measurements. Inspect interactive observations by
conversation or pane and treat each grouping as a view of the same data.
Keep cache reads and new input separate, keep missing counts and timings
unknown, and record any collection outage. A retry of a saved result is
a delivery attempt. Message bytes and interactive token observations
measure separate activity. A release fixture with synthetic usage does
not establish a real-use baseline.

### Diagnose build failures

Run `./bin/orcan build --check-space`, `docker context show`,
`docker buildx inspect` and
`docker info --format '{{.Name}} {{.DockerRootDir}} {{.Driver}}'` on the same
client used to build. Identify the selected builder, driver and worker. If
you have access to that daemon host, check available blocks and inodes with
`df -h` and `df -i` on the Docker root and the actual worker content and
snapshot locations. A client-side source filesystem measurement or an
unknown daemon result does not establish available builder space. On a
containerd-backed worker, the snapshot and content stores may occupy a
different filesystem from Docker's reported root.

Classify `no space left on device` as a capacity failure and record the
failing build step, builder, and observed filesystem or unknown. A passing
preflight does not predict peak compile or snapshot use. Keep the working
artifact and caches, and defer a cold rebuild to a worker with enough
capacity. Diagnose a compiler, test or dependency failure at the reported
step separately.

## Host checks (fast — CI)

Install `uv` before running host tests. `make test-host` automatically loads
`requirements-test.txt` into a uv-managed environment, then runs Pytest and the
release checks. It does not need global Python packages and does not modify the
checkout's `.venv` or create a project lockfile.
Runs that include Cockpit tests also load the Cockpit package and its runtime
dependencies so PTY tests run in the same suite.

The root `pyproject.toml` contains tool settings only. Use `uv run --no-project`
for ad hoc commands from the repository root. A root `uv.lock` produced by a
plain `uv run` is a local artifact and is ignored. Dependency lockfiles remain
tracked separately in `plugins/cockpit/uv.lock` and `plugins/redis/uv.lock`.

```bash
make validate
make test-host
make docs-check
```

| Target | What it does |
| --- | --- |
| `make validate` | Required files, shell/Python syntax, pyproject version, product-name, Compose `config` if Docker is up |
| `make test-host` | Pytest host tests for config I/O, `apply-config`, version / release check, preview script checks |
| `make format` / `make format-check` | Apply / verify Ruff formatting for host helpers, cockpit, and host tests |
| `make docs-check` | Strict MkDocs build + product-name check |

## Fast development loop

Run the smallest relevant check while editing. Full host tests remain the
default for `make test-host` and CI; CI collects coverage in that same run,
not a second execution of the suite.

```bash
make test-fast
make test-host TEST_ARGS="tests/host/test_named_instances.py -k registry"
make test-integration
make test-host TEST_ARGS="--durations=20"
```

`test-fast` excludes explicitly marked integration tests, classes and modules.
Use `@pytest.mark.integration` or `pytestmark = pytest.mark.integration` for
Git/CLI, PTY or network operations, including those in imported fixtures/helpers.
Unmarked tests cannot launch subprocesses: an autouse fixture rejects `Popen`
and asks for a mocked boundary or an integration marker. Imports alone no longer
determine selection. These modes are developer shortcuts, not replacements
for full CI. `TEST_ARGS` also accepts pytest paths, node IDs and `-k` filters;
it applies to `test-host`, `test-fast`, `test-integration` and `test-coverage`.

The host test runner gives pytest a private directory under `/tmp` and removes
it when the runner exits. This lets `tmp_path` fixtures represent project
folders and startup settings when Orcan's tool environment places `TMPDIR`
under `/var`. To keep fixture files for diagnosis, pass your own unique
`--basetemp` in `TEST_ARGS`.

```bash
orcan_test_base=$(mktemp -d /tmp/orcan-host-tests.XXXXXX)
make test-host TEST_ARGS="tests/host/test_up_plan.py --tb=short --basetemp $orcan_test_base"
```

Pure worktree contracts live in `test_git_worktrees.py`. Real Git operations in
`test_git_worktrees_integration.py` use a separate copy of the test repository.
Reuse `git_repo_factory` for an empty repository and
`committed_git_repo_factory` when you need an initial commit.

Orcan retains tests for the `orcan studio …` host bridge. Desktop UI, Tauri,
Rust and browser checks live in the
[Orcan Studio repository](https://github.com/aKyther/orcan-studio).

Default CI coverage measures the test process, not helper subprocesses. All tests
still run, including real CLI operations. For an accurate extended diagnostic:

```bash
make test-coverage-subprocess TEST_ARGS="tests/host/test_studio_probe.py"
```

This explicit mode enables Python subprocess startup instrumentation and combines
per-process data after the suite. It adds overhead; do not add another full run
to CI. Child commands keep their working directories;
reports are collected in the checkout even for tests running in temporary folders.
Separately installed Python interpreters without coverage and killed processes
may not contribute. Inline Python version/PATH discovery is not instrumented.
Normal `test-host`/`test-fast` do not enable instrumentation.

## Smoke tests (Codex selection — local)

```bash
make test
```

Runs `tests/smoke/test-container.sh` after `orcan build --agent codex`. It asserts the selected manifest and Codex CLI. Not run in CI (image build is too heavy).

## Maintainer previews (`scripts/dev/`)

Checkout-local helpers under `scripts/dev/`. They are **not** the public `orcan` CLI. Prefer the thin `make dev-*` wrappers so the developer testing workflow is easy to discover without disturbing an installed daily Orcan stack.

### Full developer browser environment — `orcan-preview`

Isolated Docker stack from **this** checkout: own image, Compose project, home/data, ttyd port, and container. Does not replace `orcan:latest` or touch `~/.config/orcan`.

```bash
make dev-start                           # build only if missing + start
# open http://127.0.0.1:17681
make dev-restart                         # fast refresh from checkout source
make dev-status
make dev-doctor                          # isolation + health + HTTP + checkout cockpit
make dev-smoke                           # real Textual + tmux PTY
make dev-a11y                            # keyboard/focus/axe (+ 480x320 viewport)
make dev-visual                          # Chromium screenshot regression (900x700 / compact)
make dev-test                            # separate real-Docker lifecycle; orcan-1 unchanged
make dev-checklist                       # print pre-merge automated + manual browser checks
make dev-shell                           # shell inside isolated preview
make dev-enter                           # isolated developer launcher
make dev-stop                            # keep image/cache
make dev-reset                           # stop + delete default fixture state
```

| Make target | Script command | Role |
| --- | --- | --- |
| `dev-start` | `start [--port PORT\|auto]` | Start; build only when the image is missing; choose a free default port |
| `dev-restart` | `restart [--port PORT\|auto]` | Refresh cockpit directly from checkout and recreate; wait until healthy |
| — | `rebuild [--no-cache]` | Full image rebuild for Dockerfile, rootfs, or dependency changes |
| `dev-status` | `status` / `url` | Health + URLs |
| `dev-doctor` | `doctor` | Docker, isolation identity, health, HTTP, checkout bind, cockpit from checkout |
| `dev-visual` | — | Chromium screenshot regression (`dev-ux.spec.js`; needs healthy preview) |
| `dev-visual-update` | — | Intentionally replace screenshot baselines after review |
| `dev-a11y` | — | Tab/focus, no overflow, axe serious/critical, tiny `480x320` (`dev-a11y.spec.js`) |
| `dev-logs` | `logs` | Follow container logs |
| `dev-shell` | `shell` | `orcan enter --shell` in the preview container |
| `dev-enter` | `enter` | Isolated developer launcher |
| `dev-stop` | `stop` | Compose down (isolation-checked) |
| `dev-checklist` | `checklist` | Pre-merge Make targets + manual browser flow (viewports, axe, Alt/resize) |
| `dev-reset` | `reset` | Stop and remove **default** `.orcan-dev-ux/` only |
| `dev-test` | — | Separate uniquely named stack; assert `orcan-1` unchanged |
| — | `check` | Validate generated config/env; no Docker |

Defaults (overridable):

| Item | Default |
| --- | --- |
| Fixture root | `.orcan-dev-ux/` (gitignored) under the checkout |
| Image | `orcan:dev-ux` |
| Container | `orcan-dev-ux` |
| Compose project | `orcan-dev-ux` |
| Host ttyd port | `17681` |
| Bind | `127.0.0.1` (loopback only); set `ORCAN_PREVIEW_BIND=0.0.0.0` explicitly for a LAN test |
| Scenario | `busy` |

Set `ORCAN_PREVIEW_SCENARIO` (or edit the saved `settings.json`) to choose the
`orcan.config.json` fixture that `write_fixture` generates:

| Scenario | Fixture written to `orcan.config.json` |
| --- | --- |
| `busy` | Default — one `dev-ux` workspace, the checkout as its only project, 3 windows |
| `empty` | One bare `scratch` workspace, single window — the near-empty cockpit |
| `long-names` | Overlong workspace and project names plus a second project, to test rail wrapping / clipping |

The next `start`/`restart` applies a changed scenario. If a saved/default port
is occupied, preview chooses the next free port; an explicitly requested busy
port fails instead. Mutating operations use a lock. Cockpit Python is loaded
directly from the checkout, so normal UX changes need only the fast `restart`;
use `rebuild` after Dockerfile, rootfs, lockfile, or dependency changes. The
image records its source commit and dirty state, displayed after startup.

Isolation guards require an explicit developer image tag and refuse Orcan's
latest and version aliases, port `7681`, Compose project `orcan`, instance
`1`, and the default live home. `reset` refuses any non-default
`ORCAN_PREVIEW_ROOT`.

`make dev-test` starts an additional uniquely named container, checks health,
HTTP, checkout path parity, Textual, and the real tmux PTY, removes it, and
confirms that the `orcan-1` ID did not change.

`make dev-visual` / `make dev-a11y` require a healthy preview (`orcan-preview doctor`
runs first). They use an isolated Playwright container
(`mcr.microsoft.com/playwright:v1.55.0-noble` by default; override with
`ORCAN_PLAYWRIGHT_IMAGE`), install `@playwright/test` + `@axe-core/playwright`
under `.orcan-dev-ux/playwright-node/`, and write failure artifacts under
`.orcan-dev-ux/artifacts/playwright/`. Override the target URL with
`ORCAN_DEV_UX_URL` if needed. Screenshot baselines live next to
`tests/browser/dev-ux.spec.js-snapshots/`.

`make dev-checklist` prints the **Before merge (automated)** list
(`dev-doctor`, `dev-smoke`, `dev-a11y`, `dev-visual`, `dev-test`) plus the
manual browser flow (F4/F1, workspace details, Enter selection, Alt+1…9, resize, compact `900x700`, tiny
`480x320`, axe). The accessibility suite also asserts Tab reaches the terminal
and that a `480x320` viewport keeps the xterm usable.

!!! warning
    The preview is a writable terminal and binds only to `127.0.0.1` by default.
    Use `ORCAN_PREVIEW_BIND=0.0.0.0` only for a deliberate LAN test; it is not
    saved for later runs. Then run `make dev-stop`. `make dev-test` always removes its separate temporary stack
    and state when it finishes, including after a failure.

### Fast tmux chrome — `terminal-ui-preview`

No Docker. Spins an **isolated tmux server** (private socket) from `docker/rootfs/etc/tmux/` in the checkout. Your normal Orcan tmux is untouched.

```bash
./scripts/dev/terminal-ui-preview              # attach; exit/detach cleans up
./scripts/dev/terminal-ui-preview --check      # assert status=2, 3 windows; no attach
./scripts/dev/terminal-ui-preview --size 140x40
```

Inside the preview: prefix **C-Space**; **C-Space r** reloads UI files from the checkout. Gallery windows exercise short/long tab titles and tiled panes.

Prefer this for status-bar / keybinding / layout edits. Prefer `orcan-preview` when you need ttyd, launcher/cockpit, or a real image build.

Host tests: `tests/host/test_orcan_preview.py`, `tests/host/test_terminal_ui_preview.py`.
Cockpit smoke (inside preview): `plugins/cockpit/smoke/test-cockpit-tui.py` via `make dev-smoke`.
Browser: `tests/browser/dev-ux.spec.js` (`make dev-visual`), `tests/browser/dev-a11y.spec.js`
(`make dev-a11y`). Lifecycle isolation: `tests/integration/test-dev-ux.sh` (`make dev-test`).

## Path parity

```bash
make test-path-parity
```

Needs Docker and the host socket. Skips cleanly if unavailable. Not run in CI.

## CI

The CI workflow runs repository validation, Python format checks, host tests
with coverage, and executor queue tests. Changed paths decide whether it also
builds the docs or builds and scans a local Docker image. Unknown change sets,
manual runs and scheduled runs select both checks. The rules are tested in
`test_ci_scope.py`.

Container smoke tests, path-parity tests and the developer preview checks run
locally when their respective areas change. See [Deployment](../deployment.md)
for documentation publication.

## See also

- [Development overview](overview.md)
- [Terminal UI](../guides/terminal-ui.md)
- [Release process](release.md)
- [Makefile](../reference/makefile.md)
- [Path parity](../concepts/path-parity.md)

## Executor cockpit and chart checks

`uv run --project plugins/cockpit --locked python plugins/cockpit/smoke/test-cockpit-jobs.py`
checks the Jobs sheet with a fake executor, without touching a user tmux session.
`uv run --project plugins/redis --locked pytest plugins/redis/tests` covers admission races,
lane leases, timeouts, compact history and chart aggregations.

With local Playwright/Chromium and its system libraries available, run
`NODE_PATH="$PWD/.orcan-dev-ux/playwright-node/node_modules" node plugins/redis/smoke/executor-dashboard.js`.
It creates synthetic SQLite data and a temporary loopback server, checks chart
rendering, tables, details, period changes and a narrow viewport, then removes its
own fixtures. It does not connect to a live executor or Codex session. A screenshot
is written to `/tmp/orcan-executor-dashboard.png`; override with
`ORCAN_DASHBOARD_SCREENSHOT`. Missing browser libraries are an environment failure,
not a passing browser test. The committed `cockpit-executor-final` profile runs
host/executor tests, the fake cockpit smoke, JavaScript syntax and strict docs.

Redis communication tests run an isolated Redis process over a private temporary
Unix socket (when `redis-server` is installed), verify health and stream persistence
across a graceful AOF restart, and clean up that process only. This is not a claim
about crash-loss guarantees. Recovery tests use a real child process inheriting
an execution lock to prove that recovery refuses an active child. Other tests
cover partial publication, durable outbox replay, stale/coalesced samples and
sanitized connection failures. No live broker is restarted.


## Native tmux latency

From the checkout on Linux with tmux installed, compare a baseline and
two hidden windows producing terminal output. Run each several times
under similar host load.

```bash
uv run --no-project python scripts/dev/tmux-latency.py --samples 100
uv run --no-project python scripts/dev/tmux-latency.py --samples 100 --writers 2
```

The script loads the repository settings on a temporary private tmux server
with a 120×30 pseudo-terminal. It measures each keystroke until the probe's
response reaches the PTY. Compare JSON `p50_ms`, `p95_ms`, `p99_ms` and the
maximum `p100_ms`. This excludes screen rendering, network and Docker attach.
The optional `--workers 1` adds a busy CPU loop. Use it only with spare
capacity. `--nice 10` increases the nice value of synthetic generators only.
They share system resources with other sessions.

### Workspace menu and session switching

Use `--menu N` to time **Ctrl+Space w** with N configured workspaces,
two of them live, plus N/5 live synthetic Reviews. Run from a writable
checkout on an executable filesystem. The temporary helper uses the
checkout's runtime modules. No user sessions or configuration are needed.

```bash
for n in 5 20 50 100; do
  for writers in 0 2; do
    python3 -B scripts/dev/tmux-latency.py --menu "$n" --samples 20 --writers "$writers" --nice 5
  done
done
```

After two warm-ups, `open` measures the prefix and key through the last
menu action reaching the PTY. `switch` measures pressing 1 or 2 until the
other live pane's marker arrives. Top-level timings measure key echoes
after navigation. All three use the requested sample count and nearest-rank
percentiles. Compare repeated runs under similar load. Avoid timing gates
in CI. Keep loaded runs within the generators' 30-second lifetime.

### Cargo profile comparison

To measure typing during compilation, pass the **installed toolchain’s bin
directory** containing real Cargo and rustc executables. Use a Linux machine
with spare CPU and at least 256 MiB free in `/tmp`. This is opt-in. The six
builds run one at a time and share CPU and memory with other work.

```bash
python3 -B scripts/dev/tmux-latency.py --cargo-bin /path/to/toolchain/bin
```

The script generates eight Rust libraries with no dependencies. It runs
`cargo build --workspace --offline --quiet` through the checkout’s project
wrapper, first Normal, Balanced, Interactive and then in reverse. Each trial
uses a new temporary home, config, Cargo home, managed runtime, target and
private tmux server. Debug info and incremental compilation are off. The
script removes each temporary tree before starting the next trial. It leaves
machine caches warm.

Each JSON line reports the observed nice value and Cargo jobs environment
(`null` leaves parallelism to Cargo), build wall time and child CPU seconds.
Only complete key-to-PTY round trips inside the leased build command count.
This excludes workspace discovery and includes Cargo startup and shutdown.
The probe pauses 10 ms after each response during builds and 30 ms in the
synthetic benchmark. Compare the sample counts and p50/p95 in both orders.
Record CPU affinity, quota and concurrent load when available. Small samples
and shared CPU throttling can change the tails. A single pair of runs cannot
establish a latency improvement.

## Cockpit responsiveness

The deterministic regression blocks discovery, Git details and brief reads while
checking that input works, repeated refreshes share one read, obsolete results
are ignored and Escape closes the brief. It never attaches to a user's tmux.

```bash
./tests/host/run.sh plugins/cockpit/tests/test_cockpit_probe.py plugins/cockpit/tests/test_cockpit_paint_skip.py
PYTHONPATH=docker/rootfs/usr/local/lib uv run --project plugins/cockpit --locked python plugins/cockpit/smoke/test-cockpit-responsiveness.py
```

`plugins/cockpit/smoke/cockpit-load.py` adds a finite real PTY/private-tmux benchmark.
It generates terminal output and synthetic slow metadata, then adds a busy child
process. Each case runs for four seconds by default (`--seconds 1..30`). JSON
reports sent/acknowledged/pending keys, nearest-rank p95/max key-to-ACK latency,
event-loop lag, read-callback duration and received bytes. Pending keys must be
reported alongside latency: a missing ACK is not a fast response. This headless
harness does not measure ttyd, browser rendering or network latency.

Run heavy cases in a capped disposable container with an existing compatible
Orcan image. Resolve checkout paths before Docker bind mounts. No user home,
Docker socket or live tmux server is mounted; the image is not rebuilt or restarted.

```bash
repo=$(pwd -P)
docker run --rm --cpus=0.5 --memory=512m --pids-limit=128 --network=none \
  --tmpfs /tmp:rw,size=128m \
  --entrypoint /opt/orcan/plugins/cockpit/.venv/bin/python \
  --mount "type=bind,source=$repo/cockpit/src,target=/source/cockpit/src,readonly" \
  --mount "type=bind,source=$repo/docker/rootfs/usr/local/lib/orcan,target=/source/orcan,readonly" \
  --mount "type=bind,source=$repo/plugins/cockpit/smoke/cockpit-load.py,target=/load-test.py,readonly" \
  -e PYTHONPATH=/source/cockpit/src:/source -e HOME=/tmp \
  orcan:latest /load-test.py --seconds 4
```

Compare the same image, CPU quota, duration and harness on both revisions.
Repeat noisy cases before drawing conclusions; a short run is a diagnostic,
not a performance guarantee. Check a normal CPU budget as well as the deliberately
restricted 0.5-CPU case. Do not add machine-specific latency thresholds to CI;
the deterministic blocked-read regression supplies the stable acceptance check.
