# Settings terminal UI

Run `orcan settings` in your computer's terminal to change how Orcan starts
or which tools it installs. Your changes stay in a draft until you review and
save them.

## Studio branch and pull request access

On a host with a compatible Studio Bridge, Studio can use Git branches and
open same-repository pull requests from a repository the selected Orcan
instance already reports. Select a configured fetch remote. Git uses the
server’s usual Git credentials and host trust. Studio’s GitHub API access is
separate and uses a token already available to the Orcan process on that server
or a GitHub CLI login for the exact hostname.

Use a short-lived fine-grained PAT restricted to the intended repositories
with **Pull requests: Read** where your organization and GitHub version
support it. Set `GH_TOKEN` for GitHub.com and GitHub Enterprise Cloud with
data residency, or `GH_ENTERPRISE_TOKEN` for GitHub Enterprise Server.
Alternatively sign in through GitHub CLI on the server for the exact host.
For an enterprise hostname, enable the GitHub plugin and configure that exact
hostname in the selected Orcan instance. Studio does not store the token.
The lookup requires a single supported fetch URL and rejects Git URL rewrites
for the selected remote. Install your organization's CA on the server before
using a private HTTPS endpoint.

Review the branch, commit and checkout path before applying. If the branch
moves, refresh and review again. Orcan preserves the original checkout and
its branch. Run Sync explicitly to reconcile the instance after attachment.


## Sections

