# Orcan flow: build, runtime, interfaces and context

Orcan manages local working context and processes. Agents remain separate tools;
Orcan does not choose a model or send their conversations to another model.

```mermaid
flowchart LR
  config[JSON build profile] --> image[Orcan image]
  image --> runtime[Host CLI: up / sync / enter]
  runtime --> plugins[Runtime plugins and checks]
  runtime --> workspace[Workspace context]
  workspace --> shell[tmux / shell]
  shell --> cockpit[Cockpit interface]
  workspace --> memory[Brief and selective knowledge]
  plugins --> executor[Redis / Celery executor]
  executor --> result[Compact result; full artifacts on demand]
```

Your saved choices set up the image, the running environment and the files
an assistant can read in each workspace.

## One operation at a time

See [First session](../getting-started/quickstart.md) for the full setup.
After changing an existing workspace, run `orcan sync`. A change to installed
tools also needs `orcan build`. Start the prepared environment with `orcan up`
and open a terminal with `orcan enter`.

Generated instructions describe the installed assistants and available tools.
An open assistant session should reread them after changes.

## Built-in plugins

See [Startup plugins](plugins.md) for configuration, temporary startup choices
and diagnostics. The Cockpit diagnostic reports availability, memory and disk
space. To check a specific terminal session, open it in Cockpit.

## What Orcan keeps between sessions

| What | Where to find it |
| --- | --- |
| The current goal, decisions and next step | The workspace's `.orcan/session-brief.md`. Press **F5** in Cockpit to preview it. |
| Facts you want to reuse across sessions | Project notes saved with `orcan memory`. Notes are shared across worktrees of the same Git repository. |

An assistant can update the brief before handing off work. Orcan archives
the previous version. The next assistant can read the brief and look up
specific project notes when needed.

### Find a project note

```sh
orcan memory --project /canonical/repo remember build-tests \
  --title 'Selected test workflow' --text 'Use the checked-in selected procedure.' \
  --tag tests --source README.md
orcan memory --project /canonical/repo search 'selected tests' --limit 3 --budget 3000
orcan memory --project /canonical/repo show build-tests
orcan memory --project /canonical/repo status
```

Inside Orcan, use `orcan-memory`. Put `--project` before the subcommand.
Search checks saved text and uses tags and titles to rank matches. Sources and
timestamps help you decide whether a note is still accurate. Updating or
forgetting a note requires its current hash so an older version cannot replace
a more recent edit.

