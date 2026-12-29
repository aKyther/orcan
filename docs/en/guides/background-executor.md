# Background executor

You can let Orcan run long project checks in the background while you keep
working with your assistant. The optional executor sends a short report with
the result and a few failure messages. It keeps full output on disk.

## Short local checks

For quick feedback, agents use the project's normal test command with quiet
output when available. They report the scope, counts, relevant warnings and
checkout state. A reviewer independently checks the critical case and expands
coverage where needed. Project requirements still apply.

These workspace and role instructions work with Redis disabled. They do
not intercept commands or isolate concurrent edits. Use the executor for
a check against a committed revision while the checkout keeps changing.

### Optional compact JUnit output

If quiet mode still prints many passing cases, use `orcan-verify` inside a
prepared container. Check availability with `orcan-verify --help` before
choosing the command. From the Orcan source root, the pilot is also available
as `./docker/rootfs/usr/local/bin/orcan-verify` before rebuilding the image.

```bash
orcan-verify -- pytest -q tests --junitxml='{junit}'
orcan-verify --json --minimum 5 -- pytest -q tests --junitxml='{junit}'
```

The wrapper runs the trusted command in place without Redis, isolation or
reuse. It substitutes one fresh temporary report path for `{junit}`. It
discards stdout, stderr and the XML after summarizing. Keep the normal
command if you need logs, warnings or permanent reports. Choose before
running the tests to avoid repeating failed work.

Success shows passed/total, skips, initial Git state, duration and raw output
bytes. HEAD and dirty flag checks cannot detect every concurrent edit.
Failures return JSON with up to three failing case names. Use
`--failure-tail` before `--` only if the last 1024 output bytes are safe
to share on failure. A nonzero runner exit takes precedence. Reported
failures, errors, missing or invalid XML, reports over 32 MiB and too few
non-skipped cases (default one) prevent success.

## Enable the plugin

When you are ready to start Orcan, enable the executor for this start.

```bash
orcan up --with-redis
orcan executor doctor
```

To enable it by default, select **Redis / background executor** under
**Optional services** in [Settings](settings.md) and follow the steps after
saving. An existing image needs to include the executor.