| To change | Open |
| --- | --- |
| Connected project folders | **Workspaces and projects** |
| Installed assistants and programming tools | **Agents and tools** |
| Browser access and other integrations | **Optional services** |
| [Project build performance](workflows.md#background-builds-and-checks), memory, CPU and time zone | **Resources** |
| Terminal windows and history | **Terminal layout** |
| Where Orcan saves its files | **Host paths** or **Artifact storage** |
| Host tool configuration directories | **Tool config mounts** |
| Files and folders to skip during ownership repair | **Sync ownership exclusions** |
| Options without a dedicated form | **Edit all settings as JSON** |

For a service, open **Setup help and examples** to see how to configure it.
Turn the service on to edit its options. For installed tools, use **Tool
descriptions and build help**. See [Image profiles](image-profiles.md) for what
gets installed when you choose a tool.

## Keys

| Key | Action |
| --- | --- |
| **Up** / **Down** or **j** / **k** | Move between choices |
| **Enter** | Open a section or edit a value |
| **Space** | Turn a service or tool on and off |
| **Escape** | Return to the previous screen |
| **r** | Review the draft |
| **s** | Open review, then press again to save and confirm |
| **q** | Exit and choose whether to discard an unsaved draft |

Use `orcan settings --cli` to answer sequential prompts for terminal layout
and optional services.

## Review and apply changes

Choose **Review and save**. Check the changes and select **Save reviewed
settings**, **Back to editing**, or **Discard changes and close**. If settings
changed in another terminal, reload the file before saving again.

For [Virtual Desktop](plugins.md#virtual-desktop), press **Space** on the service and
choose **Save and sync reviewed settings**. Confirm to sync the entire
selected configuration. With a compatible prepared image, run `orcan up`
when ready. This also applies when disabling the desktop. Other edits
retain the ordinary save-only workflow.

After saving, follow the commands shown by Settings with the same
[instance and path selectors](../reference/cli.md#select-an-instance).
A change to installed
tools needs a new image. A startup change may need you to finish active work
and restart Orcan. Setting a value already in effect may only need
`orcan sync`. Window layout applies to new sessions. Changes to how much terminal history
you can scroll through take effect when Orcan recreates the container.

Use `orcan sync --timings` to see preparation, ownership and reconciliation
times. Each pass rereads templates and checks individual workspace files.

## Preview startup

Run `orcan up --plan` to see which image, services, ports and paths Orcan would
use. The preview reads saved settings without starting Docker or asking for
logins. It also shows whether you need to run `orcan sync` first.

Use `orcan up --plan --json` for script output. The same [startup flags](plugins.md#one-start-overrides)
work in a preview, including `--resume` to inspect the last startup choices.
For service setup details without opening Settings, use, for example,
`orcan plugins help --plugin ssh`.

## Workspace editor

Save or discard your Settings draft before opening **Workspaces and projects**.
It has its own draft and save step. A **workspace** is a named group of project
folders.

1. Choose **Create workspace** and give it a name, or open an existing workspace.
2. Choose **Add projects**. Press **Enter** or **Right** to open a folder,
   **Left** to go up, and **Space** to mark a folder as a project. Press **r**
   to refresh the folder list. Orcan checks Git when you add the selected
   projects to the draft.
3. Choose **Add selected projects** to return to the draft. You can mark folders
   in several places before returning.
4. Open a selected project to edit its name or how Orcan uses it. Git projects
   start with **Worktree**, a separate working copy. Choose **Mount as-is**
   to use the original folder. For a worktree, check the suggested branch name.
5. Choose **Save changes**. Orcan validates the draft and creates the requested
   worktrees. Run `orcan sync` from your terminal to apply the saved changes.

Press **Escape** to return to the workspace list with the draft open. Choose
**Close / discard draft** to leave without saving. A failed save can leave
working copies already created on disk. Check the error before closing the draft.

In `orcan init` or the Settings workspace manager, remove a workspace or
one project and choose whether to keep its directories. Keeping them is
the default. Only registered Git worktrees belonging to this instance and
selection can be removed from disk. Mount as-is directories, other
instances' checkouts and worktrees shared with another workspace stay.

On **Save changes**, each selected worktree with local changes requires
you to type its displayed `workspace/project` name. **Esc** cancels the
save. The sequential `orcan init --cli` cleanup also waits for the final
save and asks separately for each affected worktree. Force permanently
discards staged and unstaged changes, untracked and ignored files.
This includes loose files in uninitialized submodule directories even
when Git reports a clean checkout. Nested Git repositories and uncertain
ownership remain protected. Git
keeps the branch. Back up files first and stop writers before saving.
Changing the target invalidates confirmation. A retry requires fresh
approval. A late filesystem failure can leave directories after the
configuration has been saved. Check the saved configuration before retrying.

## Sync ownership exclusions

If a remote mount or a file under the Orcan data root must keep its owner,
open **Sync ownership exclusions** in `orcan settings`. The list applies to
every workspace in the selected configuration.

- **Add absolute path** skips one host file or directory and its contents.
  Enter the full path, including any spaces, without shell quotes.
- **Add name or glob** skips matching names at any depth. Enter a name such
  as `node_modules` or a case-sensitive pattern such as `external*`, without
  slashes or quotes.

Press **Enter** on an entry to edit it or **d** to remove it and confirm.
Keep `$ORCAN_PROJECTS_ROOT` to skip the managed projects directory by default.
Press **r** to review, then **s** to save. The next `orcan sync` uses the list
without extra flags. Ownership edits alone require no build or restart.

For one run, `--chown-exclude` adds a path and `--no-chown` adds a name or
pattern. Neither changes the saved list. See
[Persistent ownership exclusions](../reference/configuration.md#persistent-ownership-exclusions).

## Tool config mounts

Open **Tool config mounts** to see mounts for the selected instance. Choose
**Add mount** or select an existing mount to edit it. Enter an existing host
directory such as `~/.config/polarion`. Settings suggests a tool name from the
directory's basename. You can edit the name and check the destination under
`/home/developer/.config` before applying the change.

**Add mount** defaults to **Read/write**. Processes in the container can
modify or delete host files through this mount. Select **Access** to switch
to **Read-only**. Existing entries keep their access mode, including read-only
entries with no explicit `access` field. Choose **Apply to draft** when ready. If
validation fails, correct the fields in the same form. To delete an entry,
open it and choose **Remove mount**. **Cancel** or **Escape** keeps the draft
as it was before opening the form.

Review and save the draft, then run Sync and recreate the selected container
when your work is saved. The bind hides any files already at its destination
in the container.

## Artifact storage and temporary files

Choose **Artifact storage** to provide an existing canonical host directory.
For a directory inside SSHFS, also specify the host mountpoint; leave that field
empty when the storage path is itself the mountpoint. Keep **Require a mounted
filesystem** enabled for SSHFS. **Use local artifact storage** clears the path.

Saving changes configuration only. Run `orcan sync`, inspect `orcan up --plan`,
and recreate after active jobs finish. The selected path is mounted read/write
at the same absolute path. Missing storage stops startup; no replacement host
folder is created. Existing artifact files are not migrated automatically.

Executor logs/reports use the path. SQLite and locks remain local. Larger dumps
and screenshots can use `ORCAN_SCRATCH_DIR`; it is separate from the default
512 MiB `/tmp` RAM filesystem. Adjust **Resources → Temporary /tmp size (RAM)**
only when more local temporary space is needed. The artifact setting does not
redirect global `TMPDIR` or move builds/tests to SSHFS.

See [mounted artifact storage](background-executor.md#optional-host-mounted-artifact-storage)
for layout, permissions and retention.


After sync/reconcile, the managed workspace `AGENTS.md` (and generated `CLAUDE.md`
when Claude is installed) includes the configured storage and scratch paths,
mount requirement and use rules, even when the executor is disabled. The workspace
`.manifest.json` also describes these paths. Project-owned instructions are not
rewritten. Context describes configured storage; agents must still confirm the
running bind and scratch path are available before use.

Use scratch for task-specific dumps, screenshots and explicit exports. Keep source,
worktrees, build/test working directories, databases, locks and caches local. Read
bounded diagnostic fragments instead of scanning shared storage or loading whole
logs into context. Remove only your own disposable scratch files when finished.
The sequential wizard accepts `-` to clear the external path or optional mountpoint.

External-storage instructions and manifest paths are generated only when
`storage.path` is non-empty. With no storage configured, or after choosing local
storage, workspace instructions contain no SSHFS/scratch-path guidance. This
also applies when the executor is enabled or an old storage environment remains.

## Diagnostics dashboard

In **Settings → Services**, enable **Diagnostics dashboard** and choose a
free host port. Save, Sync and recreate the selected instance with an image
built with dashboard support. Check `orcan up --plan` first. The default
address is `http://127.0.0.1:8766/` on the Orcan host. The executor uses
8765 by default. Diagnostics accepts loopback binds only and cannot be
combined with the external Docker network plugin.

Use `orcan plugins doctor --plugin diagnostics` for readiness and
`orcan plugins diagnostics` for the same read-only JSON snapshot as the panel.
For a remote host, use an explicit local SSH port forward to its loopback
endpoint. Use a user-controlled local machine because the dashboard
does not require authentication. The HTTP listener is reachable to peers
on the container network.

Orcan samples every 30 seconds by default, even when the panel is closed.
To change it, set **Sampling interval (seconds)** under **Diagnostics
dashboard**. The range is 5 seconds to 1 hour. Save, sync, and recreate the container
to apply the new interval. Shorter intervals can reach the history row limit
before 14 days. Gaps longer than three intervals have no derived rate. CPU is measured in cores, memory in bytes (shown as MiB), and network traffic in
bytes per observed interval on non-loopback interfaces. First samples,
counter resets, and longer gaps have no derived rate. Instance network
traffic includes activity that has no connection to model usage. A pane
count observes the foreground client. It cannot tell whether an agent
is working or how many vendor sessions are saved.

Use the [rollout and pair baseline checklist](../development/testing.md#roll-out-diagnostics-and-establish-a-pair-baseline)
to record the first real-use window. Use the
runtime markers to locate the change. Compare dates with the same workspace,
mode, reviewer count, and optional patch/model filters. Review counts
reflect activity observed within each window. A continued review stays
in the cohort of its starting runtime, with its later runtimes listed
on the review row. Duration needs a comparable clock in one runtime.
An operator-confirmed submission has no observed delivery timestamp. Check coverage before
interpreting the median or slow cases. Open the review rows to see the
revision and runtime run behind each observation.

The timeline separates result saved, pending or ambiguous delivery, and
submission. A retry sends the saved text through the review command. It
does not launch another model. The panel counts controlled client launches
and displays usage only when real measurements are available. Tracked
terminal delivery does not measure hosted model usage. Orcan does not
estimate token counts, costs, or charges from network traffic.

### Measure messages and managed usage

Use **Messages and measured input** to choose a time window and optionally
filter by workspace, opaque pane ID, or exact managed invocation ID. Use
`orcan plugins diagnostics --start UNIX_SECONDS --end UNIX_SECONDS` for the
same JSON. Add `--workspace`, `--tab-id`, or `--invocation` for narrower views.
The timeline shows group, attempt, and measured size for recent events.

A message counts after Orcan observes successful paste and Enter. UTF-8 bytes
measure the rendered text, including Orcan's headings and excluding tmux
framing and Enter. Pending, ambiguous, and manually confirmed deliveries
remain separate. A plain resend is a new submission. Retrying a tracked
result reuses it, and replaying the same accepted reply adds no submission.
Managed prompt bytes measure the exact stdin passed to the client. Git
patch bytes describe the patch only.

Usage belongs to a managed invocation launched within the window. It comes
from structured results on the verified Codex 0.177.4 and Claude Code 2.1.347
adapters. Cached input is shown separately. New input is total input with
cache reads subtracted when both are reported. For Claude, total input
includes cache reads and cache creation. Missing counters and other client
versions remain unavailable. Interactive session context, content typed
directly into panes, and provider charges are outside this measurement.
Time alignment does not identify which message caused a model call.

### Collect interactive usage locally

Enable **Diagnostics dashboard** and **Collect local interactive agent usage**
under **Settings → Services**. Sync and recreate with a compatible image.
Already-running agents keep their settings. Start `claude` or `codex` as usual
in an Orcan workspace tab, or resume a conversation through the terminal CLI.
Direct binary calls and unrecognized option combinations can bypass collection.

Orcan bundles OpenTelemetry Collector core 0.167.0. Its HTTP listener is on
container loopback and has no published port. Claude Code 2.1.347 uses OTLP
metrics for new input, output, cache reads and cache creation. Codex 0.177.4
uses its terminal completion span when it can be linked to a native
conversation. Existing, managed and ambiguous exporter configurations take
precedence. Orcan leaves those launches unchanged and reports collection as
unavailable. The local receiver never forwards telemetry to an external
destination. With interactive collection enabled, Orcan's safe review events
also go through this Collector. The adapter deduplicates their event IDs.
An outage can leave observation gaps while review execution, delivery and
saved results continue independently.

In **Messages and measured input**, select a window and filter by workspace,
pane or interactive session ID. The separate interactive table shows
registered launches, observed token categories and opaque session links.
CLI users can add `--session-id ID` to `orcan plugins diagnostics --start UNIX
--end UNIX`. An unobserved launch means usage is unavailable. Window
attribution uses the recorded observation time. No raw session ID, request
content, account identifier or credential is stored. The receiver can miss
unflushed exports and launches opened during an outage. If the diagnostics
ingestion process restarts, launch registrations expire and an agent needs
a fresh launch or resume to collect again.

Group interactive usage by workspace and role, window, pane, or conversation.
Each grouping presents the same observations from a different view. Do not
add the totals across groupings. Window metrics survive rename or
renumbering and include all measured panes in that window. Pane measurements
stay distinct after a split. A moved pane keeps its pane ID. Its next
measured launch records the new window. Launch details show the window
label and role recorded then, where Orcan can verify them. Resuming in
another window links the conversation and counts only newly observed usage
from that launch.

Use `--group-by window` or `--window-id ID` with the diagnostics activity
command. The existing `--tab-id` option and `tab_id` field still refer to
the pane lifetime. Older observations have no verified window or role.
Tracked review replies still go to the original verified return pane.
Splitting or renaming its window does not redirect that reply.

See the [Claude Code monitoring options](https://code.claude.com/docs/en/monitoring-usage)
and [Codex OpenTelemetry configuration](https://learn.chatgpt.com/docs/config-file/config-advanced#observability-and-telemetry).

See the [Codex non-interactive JSON format](https://learn.chatgpt.com/docs/non-interactive-mode)
and the [Claude Code structured output format](https://code.claude.com/docs/en/headless).

History uses a private SQLite database under `ORCAN_DATA/diagnostics`.
The unnamed instance and named instances use separate paths. History
survives recreation.
Records are kept for up to 14 days while the sampler runs, subject to row
limits. The dashboard stores review metadata and timestamps. Review text,
patches, tokens used for authentication, and provider output stay outside
the dashboard. Use the reported runtime version when comparing observations.
Build revision and image identity can be unavailable.

## Agent review

Use an open reviewer tab with `message` to ask the agent already there.
Use `start` to launch a separate managed review with its own client, model,
and round limits.

### Ask an agent in another tmux tab

In the Orcan workspace, run this from the coder tab in the repository under
review. Use a local base ref and the commit you want reviewed. Send the
scope, checks, reply tab and any explicit limit. Say whether this is a single
review or an authorized fix cycle. No round count is required.

```bash
base=$(git rev-parse --verify 'origin/main^{commit}') &&
revision=$(git rev-parse --verify 'HEAD^{commit}') &&
orcan-review message --to reviewer --text "Review $base..$revision. Verify that the documented startup flags work. I ran the focused CLI tests and docs check. Single review, no edits. Reply to coder."
```

From the reviewer tab, send the verdict and evidence back to the coder.
For example, after running the checks:

```bash
orcan-review message --to coder --text "APPROVED ${revision:?Set revision to the reviewed SHA}. Focused CLI and docs checks passed independently."
```

Set `revision` in the reviewer shell to the exact SHA from the request, even
if the checkout has moved. On a host tmux
session, use `orcan settings review message` with the same arguments. Use
`./bin/orcan settings review message` when testing from the Orcan source checkout.

A tab has an **index**, such as **#1**, and a **window name**, such as
`coder`. Both `--to` and `--reply-to` take the exact current window name.
If #1 is named `coder`, use `coder`. A stale name such as `tab-1` is refused
and Orcan can suggest the current name at that index. Confirm it before retrying.

Orcan delivers within the sender's tmux session to one matching window with
one pane. Claude Code or Codex must be in the foreground and ready for input.
Leave copy mode first. Orcan preserves line breaks and submits with Enter.
A generic window name can receive a message. The window name selects an
agent profile at fresh launch only if it resolves to a recognized role or
custom profile. See [Roles for tmux tabs](#roles-for-tmux-tabs) for suffixes
and rename behavior.

Ask the current agent to send work by role or exact tab name. For example,
“Write to coder with a plan and have them work with reviewer” authorizes the
agent to send the plan and coordination instructions in the same turn.
Ask for a draft or copy-ready prompt to keep the message in chat.

### Reuse verified context

Share the conclusion and point to the source file, symbol or test that
supports it. Include the base and target SHA and say whether the working tree
was clean. For local work, identify the relevant staged, unstaged and untracked
files. The same HEAD can describe different work in two tabs.

Before relying on earlier findings, check current instructions, the requested
range and local changes, including related callers, configuration and fixtures.
Reopen the affected sources if they changed, the decision carries risk, the
evidence is incomplete or anything is uncertain. Read the full required diff.
Earlier conclusions can guide independent review but cannot replace it.
The assistant checks evidence and routes implementation and testing to the
coder. Existing authorization and review limits still apply.

### Hand off test evidence

Include the exact command, scope, environment, revision, working tree state,
result counts and omissions. Remove secrets and private paths. Keep passing
logs out of the message. This example records a local run of the
[tmux latency checks](../development/testing.md#cargo-profile-comparison).

```text
Coder, Linux, tmux 3.6a, private 120×30 PTY, offline
Base and HEAD 99a4cfd5601a433af06952d5e622194986e3e0ac, dirty tree
Local scripts/dev/tmux-latency.py and tests/host/test_tmux_latency.py
Scoped git diff SHA256 0bbf5d5638621bf45c228aa244dbf95d16c840ae0d7a1607f001c1944bfa15f2
UV_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 make test-host TEST_ARGS="tests/host/test_tmux_latency.py --tb=short -p no:cacheprovider"
2 passed, 0 failed, 0 skipped. Private writer probe, identical fixture inputs
and sample boundaries checked. No real compilation or browser in this test run.
```

The digest covers only the two tracked files named above. Check untracked
inputs separately. For example, the real build comparison also needs the
performance module and wrapper. A reviewer checking a compilation claim must
independently exercise that path within the authorized scope or report the gap.

Rerun affected checks when inputs change, risk warrants it, rules require it
or evidence is missing. Avoid repeating a full suite solely because the work
changed hands. Never carry a pass forward automatically. Each authorized review
still requires an independent check of the decisive case.

### Close a review between tabs

The assistant names the owner, acceptance case, authorized reviewers,
any explicit limits and return path. The coder owns implementation and fixes.
Name a documenter only when documentation and delegation are in scope. These instructions guide
the agents. Orcan does not start a review or grant editing rights on its own.

The reviewer independently checks the decisive case and replies once through
the requested route. Include the reviewed SHA, evidence and any gaps.

| Tab verdict | When to use it |
| --- | --- |
| `APPROVED` | No blocking issue remains. |
| `CHANGES_REQUESTED` | An in-scope correction is required. |
| `BLOCKED` | Evidence is missing. Explain what would allow a decision. |

Use P0 for critical risks, P1 for serious defects, P2 for test or maintenance
gaps and P3 for optional suggestions. State the impact that makes a finding
blocking. A preference alone does not require another round.

A single tab review stays single. An authorized fix cycle between tabs has
no default round limit. Review, commits and publication each need permission.

1. After `CHANGES_REQUESTED`, check the findings against the agreed behavior.
   Before editing, the coder checks that another review is authorized, the
   reviewer is available and any user limit allows it. Otherwise stop and
   report the blocker.
2. Fix only confirmed blockers and regressions. Send each ready revision
   with the exact base and target, changes and checks. For uncommitted work,
   include the working tree state and a digest covering the exact diff.
   The coder waits for the verdict before making more changes.
3. The reviewer independently checks each new revision. Stop on `APPROVED`,
   `BLOCKED`, an unchanged diff, reaching the user’s limit, withdrawn
   permission or a repeated dispute without progress. Escalate disputes with a concrete case.

Approval covers only the reviewed revision. If a revision cannot be reviewed
after editing, stop edits and publication. Report `PENDING_FINAL_REVIEW`,
the last verdict, reviewed and current revisions, and the blocker.

Managed reviews retain separate limits, costs and the first-line format
`APPROVE`, `CHANGES_REQUESTED` or an authorized `QUESTION`.

### Recover a failed delivery

A managed `start`, `next`, or `answer` call can send results to a ready
tab with `--reply-to coder`. Orcan checks the recipient before running the
review and again before delivery. A completed verdict is printed in the
sender's terminal even if delivery fails.

Check the intended pane by its exact name. If the message was submitted,
stop. If the exact draft is still in the input field, submit it once when
the agent is ready. If neither is present and you confirmed delivery did
not occur, copy the saved result from the sender's output and use `message`
to send it to the verified recipient. Include the reviewed revision when
the result needs context. If delivery is unclear, confirm with the recipient
before resending. Save the original verdict and revision in a text file
if you need to resend it later from the sender's tab.

```bash
orcan-review message --to coder --text "$(cat /path/to/saved-result.txt)"
```

Retry delivery with `message`. The `start`, `next`, and `answer` commands
are for running the review.

### Track a return address for a review

On Linux, send a tracked request from the repository under review. Orcan
records your pane as the return address. Use `--session` only when you
explicitly choose a reviewer in another session on the same tmux server.

```bash
orcan-review request --session workspace-b --to reviewer --base origin/main --revision HEAD --text "Check startup flags. Focused CLI and docs checks passed."
```

Submission returns after the delivery attempt. The sender can continue working. The
reviewer receives the committed revision, scope, request ID, and a reply
command. The request ID fixes the reviewed revision. Replaying the same
accepted text returns its status without sending it again. From the selected pane, the reviewer publishes the completed result:

```bash
orcan-review reply REQUEST_ID --text "APPROVED ${revision:?Set revision to the reviewed SHA}. Focused checks passed independently."
```

Use `message` for a handoff without a tracked return address. Use
`orcan-review status REQUEST_ID` for the two delivery states, and add
`--result` to read the saved answer. Use bare `status` to list requests in
which the current pane participates. A submitted request awaits a result.
A saved result can be pending even when the review is complete. Submitted
means tmux sent the text and Enter. Orcan cannot tell when the agent read it.

Names and indices can change while a request is open. The return address
continues to identify the original pane, including after a rename. Closing
or respawning a pane or restarting the tmux server invalidates its address.
Make the intended pane ready, then use `orcan-review retry REQUEST_ID` for
a pending delivery. For an ambiguous delivery, inspect the pane first.
Use `--mark-submitted` after confirming submission, or `--confirmed-unsent`
only after confirming neither a submission nor a pending draft exists.

The requester can explicitly choose a new return pane for a saved result
with `retry REQUEST_ID --session SESSION --to WINDOW`. If the original
requester pane is gone, supply the original recovery key with `--author-key`.
Keep that key private. A retry or retarget uses the saved result and
does not run another review.

Tracked requests and results are stored privately under
`~/.local/state/orcan-review-routes`, with a limit of 128 requests.
Ordinary records expire after seven days and are removed when a new request
is created. Ambiguous deliveries keep their reservation until explicitly
resolved so another request cannot submit an earlier draft.

### Track several independent reviews

Start a group with one revision and a separate scope for each exact
session and window. Each pane receives its own request and reply command.

```bash
orcan-review request-group --base origin/main --revision HEAD \
  --reviewer workspace-b reviewer "Check settings validation" \
  --reviewer workspace-c reviewer "Check delivery and recovery examples"
orcan-review group-status GROUP_ID --results
```

Group status shows expected reviewers, returned results, and results
submitted to the return pane. A slow or unavailable reviewer leaves their
own request pending. Retry one child by its request ID. A retry leaves
other requests alone. The author reads the individual results and decides
how to act on them. Review rounds apply to a managed client, while group
size counts explicitly chosen in-session reviewers.

### Start a separate managed review

Open **Agent review** in `orcan settings` to choose Claude Code or Codex, set
the models used for reviews, and allow up to five rounds per cycle. Claude
defaults to Sonnet and Codex defaults to `gpt-6.2-sol`. Edit the model ID if a
different model is available for your client. Claude uses an estimated USD
budget per call. Both clients have a three-minute timeout per call.
Controlled Codex runs use existing authentication and the selected model
with a fresh, read-only session. They skip user configuration and disable
shell commands, subagents, apps, plugins and web search for that run.

Run the command from a Git checkout on the host. Inside an Orcan workspace,
use `orcan-review` with the same subcommands. Existing containers need an
image build and recreation to pick up the command. Run `orcan sync` after
saving review settings to update the workspace's configuration. Review compares
committed `HEAD` with its merge base against the supplied local ref, such as
`origin/main` or `origin/master`. Pass `--revision SHA` to review another
locally available commit. The client receives the patch and author notes.
**Maximum patch per call** defaults to **256 KiB** and accepts 16–1024 KiB.
The cap applies to the patch sent to the model. After the first round, that
patch contains changes since the last reviewed revision. Oversized patches
are rejected before the client starts. Split the changes or raise the cap
in Settings. Larger patches can increase model usage.

```bash
orcan settings review start --base origin/main --revision HEAD --notes "Check the documented flags"
```

Without `--rounds`, `start` requests one round. The `review.max_rounds`
ceiling defaults to five. Explicit settings still apply. The ceiling grants
no permission for extra paid calls. For an authorized managed cycle, pass
`--rounds N` within the configured limit. After findings, commit a
changed patch and run `orcan settings review next --notes "Explain the fixes"`.
Approval ends the cycle. Failed launches after reservation count toward the
limit. Use `orcan settings review close` to close an interrupted or failed
cycle. `--client` and `--model` select overrides when starting a cycle.
The host and container each keep local cycle state per checkout. Named
containers also keep state per instance, even when they share the cache.
After upgrading a named container, start a new review cycle. Continue a
cycle from the environment and instance where it started.

An explicit `CONFIG` selects the same file for Settings, host review, sync
and startup. Resolve a relative path from the invoking directory.

**Maximum question replies per cycle** is zero by default. Raise it in
Settings and pass `--questions N` at start to authorize up to five replies
separately from review rounds. If the reviewer asks a question, use
`orcan settings review answer --text "Author's answer"`. The review continues
on the same commit using the model selected at start. Each reply starts one
additional client call, with the same per-call timeout and Claude budget.
For example, one review round and two allowed replies authorize at most three
client calls. These controls apply to Orcan's review command. A slash command
started directly in Claude Code or Codex follows the client's own settings.

### Authorship and publication

Before committing or publishing, agents must check their own additions
for AI signatures. This applies to commits and to GitHub, GitHub Enterprise
and GitLab pull requests, merge requests, issues, work items, comments,
reviews and replies. Leave out model co-author trailers, assistance
footers, signature emoji and session links.

When editing an existing description or reply, keep all previous signatures,
credits, authorship, trailers and cryptographic signatures intact. This
includes AI credits someone else added. Never clean up past content or
rewrite history to apply this rule. Git signing stays under user control.
Publication still needs separate authorization.

The Orcan image supplies a Claude Code policy in
`/etc/claude-code/managed-settings.d/90-orcan-attribution.json`.
It sets [Claude attribution](https://code.claude.com/docs/en/settings-reference#attribution)
to empty strings for `commit` and `pr`, and disables `sessionUrl` on
clients that support it. This covers existing homes in the updated image
without rewriting user settings, hooks or extra launch arguments.
Managed review also passes the same settings when launching Claude on
the host. Other enterprise policies or a client without support for these
settings can affect the result.

The shared instruction applies to Claude and Codex through generated
workspace instructions, Quick Review, project starters and role launches.
Check the final draft yourself before publishing. Orcan does not intercept
Git or forge traffic. Existing sessions and custom instruction files are
not rewritten.

### Roles for tmux tabs

Rename an Orcan tmux window with **Ctrl+Space**, then **,**. Use a built-in role
name, `coder`, `reviewer`, `assistant`, or `documenter`, optionally followed
by a numeric suffix such as `documenter-2`. On a fresh launch, Orcan passes the
matching role to the client. After a hook confirms the launch in the selected
pane, the status bar shows `[♣]`, as in `coder [♣]` or `coder-2 [♣]`. This
also applies to custom profiles.

On resume or continue, Orcan does not add the role again or show `[♣]`.
Its absence does not mean earlier instructions were lost. **Run**, **Ask**
and **End** track turn events independently.

Allow time for the first hook and the shared status refresh. The marker can
linger until refresh after exit or disappear after 15 minutes without a
fresh signal. It does not indicate task progress or success.

The coder and reviewer profiles include guidance for Python, Scala, and Java.
Use the assistant profile to talk through technical decisions, analyze code
in the workspace, and develop prompts ready to give to another agent. The
built-in assistant analyzes, decides, coordinates and checks evidence. Even
“implement it” tells the assistant to send code, tests and fixes to the coder
through Orcan. You do not need to name the coder. If there is no unique ready
coder, the assistant reports the blocker and leaves files untouched. Discussion
and requests for a prompt alone stay in chat. Review, publication and deployment
each need separate authorization.

Use `documenter` to plan, write, or review guides, configuration examples,
and Mermaid diagrams. The profile favors plain English and short first-run
instructions, and asks the agent to verify examples against the product.
Add `documenter` to a custom initial tab layout if you want it on new sessions.

An exact profile name wins before Orcan tries removing one numeric suffix.
A name assigned by tmux automatic rename does not assign a role.
Rename the window to `scratch` to clear the label and the assignment for
future sessions.

Run `claude` or `codex` from the interactive Bash or Zsh shell in that
window to start a new local session with the role. Look for
`Orcan role: coder` or the corresponding role name when the client starts.
Agents already running keep their original instructions.
Orcan appends instructions for Claude and combines the role with the
effective developer instructions for Codex. Both clients continue to load
their normal repository instructions. Claude reads the role from an
anonymous file. Codex receives the merged instructions as a configuration
argument, so role files should not contain secrets.

To override or add a profile, put a UTF-8 Markdown file in
`roles/<id>.md` under the active host `ORCAN_HOME`, then run `orcan sync`.
For a named instance, use its configuration home and run
`orcan --instance NAME sync`.
Use ASCII identifiers of at most 64 characters, starting with a lowercase
letter and containing only lowercase letters, digits and hyphens. Each
profile must contain text and fit within 16 KiB. Orcan accepts up to 64
custom profiles, including overrides. Sync stops if you exceed that limit.
The name `scratch` is reserved for clearing a role. Orcan ignores filenames
that do not match the identifier rules or end in anything other than `.md`.
Use regular files in a real directory. Sync reports unreadable files and
invalid profile contents by identifier. An invalid override blocks the
built-in profile of the same name. The client starts without a role and
reports the load failure.

Role loading works with `codex --yolo`. The Orcan shell alias for `claude`
also translates `claude --dangerous` to `claude --dangerously-skip-permissions`
for supported fresh launches in tmux, including windows without a role.
Standard input and output must both be attached to a terminal. The adapter
passes the original arguments through for `--resume`, `--continue`, other
noninteractive modes, explicit Codex profiles or remote modes, and
unrecognized switches. After an Orcan restart, `codex resume` and Claude
`--resume` or `--continue` use the client's normal saved-session behavior.
An explicit `claude --append-system-prompt-file FILE` uses your prompt file
and bypasses role loading.
Use `command claude` or `command codex` to bypass the shell adapter.
Built-in profiles ship in the image. To use updated wording, rebuild or
pull the updated image and recreate the container, then start a fresh agent.
`orcan sync` updates custom profiles only. An override continues to take
precedence. To return to the built-in profile, move the override outside
`roles/`, sync that instance and start a fresh agent.

### Project memory from reviews

A controlled review can propose up to three durable notes. After the cycle
approves, exhausts its rounds, or is explicitly closed, inspect the latest
verdict's proposals and save the ones you approve individually. With
`--reply-to`, the recipient sees when proposals are available. Inspect them
in the checkout that ran the review.

```bash
orcan settings review memory list
orcan settings review memory save TOKEN
```

The list shows each note's text, source, reviewed commit, base and approval
token. A source must refer to a file in the patch sent for that verdict.
If the proposal includes a line number, it must appear in that patch. The
token identifies the exact proposal you approved. Saved notes go to the
project's existing memory shared across Git worktrees. To replace a note,
inspect it with `orcan memory --project . show ID` and pass its current
`--expected-sha256 HASH` to `memory save`. List and save run locally.

Start a cycle with `--recall "search keywords"` to include up to three project
notes, with a combined search output budget of 3000 UTF-8 bytes. The cycle
reuses this snapshot for later rounds and clarifications. In an Orcan
container, use `orcan-review` for the same commands.