The managed Claude setup can look up existing notes from the current project
during a conversation. Orcan uses the prompt locally for that lookup. A session
can also load a short brief at startup. See [Brief compaction](../reference/cli.md#brief-compaction)
for archiving and updating the handoff.

### Hand off a repeatable task

When a build or test procedure has been verified, update the existing project
guide with when to use it, the commands, and what a successful run proves.
Reuse that link or file reference in later assignments. For Orcan, see
[Testing](../development/testing.md#local-workflow).

Give the receiving agent the task, the procedure to follow, and the result
you need back. If a saved project decision applies, include its note ID or
source and the revision at which it was verified. Look up the note before
including it and check that it still applies to the target checkout.

When review is authorized and a reviewer is available, the coder asks for an
independent check of the committed changes, especially when they cross layers
or affect existing users. The request names the base and committed revision,
what to examine, and the checks already run. The coder records the outcome
in the handoff. See [Agent review](settings.md#agent-review).

For a Studio bridge assignment, point both coder and reviewer to
`docs/development.md#opt-in-check-against-the-real-orcan-bridge` in the
Orcan Studio checkout. Its named-tabs example shows how to specify the two
revisions, the applicable contract, and the evidence to return. Ask the coder
to run it and the reviewer to repeat it independently.

Use the session brief to record which part of the task is complete and what
needs to happen next. A project note can keep the verified finding and point
to its source for future tasks.

## Bounded work under pressure

Use [Terminal layout settings](daily-use.md#adjust-tmux) to choose the scrollback
limit. By default, tmux keeps up to 20,000 history lines per pane.

The cockpit uses time and byte budgets per PTY callback, with a bounded chunk size,
then returns to the event loop. Linux's readable-fd notification schedules the next
read; it does not accumulate an extra self-scheduling callback chain during output
floods. This provides backpressure rather than dropping terminal output. Brief
previews and reconnect-state reads are bounded before decoding/parsing.

```json
{
  "cockpit": {
    "pty_read_bytes": 262144,
    "pty_read_ms": 8,
    "pty_chunk_bytes": 16384,
    "peek_chars": 1200
  }
}
```

These are runtime settings: sync and restart the cockpit session to use them.
They do not reserve RAM/disk, cap a child agent's memory, limit tmux's own history,
or guarantee availability after container OOM or disk exhaustion. `resources`
controls container limits. Direct shell/tmux access is useful when diagnosing the
UI separately. No live container settings are changed merely by checking diagnostics.

For [background checks](background-executor.md), return control after submitting an
exact committed SHA. Successful stdout never enters agent completion messages.
Failure excerpts are bounded; full logs/XML are consumed in explicit chunks.
Dashboard instrumentation stays out of agent results. A background process avoids
blocking a turn, but does not itself make tests faster or prove token-cost savings.

## Automatic cache maintenance

Orcan checks shared tool caches once per hour, starting when the container starts.
This service works without Redis or the background executor. One shared lock and
last-run marker prevent containers using the same cache from pruning it together.

The hourly interval is a check frequency, not a one-hour lifetime for packages.

| Tool | What Orcan does | What stays |
| --- | --- | --- |
| uv | Runs native `uv cache prune` hourly, with a short lock wait; busy runs are deferred. | Useful cache entries remain according to uv's own rules. No `--force` or `--ci` is used. |
| Gradle 8+ | Installs a native unused-entry policy: downloaded resources 14 days, generated resources and snapshot distributions 7 days, released distributions 30 days. Gradle 8.8+ build cache entries use 7 days. | Recently used entries remain. Gradle applies cleanup during its normal lifecycle, generally at most daily; Orcan does not launch builds just to clean caches. |
| Cargo 1.88+ | Sets `CARGO_CACHE_AUTO_CLEAN_FREQUENCY` to `1 hour` unless already set. Cargo checks its native age-based cleanup during normal use. | Cargo's default retention ages stay unchanged. Installed programs and project `target/` directories are not removed by this service. |

uv pruning is not an age-based or fixed-size cap. These policies reduce stale
cache accumulation; they cannot guarantee a maximum cache size or reclaim space
immediately. Older Gradle/Cargo versions retain their own supported behavior.
See the native [uv cache](https://docs.astral.sh/uv/concepts/cache/),
[Gradle retention](https://docs.gradle.org/current/userguide/directory_layout.html#dir:gradle_user_home)
and [Cargo cleanup](https://doc.rust-lang.org/cargo/reference/config.html#cache)
documentation.

Orcan creates `gradle/init.d/orcan-cache-retention.gradle` only if it does not
exist. Existing content is preserved. Custom Gradle/uv cache locations and
symlinked cache roots are skipped by the hourly service. No recursive cache
removal, `cargo clean`, or deletion of installed tools is performed.

To disable Orcan's policy, run inside the container:

```bash
touch "$XDG_CACHE_HOME/orcan-maintenance.disabled"
```

uv skips its next hourly pass; the installed Gradle policy checks this marker on
its next invocation. New Orcan shells default Cargo's cleanup frequency to
`never` while the marker exists; an explicit frequency setting takes precedence.
Remove the marker to allow the policy again. Existing shells retain their
exported Cargo setting until reopened. Gradle and uv may still perform their
own normal cache management independently of Orcan.

Service results are in
`~/.local/share/orcan/history/supervisor/childlog/cache-maintenance.err.log`.
Busy or unavailable uv caches are reported as deferred rather than forcibly
cleaned. Cache checks are separate from `orcan storage clean`, which manages
executor-owned completed data. To activate this feature on an existing runtime,
finish active work, rebuild the Orcan image and recreate the container.