Open **Jobs** in Cockpit, Orcan's terminal menu, to see recent checks. You
can also run `orcan executor url` to get the address of the read-only dashboard
on port 8765 by default. See [Dashboard settings](#dashboard-settings) for
access from another device.

## Commands for users and agents

Run `orcan executor help` on your computer, or `orcan-executor help` inside
Orcan. For a first check, follow [First verification after
startup](#first-verification-after-startup).

### Dashboard settings

Set **Dashboard bind address** and **Dashboard host port** under the Redis
plugin in Settings. The dashboard can run with the browser terminal disabled.
Existing configurations without `plugins.redis.bind` inherit the browser
terminal bind address. Set an explicit dashboard address to keep it independent
of future changes to the browser terminal.

If the dashboard is bound to all addresses, `orcan executor url` prints a
localhost URL. Use the host's address when connecting from another device.
Browser terminal authentication also protects the dashboard. Redis stays
inside the Orcan environment.

## First verification after startup

Inside Orcan, move to your project folder. Use a project with a saved Git commit
and a reviewed procedure.

1. Run `orcan-executor profiles --repo .` to see the procedures. If you have none,
   follow [Define project procedures](#define-project-procedures).
2. Run `orcan-executor submit --repo . --sha HEAD --profile PROFILE` with the
   name of a small procedure. Keep the job ID and commit identifier it prints.
3. Open **Jobs** in Cockpit or the dashboard to see when the job finishes.
4. Run `orcan-executor result JOB_ID` and check that it reports the commit you
   submitted. After reading the result, run `orcan-executor ack JOB_ID` to record
   that you read it.

This checks that Orcan can accept a job, run it against the saved commit and
return its result. For a job that cannot start, see
[Service readiness and admission status](#service-readiness-and-admission-status).

## Caller contract: keep useful evidence, leave successful output on disk

Generated workspace `AGENTS.md`/`CLAUDE.md` instruct callers to use committed
procedures and consume compact results first. Configure pytest with
`--junitxml {junit}`. For Gradle and other JVM runners, declare accurate `junit`
globs for every test task in the procedure. A custom runner should emit JUnit XML
or use a reviewed wrapper that preserves the real command exit code.

Do not hide errors with `|| true` or a pipeline that turns a failing command into
success. Check that the expected report exists and the intended test scope ran;
missing XML or zero tests is not evidence that the tests passed. Set
`"require_junit": true` on test profiles to enforce this contract. The default
`minimum_tests` is 1; set a non-negative value explicitly if a different minimum
is expected. Every declared `junit` glob must match an execution-generated or
updated report, and `{junit}` output must exist when used. Missing, unchanged or
malformed reports and insufficient test counts prevent a passed result. An empty
suite is accepted only with an explicit `minimum_tests: 0` and an existing valid
report. New Python, Java and Scala test profile templates enable `require_junit`;
existing profiles keep their policy until explicitly updated.

Successful output stays in disk artifacts. Return status, exact SHA and counters;
on failure, include bounded failure diagnostics. Read a failed-case report or a
small relevant log fragment only when the compact result is insufficient. Do not
load full logs or passed-case output after success. Non-test procedures use exit
codes. Each executed step writes a separate `steps/step-NNN.log`. Its complete
output is appended to `output.log` when the step exits, including on timeout.
A failed run also writes `diagnostics.json`: counters, structured failures and
references to JUnit files and the failed step log. The notification points to this
artifact, not to a combined log tail. If no structured failure is available, it
reports the step, outcome and exit code and explains that the step artifact must
be inspected. It does not guess which raw output lines are errors. Legacy saved
results may still contain their old log-tail diagnostics.

## Configure queues and execution budgets

Use `orcan settings` to choose the Redis/executor plugin and edit its settings without changing workspaces:

```json
{
  "plugins": {
    "redis": {
      "enabled": true,
      "split_lanes": false,
      "workers": 5,
      "max_running": 5,
      "max_pending": 100,
      "timeout_seconds": 1800,
      "retention_seconds": 3600,
      "log_limit_mb": 16,
      "artifact_limit_mb": 64,
      "detail_budget_mb": 1024,
      "redis_memory_mb": 128,
      "visibility_timeout_seconds": 86400,
      "port": 8765
    }
  }
}
```

`orcan sync` validates these values and writes the executor section into runtime JSON; host commands translate
its settings into the process environment at launch. Then recreate the container with
`orcan up`, which selects enabled plugins. `--with-redis` remains a one-start override. Sync alone does not restart
workers. Drain queued and running work before changing queue topology; already
pinned jobs retain their recorded lane and are not automatically migrated. Without
a plugin section, built-in defaults apply. Legacy top-level `executor` settings remain readable.
`orcan-executor settings` shows the effective process settings and their source.

`workers` (1..10, default 3) starts independent Celery workers on one shared queue
when `split_lanes` is false. Each worker executes one job at a time and has its own
process lock, heartbeat and log. All profiles use the shared queue in this mode,
including profiles labelled `light` or `heavy`. Set both `workers` and
`max_running` to 5 to allow five procedures to run concurrently. Queued work
from multiple sessions waits for a free worker; repository turns still apply.
`doctor` reports `configured_workers`, `ready_workers` and individual slots per
lane. One worker stopping does not clear the other workers' readiness.
Set worker counts in JSON; no `.env` file is involved.

`max_running` (1..10, default 3) is an atomic instance-wide admission cap shared by
all lanes. Workers defer capacity-blocked jobs for a later attempt without running
their procedures or consuming an execution attempt. Failed procedures are not
retried by this mechanism. Queued jobs can still be cancelled. A stale running job
after worker loss occupies capacity until explicitly recovered.

Admission retries have no retry-count limit. Their delay grows exponentially
from 1.5–3 seconds to 30–60 seconds, with jitter to spread worker requests.
Each deferral logs the job ID, admission reason, retry count and delay.
This does not retry failed procedures. A healthy Redis and worker heartbeat do
not prove that queued messages are still deliverable. If an older worker lost a
message after exhausting retries, inspect diagnostics and use explicit per-job
recovery after deploying the fix; restarting Redis alone cannot restore it.

Queue waiting has a separate 30-minute limit. Overdue queued jobs finish with
`timed_out`, `phase: queue`, zero tests executed and an explicit error for the
registered caller. Local maintenance checks every 30 seconds, including when
Redis is unavailable; the durable result is published when transport recovers.
Workers also check this deadline before admission. Running procedures and jobs
with held execution locks are protected. Explicit recovery of a still-pending
job starts a fresh queue budget, preserving its ID, SHA and original creation
time. Completed timeouts require a new submission; they are not silently retried.
`result` and `wait` return exit code 1 for a queue timeout. A locally stored
terminal result remains readable without a working Redis connection.

Diagnostics warn after two minutes of queued work without execution activity,
even when worker heartbeats are healthy. The dashboard defaults to the last
24 hours for its history, metrics and live snapshots; shorter windows remain
available in the period selector.

`make test-executor-queue` runs queue safety regressions without Redis or Celery
services and writes a JUnit report. CI and release validation run this check to
guard admission retries, queue deadlines, execution locks, caller errors and the
dashboard's default history window.

### Reuse verified operations

An operation can reuse a previous successful verification when its committed
inputs, procedure, selected tests and declared environment are unchanged. This
works for Python, Gradle, linters, documentation and other reviewed procedures;
the executor does not guess imports or maintain language-specific dependency
graphs. Each profile is one operation and defines its complete input boundary.

Reuse is opt-in in the reviewed project profile. Profiles without this contract keep
running fresh. Use this especially for integration tests with a live database,
network, SSHFS, current time or mutable external fixtures. Never enable reuse
for deployment, migrations or commands whose side effects must happen again.

For example, this profile verifies a Python project with `src/` and `tests/`:

```json
{
  "version": 1,
  "profiles": {
    "unit": {
      "requires_tests": true,
      "require_junit": true,
      "steps": [{"argv": ["uv", "run", "--locked", "pytest", "-q", "{tests}", "--junitxml", "{junit}"]}],
      "reuse": {
        "ttl_seconds": 3600,
        "tools": [["python", "--version"], ["uv", "--version"]],
        "environment": ["PYTHONWARNINGS"]
      }
    }
  }
}
```

By default, every tracked file is an input. Different commits with the same
files can share the result. To use a narrower list, add an `inputs` array inside
`reuse`. For example, a small Python project might use
`["src/**", "tests/**", "pyproject.toml", "uv.lock"]`.

Include shared libraries, fixtures, schemas, generated-code sources, root
`conftest.py`, test configuration and helper/build scripts when the operation
uses them. A missing input pattern disables reuse and queues fresh work. `**`
matches zero or more path segments; `*` matches within one segment. Paths, file
modes and Git blob IDs form the input SHA-256; renames and deletions invalidate
the proof. Symlinks and submodules within the boundary disable reuse.

Gradle uses the same contract, for example version probes `[["java", "-version"],
["gradle", "--version", "--no-daemon"]]`. Keep the whole tree initially, or
include every relevant source, resource, wrapper, build script, lockfile and
shared build plugin. This feature reuses a **verification**, not Gradle's build
outputs. Dependency and compilation caches remain separate.

Tool probes run outside the producer's dirty checkout. They must use system
executables and version-only flags. The identity includes the selected tool
binary/version hashes, executor validation code, platform, Python runtime and
declared non-secret environment variables. Standard path, locale, timezone,
Java/Python environment values and `ORCAN_EXECUTOR_CACHE_EPOCH` are included
automatically. Bump that public epoch after changes to external tool settings
that version probes cannot describe. Profiles must declare all other relevant
environment inputs; this contract cannot prove purity automatically.
Version probes must identify the runtimes actually used by the operation,
including Python selected by uv. Pin those runtimes or name their resolved
executable paths. Untracked automatic toolchain changes require fresh work or
an updated epoch. Orcan image version/build-profile metadata and loaded runner
code also participate, protecting rolling worker updates.
As a conservative boundary, a new container mount namespace or host boot starts
a fresh verification generation. History survives; old verdicts are not used to
certify a newly created runtime whose libraries may have changed.

For an opted-in profile:

- Identical active work at the same SHA is joined atomically in SQLite. Every
  caller can register its own notification; the CLI does not publish another
  task message. A still-unpublished or uncertain task remains pending explicit
  recovery; joining does not resend it.
- A complete, unexpired success for the same inputs can produce a new receipt,
  including across different SHAs. The receipt has its own ID and target SHA,
  the original job/SHA/date, input/environment hashes and original test counts.
  It records **zero tests executed now**. Statistics do not add the original
  execution time, test counts or logs again.
- The source report, JUnit and archived artifacts must still match their sealed
  SHA-256 hashes. Evidence is copied into the receipt so later source retention
  cannot remove its proof. Evidence is bounded to 2048 files and 64 MiB; larger
  or unverifiable proofs fall back to fresh work.
- A later failed execution invalidates earlier successes with that identity.
  Failures, interrupted work, expired artifacts and reused receipts are never
  sources for another cached verdict. Reuse cannot extend the original TTL.

```bash
orcan-executor submit --repo . --profile unit --test tests/test_api.py
# Run again, even if identical work or a reusable proof exists:
orcan-executor submit --repo . --profile unit --test tests/test_api.py --force
```

`--reuse` remains available to join identical active work for a profile without
completed-verification reuse. `--force`, `--reuse` and `--replace-pending` are
mutually exclusive. Pending replacement keeps its existing ownership rules;
it does not implicitly join other tasks or use a cached verdict.

The dashboard separates joined submissions, reused verifications and executed
procedures. Submission counters use the retained window: up to 30 days and
10000 requests. `profiles` shows whether reuse is enabled, its TTL and whether
inputs cover the full tree or a declared boundary. Review that boundary in the
submitted profile. A reused row and notification name the original proof. No new JUnit
run is claimed: ordinary executions still require fresh reports under the
profile's existing policy. Missing identity/proof information always causes a
fresh execution, never an assumed success.

### Set up reuse in a Java project with an AI agent

Large Java checks often repeat compilation and tests after small changes. A
reviewed reuse contract lets the executor return an existing proof when an
operation's complete inputs are unchanged. Keep normal test coverage: reuse
changes how an unchanged operation is verified, not which changed behavior is
checked.

Configure this in the Java project's Orcan-managed profile file, whose path is
reported by `orcan-executor profiles --repo PATH`. Do not add configuration to the
Java source tree or the global `orcan.config.json`. Review the procedure before
submitting; its definition is frozen with the job. Preserve existing custom profiles.

#### Inspect the real build first

Before editing, the agent should identify:

- Repository instructions, existing executor profiles and the actual Gradle
  working directory. A repository may build from its root or from `java/`.
- The real unit-test tasks, selectors and generated JUnit paths. Custom test
  tasks and subprojects can use different output directories.
- The actual JDK and Gradle version used by the worker. Preserve the project's
  wrapper if it uses one. Do not replace `./gradlew` with installed `gradle` just
  to make a version probe convenient.
- Shared source modules, resources, schemas, fixtures, generated-code inputs,
  root and included build scripts, `buildSrc`, convention plugins, version
  catalogs, dependency locks and wrapper files used by the operation.
- Any live database, network, SSHFS, mutable service, current-time or other
  external-state dependency. Keep those operations fresh unless their entire
  state has a reviewed immutable identity.

Version probes must describe the tools actually used. Installed `gradle
--version` is not a probe of a different version pinned by `gradlew`. For a
wrapper build, its tracked wrapper files belong in the input boundary; probe
the real JDK and any other system tools used. Review mutable Gradle init scripts
and global settings too. Pin external tooling/settings or update
`ORCAN_EXECUTOR_CACHE_EPOCH` when they change.

The producer and worker must agree on the declared environment. Setting
`JAVA_HOME` or an epoch only in the submitting shell does not forward that
variable to an already-running worker. An environment mismatch prevents sealing
a reusable proof; it must not be treated as successful cache validation.

#### Start with a conservative profile

The example below assumes an existing **installed-Gradle** build from the
repository root. Adapt its task, working directory, probes and report paths to
the inspected project. Add `reuse` to a suitable existing profile where possible.
Keep integration profiles separate and omit `reuse` from them.

```json
{
  "version": 1,
  "profiles": {
    "java-unit": {
      "requires_tests": true,
      "require_junit": true,
      "minimum_tests": 1,
      "timeout_seconds": 1800,
      "steps": [
        {
          "argv": [
            "gradle", "--no-daemon", "--console=plain",
            "--max-workers=1", "test", "{gradle_tests}"
          ],
          "cwd": "."
        }
      ],
      "junit": ["build/test-results/test/*.xml"],
      "reuse": {
        "ttl_seconds": 3600,
        "tools": [
          ["java", "-version"],
          ["gradle", "--version", "--no-daemon"]
        ]
      }
    }
  }
}
```

There is no `inputs` field yet: every tracked file participates. If the build
runs with `cwd: "java"`, a report glob would normally start with
`java/build/test-results/`; globs are relative to the repository root, not the
step's working directory. Inspect actual outputs before choosing them.

After reviewing dependencies, the agent may split independent operations into
separate profiles and narrow their inputs. A module profile must include every
shared module and build input it uses. A test filename alone is not a complete
boundary. Do not guess imports or exclude build/config files just to get hits.
An unmatched pattern disables reuse, so optional paths should not be listed as
if they existed. Keep the full-tree boundary when the dependency closure is
unclear.

#### Validate behavior and coverage

First confirm that the installed executor supports this version's `--force`
and profile reuse metadata. If the image is older, prepare the configuration and
report that an explicit image update is required. Do not rebuild or restart a
running container solely to demonstrate reuse.

After committing the reviewed profile, these commands illustrate a selected
unit-test check. Replace the path and class with real project values:

```bash
orcan-executor profiles --repo /absolute/path/to/java-repo
orcan-executor submit --repo /absolute/path/to/java-repo \
  --profile java-unit --test com.example.rules.PricingTest --force
# While the baseline is queued/running, this joins the same execution:
orcan-executor submit --repo /absolute/path/to/java-repo \
  --profile java-unit --test com.example.rules.PricingTest
# After consuming the successful baseline, this can return a reused receipt:
orcan-executor submit --repo /absolute/path/to/java-repo \
  --profile java-unit --test com.example.rules.PricingTest
```

Use the agent's existing explicit notification binding for asynchronous work.
Return control after a queued submission; consume its compact result through
the configured channel. Without a connected channel, report verification as
pending. Do not poll, run an interactive listener, or guess another agent's
session UUID. Do not retry a failed procedure just to obtain a cache hit.

Use the same baseline to check active joining and later reuse; a separate full
execution is not needed for each acceptance item.

Check the following evidence:

1. A forced baseline produces a real terminal result and valid JUnit with at
   least the required number of cases. Missing XML or zero unexpected cases is
   a failure, even if a command prints success.
2. An identical later request returns `submission: reused` and
   `verification.kind: reused`. Its receipt names the original job/SHA/date and
   input/environment hashes. It has zero newly executed tests; original counts
   remain in `verification.counts`.
3. Identical active requests join one execution and can notify each caller.
4. A changed relevant Java file, shared dependency, resource, build/lock file,
   test selection or declared environment requires fresh work. `--force` also
   bypasses joining and completed-verification reuse.
5. With full-tree inputs, a documentation change also requires fresh work.
   Reuse across a docs-only commit is expected only after a reviewed boundary
   excludes that file. Changing the profile itself invalidates the old proof:
   establish a new baseline before checking the narrower contract.

Use existing legitimate changes or a disposable fixture for mutation checks;
do not create unrelated project commits merely to demonstrate invalidation.
If a check cannot be performed, record it as pending rather than claiming it
passed. Keep required full/integration checks in the project's normal acceptance
flow. This contract does not infer that a selected suite covers a full suite.

`--force` guarantees a new **executor operation**. Gradle can still use its own
dependency, compilation or task-output caches. If acceptance requires fresh JVM
test execution, use the project's reviewed Gradle policy and verify what ran.
Do not claim fresh test processes from the executor's `--force` flag alone, or
disable all Gradle caches globally to demonstrate executor reuse.

#### Prompt to give an AI agent

Copy this request and supply the real repository path:

```text
Set up Orcan executor verification reuse in /absolute/path/to/java-repo.
Follow the Java-agent setup section of Orcan's background-executor guide.

Read repository instructions and inspect the Orcan-managed profile, the actual JDK,
Gradle/wrapper, test tasks, selectors, JUnit outputs and shared build/source
dependencies. Preserve existing procedures, coverage and unrelated edits.

Enable reuse only for reviewed deterministic unit/static-check operations.
Start with all tracked files as inputs. Narrow or split profiles only after
identifying every shared dependency, resource, fixture and build/config/lock
input. Keep live integration, database, network and SSHFS checks fresh. Probe
the actual toolchain, and verify producer/worker environment agreement.

Commit the profile before submitting it. Validate a forced baseline, an
identical reused receipt, active-request joining, and invalidation for relevant
input/scope/environment changes. Use legitimate changes or disposable fixtures;
do not manufacture unrelated commits or run an extra full suite for each reuse
demonstration. Respect normal full/integration gates.
Use explicit existing notifications and return control after submission.

Report profile names, exact commits and scopes, newly executed versus reused
test counts, source proof IDs/SHAs, relevant cache limits and pending checks.
Never copy old JUnit into a fresh run, reduce assertions, assume a selected
suite covers a full suite, or claim that --force disables Gradle's own caches.
Do not deploy, rebuild/restart the live container, or change global worker
settings without separate authorization. If the executor image is too old,
prepare the changes and report the required update instead of claiming reuse.
```

This cap limits jobs, not CPU or memory. Docker's `resources.cpus` and
`resources.memory` limits apply to the whole container. Gradle/JVM/compiler
parallelism must be set in project commands. For a small JVM environment, start
with one heavy build and a lightweight lane, then measure resource pressure.
Do not assume that three worker processes mean three total OS processes.

A profile may set `"timeout_seconds": 600`. Explicit `submit --timeout` wins,
then the submitted profile timeout, then the runtime default. `max_pending`
remains 1..10000; detailed-result retention remains 60..86400 seconds.

Use `doctor --lane heavy` to require a matching live worker lock and readiness
lease. `doctor` without a lane reports whether any worker is ready. Submission
will not publish a task into an unavailable lane: it preserves a local queued job
and reports `queued_locally` with recovery instructions. Start/fix the lane worker,
then use `recover --job JOB`. Optional lane readiness is also shown by plugin doctor.

## Redis diagnostics and controlled recovery

`orcan-executor diagnostics` inspects the local instance without changing jobs.
It returns only selected numeric Redis INFO fields, AOF write status, worker
heartbeat timestamps, publication counters and execution-lock conditions. It does
not return Redis configuration, client lists, broker URLs or raw exceptions.

The maintenance service samples health about every 30 seconds and stores only the
latest bounded snapshot in SQLite. Health events wake the existing dashboard SSE
connection; they coalesce in the durable outbox during an outage. The dashboard
reads cached health without polling Redis. Its SSE keepalive also refreshes local
cached data so a stopped sampler becomes visibly stale after 90 seconds.

The Redis panel shows memory against its actual limit, AOF state, recorded key
evictions and error replies, event backlog, publication failures, lane heartbeats
and possible interrupted jobs. Communication counters are cumulative for the local
instance; Redis server counters are cumulative since its restart. Queue median/p95
use completed jobs in the selected time window. Oldest queued age and interrupted
candidates describe the current instance, not a historical window.

`plugins.redis.redis_memory_mb` accepts 32..4096 MiB (default 128) and changes the Redis
process's maxmemory budget after recreation. The noeviction policy remains: a full
broker can reject new writes, rather than silently evict task keys. This is a Redis
budget, not a whole-container reservation. Memory pressure is reported from 85%.
AOF stays enabled with fsync every second; this does not guarantee zero data loss
on host failure. Back up persistent state if needed.

`plugins.redis.visibility_timeout_seconds` accepts 22200..86400 seconds (default 86400).
The lower bound leaves a margin above the maximum six-hour task deadline. A long
visibility timeout may delay broker redelivery after a crash. Explicit recovery
can be used without waiting for it, but only after verifying execution stopped.
All workers sharing a queue must use the same visibility timeout.

A running row with a free execution lock is an interrupted-job **candidate**.
A missing heartbeat alone is insufficient: a child JVM may still hold the inherited
lock. An unreadable lock is unknown, not free. Inspection covers at most 100 active
rows, with running jobs first. Active rows are prioritized in the dashboard list.

```sh
orcan-executor diagnostics
orcan-executor doctor --lane heavy
orcan-executor recover --job JOB
```

Recovery locks the job again, rechecks its state and holds that lock through
publication. It refuses a lock held by any process, and refuses a completed job.
A confirmed interrupted row becomes queued, freeing its stale running slot. Failed
publication leaves a durable pending job for a later explicit recovery. The job's
SHA and attempt count remain pinned; previous worktrees are preserved. The existing
three-attempt interruption limit still terminates exhausted jobs without rerunning
their procedure. No failed test or uncertain Codex notification is automatically resent.

Publication states distinguish `published`, `lane_unavailable`,
`readiness_unavailable`, `uncertain`, `recovery_pending` and legacy `unknown`. An error while publishing
may mean acceptance is uncertain. Repeated delivery can happen; execution locks
and terminal-state checks prevent concurrent or completed-job execution. Stream
publication also remains at least once; consumers deduplicate event IDs.

Official references: [Redis INFO](https://redis.io/docs/latest/commands/info/) and
[Celery Redis visibility timeout](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html).

## Jobs in the cockpit and dashboard measurements

Open **Jobs** in the cockpit utility rail or **Background jobs** in its command
palette. The panel shows the instance's latest 20 jobs from the last three hours,
plus active jobs, profile queue, step, commit and readiness. Refresh explicitly
with the button or `r`; Escape closes it. It does not type into tmux or acknowledge
results. Use the shown CLI commands for result retrieval or queued cancellation.
The dashboard remains available through `orcan executor url`.

Dashboard charts use local JavaScript without a CDN. They show completed tasks,
log bytes against compact completion plus CLI detail bytes, and average queue/run
time. A table exposes the same values. Time buckets use completion timestamps;
lines connect buckets that contain completed jobs. Profile/repository/queue usage
shows which procedures used the executor.

See [What the measurements mean](#measure-the-benefit-without-inventing-model-usage)
for how log sizes, timings and notification counts are calculated.

Child CPU counters cover OS-accounted waited-for child processes during the job,
including tools that exit and are reaped. They exclude still-running JVM daemons,
unreaped descendants and remote models. They are not whole-container CPU usage.

## Define project procedures

Inside Orcan, in a project:

```sh
orcan-executor init --repo . --kind python
# Review/edit the returned Orcan-owned config path. No project files are added.
orcan-executor profiles --repo .
```

Profiles are stored under the executor state directory in
`project-profiles/<project-key>/checks.json`, outside the source project. The key
uses the canonical Git common directory, so worktrees share their project's
profiles; a directory without Git uses its canonical path. `init` prints the exact
path to edit, and `profiles --repo PATH` shows it again. Commit your source changes;
do not add an executor directory or config to the project.

Submission freezes the selected definition in the job database. Editing a profile
after submission cannot change that job's commands, lane, reports or artifacts.
Results include `procedure_sha256` alongside the source SHA; reuse identity includes
the definition. Existing committed `.orcan/checks.json` files are a compatibility
fallback when no Orcan-managed profile exists. An invalid external config rejects
submission instead of silently falling back to a different procedure.

Choose `python`, `java`, `scala` or `custom`. This scaffolds a JSON configuration;
it does not install project tools or overwrite an existing file. Python examples
use locked uv dependencies, pytest, Ruff and MkDocs. Java uses the project Gradle
wrapper, including a `java/` subdirectory when present. Scala uses sbt. Adjust
profiles for Maven, multi-module builds, Scala on Gradle or other project layouts.
Required tools and project dependencies must already be available to Orcan.

```json
{
  "version": 1,
  "profiles": {
    "selected": {
      "requires_tests": true,
      "steps": [
        {"argv": ["uv", "run", "--locked", "pytest", "-q", "{tests}", "--junitxml", "{junit}"], "cwd": "."}
      ]
    },
    "docs": {
      "steps": [{"argv": ["uv", "run", "--locked", "mkdocs", "build", "--strict"]}]
    }
  }
}
```

Procedures are read from the submitted commit, not mutable agent files. Each step
is an argument array executed directly, without a shell. `cwd` is relative to the
snapshot. Multiple steps run in order and stop on failure. Approved scripts can be
called explicitly. These procedures have developer access: review them as code.
They are not a security sandbox, and ignored local credentials are not copied.

Standalone placeholders expand to arguments: `{tests}` for pytest node IDs,
`{gradle_tests}` for repeated `--tests` options, `{sbt_tests}` for a `testOnly`
command and `{junit}` for an executor-owned JUnit XML path. JVM procedures list
snapshot-relative `junit` globs, such as `build/test-results/test/*.xml` or
`target/test-reports/*.xml`. pytest and JVM XML produce the same test counters,
skip counts and bounded failure summaries. A procedure without XML reports its
exit status; zero test counters do not claim tests ran.

## Submit and receive

```sh
orcan-executor submit --repo . --sha HEAD --profile selected \
  --test tests/test_feature.py --task feature-change
# Java: --test 'example.FeatureTest.method'
# Scala: --test 'example.FeatureSpec'
# Documentation: --profile docs, without --test
```

Commit first. Submission returns a job ID and full SHA immediately. The worker
creates a detached worktree using the durable Git common directory and pins
`refs/orcan/executor/jobs/JOB`. Removing an agent branch or task worktree does not
lose the queued snapshot. Keep the underlying Git repository accessible.
The agent returns to the conversation. New edits need a new commit and job.
Full suites and coverage require an explicit profile/scope choice.

A **separate controller process**, not an interactive agent tool call, owns:

```sh
orcan-executor listen --after 0-0
```

Each completion is one JSON line. Save `stream_id` and resume with `--after ID`.
Delivery is at least once; deduplicate `event_id` within this executor state.
The listener does not invoke a model or resume a chat. Controller integration is
needed to deliver a new turn. `wait JOB --timeout SECONDS` is only for scripts
that deliberately block. Without that integration, return verification as pending.

```sh
orcan-executor result JOB
orcan-executor logs JOB --offset 0 --limit 4000
orcan-executor artifacts JOB
orcan-executor logs JOB --artifact report.json --offset 0 --limit 4000
```

Use `artifacts --after NAME` for the next page of XML/report filenames.
Artifact reads support long failure traces without a full model-facing dump.
Log reads return `next_offset` and `more`; each read is capped at 16000 bytes.
`result --full` gives artifact paths rather than dumping full traces into the model.
The dashboard offers full JSON and log downloads. It has no submit, merge or deploy
controls. Successful stdout never enters a completion event. A passed result means
no detected error in that procedure; skipped integration tests did not run.

## Heavy tasks beyond tests

When the executor is ready, agents should prefer it for approved heavy or verbose
work: compilation, builds, static analysis, code generation, reports and docs, as
well as tests. Keep quick reads and small interactive edits direct. Use a reviewed
project profile; the executor is not permission to deploy or change
external systems. A missing profile must be prepared and committed first.

For example, a Java `build` profile can contain:

```json
{"steps": [{"argv": ["./gradlew", "--console=plain", "--max-workers=1", "classes"]}]}
```

Add it under `profiles` in the Orcan-managed config returned by `init` and review it. Then submit
`orcan-executor submit --repo . --sha HEAD --profile build --task compile`.
No `--test` is needed. Zero test counters mean no tests were reported, not a failed
build. Register the requesting Codex session with `--notify-codex-thread` when
available and return control; the controller delivers the compact result.
Profiles may declare output files with `artifacts` for bounded retrieval before TTL.

## Compact history and time windows

Detailed reports, logs, notification subscriptions and pinned snapshots have a
short lifetime. Compact job records and numeric measurements remain available
for **30 days**, with at most **10000 expired entries**. Cleanup strips diagnostic
text, test selectors, progress, artifact/worktree paths and the Git-directory path.
It preserves the task, repository, SHA, profile, status, timestamps, elapsed time,
test counters, byte measurements and delivery/receipt measurements. Active jobs
and dirty retained worktrees are never removed by these history limits.

The dashboard defaults to the **last 3 hours**. Choose 24 hours, 7 days or 30 days.
Counts and measurements use the selected completion-time window; active jobs are
always visible. The list shows at most 100 recent submissions.
All terminal jobs, including cancellations and jobs without metrics, count as
completed. Measured JSON lines are counted separately. The coverage note gives
sample counts for logs, results, returned bytes and durations. Recovered records
can lack notification and detail-read measurements; they are marked as partial,
not treated as measured zeros. Byte reduction compares only jobs with both log
and result measurements. Returned-byte comparisons exclude recovered records
whose detail-read history is unknown.

Counts, profile usage, durations and chart values share one SQLite read snapshot.
Charts include idle intervals: grouped bars distinguish successful, failed and
cancelled jobs; duration lines break at missing or incomplete samples. Queue p95
uses the nearest-rank percentile of individual measured jobs, not bucket averages.
The accessible data table shows missing-data coverage for incomplete buckets.

An expired entry
has no report or log link. Total execution time is measured job duration, not a
claim about saved developer/model time.

```sh
orcan-executor history --hours 3
orcan-executor stats --hours 3
```

`stats` without a window covers up to 30 days. History is local to the Orcan
instance and stored in its persistent SQLite database, not in Redis. Restarts
preserve it when the history mount is preserved. Old rows already deleted by an
earlier version cannot be recovered. Profile definitions work in an isolated
snapshot; a build that needs uncommitted local files requires a suitable committed
profile or explicitly selected directory snapshot.

## Communication and retention

Celery uses a dedicated Redis queue, late acknowledgements and one prefetched job.
Per-job OS locks prevent duplicate active execution. There is no automatic retry
of failed tests. Redis Streams carry queued, running, procedure-step and completed
events. The dashboard consumes them through blocking reads and SSE; the agent
listener emits only completed results. No periodic model/status polling is needed.

By default, detailed results stay available for **one hour after completion**.
Change **Retention seconds** under **Redis / background executor** in
`orcan settings` to use a value from 60 to 86400.
Stream entries are age-trimmed and capped at 10000; an inactive stream expires.
Under high volume, a stream cursor can fall behind the retained history before
an hour. Completed reports, logs and pinned refs are cleaned locally
within roughly 30 seconds after their deadline. Unread results can expire too.
Save evidence you need before that deadline. Active and queued jobs do not expire.
Modified worktrees are preserved independently of artifact expiry. Their logs and
reports still expire. A storage budget may expire completed evidence before its
normal deadline; queued and active jobs remain protected.

SQLite is the durable job/outbox store; files hold full logs and XML. They live
under `~/.local/share/orcan/history/executor/INSTANCE` (default instance: `default`), in the existing persistent history
mount. Named instances use separate state and default queue names. Redis uses AOF and a 128 MiB no-eviction limit. Large log files are never
copied into broker memory. Queue/outbox publication failures leave local evidence;
commands do not expose credential-bearing broker errors.

```sh
orcan-executor recover --job JOB       # explicitly requeue a pending/interrupted job
orcan-executor recover                # publish pending events
orcan-executor recover --replay-events
```

Stop an old worker/build before recovering an interrupted job. A build inherits
its job lock so recovery cannot run another copy while that build survives.
No result implies automatic acceptance: verify the exact committed SHA. No merge,
push, deployment, remote execution or automatic AI invocation is added.


## Check whether the flow helps

Compare the same check and commit, with the same test scope. Use the dashboard
to compare queue time, run time, full log size and how much extra detail you
needed to read. See [What the measurements mean](#measure-the-benefit-without-inventing-model-usage)
for the scope of each metric.

## Executor stress and resilience checks

`uv run --project plugins/redis --locked python plugins/redis/smoke/run.py` runs an isolated
same-container Redis/Celery/Supervisor fixture, using the installed Orcan image as
a base. It never changes the live Orcan container or its image tag. The fixture
submits 50 actual pytest jobs through eight producers, with ten duplicate queue
deliveries and a deliberate 40-pass/10-failure split. It checks one execution per
job, exact SHA, safe worktree cleanup, bounded agent output and a consumer reconnect
after 25 completions. It also checks a stopped/restarted worker, broker outage with
a durable submission and explicit recovery, event replay, and TTL cleanup while
preserving queued work. These are local functional measurements, not a production
throughput guarantee or a full JVM run.

A profile may declare `artifacts` as snapshot-relative file globs. The executor
archives matching files before removing its checkout, including diagnostic logs
when a step fails. Full files follow the same completed-job TTL and remain available
through `artifacts` / bounded `logs --artifact ...` reads. Orcan's `executor-final`
profile uses this to preserve smoke reports and Supervisor logs from nested worktrees.
Supervisor's fixture socket uses a short container-local path, since Unix sockets
have a small path limit; diagnostic files are copied to the retained report.

## Executor plugin, admission and consumption

Use `orcan plugins doctor --plugin redis` to check the executor package.
The package ID is `redis`, and `executor` is an alias. Notifications require
an explicit destination.

Orcan stores named procedures per project outside the source tree. Python/pytest,
Java/Gradle, Scala/sbt, lint, documentation and small custom checks use the same
submit/result flow. Choose a scoped procedure rather than silently running a full
suite. Success reports contain counters; failures contain bounded excerpts with
an explicit count of omitted failures. Use `artifacts` and paginated `logs` to
consume all relevant long traces or JUnit XML, without dumping them into context.

```sh
orcan-executor submit --repo . --sha HEAD --profile selected --test tests/test_api.py --reuse
orcan-executor cancel JOB_ID
orcan-executor ack JOB_ID
```

`--reuse` atomically reuses an identical queued or running check (same Git common
directory, SHA, procedure, selectors, environment and timeout). The returned job
may retain its original task label. A reviewed profile's `reuse` contract also
enables automatic joining and explicit completed-verification receipts, as
described above. Use `--force` for an independent fresh check. Profiles without
that contract do not reuse completed checks. `cancel` only cancels queued work;
it never terminates an agent or a running build. Late deliveries of a cancelled
job perform no checks. Cancellation also frees admission capacity.

`ack` explicitly records that a terminal result was consumed. It is idempotent,
does not delete the report, and does not mean the code passed or was accepted.
Listening and displaying a result alone do not prove it was consumed. The dashboard
shows confirmed receipts, CLI detail-read counts/bytes, and log/result sizes grouped
by status. This separates successful-output suppression from failure compaction.
These measurements exclude model CPU/GPU and do not claim measured token savings.

The default admission limit is **100 queued plus running jobs**, enforced atomically
across producers. Change **Max pending** in the executor settings to set a
limit from 1 to 10000. A full queue rejects the new job and keeps existing jobs. Each worker has prefetch one and executes one task
at a time. Avoid raising parallelism blindly on memory-constrained JVM workloads.

### Separate lightweight and heavyweight queues

A procedure can declare `"lane": "light"` or `"lane": "heavy"`; omitted means
`"default"`. With split lanes enabled, routing reads the procedure frozen at submission, not later config edits.
In shared-queue mode, lane labels do not create separate queues.
Keep `workers` at 1 when using split lanes. Turn on **Split lanes** in the
executor settings to start one worker per lane. The global `max_running` cap
(default 3) limits simultaneous checks, while separate queues let a lightweight
check start even if a JVM build is queued in the heavy lane. CPU and memory
limits still apply to the whole container.

For isolated development, foreground `orcan-executor worker --slot 2` serves a second shared-queue slot.
Use `orcan-executor worker --lane light` or
`--lane heavy` serves the corresponding queue. With split lanes enabled, a lane without a matching worker
is retained locally with queued_locally until explicitly recovered; the default worker does not steal its jobs. General `doctor`
readiness means at least one worker is available, not that every optional lane is
served. Use doctor --lane LANE and the Supervisor process list to verify enabled lane workers.

### Fair admission and pending replacement

Admission rotates repository turns within each lane. Worktrees sharing a Git common
directory share one turn. FIFO is normally preserved within a repository (with
the missing-delivery fallback below). A repository that
has not had a turn is served before one that has; otherwise the least recently
served repository goes next. A lone repository can keep using available capacity.
Only known-published queued entries and the current dequeued entry participate;
locally unsent rows do not block a healthy queue.

This is non-preemptive admission fairness, not a CPU-time quota or one global
ordering across lanes. Running work is never interrupted. Existing capacity/fairness
waits use Celery's bounded-delay retries (currently three seconds), without consuming
an execution attempt. If the same preferred queued entry is not delivered for 30
seconds, another entry may proceed and records a fairness bypass. This prevents a
lost broker message from blocking the whole lane forever; it does not restart the
missing job. The counter is visible in statistics. No separate polling agent or scheduler is started. The Jobs
panel and dashboard distinguish waiting for capacity from waiting for another repo.
Fairness records expire after 30 inactive days; active repositories remain tracked.

For a continuing task whose latest revision replaces its earlier pending check:

```sh
orcan-executor submit --repo . --sha HEAD --profile selected \
  --test tests/test_feature.py --task feature-check \
  --replace-pending feature-check --notify-codex-thread "$CODEX_THREAD_ID"
```

Use a unique group for that task/workstream. The group is 1..80 ASCII letters,
digits or `._:/-`, starting with a letter or digit. Without the flag, no existing
job is replaced. `--reuse` is a separate, mutually exclusive choice for identical
SHA checks. Replacement is unavailable for non-Git directory snapshots.

Replacement requires the same Git common directory, group, owner session, profile,
ordered selectors, lane and timeout, plus a different SHA that is a descendant of
the old SHA. For manual submissions without a notification target, the owner scope
is empty: choose a group unique to that manual workstream. No session is inferred.
A check subscribed to by another session is protected. Running or already claimed
work is protected even if its row still briefly says queued. Equal, older,
divergent or rebased commits do not automatically cancel each other.

Scoped submissions are serialized through a bounded set of 64 lock files. The scan
checks at most 100 candidates with a short ancestry-check budget; unknown or busy
candidates are preserved. Locks are held through a single SQLite transaction that
cancels eligible old rows and accepts the new row. Replaced jobs release queue
capacity, so a full queue can accept their replacement atomically. A failed new
admission does not cancel old work.

Old entries become `cancelled`, retain `superseded_by` pointing to the new job and
keep their pinned refs until artifact TTL cleanup. Existing notification subscribers
receive a cancellation with that link. The dashboard counts replaced entries but
records no execution duration or test run for them. A superseded result is **not**
acceptance of the new commit. Read and acknowledge the new job's exact-SHA result.
If the broker is unavailable, replacement metadata remains durable and the new job
reports queued_locally; explicitly recover it after readiness is restored.

### Recovery and retention

Celery uses late acknowledgements, JSON messages, prefetch one and redelivery after
worker loss. Per-job locks and terminal-state checks prevent duplicate execution.
Interrupted execution can be recovered explicitly with `recover --job JOB_ID`;
after three interrupted starts the job becomes an infrastructure error. Ordinary
test failures and timeouts are terminal, never automatically retried until green.
A broker's visibility timeout can delay redelivery; explicit recovery is the prompt
operator path after checking the previous process has stopped. Child build processes
inherit the execution lock, preventing a second run while an orphan still executes.

Completed communication/report retention defaults to **one hour**, including
cancelled jobs. Active jobs are not expired with their results. Worker readiness
has a renewable 45-second Redis lease. Durable local metadata and a transactional
outbox permit event recovery after broker loss. Redis Streams carry bounded events;
full logs and report files stay local. Dirty retained worktrees remain protected.

## Projects without Git

Use an explicit directory snapshot; Orcan does not initialize or modify Git in the
source project. Scaffold the Orcan-managed profile with `init`, then select the source files required
by the chosen procedure:

```sh
orcan-executor init --repo /projects/plain --kind python
orcan-executor submit --repo /projects/plain --directory \
  --include pyproject.toml --include uv.lock \
  --include app.py --include tests/test_app.py \
  --profile selected --test tests/test_app.py --reuse
```

The procedure configuration is included automatically. Every `--include` names one
regular project-relative file; directory traversal, symlinks, Git metadata, `.env`
files, `runtime.conf` and named SSH private keys are rejected before reading them.
There is no recursive scan or automatic copying of dependencies, caches or secrets.
Limit: 512 files, 8 MiB per file and 32 MiB total. This explicit mode is intended for
small source sets; large projects should use a normal Git workflow.

Orcan privately packages these files in an executor-owned Git snapshot, pins its
commit and uses the existing isolated-worktree pipeline. The SHA identifies that
snapshot, **not a commit in the user's project**. Selected files and execute bits
are stable; edits in the source after submission do not affect execution. Identical
snapshots are reusable. Unreferenced owned source caches expire after the retention
period; caches referenced by active or retained jobs remain available. Project
`.git` metadata, agent worktrees and original files are untouched.

## Submission identity and experimental tmux delivery

Every CLI `submit` records an origin observation: the submitter PID and start
identity, PID namespace, working directory, reported workspace and available agent
UUID. When `TMUX` and `TMUX_PANE` are present, Orcan queries that exact socket and
pane for session/window/pane IDs, names, server identity and pane owner. Missing or
stale environment data is marked unconfirmed. It never selects the active pane as
a fallback. Reported workspace and Codex thread values are observations, not
permission to send a notification. No environment dump, command arguments, terminal
contents, credentials or transcript are collected.

The submit response includes `submission_id` and `origin`. Inspect up to 100
origin records for one job with:

```sh
orcan-executor origins JOB_ID
```

Each joined submission keeps its own origin. Reusing verification evidence does
not reuse another submitter's identity. Historical records have no invented origin.
Collection does not enable any notification destination.

### Compare terminal input with the existing adapters

`--notify-tmux` is the only Claude notification adapter in Orcan and an
experimental alternative to `--notify-codex-thread` for Codex. These options
are mutually exclusive. Without the new
flag, existing execution and notification behavior is unchanged. Celery still runs
the same submitted profile; the existing notification controller handles the new
explicit destination after completion.

Launch one agent as the owner of a dedicated tmux pane:

```sh
# Inside the intended tmux pane. This replaces its shell.
exec orcan-executor agent -- codex
# Other clients can be launched the same way, for example:
# exec orcan-executor agent -- claude
```

With `orcan up --with-redis` (or `--with-executor`), new interactive shells
also provide these shortcuts:

| Client | Normal | Skip client approval prompts |
| --- | --- | --- |
| Codex | `codex-tmux` | `codex-tmux-yolo`, `codex-yolo-tmux` |
| Claude | `claude-tmux`, `cc-tmux` | `claude-tmux-yolo`, `claude-yolo-tmux`, `ccy-tmux` |
| Cursor Agent, when installed | `agent-tmux`, `ag-tmux` | `agent-tmux-yolo`, `agent-yolo-tmux`, `agy-tmux` |

These aliases include `exec orcan-executor agent --`. Extra arguments are passed
through unchanged, including resume commands, flags and quoted prompts:

```sh
codex-tmux resume --last
codex-tmux-yolo resume --last
claude-tmux --resume
ccy-tmux --resume
```

List the currently loaded shortcuts with `alias | rg 'tmux'`, or inspect one
with `alias claude-tmux-yolo`. The shell's `alias` command lists all aliases.

The shortcuts are defined only when `ORCAN_REDIS_ENABLED=1` and the executor CLI
is available. This checks configuration, not worker health; submission still
checks readiness. Ordinary client commands and aliases keep their behavior.
Image aliases load from `/etc/orcan/shell/aliases.sh`; personal
`$ORCAN_DATA/dotfiles/aliases.sh` overrides load afterwards. Image changes need
a rebuild/recreate and a new shell.

The wrapper records a fresh instance UUID and passes `ORCAN_AGENT_INSTANCE_ID` to
the agent and its child processes. It preserves arguments, working directory and
existing client configuration. It requires `exec` ownership: when the agent exits,
the pane exits or remains dead instead of returning to a shell that might receive
a late result. Use a new pane for a new agent run.

The agent can then request terminal delivery:

```sh
orcan-executor submit --repo . --sha HEAD --profile selected \
  --test tests/test_api.py --task tmux-comparison --notify-tmux
orcan-executor deliveries --job JOB_ID
# Only after actually consuming the result:
orcan-executor ack JOB_ID --tmux-instance "$ORCAN_AGENT_INSTANCE_ID"
```

With this flag, missing tmux context, an unregistered instance, a mismatched pane
or PID namespace, replaced processes and copy-mode reject the request **before**
creating a job, directory snapshot or queue publication. No automatic fallback to
another adapter occurs. Terminal identities are rechecked before result delivery.

The adapter serializes delivery for an instance, loads the bounded result as a
single-line literal tmux buffer, pastes into its exact pane with bracketed-paste support and
sends Enter. Payload text is never interpreted as a shell command or key names by
the adapter. This does not establish which input screen the client is showing:
Enter can steer an active turn or answer a client prompt. This transport does not
provide the structured acceptance of a client API/channel.

`queued` means the paste and Enter commands completed, **not** that the agent read
or processed the result. A missing/dead target is unavailable. Partial or uncertain
input is marked `unknown` and is not retried automatically. Pending destinations
interrupted during controller delivery also become unknown after restart. Inspect
the existing result and delivery receipts before any manual follow-up.

New source must be installed in both the CLI and notification controller before
using this experiment; changing a checkout does not update the running image.
Tests use a private tmux server and a dummy input receiver, never a live AI session.
The isolated test proves terminal transport only, not client prompt readiness or
agent consumption. Codex queue delivery remains available while comparing behavior.

## Deliver compact results to a Claude Code session

Claude uses only the registered tmux adapter in Orcan. Launch `claude-tmux` or
`claude-tmux-yolo` in a dedicated pane, then submit with `--notify-tmux`. The
wrapper passes its own `ORCAN_AGENT_INSTANCE_ID`; acknowledge a consumed result
with `orcan-executor ack JOB --tmux-instance "$ORCAN_AGENT_INSTANCE_ID"`.
See [submission identity and tmux delivery](#submission-identity-and-experimental-tmux-delivery)
for aliases, flag forwarding, preflight checks and delivery limitations.

Orcan does not provide a Claude MCP notification channel. A prior configuration
that launches `orcan-executor claude-channel` must be removed from that client's
MCP settings before its next launch. Do not change unrelated MCP servers or
restart an active client automatically. Existing channel delivery history is
retained; old destinations are never converted to tmux or Codex targets.

## Deliver compact results to a Codex session

The executor can opt in to **local** `codex queue` notifications. A dedicated
Supervisor service (`executor-notifications`) consumes Redis Stream events and
passes a bounded result to the explicitly selected conversation. It does not type
into tmux, open a separate chat, choose a model, or use a remote execution endpoint.
The normal submit/listen flow remains unchanged when no destination is registered.

```sh
# Run inside the Codex session that requested the check.
# Use CODEX_THREAD_ID only when supplied by that session; never guess a destination.
orcan-executor submit --repo . --sha HEAD --profile selected \
  --test tests/test_api.py --task api-check --reuse \
  --notify-codex-thread "$CODEX_THREAD_ID"

# Or attach a known session UUID to an existing job, including a completed job:
orcan-executor notify JOB_ID --codex-thread SESSION_UUID
orcan-executor deliveries --job JOB_ID

# After the target agent actually consumes the result:
orcan-executor ack JOB_ID --codex-thread SESSION_UUID
orcan-executor stats
```

All commands also work through `orcan executor` on the host. UUIDs are required;
session names, `--last`, and inferred destinations are intentionally unsupported.
Empty or invalid submit destinations are rejected before creating a job. `--reuse`
can share an active check between sessions; each session has an independent delivery
record, with at most 16 subscriptions per job. Re-registering the same job and UUID
is idempotent. A notification contains at most **4096 UTF-8 bytes**: job ID, exact
SHA, status, counters, bounded failure excerpts, and commands for details and receipt.
Successful stdout and dashboard instrumentation are excluded. Diagnostic excerpts
are explicitly marked as untrusted project output.

| State | Meaning |
| --- | --- |
| `pending` | Registered; waiting for a terminal result or the controller |
| `sending` | The controller has claimed the attempt |
| `queued` | `codex queue` exited successfully; consumption is unconfirmed |
| `consumed` | The specific session explicitly acknowledged the result |
| `unavailable` | Codex could not be started; no delivery was attempted |
| `unknown` | Timeout, nonzero exit, or an interrupted attempt; acceptance is uncertain |

The controller has a single local process lock. Per-job execution locks and an
atomic delivery claim prevent duplicate attempts from replayed events or concurrent
handlers. On restart, durable pending registrations are recovered even if Redis
history has been lost or trimmed. Broker reconnection retries transport only.
A registration for a running job waits for its completion event.

**This adapter does not claim exactly-once delivery.** The CLI does not let Orcan
supply a provider idempotency key. A crash after Codex accepted a message but before
Orcan stored the outcome is ambiguous. `sending` becomes `unknown` on controller
restart, with no automatic resend. Nonzero exits and timeouts are also not retried.
Re-registering preserves these states; inspect the target queue before manually
sending a replacement. This first adapter has no automatic retry for unavailable
Codex either. Install/select Codex and verify the controller before opting in.

A successful CLI exit means the message was queued, not that an active turn was
steered or an idle conversation started working. Delivery depends on the Codex
session consuming its queue. A session receipt confirms reading, **not that the
checks passed, the commit is accepted, or code should be merged**. Standard `ack JOB`
records job consumption without claiming consumption by any specific session.

Install a Codex image profile that includes a CLI with `codex queue --help` support.
After upgrading Orcan, rebuild the image and recreate the container with
`--with-redis` to install the supervised controller. `orcan sync` updates generated
agent guidance but cannot add a service or binary to an older running image.
Use the existing `orcan-supervisor-status` helper inside Orcan to inspect services. A manually started controller must run in
its own process, never as an indefinite listener in an interactive agent turn.

Notification delivery is limited by the default one-hour detailed-result TTL; compact delivery states and numeric measurements remain with history. Queued
or running jobs and their registrations are retained; notification attempts hold
the same lock as cleanup. Expiry is not proof that a message was consumed, and
local expiry cannot delete a message already accepted by Codex.

The supported command is documented in the [Codex CLI reference](https://learn.chatgpt.com/docs/developer-commands).
The [App Server protocol](https://learn.chatgpt.com/docs/app-server) exposes session
and turn operations over JSON-RPC. A future adapter can use that protocol to track
queue identifiers and active turns directly; this implementation invokes the CLI.

## Measure the benefit without inventing model usage

Celery schedules work; **compacting the output** reduces the text supplied to the
agent. The dashboard and `stats` distinguish:

- Full log bytes/lines versus canonical compact completion JSONL bytes. Reduction
  may be negative for quiet tasks. Success and failure totals are also shown separately.
- Raw detail bytes versus the exact emitted CLI JSONL bytes, including escaping and
  metadata. Re-reading a chunk counts again. Dashboard downloads are not CLI reads.
- Notification payload bytes attempted, accepted by the Codex queue, explicitly
  consumed by sessions, and of uncertain status. Acknowledging a session does not
  count its message twice. Shared checks may produce one notification per session.
- Queue time, execution time, and local adapter duration. Adapter duration includes
  the CLI operation, not model response time. Executor CPU measures only the Python
  executor process, excluding child tools and model CPU/GPU.

Do not add canonical completion bytes to notification bytes as if both were always
read by the same agent: these are separate delivery paths, not a complete ledger of
all agent input. The reports do not count the rest of a conversation or tool usage.

Token estimates use a labeled **UTF-8 bytes / 4 heuristic**. They are not tokenizer
counts or measured token savings. Codex queue does not return provider usage,
cached-input counts, reasoning/output tokens or billing cost; `stats` reports
measured model tokens and cost as unavailable. Fewer payload bytes do not establish
how much model compute, cost or wall time was saved. Provider-reported usage would
need a separate session integration and an explicit comparison baseline.

For evaluation, compare the same procedure, SHA and test scope. Inspect failures
separately: a compact error is useful only if the agent can recover the necessary
trace through bounded reads. Watch pending/unknown notifications, receipt counts,
queue delays and repeated detail reads alongside byte reduction. Statistics cover
retained jobs, not an unbounded lifetime history.

### Storage and low-space admission

Use `orcan storage` on the host, or `orcan-executor storage` inside Orcan,
for JSON disk and category measurements. The host command requires a running
container. Categories include job artifacts, executor worktrees, directory
snapshots, and shared uv, pip and Gradle caches. These are allocated bytes,
not an estimate of recoverable space. Overlapping paths and hardlinks can
appear in several categories. Scans stop at 150,000 entries per category;
`incomplete: true` means the measurement is partial. File contents are not read.

Run `orcan storage audit` for a read-only inventory across categories,
including project runtimes, Cargo, npm and pnpm. Inside the container use
`orcan-executor storage audit`. The audit works without a Redis worker.
It lists up to 20 largest runtimes with a breakdown by tool. Names appear
when the configured workspace or checkout matches the runtime ID.

The first category to encounter a regular file receives its allocated bytes.
The audit counts each device and inode pair once. `repeated_reference_bytes`
counts subsequent references, including hardlinks and overlapping paths.
It cannot identify separate copies with identical content or predict savings.
The scan shares a budget of 150,000 entries and checks a five-second deadline
between entries. If `incomplete` is true, rerun a single category, for example
`orcan storage audit --category project_runtime`. Separate runs do not share
file identities, so their totals may overlap. The audit never deletes files.

Run **`orcan storage plan`** on the host or **`orcan-executor storage plan`**
inside the running instance to estimate potential runtime savings. Both print
JSON and work with Redis disabled. The plan has no `--apply` mode. It never
calls cleanup or changes sync. Use `audit --category project_runtime` to
investigate individual tools.

The unit is the entire workspace runtime. A nested build root can have a
different project hash even while its checkout is in use. A project hash
mismatch alone never qualifies a directory for recovery.

| State | Evidence |
| --- | --- |
| `active` | A tmux session name, its workspace marker or a held workspace lease matches. Detached sessions count. The marker survives session renames. |
| `protected` | The runtime configuration still lists the workspace, including disabled entries. No active signal was confirmed. |
| `candidate` | The workspace ID is absent from configuration, no session matches, the existing lease is free and the scan completed. Inspect independently before making a decision. |
| `unknown` | The evidence is insufficient. Check the row’s `reasons` and the report’s `warnings`. |

The plan reads the instance’s generated configuration. It briefly probes
existing lease files with a nonblocking lock and never creates one. Missing
leases, sessions without a workspace marker, unusable configuration or
unreadable trees suppress candidate estimates across the report. An incomplete
scan returns `incomplete: true` and `potential_bytes: null`. A complete scan
with no candidate blocks returns zero. Limits are 150,000 entries, 256
workspace rows, 64 directory levels below the workspace and a five-second
budget checked between operations. Filesystem calls can take longer.

`exclusive_bytes` counts allocated regular-file blocks once within each
workspace. All hardlinks must be present in that workspace for an inode to
contribute to `potential_bytes`. Other linked blocks appear in `shared_bytes`,
which can overlap between rows. The scan skips symlink targets, file contents
and directory blocks. Activity can change after observation, open files can
retain space and filesystem snapshots or compression can affect actual savings.

`orcan storage docker` reports Docker images, containers, volumes and builder
cache using the existing build storage diagnostic. It does not delete data and
can run without a running Orcan container. Daemon free space can be unknown
when Docker is remote; local free space is not a substitute.

Before starting a procedure, the executor checks the state, worktree and artifact
filesystems. Each must have at least 1 GiB free. The worker process
can set `ORCAN_EXECUTOR_MIN_FREE_MB` (1–1048576 MiB); effective executor settings
show the selected value. Workers check the reserve before each procedure command and about once per
second while it runs. If free space drops below it, the command process group
is stopped and the job returns an error, without automatic retry. This is not a
per-job disk quota or a guarantee against sudden disk exhaustion. Parallel builds share
the same disks. A blocked job stays queued with `admission_reason: disk_space`,
does not consume an execution attempt, and is retried through normal admission.
The existing 30-minute queue wait limit still applies. Cockpit Tasks highlights
these jobs. An unreadable filesystem also blocks admission.

Preview expired-data cleanup with `orcan storage clean`. Run
`orcan storage clean --apply` to execute the same guarded retention procedure.
The response counts eligible jobs and unused directory snapshots, and previews
up to 50 candidate paths (`candidates_truncated` reports truncation). A preview
reserves nothing; apply rechecks current locks and state. Normal maintenance
continues to apply the existing retention age automatically.

Maintenance also closes an abandoned `running` attempt as `error` once its
configured execution timeout plus 60 seconds has elapsed and it can acquire the
execution lock. It rechecks state under that lock. Held locks, including locks
inherited by live children, and missing or unreadable lock files prevent this
transition. No procedure is retried and no successful result is inferred. Existing
evidence and worktrees then follow the normal retention rules. A cleanup preview
does not change running jobs.

Active jobs, execution locks, user repositories and shared caches are protected.
Worktrees containing tracked changes, untracked files or ignored files are
retained. Their completed artifacts expire independently, so a changed checkout
cannot keep logs indefinitely. A job's generated files are not assumed safe to
remove merely because Git ignores them. Review retained worktrees
separately; do not use force removal to make a storage check pass. Cleanup never
runs Docker prune or a shared package-cache cleaner, never restarts Orcan, and
may expire oldest completed artifacts early when the detail budget is exceeded.

A reviewed procedure can declare `cleanup_ignored`, a list of literal relative
output directories, for example `["plugins/redis/.venv", ".venv-docs", "site"]`.
Both completion and retention may remove an otherwise unchanged worktree when
all remaining files are Git-ignored outputs under those directories. This uses
ordinary `git worktree remove`, without force. Tracked changes, untracked files,
undeclared ignored paths and output roots that are files or symlinks still keep
the checkout. Archive required evidence before allowing its output directory.
The submitted procedure freezes this list; editing a profile does not change
cleanup permissions for older jobs. Review these paths with the procedure.
New Python, Java and Scala profiles declare their usual environment, cache and
build directories; additional project-specific outputs need explicit paths.

Completion cleanup uses the same conservative worktree check as retention,
including undeclared ignored outputs such as `site` and `.build`. A Git inspection timeout
retains the worktree and does not stop cleanup of other jobs. A directory-setup
failure ends the job with an explicit setup error, even if no report file can
be created; use the compact result for this failure.

Cockpit calls `orcan-executor pulse` for the Tasks badge every 15 seconds. This
endpoint returns only the outstanding attention count and filesystem reserve
status; it does not build board analytics or scan cache/worktree contents. An
unreadable disk returns an unknown reserve status while preserving the count.
The open Tasks panel refreshes its overview every 5 seconds without overlapping
requests. These display updates never acknowledge results or start procedures.


### Generated environments in executor worktrees

Completion and retention recognize standard ignored tool outputs even for older
procedures: Python virtual environments with `pyvenv.cfg`, Python tool caches,
Rust/Maven/Scala `target` directories, Gradle `build`/`.build`/`.gradle`, Node
`node_modules`, and MkDocs `site`. Environment and build directories require the
matching tool configuration or build marker. Git must ignore the output directory,
and it must contain no tracked files. Symlink output roots are preserved.

An otherwise unchanged executor worktree is removed together with those local
environments and build outputs through ordinary `git worktree remove`. Source
changes, untracked files and unidentified ignored outputs still preserve the
checkout. Reviewed `cleanup_ignored` paths cover additional project-specific
outputs. Active jobs and inherited execution locks remain protected; shared
package caches and directories outside the worktree are unaffected.

### Disk budgets and bounded output

New jobs are admitted using actual filesystem free space, not the total size or
number of files in executor worktrees. Worktree sizes are informational: a
partial category scan never blocks a job. The legacy `worktree_budget_mb` and
`ORCAN_EXECUTOR_WORKTREE_BUDGET_MB` settings remain accepted but are ignored.

All sizes below are MiB. Configure them under `plugins.redis` in Orcan settings:

| Setting | Default | Behavior |
| --- | ---: | --- |
| `log_limit_mb` | 16 | Combined command output per job; overflow stops the command and returns an error. |
| `artifact_limit_mb` | 64 | Total copied JUnit and declared artifact payload per job; oversized evidence cannot pass. |
| `detail_budget_mb` | 1024 | Budget for completed log/report directories; maintenance expires oldest completed details first. |

Workers also accept the corresponding `ORCAN_EXECUTOR_LOG_LIMIT_MB`,
`ORCAN_EXECUTOR_ARTIFACT_LIMIT_MB` and `ORCAN_EXECUTOR_DETAIL_BUDGET_MB` variables. Each accepts 1..1048576 MiB.
Service stdout/stderr already rotate at 2 MB per file with one backup per stream.
The per-job log is kept both by step and as a combined log, so their disk payload
can be about twice `log_limit_mb`. Budget cleanup runs about every 30 seconds;
active jobs, temporary source reports, build outputs and protected modified
worktrees can exceed these budgets. This is not a container filesystem quota.
Under low disk space, maintenance can remove clean completed worktrees before
their normal retention time, under the execution lock. Fresh reports keep their
normal retention and detail-budget rules. Active, modified and unidentified
worktrees remain protected; cleanup cannot always recover enough space.

A reviewed procedure can set `cleanup_archived_reports: true`. After archival,
Orcan removes only untracked files matched by that procedure's `junit` globs
whose bytes match an archived XML file. Tracked files, changed reports, unrelated
ignored files and symlinks are preserved. This allows an otherwise unchanged
executor checkout to be removed without retaining a second copy of its reports.
New generated profiles with source JUnit globs opt in; review their output paths.
For older completed jobs, explicitly preview and apply this same rule:

```bash
orcan storage clean --archived-reports
orcan storage clean --archived-reports --apply
```

### Studio build storage

Desktop build storage belongs to the separate
[Orcan Studio repository](https://github.com/aKyther/orcan-studio).
Use `make storage` there to preview its Cargo target, or
`make storage STORAGE_ARGS=--apply` to clean through Cargo.
The Orcan CLI manages runtime and executor storage.


### Optional host-mounted artifact storage

Open `orcan settings` → **Artifact storage**. Set **Artifact storage host path**
to an existing canonical host directory. It can be an SSHFS mount that you already
manage. Orcan does not establish SSH connections or manage keys.

```json
{
  "storage": {
    "path": "/mnt/archive/orcan-data",
    "mount_path": "/mnt/archive",
    "require_mount": true
  }
}
```

When the storage path itself is the mountpoint, leave `mount_path` empty. For a
subdirectory, enter its actual host mountpoint. The exact expected mountpoint is
checked, so an unrelated parent filesystem cannot satisfy the mount requirement
after SSHFS is unmounted. For a normal local directory, disable **Require a
mounted filesystem**. Choose **Use local artifact storage** to disable the path.

Save, run `orcan sync`, inspect `orcan up --plan`, then recreate the container
after active jobs finish. The generated bind uses the same absolute host and
container path, with `create_host_path: false`. A missing/inaccessible path or
missing required mount stops startup before container lifecycle actions. The
container checks permissions and prepares only its own namespaced subdirectory;
there is no recursive ownership change on the storage root. On Linux, configure
SSHFS access so both Docker and the container UID can access the selected path.

New executor attempt payloads go under
`STORAGE/orcan/INSTANCE/executor/JOB/ATTEMPT`. Logs, copied artifacts, reports and
JUnit use this location; the existing detail budget and retention still apply.
SQLite, run locks, scheduler state, worktrees, shell history and Supervisor logs
remain local. Reuse receipts keep their bounded evidence locally as before.
Missing storage pauses admission without creating a local replacement directory.
A write failure during execution produces a local error result; it never retries
the procedure automatically. A storage-path change does not move previous files.
Local legacy evidence remains readable. Before replacing one external path with
another, retain or migrate the old data separately; Orcan does not crawl old
mounts to find it.

The container also exports `ORCAN_SCRATCH_DIR`, prepared as
`STORAGE/orcan/INSTANCE/scratch`, for screenshots and larger disposable dumps.
This folder is user-managed: executor retention never deletes arbitrary scratch
files. No source files or existing data in the chosen storage root are moved.

### What happens to /tmp?

`/tmp` remains a separate **512 MiB tmpfs** by default. Its files use memory
(and may use host swap), disappear with container recreation, and are separate
from the artifact storage bind. Edit **Resources → Temporary /tmp size (RAM)**
(`resources.tmpfs_size`, for example `1g`) if a larger local temporary area is
needed. The limit is shared by all container processes and uses the container's
memory budget; increasing it does not add RAM.

Do not set global `TMPDIR` to SSHFS: build tools, test runners and local sockets
also use temporary directories. For a specific dump/export command that supports
`TMPDIR`, select it just for that command, for example:

```bash
TMPDIR="${ORCAN_SCRATCH_DIR:-/tmp}" your-dump-command
```

Code that writes to `/tmp` explicitly is unaffected by `TMPDIR`.


### Service package and runtime settings

`plugins/redis/` contains the complete executor extension: `src/orcan_executor/`,
`tests/`, `smoke/`, its Python project and lock, settings metadata, Compose overlay
and Supervisor templates. The shared container launcher calls its bundled hook;
the Redis hook validates worker settings before selecting programs. When disabled,
it installs no executor services.

Host configuration and runtime executor settings use the package's `plugin.json`
for defaults and bounds. Standalone executor wheels bundle that descriptor.
Compose requires settings resolved by `orcan up` and forwards all runtime fields,
including storage budgets. The runtime installs this package and its `.venv`
under `/opt/orcan/plugins/redis/`.

`plugins/cockpit/` contains the complete terminal extension. It reads task status
through the executor CLI and does not manage the queue database. Both public
console command names remain unchanged.

### Service readiness and admission status

`orcan-executor doctor` reports two different checks:

- `services_ready` (also the compatibility field `ready`) means the broker and
  selected worker lane are available. Its exit code keeps this meaning.
- `can_start` means those services are ready, storage has the required free-space
  reserve, and the global running-job limit has a free slot at this moment.

`admission.reasons` and `admission.messages` explain low disk space, inaccessible
storage or occupied execution slots. Filesystem details include available bytes
and the required reserve; messages also show MiB. This is a snapshot, not a slot
reservation. Repository scheduling and admission are checked again for each job.
It does not scan checkout contents or require complete size accounting.

The ignored legacy `worktree_budget_mb` is hidden from both settings editors,
plugin help and effective executor settings. Existing configuration values remain
accepted and preserved for compatibility; they do not limit worktree size.
