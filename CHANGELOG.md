# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
- Attention now tracks Claude turns after selecting a session with `claude --resume` or `claude -r`, including `claude-yolo --resume`.
- tmux tabs replace role labels with `[♣]` once a hook confirms a client launched with the matching role in the selected pane.
- Workspace reconciliation reads shared agent templates once per pass and avoids rereading unchanged instructions. Each workspace still gets its own checks.
- Shortened the four built-in tab profiles. Existing custom profiles still take precedence.
- Attention recognizes the Codex resume picker and keeps npm launches visible as unknown after the switch from Node to the packaged binary. Run, Ask and End still require explicit turn signals.
- **Ctrl+Space w** builds only the visible page of native tmux actions and preview targets. Each opening still reads current configuration and session data.
- Authorized tab fix cycles require review of each revision with no default round limit. Single reviews stay single. Managed review still defaults to one round with a configurable ceiling of five by default.
- Opening a workspace now refuses conflicting tmux sessions instead of replacing them. Reattaching requires the same workspace name and root.
- In **Ctrl+Space w**, a matching unmanaged tmux session no longer hides a configured workspace or its brief preview.
- In **Ctrl+Space w**, press **/** to filter workspace and Review names. Live sessions show recent agent signals from the shared tmux snapshot.
- **Ctrl+Space w** lists newly added workspaces first, marks the current client’s session and distinguishes live sessions from new ones. Live Reviews stay in a separate section, newest first. Press **i** and choose a workspace or review to preview Project and Next without switching.
- In tmux clients narrower than 120 columns, **Run**, **Ask** and **End** give their space to window tabs. Agent markers and shortcuts remain available.
- Quick Review now requires `--base-branch` for `mark-reviewed` and shows the branch in the confirmation popup. Missing or mismatched Git pins block marking and require a full review.
- Inspect [Quick Review context](docs/en/guides/terminal-ui.md#main-pr-context) before resuming with **Ctrl+G → V** or `orcan-quick-review context`. See current brief headers, local work and the delta since an explicitly marked pair. GitHub notes and CI require a separate request. Marking is local and grants no approval.
- Quick Review protects a fetched PR head if Check or Refresh stops before recording it. Recovery of a 5.1.0 journal stops if only the new base explains an earlier source commit.
- Inspect Quick Review workspaces with **Ctrl+Space R → Ctrl+L** or `orcan-quick-review lifecycle`. Compare record age and tmux sessions locally. Request the main PR state and separate Cleanup and Delete estimates when needed. Removal still requires individual confirmation.
- Quick Review keeps the last verified PR head through repeated Refresh interruptions and tracking reflog expiry. Check and the push guard detect a later rewind even when the local branch moved before the review record was saved.
- Protect files under uninitialized submodules during review refresh, cleanup and managed worktree removal. Quick Review guards rewound pushes and changed base branches, resumes verified interrupted advances, and supports confirmed Delete on older detached entries. Use **Ctrl+G → I** for selected disk use and **Ctrl+Space L** for the last session. Built-in roles now cover review-specific responsibilities.
- Open a GitHub or Enterprise pull request from native tmux with **Ctrl+Space R**. [Quick Review](docs/en/guides/terminal-ui.md#quick-review) verifies the PR and sets up a private worktree tracking its source branch, including same-host forks. Resume local edits and commits, compare local and remote tips, refresh only by clean fast-forward and use an explicit `git push` with destination checks. The original checkout stays untouched. Paste a URL directly, fetch bounded PR history and find live reviews below regular workspaces in **Ctrl+Space w**. Archive and Cleanup preview their scope and require confirmation.
- Refresh Quick Review in place by verified fast-forward. Retry interrupted operations and [inspect disk use](docs/en/guides/terminal-ui.md#inspect-space-and-recover-interrupted-operations) with `orcan-quick-review space`. The native **Ctrl+Space R** and **w** menus start fewer processes.
- [Add sandbox projects to a Quick Review](docs/en/guides/terminal-ui.md#add-projects-to-a-review) with **Ctrl+G → +** or the container CLI. Choose a shared mount, a private worktree at local HEAD or another PR with a verified push destination. Extra checkouts survive refresh of the main PR.
- Tell agents to omit their own AI signatures on commits and GitHub, Enterprise and GitLab contributions while preserving existing credits and signatures. Disable automatic [Claude attribution](docs/en/guides/settings.md#authorship-and-publication) in the image and managed review.
- Permanently delete one Quick Review with **Ctrl+G**, **Z** or `orcan-quick-review delete` after confirming its name and snapshot. In init and Settings, keep managed worktrees by default or confirm each dirty worktree by name at save time.
- Document [test handoffs](docs/en/guides/settings.md#hand-off-test-evidence) with a real local run and require independent verification of the decisive case during review.
- Guide the assistant, coder and reviewer to [reuse verified context](docs/en/guides/settings.md#reuse-verified-context) after checking revisions and local changes.
- Compare [private tmux latency during offline Cargo builds](docs/en/development/testing.md#cargo-profile-comparison) across all three performance profiles.
- Choose Normal, Balanced or Interactive in Settings → Resources to [adjust priority and Cargo parallelism](docs/en/guides/workflows.md#background-builds-and-checks) for new project builds.
- Preview potential runtime savings by workspace with [`orcan storage plan`](docs/en/guides/background-executor.md#disk-budgets-and-bounded-output), including protection reasons and incomplete scans.
- Skip rereading the requested task manifest when ranking related context by ID.
- Limit the shared tmux status refresh to panes carrying an agent signal while keeping the full navigation list.
- Match literal ownership exclusions by name and prepare each glob once per sync walk.
- Route implementation requests from the built-in [assistant](docs/en/guides/settings.md#roles-for-tmux-tabs) to a ready coder even when the user omits the role name.
- Skip workspace record scans for `orcan attention --agents`, status bar agent popups and refreshes in Agents or Panes.
- Run individual builds and checks with [lower CPU priority](docs/en/guides/workflows.md#background-builds-and-checks) using `orcan-project-tool --profile background`.
- Show CPU and memory limits, throttling, resource pressure and free disk space in Attention Resources. Add a [private tmux latency test](docs/en/development/testing.md#native-tmux-latency).
- Inspect the largest project runtimes and shared caches with [`orcan storage audit`](docs/en/guides/background-executor.md#storage-and-low-space-admission). Count hardlinked files once across categories.
- Default new [tool config mounts](docs/en/guides/settings.md#tool-config-mounts) in `orcan settings` to read/write. Existing mounts keep their access mode.
- Save [ownership exclusions](docs/en/guides/settings.md#sync-ownership-exclusions) for files, directories and name patterns in `orcan settings` so every `orcan sync` applies them.
- Clarify [review handoffs between tabs](docs/en/guides/settings.md#close-a-review-between-tabs), including ownership, priorities, reply routes and fixes awaiting review after the last round.
- Guide agents to use [quiet project checks](docs/en/guides/background-executor.md#short-local-checks), share concise results and preserve independent review. Optionally summarize noisy local JUnit runs with `orcan-verify`.
- Enable a shared, authenticated [Virtual Desktop](docs/en/guides/plugins.md#virtual-desktop) from Settings with Save and sync, then use `orcan up` and `orcan url --desktop` to watch or control graphical apps in a browser.
- Inspect retained interactive and managed token usage by workspace, role, session or day with `orcan attention --usage` or Ctrl+T inside Attention.
- Select project notes, decisions, tasks and file references on demand with `orcan context task` or `orcan-task-context`.
- Sample CPU, memory and process counts with `orcan attention --resources` or Ctrl+G inside Attention.
- Search task checkout observations in History and link an explicit Git result with `orcan-inbox complete --commit`.
- Search completed work, archived brief headings and decisions tagged `decision` in tmux History and `orcan attention --history --filter TEXT`.
- Click agent counts in the tmux bar to filter Attention, see tab markers and press Ctrl+Space N to visit the next agent alert.
- Show Codex and Claude Code turn signals and permission requests in tmux Attention and `orcan attention --agents`.
- Add Orcan Attention to tmux and the CLI for cross-workspace tasks, managed reviews, recent work and live pane navigation.
- Explain how to select and copy text across screens in tmux help.
- Show the Codex Ctrl+O shortcut for copying the last completed response in tmux help.
- Add reviewed Studio workspace project attachment from reported Git branches and same-repository pull requests.
- Preserve literal host directory paths in the tool config mount editor.
- Ask the coder to seek an independent check when review is authorized and a reviewer is available.
- Add a Settings form for adding, editing and removing host tool config mounts.
- Ask the reviewer to verify exact revisions, isolate regressions, and document the scope of image and migration checks.
- Ask the coder to verify cross-layer changes through normal entry points and report the scope of each check.
- Group interactive usage by tmux window, pane, workspace and role, or native conversation.
- Route review observation metadata through the local Collector when interactive collection is enabled.
- Collect opt-in local token usage from supported Claude Code and Codex terminal launches.
- Show submitted message bytes and observed managed-review token usage in diagnostics.
- Configure the diagnostics sampling interval in Settings, with a 30-second default and a 5-second minimum.
- Add a local diagnostics dashboard for workspace activity, review delivery, and resource observations.
- Ask the coder to document user-facing changes and use clear names with brief rationale comments.
- Track independent reviewers for one committed revision with partial group progress.
- Refine the documenter profile and define how it requests a project contract check from the reviewer.
- Track same-server review requests with a saved return address and explicit result retry.
- Let Studio plan and save host tool config mounts through an Orcan-owned settings review.
- Add the built-in documenter tab role for user guides, configuration examples, and documentation review.
- Mount selected host tool configuration directories in an instance with read-only access by default.
- Streamline the built-in assistant profile and clarify assignment, verification, and engineering review expectations across roles.
- Let Studio review and save initial terminal tab layouts through an Orcan-owned settings plan.
- Show the current tmux window name when review delivery receives a missing numbered tab name.
- Persist GitHub CLI logins across container recreation with an opt-in private file profile per instance.
- Use an Orcan GitHub file profile explicitly from the Linux host with `orcan gh`.
- Set an ordered initial tmux layout in Settings with custom names or the assistant, coder, reviewer preset.
- Preserve external project bind mounts for paths containing a space before `#`.
- Show scratch and existing-project paths up front, and explain which project selection modes edit the original folder.
- Start new single-project tmux sessions in the project folder and preserve the current directory when reattaching.
- Show a readiness verdict and next command in `orcan doctor`, and introduce `orcan setup` as the first-session recovery command.
- Tell workspace agents to deliver explicit requests for named-agent handoffs in the same turn.
- Cache Python bytecode outside checkouts for host `orcan sync` and managed Python tools.
- Speed up `orcan sync` by reading image agent labels and avoiding redundant host settings and ownership-policy processes.
- Let `orcan sync` regenerate runtime JSON after an interrupted write.
- Preserve instance and configuration paths in commands shown by `orcan setup` and report agents declared by the selected local image.
- Keep runtime files current when the first `orcan sync` saves the default ownership exclusion.
- Run host tests inside Orcan without a manual pytest temporary directory override.
- Keep assistant prompts as short as the task permits while preserving requirements and observable acceptance criteria.
- Add an `assistant` tmux tab role for technical conversation, code analysis, and prompt design.
- Load tab roles with `codex --yolo` and support `claude --dangerous` as a shorthand for `--dangerously-skip-permissions` in fresh interactive tmux sessions.
- Assign tmux tab roles by window name and load their Markdown profiles when starting Claude Code or Codex interactively.
- Apply `orcan sync` ownership flags for one run alongside existing saved exclusions. The default `$ORCAN_PROJECTS_ROOT` entry skips managed projects when they are a strict subdirectory of the Orcan data root.
- Defer Git detection until selected folders are added to the workspace draft and reuse the configured project paths during validation.
- Add `orcan sync --timings` and reduce the per-file cost of applying ownership exclusions.
- Keep arrow navigation responsive in the workspace editor by reusing the folder scan and drawing visible rows.
- Let controlled reviews propose project memory notes for explicit approval and optionally recall a bounded set of relevant notes.
- Add `orcan setup` to show effective paths, first-run readiness and the next step for new and existing instances.
- Raise the default review patch limit to 256 KiB, make it configurable, and apply it to the patch sent in each call.
- Isolate review state for named instances, honor the selected config in Settings, and guard tmux delivery against renamed cards and copy-mode.
- Reject startup field bindings in host commands and reject plugin filters on the full schema command.
- Add on-demand host plugin commands and a workspace manifest exporter configured in Settings.
- Configure the executor dashboard bind address independently from the browser terminal in Settings.
- Configure bounded Claude Code and Codex reviews, with author notes, separate limits for review rounds and clarifications, and optional tmux replies.
- Preserve the caller's terminal and resolve the running container once when attaching to a workspace by name.
- Render pane labels with native tmux formats and batch tmux environment updates when opening a workspace.
- Use the browser terminal container port in Compose publishing and health checks, as shown in the startup preview.
- Carry the Settings color and spacing into the workspace editor, host paths and SSH setup help.
- Clarify version-tag selection and the next steps after changing Orcan versions.
- Point fresh installations to project setup when `orcan doctor` reports missing runtime files.
- Show the startup step in Settings when the terminal scrollback limit changes.
- Group `orcan help` by task and link each user to the first-session guide and command reference.
- Make the generated workspace README show project folder locations and shared instructions.
- Clarify in build help when changes to installed tools need a new image.
- Link to the first-session guide after installation and show how to open the local terminal after `orcan init`.
- Preview the latest handoff and its next step in the Cockpit workspace picker.
- Suggest relevant project notes when Claude receives a prompt in a workspace with an identifiable project. Memory lookups open existing stores read-only.
- Ask workspace agents to save a bounded handoff after material work and resume from it. Claude workspace defaults also load the current brief through a session-start hook.
- Improve Settings readability with grouped rows, aligned values and a highlighted selection. Restore the selected row when returning from a form or draft review.
- Remove unused tmux status scripts and start new workspace sessions with one window by default.
- Export VS Code workspaces on demand and bind only agent data used by the selected image.

- Keep Cargo build artifacts and incremental state outside managed worktrees while sharing the persistent Cargo package cache.

- Isolate Gradle and sbt build state in managed workspaces, and configure persistent npm and pnpm download caches.

- Stop creating the redundant `~/orcan-map` shortcut directory in the container.

- Isolate Python environments and tool caches per workspace and project while reusing downloaded uv packages across workspaces.

- Preserve inactive workspace data until tmux sessions and tool processes exit, including when tmux runs under the C locale.

- Separate host configuration from new installations’ data under `~/.orcan`. Edit host paths and the full JSON draft in Settings. Group generated settings and state by plugin.
- Default new Git projects to worktrees with an editable project-and-workspace branch name.

- Add `orcan init --scratch` to prepare a first Orcan setup without projects.

- Resume the last workspace on entry, switch to configured workspaces without starting every session, and show the active workspace on the tmux status bar.

- Preserve multiline Vim paste indentation with `tmux-256color` and bracketed paste from the tmux buffer.

- Open tmux directly with `orcan enter`. Use `--launcher` for Cockpit or `--scratch` for a project-free shell with a persistent working folder.

- Start the pane API with the container on a private Unix socket for workspace and tmux discovery, headless Codex runs, and reconnectable NDJSON output.

- Hide the ignored legacy worktree budget from settings and plugin help while preserving old configurations. Executor doctor now separates service readiness from admission, showing disk reserve, storage errors and occupied execution slots.

- Add hourly native cache maintenance independent of Redis: safely prune uv, seed version-guarded Gradle retention and set Cargo automatic cleanup checks to hourly. Coordinate shared containers, preserve existing policies and installed tools, and document opt-out markers and native retention limits.

- Use actual free disk space instead of a worktree size budget for executor admission. Monitor the reserve during commands, report low-space waits clearly, and reclaim only disposable completed worktrees under pressure while preserving fresh reports and active/modified work. Accept the old worktree-budget setting as ignored compatibility data.

- Review beginner guidance against the CLI: use the sequential setup questions explicitly, explain project labels and folder navigation, lead configuration with file-free editing, and prioritize common project/agent problems in help.

- Simplify README and organize user documentation around installation, a first agent session, daily use and symptom-based help. Keep detailed instructions in one place and Studio in its separate repository.

- Keep each extension in one package: move Cockpit source, tests, smoke fixtures and Python dependencies under `plugins/cockpit`, and the executor application and its tooling under `plugins/redis`. Update image paths, build inputs and maintainer commands while preserving public CLI names.

- Give the Redis plugin ownership of executor Supervisor programs and service selection. Share package-owned setting defaults and bounds with the runtime executor, bundle the contract in standalone wheels, and forward all storage budgets through Compose.

- Ignore the empty root-level uv lockfile from ad hoc commands; keep Cockpit and executor dependency lockfiles tracked.

- Raise the category storage-report traversal limit to 150,000 entries; admission accounting remains independent of this limit.

- Automatically recognize ignored Python environments/caches, Rust/Maven/Scala targets, Gradle outputs, Node dependencies and MkDocs builds when retiring executor worktrees, including legacy procedures. Preserve source changes and unidentified files.

- Raise the default executor worktree admission budget to 8 GiB; explicit configured limits still take precedence.

- Count executor worktree bytes beyond the report entry limit, so many small files do not falsely block queued jobs; retain byte-budget and unreadable-directory checks.

- Allow reviewed executor procedures to release worktrees containing declared ignored output directories. Close overdue abandoned attempts only under a free execution lock, without retrying or claiming success.

- Deduplicate plugin settings in the host application: use package-owned defaults and validation, remove unused ttyd/executor editors, and exercise the active plugin editor with shared integration fixtures.

- Omit all external-storage guidance from generated workspace instructions when the storage path is unset or cleared, including with the executor enabled.

- Describe configured host storage, scratch paths and cautious usage in generated workspace agent instructions and manifests, including when the executor is disabled; allow clearing storage fields with `-` in the sequential wizard.

- Snapshot module namespaces while fingerprinting loaded executor code so concurrent imports cannot interrupt reuse submissions.

- Add optional host-mounted artifact storage in settings, with path-parity binds and exact mountpoint checks. Keep executor metadata/locks local while routing new payloads to storage; expose a separate scratch directory and clarify the RAM-backed `/tmp` setting.

- Move the Tauri desktop application, frontend, desktop tests and installer CI to the separate `orcan-studio` repository; retain the host JSON bridge and terminal/runtime management here. Desktop build storage is now managed in Studio.

- Expire completed executor artifacts independently of modified worktrees; add completed-detail and worktree admission budgets, bounded job output and artifact copies, and explicit cleanup of byte-identical archived JUnit copies.
- Add Studio Cargo target storage preview/cleanup and a 2 GiB pre-build cleanup threshold for the supported Studio build entry points.

- Resolve `owner:branch` worktrees on company GitHub Enterprise hosts using the origin hostname for API calls, while preserving the Git transport, SSH user and port.

- Accept GitHub `owner:branch` worktree sources in workspace setup and the CLI; discover renamed forks, fetch and track the exact branch, and stop instead of falling back to HEAD when a fork source is unavailable.

- Show text entry in init and settings in centered dialogs with visible actions, mouse support and scrolling for long values.

- Keep the cockpit keyboard workaround local to its process and verify Alt shortcuts through the embedded PTY and an isolated tmux server.

- Preserve Alt+C and Alt+digit tmux shortcuts in the cockpit on terminals supporting the Kitty keyboard protocol.

- Keep Tasks low-disk warnings yellow in the cockpit theme and preserve focused workspace buttons as the attention list changes.

- Refresh cockpit Tasks automatically, show a background attention counter and low-disk warning, and preserve controls and scrolling across updates.

- Preserve ignored executor outputs during completion cleanup, isolate cleanup timeouts, and report directory-setup failures without leaving jobs running.

- Add storage reports and preview-first expired executor cleanup, with low-disk admission checks and cockpit warnings.

- Keep attention counts independent of recent jobs, match linked worktrees, and clear stale workspace buttons after refresh failures.

- Cockpit Tasks now highlights unreceived executor results and uncertain queue delivery, with links to matching workspaces.


### Removed

- Remove the Claude MCP notification channel, its CLI flags and MCP-only dependencies. Claude executor results now use only registered tmux delivery. Update generated agent instructions, CLI help and setup documentation; retain old delivery history without redirecting it to another adapter.

### Added

- Store new per-project executor profiles in Orcan's data layer instead of adding `.orcan` to source projects. Share profiles across Git worktrees, freeze the selected definition when submitting, include its SHA-256 in results and support directory snapshots without source-tree configuration. Existing committed profiles remain readable.

- Add opt-in `*-tmux` agent aliases when Redis/executor is enabled. Preserve resume commands, quoted arguments and client approval flags while replacing the pane shell through the registered wrapper; keep ordinary aliases unchanged. Teach generated agent instructions to select tmux delivery from their own wrapper instance and acknowledge consumed results.

### Fixed

- Propagate failures while listing or removing orphaned tmux sessions, distinguish an absent server from a lost configured server, and compare effective settings defaults before prescribing build/startup work; representation-only saves still refresh prepared files through sync. Review now identifies explicit-default edits without claiming plugin changes.

- Preserve init and sync error status, show bounded reconcile diagnostics and distinguish prepared files from applied workspace state. Do not pull images during metadata inspection. Expose Save, Back and Discard in settings review, show change-specific apply steps, skip `chown` for already owned entries and remove unconditional restart advice. Propagate tmux reconcile failures and prevent orphan pruning against incomplete state.

- Keep cockpit selection text visible when the theme uses transparent selection foreground. Choose contrasting ink and suppress reverse, dim, conceal and blink attributes inside the highlight while restoring original terminal styling when selection clears.

- Give cockpit rows Textual selection offsets so normal mouse dragging selects individual lines instead of highlighting the entire terminal. Map Unicode content offsets back to complete grapheme cells for painting and copying.

- Use Rich cell widths throughout the cockpit grid, including Indic graphemes with multiple continuation cells, and expose complete emoji in diagnostic screen snapshots. Reserve a separate bounded budget for terminal responses without splitting accepted paste frames or displacing queued user input.

- Preserve complete emoji graphemes across cockpit PTY reads. Bound the combined raw and navigation input buffers, reserving paste framing, and reject whole events on overflow. Send ordinary multiline pastes unchanged to agents; move the private-file fallback from 32 KiB to the 1 MiB input budget.

- Give each executor Docker smoke run a unique container name so independent verification worktrees cannot collide with an active fixture.

- Preserve cockpit input order across asynchronous tmux navigation, keyboard, paste and mouse events. Repair half-overwritten wide characters and right-margin wrapping. Return terminal device/status replies so waiting applications can redraw without keyboard input; explicitly repaint resized terminals. Add idle/full-frame checks through a real PTY and private tmux, plus Unicode load measurements.

- Update the executor integration smoke assertion to check structured failure references and bounded failed-step artifacts instead of the removed `summary.log_tail` field.

- Use host-visible canonical fixture paths for executor Docker smoke bind mounts when checks run in detached executor worktrees. Include the isolated load helper, pin the fixture worker/lane settings and retain bounded Docker failure diagnostics.

- Give the isolated executor Docker smoke test its own closed build context so its fake Codex transport is available without adding test files to the production image context.

- Preserve reverse-video with default terminal colors and bound the cockpit style cache. Run tmux navigation asynchronously with a two-second timeout and ordered, bounded queue. Queue mouse writes alongside keyboard input. Follow incremental terminal modes for mouse reporting and bracketed paste, including split and grouped mode changes.

- Preserve OSC hyperlinks and clipboard sequences across cockpit PTY reads with bounded buffering. Keep hyperlink metadata attached to screen characters during overwrite, wrap, scroll, edits and resize. Correct SGR mouse releases and legacy mouse encoding.

- Preserve UTF-8 characters split across cockpit PTY reads. Render wide glyphs without extra spaces and use terminal cell coordinates for links, cursor and copying. Cache rendered rows so output and cursor blinking do not rebuild the whole terminal frame.

### Added

- Record per-submission executor origin metadata, including confirmed tmux identities when available. Add opt-in `--notify-tmux`, an `agent` exec wrapper and explicit tmux-instance receipts for isolated terminal-delivery comparison. Invalid tmux destinations are rejected before submission; existing adapters remain the default.

- Add `orcan sandbox pull` for bulk fast-forward updates of clean parent repositories, with dry-run, directory exclusions, timeouts and compact JSON results. Skip linked worktrees and local changes.

### Changed

- Make project browsing explicit: Enter/Right opens folders, Space marks projects, and a visible parent-folder action supports returning. Show selected paths together and report the effect of navigation and selection actions.

- Restore Left/Right folder navigation in the project picker while preserving multi-folder selections. Add subtle dividers and spacing between workspace editor sections.

- Replace the interactive workspace scanner with a vertical draft editor: name a workspace first, select multiple projects, edit mount/worktree mode and branch per project, and create worktrees only on final save. Expose actions through arrow navigation and Enter; preserve separate sync and explicit managed-worktree deletion.

- Separate `orcan init` from runtime sync in TUI, sequential and PATH modes. Run `orcan sync` explicitly after saving; ownership exclusion flags now belong to sync only.

- Simplify terminal setup: provide selectable workspace actions, explain mount/worktree outcomes, start workspace groups collapsed, show project paths on demand with `v`, and move service JSON examples and image guidance into separate help views. Disabled services show their enable switch first; mount as-is and per-project worktree choices remain available.

### Added

- Document Java/Gradle verification reuse setup for AI agents, with a reviewed profile example, wrapper/toolchain and JUnit checks, invalidation acceptance steps and a copyable handoff prompt.

### Added

- Reuse opt-in executor verifications by committed input content, profile, scope and environment. Join identical active requests without duplicate publication; preserve source evidence and SHA provenance, provide `--force`, and distinguish reused verdicts from newly executed tests in results and dashboard counters.

### Fixed

- Make workspace keyboard focus clear after F4 with a focus heading, arrow/Enter hints and a bright cursor row distinct from the attached workspace.

- Give Cockpit input and painting time between exhausted PTY read budgets, and open terminal links outside the UI loop so slow browser helpers do not freeze the interface.

- Keep executor admission retries unlimited with capped exponential backoff and jitter. Log each deferral without rerunning failed procedures; prevent Celery's default three-retry limit from stranding queued jobs.
- End queue waits after 30 minutes with a durable caller-visible timeout, protect active execution locks and reset the queue budget only on explicit recovery. Warn about stalled queues and default the dashboard history and live snapshots to 24 hours.
- Run broker-free executor queue regressions in CI and release validation through `make test-executor-queue`.

### Added

- Report storage before actual image builds and through `orcan build --check-space`: source capacity, native daemon capacity when verifiable, image/container usage and builder cache. Warn below 2 GiB without blocking; report remote/container free space as unknown. Never clean or pull anything during diagnostics.

- Require plugin-owned setup help and JSON examples shared by settings, CLI help and startup plan; explain authentication, settings, dependencies and build/cache behavior in the TUI.
- Select optional JVM tools and project Python 3.11/3.12/3.13 with a default runtime, resolve JDK dependencies, and omit unselected project toolchains from builds. Keep core service runtimes separate.
- Default the shared executor pool and admission cap to 3, with configurable ranges of 1–10; support worker slots through 10 and retain explicit saved settings.

- Make `orcan settings` a full-screen terminal UI with grouped plugins, agent/image selection, resource and tmux settings, guarded review/save, and a workspace-manager entry. Keep the sequential wizard as `--cli`.
- Add read-only `orcan up --plan [--json]` to preview image requests, plugin selection, ports, mounts and startup requirements without Docker calls, credential acquisition or file generation.

### Changed

- Make `orcan up` start-only: require prepared configuration and a local image, with explicit sync/build instructions on failure. Remove automatic sync/build and the hidden startup ownership mode; disable Compose builds/pulls for startup and plugin retries. Restore explicit sync/build next steps in settings and plans. Replace entrypoint recursive ownership repair with top-level write checks.

- Remove whole-filesystem image flattening; share the core across independent JVM and service-dependency stages. Restrict Docker context inputs, keep wheel caches outside image layers, remove duplicate GLab installation, and only probe selected JVM tools.

- Reuse completed images in plain `orcan build`, share fingerprints with startup, and show package requirements in build/startup previews. Settings supports Go/Rust source images and dependency-aware plugin selection; validate dependency cycles and run required plugins first.

- Make `orcan up` prepare generated configuration, reuse completed image builds, validate Compose before startup, and verify readiness. Preserve unchanged containers through Compose convergence, expose the last startup stage in `status`, and retain image layers for local builds.

- Group startup integrations into bundled `plugins/<id>/` packages with shared selection, typed settings, operating rules, lifecycle hooks and diagnostics. Add the grouped plugin list to `orcan settings`; plain `orcan up` uses the saved selection, while existing flags and `--with`/`--without` override one start. Keep authentication transient and legacy executor/terminal configuration readable.

### Changed

- Resolve host settings from `orcan.config.json` and generated workspace manifests. Stop creating or sourcing `.env`, disable Compose dotenv loading, and store launch/preview state as JSON. Existing dotenv files are left untouched and ignored; migrate non-secret overrides into JSON before recreating a container.

### Fixed

- Persist ownership exclusions across explicit and automatic sync, including project additions through init; accept ownership flags in init and reject invalid saved policies before touching runtime files.

### Fixed

- Fall back to the official Claude downloads bootstrap when the built-in public installer returns HTTP 403, preserving native version selection and custom-source checksum requirements.

### Added

- Teach Claude callers to prepare requested executor MCP setup, preserve existing entries and explain explicit channel consent before verifying a small procedure.

- Add an opt-in Claude MCP stdio channel for compact executor results, with explicit per-connection subscriptions, durable adapter-specific delivery states and consumption receipts.

- Enforce opt-in JUnit report presence, freshness and minimum test counts; enable the policy in new test templates. Archive per-step logs and failure-only diagnostic indexes, and replace automatic mixed-log tails with failed-step references.

- Teach executor callers to produce structured test reports, preserve exit codes and keep successful output out of agent context; document the mixed-log fallback limitation.

- Configure one to five independent executor workers on a shared queue, with per-worker readiness and a separate global running-job cap. Shared-queue mode routes every profile to that queue; split lanes remain available.

### Fixed

- Count every completed executor job, disclose measurement coverage and recovered history, and read dashboard analytics from one database snapshot.
- Separate errors and cancellations in chart bars, show idle intervals and queue p95, and leave gaps for incomplete duration and byte measurements.

- Keep cockpit workspace discovery, Git details, activity previews and brief loading off the UI loop; coalesce slow probes and reject obsolete view results.
- Prevent periodic chrome probes from accumulating background threads when their UI awaiters are cancelled.

### Added

- Deterministic cockpit responsiveness regressions and a finite private-tmux load benchmark for input, output floods, slow metadata and CPU contention.

### Added

- Rotate executor admission by repository within each lane, preserving FIFO and shared worktree identity; show capacity versus fairness waits.
- Add opt-in `submit --replace-pending GROUP` for matching owned ancestor checks, protecting running/shared work and preserving superseded history, refs and notifications.

### Added

- Sanitized Redis/AOF diagnostics, heartbeat timestamps, durable communication counters, queue median/p95 and stale-sample warnings in the dashboard and cockpit.
- Guarded explicit recovery for interrupted jobs, preserving active child processes and old worktrees; track publication uncertainty and recovery attempts.
- Configurable Redis memory and visibility-timeout budgets, with bounded health snapshots and coalesced events during outages.

### Added

- Executor settings wizard, atomic cross-lane running-job limits, profile timeouts, queue-specific readiness and durable local recovery for unavailable workers.
- Cockpit Jobs overview and local dashboard charts for throughput, queue/run times and log/result/detail bytes, with accessible tables and repository/profile/queue usage.
- Measured waited-for child CPU time; agent guidance distinguishes resource limits, estimated token reduction and unavailable model cost.

### Added

- Preserve compact executor history and numeric measurements for 30 days after log expiry, capped at 10000 expired entries; add dashboard time windows and `history --hours` / `stats --hours`.
- Guide agents to use reviewed executor profiles for approved heavy builds, analysis, generation and reports, as well as tests.

### Added

- `orcan sync --no-chown "external"` skips ownership traversal by name at any depth; repeatable quoted globs such as `"external*"` are supported.

### Added

- `orcan sync --chown-exclude /absolute/path` skips ownership changes and traversal of selected data subtrees, including SSHFS mounts; the flag can be repeated.

### Documentation

- Explain the first executor verification, exact-SHA result retrieval and acknowledgement after startup.

### Added

- Explicit Codex queue result notifications with a separate event-driven controller, bounded payloads, per-session receipts, replay protection, and visible uncertain delivery states.
- Notification byte/timing measurements and exact bounded log JSONL accounting; provider token usage and cost are explicitly unavailable.


### Fixed

- Preserve the selected executor worker lane: remove a duplicate Celery queue argument that redirected heavy/light workers to the default queue.

### Changed

- Name the background capability as the executor plugin, retaining `--with-redis` activation; add bounded admission, optional light/heavy lanes, queued cancellation, active-job reuse, explicit result receipts and detail-consumption metrics.
- Support explicit isolated source snapshots for projects without Git, with bounded file selection and TTL cleanup.

- Use immutable SemVer change tags and separate explicit SHA-pinned release declarations; stop creating checkpoint and CalVer tags.

### Added

- Uniform image-profile lists support agent versions/npm sources, verified native
  installer sources, Go/Rust image references and `orcan build --config FILE`.
- Built-in plugin descriptors and finite validators organize SSH, Docker, ttyd,
  Redis and cockpit. `--with-ssh` is the preferred SSH capability flag.
- Explicit workspace/project knowledge with bounded FTS5 retrieval, revision guards
  and handoff recaps reuses the existing brief/archive without invoking models.
- Cockpit PTY time/chunk budgets and bounded file reads reduce callback backlog and
  oversized-state allocation; runtime diagnostics expose cgroup/disk data.

- JSON image build profiles select agents and optional Go/Rust toolchains;
  `orcan build --plan` previews the resolved selection without Docker.
- Workspace/project and home initialization now follows the baked agent manifest.
  Claude/Cursor defaults are seeded only for selected clients; unchanged managed
  workspace defaults can be removed when switching images, preserving custom files.

- Optional `orcan up --with-redis` background executor inside Orcan, with project-owned
  Python/Java/Scala procedures, snapshot worktrees, compact Redis Stream results,
  bounded log reading, a read-only dashboard and one-hour completed-result retention.
  Generated workspace agent instructions describe availability and the full workflow.
- Isolated 50-job Redis/Celery stress coverage checks duplicate delivery, consumer
  reconnect, broker recovery, worker restart and TTL cleanup. Project diagnostics
  can be archived before executor worktree cleanup.


- Confirmed alias requests now teach their selected action by appending wording
  directly to its JSON examples, with duplicate/conflict checks and atomic writes.
  Older feedback journals remain readable but are no longer written.

- Experimental local actions pair JSON descriptions/examples with Bash scripts.
  Offline scikit-learn recognition and optional local Ollama propose actions;
  execution always needs confirmation. Corrections stay in local example memory.

- Agent defaults recommend scoped, plain tool output and choose tools by task
  size and purpose instead of requiring newer replacements for every command.
- Brief compaction adds `orcan compact` on the host and `orcan-compact` in the
  container, with size checks, exact history archives and revision guards.
  Workspace instructions ask agents to check at task start and milestone handoff.

- Context attachment and worktree creation reject workspace metadata paths
  before writing configuration or creating a branch. Sync errors now include
  the resolved checkout path to help repair existing entries.

- Studio groups a workspace's checkouts of the same Git repository, with
  separate branch labels, status, paths, and actions in Contexts and the map.

- Existing linked worktrees attach with `repo--branch` workspace names, with
  numeric suffixes for collisions and unchanged labels on repeated attachment.

- Container refresh and selection share an activation guard and in-flight probe
  reads. Late replies cannot switch or lock a newly selected container; checks
  finish their activity entries on the checked profile, even when superseded.
- CI skips strict documentation builds for unrelated changes while retaining
  full host checks and full-scope manual and weekly runs.

- Workspace rename/removal and Git parent updates retain the checked target
  through approval, sharing the same guarded apply path as worktree cleanup.
  Switching containers also expires pending draft-discard confirmations.
- Failed branch discovery retries when Worktrees is reopened. Cleanup resolves
  memberships through one indexed report instead of scanning projects per row.

- Worktree cleanup keeps the checked connection, report and managed root through
  approval; stale inventories and changed-target confirmations cannot act on a
  newly selected container. Branch and worktree inventories load on demand.
- Context views render once per report when opened. Map resize keeps existing
  SVG paths and batches anchor measurements before geometry updates.
- Container creation validation runs in-process in fast tests, with CLI checks
  retained for rejection without writing configuration.

- Studio probe reads branch, upstream, divergence and dirty state in one local
  Git status snapshot, halving Git processes per repository without stale caches.
  CLI transfers share one archive producer across profile and WSL transports.

- Compatibility WSL installation streams share bounded response capture and an
  idle watchdog. Diagnostic pipes are drained during binary transfer, and stdin
  is closed before waiting for receivers that require EOF.

- Optional Studio render measurements track map rebuilds, geometry and selection
  without saving host contents. Large-map browser checks attach timing samples
  and assert that selecting a project does not rebuild the full map.

- The complete container creator owns its form, readiness and approval state in
  one UI module. Native installation endpoints and curses-free context mutations
  are separated from the application entry points without changing commands.

- Context tests mark only process-backed classes as integration. Pure selection
  and configuration contracts run in the fast suite; content-editing tests reuse
  private copies of a session-scoped tracked Git fixture.

- Command JSON/log capture fails explicitly above 16 MiB per stream instead of
  growing without a bound. Successful captures move buffers without duplicating
  them; binary image exports remain streamed to private files.

- Provisioning and SSH preparation use bounded commands, including stdin payloads.
  Profile transfers stop after five minutes without activity, retaining resumable
  payloads rather than timing out a healthy large transfer.

- Large context maps index project bindings and update status once per render.
  A 100-project browser fixture checks filters, both connection anchors and drafts
  retained across workspace selection.

- Host tests explicitly mark external boundaries and reject subprocess launches
  in unmarked tests. Worktree lifecycle tests reuse private committed Git copies;
  the fast suite no longer accidentally runs helper-backed GitLab/executor tests.

- Context endpoints share native argument builders. Terminal selection/history,
  Studio branch discovery and activity rendering have separate modules. Unknown
  branch lists are not presented as proof that a branch is new.

- CI selects expensive Studio/image jobs from changed paths, retains full host
  checks, and runs everything on manual/weekly checks or unknown inputs. Browser
  downloads are cached separately; image vulnerability policy is unchanged.

- Worktree creation reports partial attachments and preserves the created checkout.
  Studio can retry only remaining attachments; failed drafts retain the existing
  worktree instead of trying to recreate its branch.

- Studio bounds captured local/WSL/SSH commands and lets users cancel a running
  read-only probe. Timeout/cancellation explicitly require a refreshed host state;
  they do not claim to roll back remote changes.

- Studio map selection preserves cards, indexes parent lookups and coalesces
  connection redraws, including collapsed groups. Browser smoke tests cover
  connection gating, responsive anchors and draft discard; demo contexts are editable.
- Host configuration saves serialize cooperating writers and reject stale loaded
  snapshots. Pure context presenters/tests are separated from Git operations.
- Optional extended coverage includes compatible Python subprocesses in the same
  test run; default CI retains fast parent-process coverage. CI Rust
  caches exclude bundles/incremental output and use compiler-specific keys.

- Studio probe bounds Docker/Git reads and reads agent metadata directly from
  new image labels. Older images keep the manifest fallback; numeric agent flags
  are accepted. Failed worktree status checks remain unknown, not clean.

- Studio CI now runs UI/native behavior tests and caches build dependencies.
  Connection models, native SSH/credentials and browser demo have separate
  modules. Tests reuse isolated Git templates and cached UI compilation, while
  pure worktree contracts remain available in the fast development suite.

- Studio reports unknown Git status instead of treating failed reads as clean,
  blocks unsafe parent updates, and deduplicates repository inspection per probe.
  Configuration writes use unique atomic replacements; Studio rejects changed
  snapshots before saving.

- Development checks add fast/integration test selections and focused pytest
  arguments. CI runs the full host suite once with coverage. Validation scans
  sources once instead of traversing build caches; release tests reuse isolated
  repository templates without sharing mutable state.

- `orcan status` reports installation, configuration home, data and config file paths.

- Preferred tools uses the shared dark form styling and focus indicator.

- Provisioning lists installed CLI and Orcan images for explicit removal without
  a transfer source. CLI-only uninstall preserves containers, images, data and
  configured projects, including projects inside the managed installation. Image
  removal refuses in-use images and removes only the selected tag.

- Container navigation and active-server highlighting stay within server views;
  setup/library views hide them without dropping the saved selection. Late
  connection checks cannot pull users back from a setup view.

- Windows terminal selection includes WSL: local WSL2 profiles use their saved
  distribution and remote profiles run SSH inside default WSL before Attach.
  Native SSH Attach preserves the saved username; Windows Terminal receives
  escaped command separators so the attach script stays in one terminal tab.
  Saved password/key profiles can open SSH terminals with independent login,
  without exporting Studio credentials.

- Identities includes optional Tester, Senior Engineer and Reviewer templates
  plus an editable preferred-tools field. Tool preferences are frozen with the
  role instructions; Default stays selected unless another identity is chosen.

- Credential, profile, identity, container and enclave editors use the same
  secondary Cancel button beside their heading to return to the library.

- Offline provisioning explains that Studio copies an existing CLI and prepared
  Docker image from a source such as WSL; Studio does not bundle either artifact.

- Scrolling over the enclave canvas scrolls Studio. Canvas zoom uses the
  zoom buttons instead of wheel, pinch or double-click gestures.

- Studio’s HTTP preview can initialize Enclaves, select servers and add containers
  without the secure-context-only UUID API. Canvas edges and preview actions use
  the same browser-compatible UUID generator.

- Enclave editors show saved servers and load their existing containers on open
  and server selection. Loading, empty and failure states appear beside the picker;
  stale responses cannot replace another server’s container list.

- Studio uses consistent compact action buttons and responsive identity/server
  cards. Enclaves opens with a saved library; New and Open lead to a separate
  canvas editor with a return action that protects unsaved changes.

- Studio navigation follows setup order: Credentials, Profiles, Identities,
  Provisioning, Servers, then Enclaves. Server details start collapsed. New
  container and identity forms open on request and can be cancelled; identity
  instructions are available on expansion.

- Host Git identity now provides container Git config defaults instead of forcing
  author/committer environment variables. Per-repository identities and conditional
  includes can override them. Requires an updated image and recreated container.

- The runtime image includes `glab` for amd64 and arm64. `--gitlab`
  and `--gitlab-hostname HOST` supply GitLab authentication from a token
  environment variable or the saved host login. Resume resolves it again;
  launch records and Compose overlays do not store tokens. GitHub and GitLab
  access can be enabled together, with hostnames reported in Studio.

- The Docker image includes pinned GitLab CLI (`glab`) alongside GitHub CLI
  (`gh`), with SHA-256-verified amd64/arm64 downloads and container smoke checks.

- Runtime flags now use `--ssh`, `--docker-socket`, `--network`,
  `--web-terminal` and `--web-terminal-auth`; old `--with-*` names remain aliases.
  `--github [--github-hostname HOST]` supplies GitHub or Enterprise authentication
  from the matching token environment variable or saved host `gh` login. Resume
  remembers the hostname and resolves authentication again without storing tokens.

- Studio adds saved manual enclaves on a Vue Flow canvas: container cards from
  multiple servers, drag layout, zoom, minimap and visual-only lines. UUID checks
  protect Check/Start/Attach, and missing runtimes are never recreated by a card.
  Native Attach supports local, WSL and system-SSH profiles. Named container
  replacement explicitly archives configuration after Down and keeps shared data.

- Studio has an install-adjacent identity library with Markdown instructions,
  UUIDs and immutable template versions. New containers can select a version
  or Default; all their workspaces inherit it alongside Orcan base rules.
  Ordinary sync rejects identity changes, and template edits affect future
  containers only. Custom identities require an updated CLI and runtime image.

- Named-instance worktree commands now use their reported namespace and registry;
  the default prune skips named instances, and forced removal cannot delete
  another instance's managed worktree. Studio probes read the selected registry.
  New/recreated containers receive the same namespace for in-container helpers;
  existing running containers and worktrees are not migrated automatically.

- Studio container creation selects installed Orcan images and reported shared project roots, displays cache/workspace paths, and remembers the selected container per profile on the device.

- Studio uses server/container terminology and compact container selection cards, separating host capacity from container resource limits without changing saved data identifiers.

- **Studio servers and named containers:** provisioning prepares host CLI/image;
  one profile can then manage several named Orcan containers. Each instance has
  its own Compose project, config, workspace metadata, worktree namespace and
  saved launch flags. Sandbox/cache and existing agent data remain shared.
  Creation offers CPU/RAM limits and browser-terminal host port, while host
  cards show engine capacity and project-filesystem free space. Start/Stop/
  Restart/Down address the selected instance; Down keeps project/config data.
  Default `orcan-1` keeps its existing layout without migration.

- **Studio single-container Enclaves:** destination preparation separates
  connection, CLI, Docker and required-image readiness, with targeted provisioning
  and a return to setup. Creation rechecks ownership and image availability;
  configuration creation is exclusive. Compact cards report paths, image,
  configured resources and access, and lead into context management.
- **Studio container lifecycle:** existing containers use actual Docker
  Start/Stop/Restart without recreation, preserving mounts, resources and ttyd
  authentication. Removed-container Start still uses saved Orcan launch options.
  Results are checked afterward; stale/failed reports do not unlock operations.
- **Studio resumable transfers:** interrupted CLI/image uploads offer Resume
  and Discard in the persistent status area. Resume reuses the exported local
  payload and sends only bytes missing on the destination, after checking the
  partial file's SHA-256. Installation requires a complete, verified payload.
  Recovery currently requires the same Studio session; source export is not
  resumable. Remote partial files use private directories and idle leftovers
  older than 24 hours are cleaned on subsequent receiver operations.
- **Studio transfer UI:** a slim, consistently styled progress track replaces
  the browser-default bar. Compact phase headings, separate percentages and
  secondary metrics reduce clutter; explanatory details use tooltips. Unknown
  totals stay indeterminate, with reduced-motion support.
- **Studio image verification:** profile transfers compare runtime configuration,
  ordered filesystem layers and platform instead of engine-specific image IDs.
  This avoids false failures between classic Docker and containerd image stores;
  real content mismatches still fail with both IDs shown. Source changes during
  export are detected before uploading.
- **Studio compact UI:** confirmations and workspace renaming use centered,
  keyboard-accessible dialogs instead of browser prompts. Profiles use compact
  cards with inline connection tests. Offline CLI and Docker-image transfer are
  separate operations; CLI installation no longer includes an image option.
- **Studio provisioning progress:** CLI/image transfers show the current phase,
  real byte counts, elapsed time, and upload percentage when the payload size is
  known. A compact status remains visible across views; each operation has its
  own progress stream and input controls stay locked until it finishes.
- **Studio transfer cleanup:** private transfer-cache directories use filesystem
  leases. Startup removes recognized crash leftovers, skips active transfers
  (including another Studio instance), and leaves unknown files and symlinks alone.
- **Studio profile transfers:** offline CLI and image provisioning now supports
  local Linux/macOS, WSL2, and SSH profiles in either direction, including
  SSH-to-SSH, using a private temporary file on Studio. Destination checks show
  existing CLI/images, skip identical images, and offer confirmed container/image
  removal without deleting project data.
- **Studio offline provisioning:** WSL CLI exports use a new bundle directory
  inside the temporary directory and keep export messages out of the archive
  stream, for both password/key credentials and system SSH.
- **SSH multiplexing:** container SSH stores control sockets under
  `~/.cache/orcan/ssh` instead of the read-only host `~/.ssh` mount, while
  preserving configured `ControlMaster` and `ControlPersist` settings.
- **Build cleanup:** `orcan build --remove-previous` asks for confirmation and
  removes previous local Orcan images only after a successful build, without
  forced removal or deleting containers, workspaces, or sandbox data.

- **Studio provisioning:** image-only transfers check destination Docker access
  and architecture. Installation verifies CLI and image presence; image-only
  transfer compares image IDs. Results offer an Enclaves shortcut and readable
  error hints with expandable technical detail.

- **Studio provisioning:** show each selected profile's address, user, and sign-in
  method. Offline CLI readiness checks destination tools and write access, and
  verifies Docker access and matching architecture when an image is included.

- **Studio SSH:** all SSH operations handle server identity approval inside
  Studio, including aliases and configured known-hosts files. An explicitly
  approved changed identity is replaced with a backup of the previous file.

- **Image size:** omit sbt native clients for other operating systems and
  architectures while keeping the matching Linux client and documentation.

- **Native remote terminal:** added `orcan attach WORKSPACE`, which creates or
  resumes a configured workspace's tmux session in the running container. Use
  it through a host SSH session, for example `ssh -tt HOST 'orcan attach WORKSPACE'`,
  without publishing ttyd. Studio can open a selected workspace in a native
  terminal through a system-SSH profile (Windows Terminal, PowerShell, Command
  Prompt, macOS Terminal, or the default Linux terminal).

- **Documentation:** the site is now English-only. The retired Polish tree and
  i18n layer no longer add duplicate maintenance work; CI fetches full history
  so strict documentation checks can read revision dates reliably.

- **Runtime:** `orcan up --resume` restarts with the flags of the last
  `orcan up`, which now survive `orcan down`. A password-protected ttyd start
  requires `--with-ttyd-auth USER:PASS` again instead of silently dropping the
  password. Orcan Studio adds Start / Restart / Stop on top of it.

- **Image tools:** added `sshpass` for explicit password-authenticated SSH
  automation inside the image.

- **tmux tabs:** fixed the embedded window-tab strip after the Warm Graphite /
  Amber theme change; tabs now render their native idle, activity, and error
  marker colours again.

## 26.3 — 2026-09-17

## [4.0.0] - 2026-09-17

- **Reconnect recovery:** Cockpit retries restoration while workspace data is
  becoming ready, and returns to the picker with clear feedback if an embedded
  tmux attach never produces its first frame.

- **Cockpit throughput:** sustained tmux output now yields between bounded PTY
  reads; hidden workspace pickers stop polling tmux/config; and the status
  bar probes Git and tmux concurrently.

- **Warm Graphite / Amber:** Cockpit, tmux, terminal tools, and ttyd now use
  a shared graphite-and-amber palette. Agent tabs keep neutral surfaces and
  show status through a compact coloured dot rather than a full-tab hue.

- **Cockpit resilience:** workspace bootstrap and Git/tmux chrome probes now run
  outside Textual’s render loop, keeping the embedded terminal responsive
  during reconnects and slow host commands.

- **Image hygiene:** `orcan build --prune` removes dangling Orcan images after
  a successful build without touching other projects’ images or BuildKit cache.

- **Cockpit responsiveness:** quiet status probes now avoid `git`/`tmux` on
  compact layouts and run less often elsewhere; touch scrolling in ttyd is
  batched to animation frames for smoother phone/tablet dragging.

- **Cockpit feedback:** notifications are now compact, dismissible low-right
  toasts over the terminal. Muted severity edges replace stock warning-panel
  styling, and they fade after four seconds without changing tmux geometry.

- **Command palette:** Ctrl+P now shares Cockpit's compact plum sheet surface
  and a quieter selection state while preserving its native search, arrows,
  Enter, and click-outside behaviour.

- **Workspace presence:** the active workspace pill now adds a muted dot and
  friendly label when the foreground tmux pane is a recognised coding CLI
  (Codex, Claude, Gemini, Copilot, and more). It intentionally describes the
  process, not inferred model activity.

- **Cockpit density:** the top bar now shows a quiet clock, with CPU/RAM in
  its hover detail; the workspace picker promotes recently attached sessions
  while keeping the configured order for everything else.

- **Workspace picker:** type while the picker is focused to narrow it by
  workspace name, session, or root; Backspace expands it again without
  changing arrow-key and Enter selection.

- **Workspace navigation:** F6 now switches to the most recently used
  different workspace, making repeated use a quick toggle between two jobs.

- **Workspace picker:** Ctrl+C copies the highlighted workspace root through
  Cockpit's normal local/browser clipboard path.

- **Project actions:** expanded live workspace details now offer click targets
  that open a fresh tmux pane in a project's directory without disturbing the
  current agent pane.

- **Mobile cockpit:** after a workspace is attached, the narrow layout is now
  terminal-first. A small workspace pill remains available, while identity and
  status chrome no longer consume terminal rows; opening F4 still leaves tmux
  at a stable size.

- **Workspace picker:** starts as a quiet decision list; press **`i`** for
  root, project/Git/worktree details and the session glance. On a narrow
  viewport it uses a full-height picker sheet with thumb-sized rows.

- **Cockpit focus:** a single violet terminal edge and a bottom-bar surface
  label now make keyboard ownership explicit when moving between the terminal,
  workspace picker, and controls.

- **Cockpit zero state:** before attachment, the terminal area now reports
  the available workspace count and one next step (the workspace pill/F4), or
  directs a new installation to `orcan init`.

- **Workspace transition:** opening a workspace now has a quiet restore state.
  A failed attach clears stale identity and offers a pointer-safe return to the
  picker as well as F4.

- **Cockpit sheets:** About, shortcuts, and session brief now share one quiet
  sheet design with visible Close controls; they use the full screen on a
  narrow terminal instead of a clipped desktop dialog.

- **Frontend toolchain:** the image now verifies Node.js 22 with npm 10 and
  includes Corepack alongside pnpm, so projects that declare Yarn can install
  and build with their pinned package manager. Frontend workflow docs clarify
  that TypeScript comes from the project's dependencies (`npm ci` then
  `npm run build`).
- **Python runtimes:** the image provides Python 3.11 and Python 3.13 as
  `python3.11` and `python3.13`.

- **Large terminal paste:** embedded Cockpit/ttyd input of 32 KiB or more is
  stored in a private temporary file and replaced with a concise instruction
  for the active agent to read it. Files expire after 24 hours.

- **Agent image selection:** `orcan build` now requires one or more explicit
  `--agent` choices (or `--all-agents`), adds Gemini CLI and GitHub Copilot
  CLI, and records installed clients in `/etc/orcan/agents.json`. `orcan
  status` reports the product version and, together with `orcan doctor`, shows
  that manifest. Cockpit also shows its running version in the top bar. Test
  and developer builds default to Codex via `ORCAN_TEST_AGENT`.

- **Image manifest safety:** registry pull and publish now require the
  all-agents `/etc/orcan/agents.json` manifest. This prevents a partial local
  build from being published under the standard image tag; Compose now forwards
  Gemini and Copilot build arguments correctly.

- **Test visibility:** CI now publishes a branch-coverage report for Python
  host and Cockpit code. Staged-paste expiry also runs when Cockpit starts.

- **Embedded terminal cursor:** Cockpit now renders pyte's cursor as a focused,
  blinking reverse-video block in shells and agent TUIs, while respecting
  applications that deliberately hide it.

- **Browser-safe About:** Cockpit's About modal now has a visible **Close**
  button and accepts **Enter**, so browser or ttyd handling of `Esc` cannot
  trap a user in the modal.

- **Return to host:** Cockpit has a visible **Exit** control that ends only
  `orcan enter` and returns to the host terminal; the container and tmux
  sessions remain running.

- **Responsive ttyd font:** an explicit `?fontSize=N` now wins even if the
  URL previously carried Orcan's responsive-font marker.

- Fixed large confirmed pastes in the embedded terminal being truncated when
  the non-blocking PTY accepted only its first buffer-sized chunk.

- **`orcan init` / `orcan context tui` scan UX:** default scan depth is now
  **1** (direct children only) instead of flattening grandchildren into one
  list. Press **`D`** (or `--depth 2`) for the old two-level scan. Changing
  parent with **`e`** / **`u`**/`←` / **`l`**/`→` (open folder) keeps
  prior Space selections. **`h`** opens **recent picks** (paths you Space-
  selected or applied before) so you can toggle them onto will-add without
  browsing there; **`o`** in that screen jumps to the pick's parent folder.
  A compact **will add** preview shows the selection without taking focus;
  **Tab** opens a full review where Space removes a pick and Enter applies.
  On the scan list, Enter opens a folder while nothing is selected, then
  applies once the stack has picks. The manage screen groups projects under
  collapsible workspaces (**←/→**). Review outcomes distinguish new, already
  connected, conflicting, cross-workspace, and plain-directory paths.
  Each selected Git project can now independently be a mount or managed
  worktree: `t` sets all selected Git projects, while `Tab` → `b` changes one.
- Fixed `orcan enter` loading a stale cockpit from another workspace checkout,
  which could fail with `ModuleNotFoundError` after an image upgrade.
- Fixed responsive ttyd typography so phone and tablet overrides no longer
  replace the configured desktop font size.
- Made repository Compose validation use isolated temporary configuration
  instead of reading or modifying the user's Orcan home.
- Removed stale Context Assertions UI references and unused picker API left by
  the workspace-overlay cleanup.
- Added ttyd renderer selection: WebGL remains the fast default, while canvas
  is available for browser/GPU compatibility. Browser diagnostics now expose
  renderer preference, pixel density, zoom, font, canvas dimensions, and an
  automatic no-WebGL fallback; ttyd also refits after its renderer initializes.

## 26.3 — 2026-09-02

## [3.1.1] - 2026-09-02

### Added

- **Workspace navigation:** the top bar now keeps the active workspace in a
  visible pill that opens one compact picker on desktop and tablet. The picker
  shows workspace roots, projects, Git branches, and tmux state on demand and
  always overlays the terminal, so switching context never resizes tmux.

- **Tablet browser UX:** a one-finger vertical drag over the embedded tmux pane
  now scrolls tmux history. The ttyd bridge handles touch events only, leaving
  mouse, trackpad, keyboard, native terminal, and Windows Terminal / WSL input
  unchanged.

### Changed

- **Terminal spacing:** the embedded tmux viewport now has a matching
  one-cell left gutter, balancing its right scrollbar edge without restoring
  the wide card padding removed by the modern theme.

- **Workspace picker:** workspace rows stay compact while root, project,
  Git/worktree, branch, and tmux details follow only the highlighted row.
  This keeps large workspace lists scannable without losing context.
- **Safe default upgrades:** Starship and lazygit defaults now refresh across
  image updates only when the installed copy still matches a default Orcan
  previously wrote. User-edited files and dotfile overlays remain untouched.

- **Terminal theme:** ttyd, Starship, fzf, zsh highlighting, and lazygit now
  share the cockpit's quieter graphite/plum foundation. The prompt is a
  compact two-line context, while semantic ANSI colours remain distinct for
  diffs, logs, warnings, and errors.

- **Tmux visual language:** window tabs, pane titles, menus, copy mode, and
  focus indicators now use the same restrained graphite/plum hierarchy as
  the cockpit instead of bright cyan pills and separator-heavy chrome.

- **Cockpit visual language:** replaced the framed navy/cyan admin-console
  treatment with quieter graphite/plum surfaces, restrained violet focus,
  borderless terminal chrome, and text labels instead of decorative emoji.

- **Cockpit:** dropped the contextual keyboard-hint strip under the terminal.
  It cost 3–6 rows for a subset of what **F1** / **?** (and tmux **prefix ?**)
  already list in full; the embedded tmux pane now gets that height back. The
  focus-context tracking that also drove the cyan focus border is unchanged.

### Fixed

- **Phone terminal:** ttyd now uses responsive xterm font sizes (16 px phone,
  14 px tablet, 13 px desktop) and follows `visualViewport` while the software
  keyboard is open. The terminal refits above the keyboard so the active input
  remains visible; an explicit `?fontSize=N` URL parameter overrides profiles.

- **Workspace picker:** pressing **Enter** now always confirms and closes the
  picker, including when the highlighted workspace is already attached. The
  existing tmux PTY is kept alive and focus returns to the terminal.

- **Cockpit:** clicking the embedded tmux pane (or any repaint with no new
  terminal output) no longer crashes with `VisualError: unable to display
  '_RenderCache' type`. The pane's frame cache was stored under
  `self._render_cache`, the same attribute Textual's `Widget` uses for its
  own strip cache; a no-output repaint could return Textual's internal
  namedtuple from `render()`. Renamed to `self._frame_cache`.

- **Safe uninstall:** `orcan uninstall --purge-data` no longer removes the
  default `$ORCAN_DATA/sandbox`. It selectively purges config, logins, history,
  and caches while preserving `ORCAN_PROJECTS_ROOT`, configured project paths,
  and development checkouts. New `--purge-images` removes local `orcan:*` tags;
  path guards fail closed for malformed config, unsafe roots, and symlinked
  data/home roots.

- Cockpit now restores the last attached workspace after a ttyd WebSocket
  reconnect or browser refresh. The reconnect hint is container-local in
  `/tmp`; tmux remains the source of truth for the active window and pane.
- Cockpit: on very narrow ttyd/mobile screens, **F4** / the workspace pill
  opens the workspace picker as an overlay drawer above the full-width
  terminal.
- **tmux:** typing lag in panes running a coding agent (codex / cursor-agent)
  is gone. The pane-border strip evaluated `#(pane-label.sh #{pane_id})` on
  every redraw, and that script ran three `tmux display` round-trips each
  time; a busy agent pane redraws constantly, so tmux's single thread spent
  its time forking the label helper instead of processing keystrokes. The
  helper now takes `#{pane_current_command}` / `#{pane_pid}` from native
  format vars (no `tmux` subprocess), and window auto-rename uses the plain
  native command name.
- Dev preview: `ORCAN_PREVIEW_SCENARIO` now actually changes the generated
  `orcan.config.json`. `busy` (default) is unchanged; `empty` writes one bare
  single-window workspace and `long-names` writes overlong workspace/project
  names plus a second project for rail wrap/clip checks. The unimplemented
  `errors` scenario was dropped (developer tooling only).

## [3.1.0] - 2026-08-28

### Added

- **`orcan upgrade` (new) — release channel split from `orcan update`.**
  `orcan update` is now the dev channel only: fast-forwards this checkout to
  `origin/main`, nothing else (dropped `--release`/`--main`/`--to`). `orcan
  upgrade [--to VERSION]` is the release channel — newest SemVer release tag
  by default, or pin a specific one (up or down); this is what the old
  bare `orcan update` did. `orcan downgrade` is unchanged, but its "pin any
  release" pointer now says `orcan upgrade --to VERSION`. Soft
  update-available hints (`orcan up`, `orcan doctor`) now say `orcan
  upgrade`. This is a clean behavior change on `orcan update` — anyone
  running it expecting the old "newest release" default now gets the dev
  channel instead; use `orcan upgrade` for that.

## [3.0.6] - 2026-08-28

### Added

- **`make tag` / `make release` split** — routine commits no longer imply a
  version bump or tag. `make tag` is a frequent, personal SemVer checkpoint
  (bump + CHANGELOG cut + commit + tag, fully pushed under
  `checkpoint/vX.Y.Z` so it can never become an `orcan upgrade`/`downgrade`
  target or trigger `release.yml`). `make release` is the rare, deliberate
  public stop, labeled CalVer `YY.Q` (e.g. `26.3`): ensures a real bare
  `vX.Y.Z` tag, adds its own CalVer tag at the same commit, groups every
  checkpoint since the last release under one CHANGELOG divider, and drives
  docs (`latest` now tracks rolling `main`; a release adds its own
  `X.Y.Z` snapshot + `YY.Q` alias, never touching `latest`). See
  [Release process](docs/en/development/release.md).

## [3.0.5] - 2026-08-27

### Fixed

- **Cockpit idle flicker (workspace list / status / metrics / ASSERTIONS):**
  periodic and watch-driven refreshes always re-painted even when nothing
  visible had changed — the workspace list did a full `ListView.clear()` +
  rebuild every 5s, which showed up as a micro-blink. Poll and file-watch
  intervals are unchanged (fresh data every tick); only the Textual paint is
  skipped when the painted signature matches, with in-place label updates
  when membership is stable but ●/○ or ▸ changes. Locked in with host
  signature tests and a smoke check that no-op `refresh_rows()` keeps the
  same `ListItem` identities.

- **Cockpit background work on idle / ASSERTIONS watch bursts:** workspace
  list live-status used one tmux `has_session` per workspace every poll;
  now one `sessions` listing. Cross-workspace pending in ASSERTIONS called
  full `list_workspace_rows()` (live probes included) on every watchfiles
  tick — now `workspace_roots()` (config paths only). Intervals unchanged.

## [3.0.4] - 2026-08-27

### Fixed

- **Cockpit crash `DuplicateIds: ... ID 'terminal'`/`'loading'` when switching
  workspaces (only visible with more than one project/workspace attached):**
  `MainScreen.select_workspace()` called `center.remove_children()` without
  awaiting it — that call only *posts* a removal message, it doesn't apply
  it synchronously — then immediately mounted a new same-id widget
  (`#loading`, then `#terminal`) into the same container. Switching to a
  second workspace before the first one's removal had actually been
  processed left the old widget still present when the new one tried to
  claim the same ID, crashing the app. Reproduced end-to-end against a real
  cockpit run (confirmed the exact crash on the pre-fix code, then confirmed
  it's gone after), fixed by awaiting `remove_children()` before mounting,
  and locked in with a regression case in `tests/smoke/test-cockpit-tui.py`
  that switches workspaces back-to-back with no settle time in between.

## [3.0.3] - 2026-08-27

### Fixed

- **CI `Host tests` failing on `test_check_loads_ui_on_an_isolated_server`:**
  `scripts/dev/terminal-ui-preview` runs `docker/rootfs/etc/tmux/options.conf`'s
  `default-shell /bin/zsh` directly on the *host* machine (unlike the real
  product, which always has zsh via the Dockerfile) — a CI runner has no
  reason to carry zsh just for this dev-only preview tool, so tmux's
  `new-session -d` couldn't spawn the pane's shell, the server died right
  after starting, and every later command reported "no server running" /
  "server exited unexpectedly". Reproduced locally with a fake nonexistent
  default-shell — identical symptom and exit code. Skip the test (like the
  existing tmux-not-installed skip) when the host has no `zsh`, rather than
  changing what the tool previews.

## [3.0.2] - 2026-08-27

### Added

- **Multi-agent restraint** guideline in the generated workspace `AGENTS.md`/
  `CLAUDE.md` (`reconcile.py`): spawning subagents costs tokens per agent —
  poll on backoff not a tight loop, and don't act on (or re-poll past) a
  garbled/unfounded subagent result. Extends the existing Karpathy-inspired
  behavioral list rather than a separate section, same reasoning as the
  earlier "think before coding" / "surgical changes" points.

## [3.0.1] - 2026-08-27

### Added

- **`orcan update --to VERSION`** and **`orcan downgrade [--to VERSION]`**: pin a
  SemVer release, or step one release back after a bad update (image still needs
  `orcan build` when rootfs changed).
- **Assertion loop smoke test** (`test_assertion_loop_smoke`): inbox accept →
  compile → fact appears in `CONTEXT-ASSERTIONS.md` (the real human-gated
  path; preview busy fixtures are not this loop).
- **Reflection batch feedback** on the ASSERTIONS card (`last batch: N facts ·
  age · haiku ok/fail`) plus first-run tips (F5 / Ctrl+P / Review), Peek→Review
  (Enter), throttled dirty-repo scans (30s), cross-workspace pending in the
  Problems tooltip, and max-3 hint strip. Preview busy fixtures use realistic
  fact-style notes (port 8000, uv, …) instead of “Dense fixture row N”.
- **IDE-style cockpit chrome:** aggregated Problems badge on 🔔 (pending +
  reflection errors + dirty repos), status-bar breadcrumb (`wN › cmd`), F5
  Peek (brief + next pending), Ctrl+P actions (split, URL pick, pin/focus
  main agent, task templates `claude`/`review`/`lazygit`), ASSERTIONS panel
  agents list + recent decisions timeline; review shows pack preview +
  `scope:` chip.
- **Live tmux pane labels** (`pane-label.sh`): border strip + window tab follow
  the live process (`claude`, `review`, …) via command/cmdline heuristics —
  Review no longer pins `select-pane -T review`.
- **Cockpit session glance** under the workspace list: up to three lines for
  the highlighted row — pending **with age** (`2 pending · 3h`), linked
  worktree count + session idle / brief age (`2 wt · idle 40m` / `brief 2h`),
  and live pane commands (`tmux list-panes`) — `session_glance.py` +
  `#workspace-glance`.
- **Pending rail pulse:** when assertions are waiting, the 🔔 button toggles
  amber `pending-pulse` so pending work is visible at a glance.
- **Per-project git status in the workspace list** (`i`-expand): bare name if
  a project isn't a git repo, `⎇ branch` if it is, `⎇+ branch (worktree)` if
  it's a *linked* worktree rather than the main checkout (`.git` as a file
  vs. a directory — no `git` subprocess needed to tell them apart). Branch
  lookup only runs for the row actually being rendered expanded, not on
  every 5s poll of every workspace.
- **`🌀` (cyclone) logo** — orcan's own elemental branding (hurricane/
  whirlwind), replacing the placeholder `◆` in the top-bar wordmark and
  empty-state cards; a plain, old (Unicode 6.0) emoji, no Nerd Font needed.
  Browser tab now reads "🌀 orcan" via ttyd's `--client-option titleFixed`
  (confirmed present in ttyd's own bundled JS) instead of following tmux's
  window title. Favicon is compiled into the ttyd binary at its own build
  time — no runtime override exists, left as a separate, bigger decision.

### Changed

- Agent orientation: **`orcan sync`** = host workspace reconcile (`reconcile-host.py`)
  always + live in-container reconcile when up; `workspace-audit.py` in
  `orcan doctor` — AGENTS/`llms`/`agents.mdc`, runtime-reconcile + troubleshooting
  (EN+PL), change-map, project-context.
- **Preview installs Claude by default** (`INSTALL_CLAUDE=${ORCAN_PREVIEW_INSTALL_CLAUDE:-1}`).
  Without `claude` on PATH, assertions **automation** auto-disables (recap/reflect
  idle; cockpit Pause/Turn off greyed); manual **Review** of inbox still works.
  `make dev-reset` / `orcan-preview reset` also clears the cockpit first-run tip.

### Fixed

- **CI failing `Host tests`** (`test_refresh_model_check_persists`): the test
  patched `context_model_check.check_recap_model`, but `automation.py` calls
  it via a directly-imported name (`from ... import check_recap_model`), so
  the patch never intercepted the call — it silently exercised the real,
  unmocked `claude`-probe instead. That only "passed" by coincidence on a
  machine with `claude` on `PATH`; a fresh CI runner has none, so it failed
  deterministically. Patch the consumer (`automation.check_recap_model`)
  instead. Reproduced the exact CI failure locally (clean checkout, empty
  `$HOME`, minimal `$PATH`, `TZ=UTC`) before and after the fix.
- **Cockpit crash on selecting a workspace** (`PermissionError` from
  `WorkspaceActivity._watch_loop`, worker traceback over the whole screen):
  `automation_dir()` trusted `$ORCAN_DATA` as a filesystem path unconditionally,
  but inside the container that env var is the *host's* path, passed through
  only for other host-side tools (`doctor.sh`) — the actual bind for this data
  lands at a fixed container path. That host path can happen to exist
  in-container too (an unrelated bind's auto-created, root-owned parent dir),
  so every `mkdir()` off it hit `PermissionError`, not just a missing-path
  error. `automation_dir()` now only trusts `$ORCAN_DATA` when this process can
  actually write the *real* target path (checked at `history/supervisor`
  itself, not just `$ORCAN_DATA`'s own root — a corrupted `history` alone
  must fall back too), falling back to the container-local default otherwise
  — fixes both the new activity watcher and the pre-existing `[p]`/`[o]`
  automation-toggle write path, which had the same latent bug. Reproduced and
  confirmed fixed against the real cockpit (`scripts/dev/orcan-preview`, a
  live `orcan-cockpit` pty session), not just a unit test.
- **Embedded tmux `clear` leaving stale text on screen:** pyte 0.8.2 has no
  implementation of CSI `S`/`T` (Scroll Up/Down Region) at all — silently a
  no-op — but tmux sends exactly that as a redraw-efficiency shortcut after a
  shell `clear` (set scroll region, `Ps S`, restore region) instead of a full
  erase+repaint. The cursor visibly moved but the buffer never actually
  scrolled/cleared. Fixed in `pty_links.py`'s existing `HyperlinkScreen`/
  `Stream` subclassing (same place OSC 8 hyperlink tracking lives): added
  `scroll_up_region`/`scroll_down_region` (unconditional on cursor position,
  mirroring pyte's own `delete_lines` buffer-shift idiom) and a
  `ScrollAwareStream` that wires CSI `S`/`T` to them. Verified with a real
  `tmux attach` PTY session, not just a unit test.
- **`orcan-context-review` UI:** each candidate shows an explicit NOTE block
  (Title / Body) and prompt „Accept this note into project context?” so it is
  obvious what text would become lasting context — not buried under metadata.
- **`orcan-context-review` duplicate check:** when `claude` is missing from
  PATH (common in lean preview images), skip with a clear message instead of
  `[Errno 2] No such file or directory: 'claude'`. Review itself still runs;
  use `--no-check` to silence the warning.
- **`pty_tmux_nav.py` matched docs:** Ctrl/Alt+arrows focus; Ctrl+Shift+arrows
  split (code had briefly kept Ctrl=split from conf, contradicting
  `BROWSER_KEY_LIMIT` / Terminal UI nav mix).
- **Cockpit left-column text silently clipping, not wrapping** (same root
  cause, three spots): the `[i] expand` half of the workspace-list legend,
  the git-status line added by `i`-expand, and the terminal hint strip
  (`#hint-strip`) all sat in fixed-height boxes narrower than their real
  content — anything past the first row vanished instead of wrapping, even
  though the text itself was wrapping correctly *inside* that invisible
  space (confirmed via Textual's own layout sizing). Legend/expand-row now
  span two explicit lines instead of one; `#hint-strip` is `height: auto`
  (`min-height: 3`, `max-height: 6`) instead of a fixed `3`, and the
  workspace root path abbreviates `$HOME` to `~` to buy back width. No
  overlap at any terminal width — the left column is a fixed 34 cols
  whenever shown, and disappears entirely (not shrinks) below the
  "minimal" tier — confirmed at 160/100/70 cols.
- **Unused gap between the workspace list and ASSERTIONS cards:** removed
  `margin-bottom` from the workspace-list card — that row now goes back to
  the list itself instead of sitting empty between the two cards.

### Changed

- Agent orientation: **F5** peek, 🔔 Problems, decisions timeline, first-run /
  `reflection_feedback` modules in AGENTS/`llms`/`agents.mdc` and Terminal UI /
  workflows key tables (EN+PL).
- Agent orientation: **F1**/`?` = shortcuts only; **About** = click `🌀 orcan`
  (`about_modal.py`); session glance + pane labels called out in AGENTS/`llms`
  / Terminal UI / workflows (EN+PL).
- **Cockpit empty / attach chrome:** branded `🌀 orcan` placeholder and
  `🌀 attaching <workspace>` card (replaces bare spinner) before the first
  PTY paint.
- **Cockpit pane nav mix:** Ctrl/Alt+arrows focus panes via `tmux` CLI
  (`pty_tmux_nav.py`); Ctrl+Shift+arrows split. Many terminals (ttyd, WT/WSL)
  deliver Alt as Ctrl, so cockpit cannot keep conf’s Ctrl=split + Alt=focus on
  the same events. `keybindings.conf` unchanged for `orcan enter --tmux`.
  Documented in F1/`?` (`BROWSER_KEY_LIMIT`), Terminal UI + troubleshooting
  (EN/PL), AGENTS/CLAUDE, llms generator.
- **Cockpit color roles split** (was one cyan doing focus, headings, wordmark,
  and badges at once — flagged as everything blending together): cyan is now
  keyboard-focus only; violet `#a78bfa` marks static landmarks (`🌀 orcan`,
  `ASSERTIONS`, action-button labels); amber `#fbbf24` marks the pending-count
  badge. Both colors already existed in the product's ANSI theme — none
  invented. Scoped to cockpit CSS only (`app.py`, `rail.py`); ttyd/tmux/
  starship/lazygit untouched.
- **Cockpit bottom status bar**: dropped the duplicate 🔔 pending-count (the
  rail's bell already shows it — two bells for one fact read as broken, not
  glance-only). **About** is its own screen (`about_modal.py`) via click on
  the `🌀 orcan` wordmark — separate from **F1**/`?` shortcuts.

### Added

- **JVM toolchain**: Temurin JDK 21 (LTS), Gradle 8.11, Maven 3.9.9,
  Kotlin 2.1.0, Scala 3.5.2, sbt 1.10.5 — always in the image, same as
  Go/Rust (not gated behind a build arg). Every archive/URL verified for
  both amd64 and arm64, and every binary actually run (not just extracted)
  before committing to it.
- **Modern CLI replacements**, matching the existing rg/fd/eza/bat/delta/
  difft convention: `btm` (bottom, for top/htop), `dust` (for du), `procs`
  (for ps), plus `dnsutils` (dig/nslookup — a real gap for a Docker-from-
  Docker setup where network debugging comes up).
- **Cockpit `[p]` pause / `[o]` off** for background Context automation (`automation.json`
  on the history bind: `enabled`, `paused`, cached `model_check`). Scan skips when
  disabled, paused, or Claude/Haiku probe fails (`orcan-context-model-check`).
- **Cascading session recap** (default scanner driver): `orcan-context-recap`
  compacts each 20-turn batch, merges with a per-session rolling compact,
  flushes to inbox on topic drift or `--flush`. State in
  `.orcan/recap/`. Legacy one-shot reflect: `ORCAN_CONTEXT_DRIVER=reflect`.
- **`orcan sync --context`** (spike): host-only import of
  `.orcan/context-inbox/` + `context-decisions/` and compile of
  `CONTEXT-ASSERTIONS.md` — no apply-config / reconcile. `--watch` polls;
  `--once` runs only when the inbox fingerprint changed. Companion to
  in-container `context-scan` under supervisord. See Context Assertions docs.
- **supervisord inside the container** — `orcan-supervisord` is the Compose
  command for both keepalive and ttyd overlays. Programs live under
  `/etc/orcan/supervisor.d/` (`keepalive` XOR `ttyd`, plus `context-scan`).
  Mode via `ORCAN_SUPERVISOR_MODE`; disable Reflection scanner with
  `ORCAN_CONTEXT_SCAN=0`. Durable logs under
  `~/.local/share/orcan/history/supervisor/` (host: `$ORCAN_DATA/history/supervisor/`).
  Helpers: `orcan-supervisor-status`, `orcan logs supervisor|context-scan`.
  See Docker reference (EN+PL).
- **`orcan-context-scan --all-workspaces`** — scan every enabled workspace
  from `ORCAN_CONFIG` (what supervisord runs with `--watch`). Default driver:
  **`orcan-context-recap`** (cascading compact); legacy: `ORCAN_CONTEXT_DRIVER=reflect`.
- **`orcan-context-scan`** (in-container): filesystem discovery of Claude Code
  and Cursor agent transcripts → batched Reflection (recap or reflect driver).
  Shares `.orcan/reflection-state.json` with the Claude Stop hook. Codex is out
  of scope. See Context Assertions docs (EN+PL).
- **Developer UX environment** under `scripts/dev/orcan-preview` with
  `make dev-*` wrappers (`start` / `restart` / `stop` / `status` / `logs` /
  `doctor` / `smoke` / `shell` / `enter` / `checklist` / `reset`), plus
  `make dev-visual` / `dev-a11y` (Playwright + axe, viewports including
  `480x320`) and `make dev-test` isolation smoke. `dev-checklist` lists
  pre-merge automated targets and the manual browser flow. Isolated image
  `orcan:dev-ux`, state in `.orcan-dev-ux/`. Also `terminal-ui-preview` for
  checkout-native tmux chrome. Documented in Testing / Makefile / Terminal UI
  (EN+PL).
- **`docs/llms.txt`** rebuilt as an opinionated agent index: source priority,
  pay-attention / non-goals, and develop-on-Orcan care points (not only links).
- **Product `AGENTS.md` + `CLAUDE.md` + `.cursor/rules/agents.mdc`** rewritten for agents
  developing Orcan (30-second map, care / non-goals, cockpit, `make dev-*`, docs/`llms`
  priority). `AGENTS.md` and `CLAUDE.md` stay identical (Cursor vs Claude Code).
  Workspace `orcan-dev` pack still points into the project after `cd orcan/`.

### Changed

- Agent orientation audit: compacted `AGENTS.md` layout scan; `llms.txt` +
  project-context (EN/PL) call out browser Alt+arrows/`BROWSER_KEY_LIMIT`
  (do not “fix” in cockpit alone); README links `docs/llms.txt`;
  `ORCAN_HOME` (config) vs `ORCAN_DATA` (tool data) clarified in AGENTS/`llms`.
- Documented **known browser limit**: Alt+←/→/↑/↓ pane focus under ttyd/xterm.js
  (`BROWSER_KEY_LIMIT` in F1/`?` and prefix-? footer; Terminal UI + troubleshooting).
  tmux binds + `pty_keys.py` verified correct — fix would need ttyd frontend change.
- Cockpit is a **persistent multi-pane** layout: **top bar** (`🌀 orcan` wordmark +
  utility rail 🔔/? + CPU/RAM/clock) \| **main** — left column (workspace list with
  `●/○/▸` legend + **`i`** expand + ASSERTIONS) and center embedded tmux + hint strip \|
  **‹›**/`F4` edge toggle \| **bottom status bar** (click 🔔 → ASSERTIONS).
  At `full` width the rail shows icon + word (Assertions / Help).
  **F2** toggles ASSERTIONS; **F4** workspaces; **F1** shortcuts + About
  (**?** only outside the embedded terminal); no cockpit **F3**/Git —
  use shell **`lg`** for lazygit; **`r`** review; **`p`** pause; **`o`** off/on.
- **Cockpit visual polish pass:** every panel (top bar, workspace list,
  ASSERTIONS, terminal, hint strip, status bar) is now a consistent bordered
  card, cyan-highlighted on focus (dim slate otherwise, matching tmux's own
  `pane-active-border-style`); trimmed padding to one level per card (no more
  double-padding from an outer wrapper). The **F4** sidebar hamburger is
  replaced by a narrow **`‹`/`›`** toggle arrow on the edge of the workspace
  panel — same action, but the arrow itself shows open/closed state, so the
  rail icon is gone. Workspace list rows are one line each (compact), the
  currently **attached** workspace is highlighted distinctly from the
  keyboard cursor row, and the list scrolls for large workspace counts.
  ASSERTIONS gained two more buttons (Pause/Resume, Turn off/on) next to
  Review, all compact (`border: none`, no more oversized default `Button`
  styling) and state-aware via a new `automation_state()` query in
  `actions.py`.
- **Cockpit clarity pass** (previously unexplained UI, flagged in review):
  ASSERTIONS gets a one-line subtitle ("Proposed, awaiting review") instead
  of a bare heading; hover tooltips on the rail icons, CPU/RAM/clock,
  Pause/Turn-off (state-aware — explains *why* Pause is greyed out when
  automation is off), and the `‹›` sidebar toggle; a `[link]` doc reference
  in ASSERTIONS and the shortcuts modal's new About section; the
  terminal-column hint strip now lists app-nav (F1–F4) *before* tmux
  pane/window hints instead of after, since the tmux entries alone already
  filled the strip's 6-item cap and crowded the app hints out entirely.
  Browser (ttyd) default font size 19px → 14px, closer to a typical
  code-editor terminal; still overridable via `TTYD_FONT_SIZE`.
- **Cockpit top bar / center column now line up edge-to-edge:** removed a
  stray outer padding on the center column that made its cards render
  narrower than the top bar and side panel; the CPU/RAM/clock text on the
  right of the top bar is now sized exactly to its content (computed via
  `rich.cells.cell_len()` in `top_bar.py`) instead of a fixed guess that left
  a gap before the card's edge.
- Cockpit shortcut map lives in `shortcuts.py` (app + tmux); host tests keep
  tmux tokens aligned with `keybindings.conf`. Standalone **prefix ?** popup
  for tmux-only help.
- Cockpit embedded terminal reads the pty via `asyncio` reader callbacks
  instead of a fixed poll interval (lower latency vs native tmux attach).
- Cockpit terminal render uses pyte **per-cell** colors (status/prompt match
  native attach).

### Fixed

- **ttyd font size default was inconsistent across 7 places.** The default
  (19px) was lowered to 14px in `cursor-ttyd` alone, which only affects a
  container with no `TTYD_FONT_SIZE` already set anywhere — `.env.example`,
  `docker-compose.ttyd.yml`, the dev-preview fixture generator
  (`scripts/dev/orcan-preview`), and all three config-wizard/apply-config
  code paths still seeded/defaulted to 19, and `apply-config.py`'s
  `ensure_env_key_unless_set` never overwrites a `TTYD_FONT_SIZE` a `.env`
  already has — so an existing `.env` (main or `.orcan-dev-ux/home/.env`)
  keeps its old value through any `dev-restart`/rebuild regardless of the
  source default. All 7 defaults now agree at 14px; an existing `.env` with
  the old value still needs a manual edit (or `dev-reset` for the disposable
  preview env) since that's by design (host-specific overrides survive).
- **change-map** (EN/PL): automation control path is
  `docker/rootfs/usr/local/lib/orcan/automation.py` (was a non-existent
  `orcan/automation.py`).
- **Cockpit ASSERTIONS: bracketed key hints silently vanished.** `[r]`/`[p]`/
  `[o]` in the action-hint line and in `automation.py`'s `status_lines()`
  parsed as (unclosed) Rich markup style tags — the bracketed letters
  disappeared from the rendered text entirely, since both strings feed a
  markup-enabled `Static`. Fixed with `\[` escaping at both call sites.
- **Cockpit shortcuts modal crashed opening `?`/F1:** the new About section's
  doc link used the full URL as both the tag value and the display text —
  Textual's own markup engine (`Content.from_markup`, not Rich's) raises
  `MarkupError` on an unquoted `://` inside a `[link=...]` tag value. Fixed
  by quoting the URL (`[link="..."]`) and using short anchor text.
- **Cockpit top-bar clock/metrics glitch:** the CPU/RAM/clock text would
  intermittently duplicate its own last character at the card's right edge.
  Two distinct Rich/Textual rendering bugs, both isolated by testing: (1)
  `content-align: right` combined with `width: 1fr`, and (2) `width: auto`
  on a `Static` whose content changes across repeated `.update()` calls (a
  per-tick clock). Fixed by giving the box an exact width computed in Python
  instead of relying on either CSS pattern.
- **Cockpit resize:** child gets a controlling tty (`TIOCSCTTY`) so
  `TIOCSWINSZ` delivers SIGWINCH to embedded tmux (pane no longer stuck at
  attach size). Spawn falls back to 80×24 when the widget is still 0×0.
- **Cockpit Alt/Meta keys:** `alt+1`…`alt+9` (and other `alt+…`) are sent as
  one ESC-prefixed write so tmux `M-1`… window binds work inside the embedded
  PTY (two-write ESC+key broke `escape-time`). Textual Option-glyph remaps
  (`¡`/`™`/…) are reversed back to Meta in `pty_keys.py` (Windows Terminal /
  Linux). Host test: `tests/host/test_cockpit_pty_keys.py`.
- **Browser ttyd on macOS:** `macOptionIsMeta=true` so Option/Alt is Meta for
  tmux shortcuts (not accent composition). Documented in Terminal UI.

## [3.0.0] - 2026-08-25

### Added

- **Docs site theme** aligned with terminal navy/cyan (`orcan.css`, favicon, Material
  `primary`/`accent: custom`, Mermaid theme helper).
- **Home** shortened to hero + path cards (Understand / Run / Change map / Look up).
- **Change map** page (EN+PL) — what to edit → repo path → doc.
- **Nav tabs**: Understand / Use / Reference / Develop; Material **tags** on key pages.
- **`docs/llms.txt`** curated agent index ([llms.txt](https://llmstxt.org/) format);
  regenerate with `make docs-llms` (hooked into `docs` / `docs-check`).
- **`make docs-venv`** recreates `.venv-docs` when pip/mkdocs is broken or host
  Python major.minor differs from the venv (host vs container checkout).
- **Docs header version chip** (`vX.Y.Z`) always visible; mike docs-alias
  dropdown styled. Clarified that the dropdown needs mike-deployed
  `versions.json` (not plain `mkdocs serve`). Theme polish: IBM Plex,
  atmosphere gradients, tab underline, card motion, code accent.
- **Nav:** Home + **Get started** (Installation first) before Understand;
  home CTA leads with Install.
- **Product version SoT** is `cockpit/pyproject.toml` (`version = "X.Y.Z"`).
  `make bump-*` / `release.sh` bump that field (and sync `VERSION`, uv.lock
  package stanza, mkdocs/README/Home). Root `VERSION` remains a CLI/image mirror.
- **Cockpit.** `agent-launcher` now wraps a live tmux session instead of
  simply exec'ing into it: a Textual workspace picker hands off to an
  embedded `tmux attach` running in its own pty (tmux stays the real
  session/window/pane engine — the cockpit only owns the outer pty and
  relays bytes/resize), alongside a side panel showing pending Context
  Assertions (count + oldest age, live-updated via `watchfiles`) with an
  `F2`-toggled action to run `orcan-context-review` in a `tmux
  display-popup`. New `cockpit/` uv project (`pyproject.toml` + `uv.lock`,
  `orcan-cockpit` console script) built into an isolated venv at
  `/opt/orcan-cockpit/venv` via `uv sync --frozen` — the first non-stdlib
  Python dependency shipped in the image; `orcan-context-*` tooling stays
  stdlib-only.

### Changed

- **Breaking: `agent-launcher` is a different program.** It was a bash
  workspace-picker that `exec`'d straight into `tmux attach`; it's now a
  two-line shim into the `orcan-cockpit` console script (see Cockpit,
  above). Non-interactive/piped use (scripts, `tests/smoke/test-container.sh`)
  keeps printing the same plain-text workspace menu.

## [2.2.0] - 2026-08-24

### Changed

- **ttyd default bind is `0.0.0.0` again** (all host interfaces), not
  loopback. Unset `TTYD_BIND` / new `.env` / new `ttyd.bind` follow this.
  Existing `.env` keys are left as-is (`orcan sync` does not overwrite
  `TTYD_BIND` once set). For local-only publish set `TTYD_BIND=127.0.0.1`.
  `orcan url` still prints `http://localhost:<port>` when the bind is a
  wildcard. Do not expose the port to the public Internet without auth
  (`TTYD_CREDENTIAL` / `--with-ttyd-auth`) and TLS.

### Fixed

- **ttyd healthcheck failed with HTTP 401 when basic auth was on.** The probe
  was a bare `curl` to `:7681`. With `TTYD_CREDENTIAL` set (`--with-ttyd-auth`
  or `.env`) ttyd requires auth, so Compose marked the container unhealthy.
  The check now uses `-u "$TTYD_CREDENTIAL"` inside the container when that
  variable is set.

## [2.1.0] - 2026-08-24

### Security

- **`security.md` documents `--with-ttyd-auth`'s trade-off.** The password
  is a CLI argument (shell history, `ps` for the life of `orcan up`) — noted
  as a warning next to the existing `TTYD_CREDENTIAL` guidance, with
  `.env`-based `TTYD_CREDENTIAL` recommended over routine use of the flag.

### Added

- **`orcan up --with-ttyd-auth USER:PASS`** — browser terminal **with** HTTP
  basic auth for that `up` run. Mutually exclusive with `--with-ttyd` (same
  `|` notation as `--with-docker | --with-network`): pick open ttyd **or**
  password-protected ttyd, not both. Default remains no ttyd. Validates
  `USER:PASS` and prints the selected user in the success summary.
- **`orcan context worktree create` picks up an already-pushed remote branch**
  instead of silently creating an empty one under the same name. When
  `--branch NAME` doesn't exist locally and `--start-point` wasn't given, it
  now tries `git fetch origin NAME` first — safely: `GIT_TERMINAL_PROMPT=0` +
  `GIT_SSH_COMMAND=... BatchMode=yes` so it can **never** prompt for a
  username/password/passphrase, plus a 5s timeout, so it can never hang. On
  success the worktree tracks `origin/NAME`; on any failure (no network, no
  credentials, branch genuinely doesn't exist) it falls back to the exact
  prior behavior — a new branch from `HEAD`. Every step prints to stderr so
  it's never silent about which path was taken.

### Changed

- **Container home cleanup, based on actually checking what reads what:**
  - `~/orcan` → `~/orcan-map` — name no longer collides with "everything
    else here is also called orcan"; still purely a human-navigation symlink
    tree (agents/cache/history/dotfiles/workspaces), confirmed nothing
    programmatic reads through it.
  - Removed `~/project` / `~/workspace` (two identical symlinks to
    whichever workspace happened to be active at container start) — same
    "nothing reads it" finding as `~/orcan-map`, but actively misleading
    with more than one workspace configured, since it implied one was
    "the" project.
  - `agent-launcher`: entering a container with zero workspaces configured
    and no `PROJECT_DIR` used to loop forever printing `No workspaces
    configured.` every 2s with no prompt — a dead end with no way out except
    killing the session. Now prints one clear message (what to run on the
    host: `orcan init` / `orcan context add`) and exits 1.
- **`container-home-README.md` added to `validate.sh`** — the source for
  `~/orcan-map/README.md` had no coverage; deleting it would have silently
  stopped that file from being seeded, with no validation failure to catch it.

## [2.0.2] - 2026-08-24

### Security

- **CI Trivy scan of the released image: 517 → 73 raw findings (57 → 36
  unique CVEs; 3 → 1 CRITICAL).** Root cause was version drift, verified by
  rebuilding the image locally and re-scanning before/after:
  - `golang:1.24-bookworm` → `golang:1.27-bookworm`. Go 1.24.x had fallen out
    of Go's own 2-latest-major support window, so several stdlib CVEs (e.g.
    `crypto/tls`, `net/http`, `mime`) never got backported fixes for it. This
    one bump cleared every finding on the Go toolchain binaries themselves
    (`go`, `gofmt`, all of `go/pkg/tool/*`) — 470 of the original 517 raw
    findings were the same handful of stdlib CVEs repeated once per Go binary
    that statically links them.
  - `lazygit` `0.48.0` (built 2025-03-01) → `0.64.1` (2026-08-12): 42 → 7
    raw findings.
  - `yq` `4.45.4` → `4.53.6` (also promoted to `ARG YQ_VERSION`, matching
    every other pinned tool in the Dockerfile — it was the one exception).
  - Remaining findings (`shfmt`, `gh`, `docker`/`docker-buildx`/
    `docker-compose` CLI plugins, Node.js) are already at their latest
    upstream release or come from apt packages/base images we don't control
    the build of — not fixable by bumping an `ARG` here.

### Changed

- **CI `image-scan` job now writes a compact Trivy summary** to the workflow
  run's summary page (JSON report parsed into finding counts, fixed vs.
  unfixed, and a top-10 table) instead of only a raw table in the step log.
  The Trivy step itself is now `continue-on-error: true`, so its outcome no
  longer fails the job on its own — worth confirming that's the intended
  policy going forward (informational dashboard) rather than an
  accidental loss of the hard CVE gate.

## [2.0.1] - 2026-08-24

### Added

- **`orcan doctor` flags a leftover pre-2.0 `space/` projects root.** After
  the rename to `sandbox/`, a stale `ORCAN_PROJECTS_ROOT=…/space` makes
  Docker recreate the missing bind as `root:root`. Doctor fails that check
  and points at `scripts/migrations/rename-space-to-sandbox.sh` (or
  `sudo rmdir` when the leftover is empty).
- **`shfmt` + `difft` (difftastic) in the image.** `shfmt` formats shell
  scripts; `difft` gives a structural diff, useful when a large refactor's
  line diff is hard to read. Both added to the "prefer the faster tool"
  guidance in the Cursor `operating-principles.mdc` rule and the generated
  per-workspace `AGENTS.md`/`CLAUDE.md`.
- **Claude Code now gets the same 6 Skills Cursor already had.**
  `/opt/claude-defaults/skills/` mirrors `/opt/cursor-defaults/skills/`
  (`docker-review`, `final-review`, `focused-implementation`,
  `karpathy-guidelines`, `project-bootstrap`, `repository-analysis`) —
  `init-claude-home` seeds them into `~/.claude/skills/` the same generic,
  missing-only way it already seeds agents/commands, so this needs no
  per-project setup and applies to every workspace in the container.
  `karpathy-guidelines` was adapted (its Cursor copy pointed at a
  Cursor-only rule file); the other five were identical for both agents
  already.
- **No AI co-author trailers in commits.** Root `AGENTS.md`, the generated
  per-workspace `AGENTS.md`/`CLAUDE.md`, and Cursor's `operating-principles.mdc`
  now all say the same thing: an agent-created commit gets no `Co-Authored-By`
  (or similar) trailer — the human is the sole author of record.

### Fixed

- **CI `image-scan` failed before producing a CVE table.** The job set
  `permissions: contents: read`, which zeroes every other `GITHUB_TOKEN`
  scope — so `trivy-action` could not use `actions/cache` for the vuln DB
  or authenticate to `ghcr.io/aquasecurity/trivy-db`. Grant `actions: write`
  + `packages: read`, pass the token as `TRIVY_USERNAME`/`TRIVY_PASSWORD`,
  and raise the scan timeout to 10m for the full image.

## [2.0.0] - 2026-08-23

### Security

- **ttyd publishes on loopback by default.** Compose uses
  `TTYD_BIND` (default `127.0.0.1`) so the browser terminal is not exposed on
  all host interfaces. Set `TTYD_BIND=0.0.0.0` (or `ttyd.bind` in config) for
  Tailscale/LAN. Optional HTTP basic auth via `TTYD_CREDENTIAL=user:password`
  in `.env` (not stored in `orcan.config.json`).
- **Sensitive path checks cover whole trees.** Mount/config paths under
  `/etc`, `/usr`, `/var`, `/opt`, and `/root` are refused (not only the exact
  roots). `/home/<user>/…` project paths remain allowed; exact `/` and `/home`
  are still blocked.
- **CI now scans the image for CVEs.** New `image-scan` job in `ci.yml` builds
  the image (not published) and runs Trivy (CRITICAL/HIGH, unfixed CVEs
  ignored).
- **Third-party GitHub Actions pinned by commit SHA, not tag.** `actions/
  checkout`, `actions/setup-python`, `softprops/action-gh-release`, and the
  new `aquasecurity/trivy-action` are pinned to a specific commit (version in
  a trailing comment). Floating tags on third-party Actions have been
  hijacked before (`tj-actions/changed-files`, CVE-2025-30066;
  `reviewdog/action-setup`, CVE-2025-30154) — a tag can be moved, a commit
  SHA cannot.
- **Workspace deletion is loudly destructive, on purpose.** Dropping a
  workspace from config still deletes its whole on-disk tree on the next
  reconcile (not just the managed symlinks) — behavior unchanged, but now
  stated up front in `reconcile.py`'s docstring, spelled out in the deletion
  warning message (what's actually lost: session brief, agent-inbox tasks,
  unsynced Context Assertions drops), and documented as a `!!! warning` in
  [Security](docs/en/reference/security.md).

### Documentation

- Security and mental-model docs spell out intentional tradeoffs: single-user
  trust model; Tailscale as the recommended remote path for ttyd (credentials
  optional secondary layer); `--with-docker` as known high-risk opt-in with
  `--with-network` as the safer reachability alternative; `sandbox/` as the
  stable projects-root anchor; cross-workspace visibility from one parent
  mount (enables dynamic workspace add/remove without recreate). PL CLI /
  workflows now document `--with-network`.
- **New EN+PL page: [Agent inbox](docs/en/ideas/agent-inbox.md).** Documents
  the `.orcan/tasks/` propose → approve → claim → complete lifecycle and the
  `orcan-inbox` CLI. [Security](docs/en/reference/security.md) gained a
  matching section spelling out that `policy: auto` + `executor: shell` means
  a claimed task runs a real shell command with no human step in between.
- **New `SECURITY.md`** at the repo root: private vulnerability reporting via
  GitHub Security Advisories, pointing to the security reference doc for the
  actual threat model.

### Added

- **`ss` / `netstat` in the image.** Added `iproute2` / `net-tools` to the
  Dockerfile package list — basic network diagnostics were missing.
- **`orcan up --with-ttyd`.** Plain `orcan up` now starts a local-only
  container (`orcan enter`); the browser terminal (ttyd) is opt-in via
  `--with-ttyd`. Capability ladder: local → `--with-ttyd` → `--with-network`
  → `--with-docker`.

### Fixed

- Clearer CLI errors when `.env` or generated runtime is missing or stale:
  distinguish what `orcan build` vs `orcan up` need, with explicit next steps.

- **`validate-project-dir.sh` matches `path_guards.py`.** Same tree rules for
  `/var`, `/etc`, `/usr`, `/opt`, `/root` in sync and wizard.
- **Host tests:** settings wizard (`ttyd.bind` prompts) and managed-root filter
  aligned with `$ORCAN_PROJECTS_ROOT/.worktrees`.
- **README:** documents local `orcan up` vs `--with-ttyd` and sync/build split.
- **`make validate`** now also runs `shellcheck` over every script it already
  syntax-checks (error-severity findings fail the build; lower-severity ones
  are printed but non-blocking, since existing scripts already carried a few).

### Changed

- **`orcan uninstall`** stops every `orcan up` overlay variant (including
  local-only keepalive stacks), not only the legacy ttyd compose files.
- **`orcan doctor`** reports running container, last up flags, ttyd on/off +
  URL, and local image presence.
- **`orcan url`** shares the same URL helper as `orcan up --with-ttyd`; detects
  legacy ttyd stacks via published ports when `up-state.env` is missing.
- **Docs (security, interface, deployment EN+PL):** capability ladder includes
  `--with-ttyd`; docker/network documented as mutually exclusive.
- **Landing pages (index, why-orcan, FAQ EN+PL):** local `orcan enter` as default;
  browser terminal via `--with-ttyd`. **`orcan migrate`** and **`orcan-inbox`**
  documented in CLI reference / ideas.
- **Architecture, mental-model, quickstart, troubleshooting EN+PL:** local entry
  default; browser via `--with-ttyd`.
- **`orcan up` hints:** docker vs network shown as pick-one, not both.

- **`orcan up` rejects `--with-docker` together with `--with-network`.** Pick
  socket control or network reachability — not both.

- Stale help text still pointing at `$ORCAN_DATA/worktrees` now says
  `$ORCAN_PROJECTS_ROOT/.worktrees`.

### Added

- **Runtime workspace modification**: a project added under the managed
  root (`ORCAN_PROJECTS_ROOT`, default `~/.config/orcan/sandbox`) now
  becomes visible in an already-running container via `orcan sync` alone —
  no `orcan down && orcan up`, no lost tmux/agent sessions. Mechanism:
  `docker-compose.yml` gains one stable, always-mounted managed-root
  volume; `apply-config.py` stops emitting a per-project Compose bind for
  anything already under it; `orcan sync` execs the new
  `orcan-runtime-reconcile` inside a running container instead of only
  regenerating host-side files.
- `orcan migrate` — moves existing project checkouts under the managed
  root (dry-run by default) so they stop needing their own bind mount.
- New container-side runtime commands: `orcan-runtime-reconcile`,
  `orcan-runtime-status`, `orcan-tmux-ensure`, `orcan-tmux-reconcile-sessions`
  (thin wrappers over shared `orcan.reconcile` / tmux logic — the same
  mechanism container boot and live changes both use).
- Tmux session cleanup for a removed/renamed workspace is now report-only
  by default (never auto-kills a session that might have an active agent
  in it).
- `orcan context recent` — usage history (recent workspaces), keyed by the
  same canonical project identity Context Assertions already uses.
- `orcan-inbox` — filesystem-based agent task handoff/inbox
  (propose/approve/claim/complete/list/watch), modeled on the existing
  Context Assertions propose→review→accept lifecycle; default approval
  policy requires human approval before a task is claimable.
- `tests/integration/test-runtime-reconcile.sh` — proves the above end to
  end against a real (isolated) container: add a project, reconcile,
  assert the container was never recreated and an active tmux session
  survives.
- **Codex CLI support** alongside Claude Code and Cursor CLI: `INSTALL_CODEX`
  build arg (default on, installed under `~/.local` via `npm install -g
  --prefix ~/.local @openai/codex` — not `pnpm add -g`, since `PNPM_HOME`
  is bind-mounted at runtime and would shadow a baked-in global install),
  `orcan build --codex` → `orcan:<VERSION>-codex`, `${ORCAN_DATA}/codex`
  bind-mounted to `~/.codex`. The single-agent variant is no longer
  hardcoded to "claude"/"cursor" — `/etc/orcan/variant` is now `full` (all
  three) or a `+`-joined subset (e.g. `claude+codex`). `CodexExecutor`
  added to `orcan.agent_executor` (`codex exec <prompt>`).

### Fixed

- `~/.codex` (a fresh bind mount) was root-owned on first boot —
  `docker-entrypoint`'s permission-fix loop covered `.cursor`/`.claude`/
  `.cache` but not the new `.codex` dir, so Codex failed to write its
  session/sqlite state ("permission denied") until fixed. Now covered.
- Explicit "prefer the faster tool" guidance (`rg`/`fd`/`eza`/`bat`/`delta`/
  `sg` over `grep`/`find`/`ls`/`cat`) in the Cursor `operating-principles.mdc`
  rule and the generated per-workspace `AGENTS.md`/`CLAUDE.md`.

### Changed

- **Breaking: managed projects root renamed `space/` → `sandbox/`.** Default
  `ORCAN_PROJECTS_ROOT` is now `~/.config/orcan/sandbox` (was
  `~/.config/orcan/space`). Migrate: `bash scripts/migrations/rename-space-to-sandbox.sh`,
  then `orcan sync && orcan down && orcan up`.
- **Breaking: managed worktrees live under `$ORCAN_PROJECTS_ROOT/.worktrees/`.**
  Default `~/.config/orcan/sandbox/.worktrees/<workspace>/<project>/` (was
  `$ORCAN_DATA/worktrees/...`, briefly also `sandbox/worktrees/...`). The
  leading dot keeps branch checkouts out of normal project listings under
  `sandbox/`, while still using the stable projects-root bind (no recreate).
  Migrate: `bash scripts/migrations/move-worktrees-into-sandbox.sh`, then
  `orcan sync`.
- **Breaking: container home layout.** Host `$ORCAN_DATA` uses a single
  `cache/` bind → `~/.cache` and `history/` → `~/.local/share/orcan/history`
  (replacing `shell-history` / `/command-history` and flat `npm|pnpm|cargo|go`
  binds). `~/orcan/` is a symlink map inside the container. Migrate:
  `bash scripts/migrations/consolidate-container-data.sh`, then
  `orcan sync && orcan down && orcan up`.

## [1.0.1] - 2026-08-14

### Fixed

- `orcan init` crashed immediately with `NameError: name '_init_colors' is
  not defined` on both the scan and manage TUI screens — a rename to
  `_init_curses_session()` updated the definition but not its two call
  sites. Neither `py_compile` nor the test suite catches this class of bug
  (`main_loop()` is curses-dependent, so nothing in the suite actually
  calls it). Fixed; verified this time with `ruff check --select F821`
  across every file touched in the v1.0.0 changes.

## [1.0.0] - 2026-08-14

### Changed

- Browser terminal look: default ttyd theme is dark navy / near-black / subtle cyan
  (was Catppuccin Mocha). Preset names `dark` and `navy` map to the new palette;
  `mocha` / `catppuccin` keep the previous look. tmux status, pane borders, and
  messages use matching truecolor styles (still no Nerd Font).
- Image tmux bumped to **3.6a** (static build from `tmux/tmux-builds`; Debian
  bookworm still packages 3.3a). Status tabs are centred; inactive panes dim;
  borders use `spaces` (gap-like) on 3.6+; modal cyan pane scrollbars on 3.5+;
  navy popups/menus; vi copy-mode (`v`/`y`).
- Pane title strip (top) now carries the clock and cpu/mem (⚙/🧠), right-aligned
  next to the pane index/command/path — moved off the bottom status-right bar,
  which keeps AI usage · brief marker · git branch · battery. New script
  `docker/rootfs/etc/tmux/scripts/pane-border-right.sh`.
- Bottom-left status simplified to just the tmux-prefix indicator (○/◉) — the
  workspace/session name pill was dropped; it duplicated the directory name
  already shown top-left (panes start in the workspace root, so the pane
  title's path basename already reads as the workspace name).
- Starship / zsh UX polish (same palette): cyan path + git, `cmd_duration` after
  2s, fzf navy theme with previews, menu-select completion, quieter autosuggest
  ghost text. No new shell frameworks (still autosuggestions + syntax + fzf).
- lazygit default theme aligned to the same navy/cyan palette
  (`docker/rootfs/opt/orcan/lazygit-config.yml`).
- Docs: [Terminal UI](docs/en/guides/terminal-ui.md) (+ PL) — palette, file map,
  agent checklist; Cursor rule `.cursor/rules/terminal-ui.mdc`.
- **Breaking:** flattened `~/.config/orcan/` — `ORCAN_HOME` and `ORCAN_DATA`
  now default to the same root (`~/.config/orcan`, no more nested `home/`
  segment). Generated runtime files moved from the hidden `.orcan/` to a
  visible `mounts/`; workspace root directories moved from `.orcan/workspaces/`
  to a top-level `workspaces/` (these are the host-backed dirs bind-mounted
  into the container at `/home/developer/workspaces/<name>` — no longer
  hidden three levels deep under a dotfile). The global worktree registry
  (`$ORCAN_DATA/worktrees/manifest.json`) and the global workspace index
  (`$ORCAN_HOME/.orcan/workspace.manifest.json`) are renamed to
  `worktrees/registry.json` and `workspaces/index.json` respectively, to stop
  three unrelated files all being called some variant of `manifest.json`.
  No automatic migration (pre-1.0), but there is a script for it:
  `scripts/migrations/flatten-orcan-home.sh` moves existing config/`.env`/
  workspace meta to the new layout in place (safe to re-run, never
  overwrites). Run it once on the host before the first `orcan sync` /
  `orcan build` with the new code. See `scripts/migrations/README.md`.
- The Claude Code Stop hook (`orcan-context-reflect`, batched Reflection) is
  now **on by default** instead of opt-in: `orcan sync` seeds it into a
  workspace's `.claude/settings.json` the first time that workspace is
  synced. Opting out is what's configurable — `orcan context hook disable`
  sticks across every later sync, since sync only ever seeds a workspace
  whose `.claude/settings.json` doesn't exist yet.
- `orcan init` (no PATH) now defaults to a curses TUI instead of the old
  sequential prompt wizard — the wizard's edit flow walked every workspace,
  then every project inside it, one keep/change/delete prompt at a time,
  which got tedious with many projects. With an existing config it opens
  straight into a **manage** screen (grid view, jump to any row: `r` rename,
  `p` change path, `d` delete project, `W` delete workspace, `n` to scan a
  folder and add more); with no config yet it goes straight to the existing
  scan-and-select screen. The old wizard is still there: `orcan init --cli`.
  tmux/ttyd settings moved out of the wizard entirely — see `orcan settings`
  below — they're tool settings, not workspace data, so they no longer show
  up while creating/editing workspaces.
- `orcan context tui`'s scan screen: text prompts (workspace name, branch,
  rename, path) are now a real line editor — pre-filled, cursor at the end,
  Left/Right/Home/End/Backspace/Delete, plus Ctrl-B/F/A/E fallbacks for
  terminals without dedicated arrow/Home/End keys (mobile terminal apps).
  Esc/Ctrl-C cancels. `curses.set_escdelay(25)` so a bare Esc doesn't sit
  for ~1s waiting to see if an arrow-key sequence follows, which reads as
  "Esc doesn't work" over a mobile/SSH terminal.
- Plain (non-git) directories are now selectable scan candidates alongside
  git repos, tagged `(no git — mount only)` — worktree mode is skipped for
  them automatically (mounted as-is) with a note after apply, instead of
  only ever finding git repos.
- `d`/`W` (delete project/workspace) in the manage screen now offer to also
  remove the managed worktree from disk (`git worktree remove` + registry
  cleanup), with a second, explicit confirmation if the worktree has
  uncommitted changes (`git status --porcelain`) that would be permanently
  lost by `--force`.
- `CONTEXT-ASSERTIONS.md` now always includes a **Workspace composition**
  section (every mounted project + its current branch) and is written
  whenever a workspace has at least one project — even with zero matched
  assertions (previously the file was deleted entirely in that case, so
  there was no way to see what composition produced, or failed to
  produce, a given result).
- Automated Reflection (`orcan-context-reflect`) now scopes a `propose`
  drafted on anything but `main`/`master` to that branch by default
  (`--branch <current>`), instead of unconditional — Reflection runs
  mid-work and can't yet know whether something is durably true or just an
  artifact of unmerged, in-progress code; the human reviewer widens the
  scope at accept time if it turns out to be universal.

### Added

- `orcan settings` — edit tool-level settings (tmux windows/prefix, ttyd
  port/font) in `orcan.config.json`, independent of `orcan init`
  (workspaces/projects). `scripts/repository/settings-wizard.py`.
- `orcan context tui` — curses TUI: parent folder → multi-select git repos →
  create/update a workspace; optional **one** branch name creates a managed
  worktree per selection. Flags: `--dir`, `--workspace`, `--branch`, `--select`,
  `--yes`, `--sync`, `--force`. Remembers last parent/branch in
  `$ORCAN_HOME/mounts/context-tui-state.json`. Host stdlib only (curses).
- `orcan up --with-network NAME` — join an existing Docker network from the
  workspace container (dynamically generated `mounts/compose-network.generated.yml`
  overlay, mirroring `--with-git`'s pattern). Lower-risk alternative to
  `--with-docker` when you only need reachability to other containers, not
  control over the host Docker engine. **Mutually exclusive with `--with-docker`**
  (pick network reachability or socket control, not both); combines with `--with-git`.
- `orcan context worktree prune [--force] [--no-config]` — reconciles
  `worktrees/registry.json` against disk (and `orcan.config.json`): drops
  registry entries whose worktree directory is gone, reports orphan
  directories under `$ORCAN_DATA/worktrees` the registry doesn't know about
  and registry entries no longer referenced by any workspace, removing both
  only with `--force`. Dry-run by default.
- `orcan context tui`'s scan screen: `e` opens an arrow-key directory
  browser (`.. (up)`/Enter/`s` select, `f` filter) instead of a blind
  type-the-full-path prompt; `h` jumps to a recently used parent directory
  (up to 8, newest first, auto-expiring after 3 days of not being picked
  again, shown with age/TTL); `/` filters the repo list by name; `?` opens
  a full keybinding cheatsheet. Both screens warn before applying if a
  selected path's project name already exists in the target workspace, or
  if the same path is already mounted under a different workspace.
- `a` on the manage screen: jump to the scan screen pre-loaded for the
  workspace under the cursor (same name so picks append instead of
  creating a new one, starting directory next to an existing project, same
  managed-worktree branch if applicable) — adding a project to an existing
  workspace no longer means retyping its name from scratch. `P` runs
  `orcan context worktree prune` in place and returns to the manage
  screen, instead of requiring a trip to the shell.
- `orcan context assert overview` — one line per configured workspace:
  composition (repo@branch) + how many accepted assertions currently match
  it, recomputed live. A glance across every workspace at once, e.g. to
  spot two that share a project but ended up with different context
  because they're on different branches.
- `orcan doctor`: new "Context" section listing every workspace's Stop
  hook status (enabled/disabled, informational either way — disabling is a
  valid deliberate choice) and, if enabled, the last recorded Reflection
  failure if there is one.

### Fixed

- `orcan context worktree create --force` (replacing an existing managed
  workspace) no longer leaves orphaned worktrees behind for projects that
  were dropped or renamed out of the new project list — those are now
  removed the same way `orcan context worktree remove` would. Unchanged
  projects are also no longer needlessly re-created (which previously made
  any `--force` replace that kept an existing project name fail outright).
- `orcan sync` seeds the Stop hook only when a workspace's
  `.claude/settings.json` doesn't exist yet — correct for a brand-new
  workspace, but if that file was created by any other path first (e.g.
  `init-workspace`'s missing-only template copy, or a workspace that
  predates the on-by-default change above), the hook silently never got
  added, with no signal. `orcan sync` and `orcan doctor` now report this
  explicitly instead of staying quiet.
- `orcan-context-reflect` model-call failures (timeout, non-zero exit) are
  now recorded (message + timestamp, cleared on the next successful run)
  into the same per-session `reflection-state.json`, instead of only
  reaching an async Stop hook's stderr that nothing reads — a hook that
  was on but silently failing every time looked identical to a healthy one.
- `claude_hook.py` (`orcan context hook enable|disable`) gives a clear
  error naming the failing path and the likely cause (a `.claude/settings.json`
  owned by a different UID than the one running the command — e.g. created
  from inside the orcan container) instead of a raw Python traceback on
  permission denied.

## [0.4.2] - 2026-08-06

### Added

- `orcan init`/config-wizard UX pass, pure stdlib — no new dependency:
  - Tab-completion for directory-path prompts (`readline`, directories only,
    `~` preserved as typed rather than expanded on screen). Degrades to
    plain `input()` if `readline` isn't available.
  - ANSI colors: cyan/bold section headings, green `✓` for completed steps
    (`success()`, indent-preserving — a `"  "`-prefixed message keeps its
    indent *before* the mark), red for warnings/errors, yellow for the
    project-adding sub-step (visually distinct from the workspace-adding
    stage's cyan heading). Off automatically for `ORCAN_NO_COLOR` or a
    non-tty stream — same convention as `cli/lib/log.sh`.
  - Host-side (`scripts/repository/config-wizard.py`), so — unlike
    container-side tools — this is live immediately, no `orcan build`/
    container recreate needed.
  - Tests: `tests/host/test_config_wizard.py` (`SuccessIndentTests`,
    `ColorGatingTests`, `PathCompleterTests`).
  - When creating a new managed worktree, offers a fast-forward-only
    `git pull` of the source repo's currently-checked-out branch first
    (default yes) — so a new worktree branches from fresh `HEAD`, not a
    stale local `master`/`main`. Silent no-op on detached HEAD; a dirty
    tree, missing upstream, or a non-fast-forward pull are reported and
    skipped rather than failing the wizard. New
    `git_worktrees.py::pull_current_branch()` /`current_branch()`,
    `config-wizard.py::_offer_pull_before_worktree()`. Tests:
    `tests/host/test_git_worktrees.py` (`PullCurrentBranchTests`, real
    bare-remote fast-forward integration test), `test_config_wizard.py`
    (`OfferPullBeforeWorktreeTests`).
- Default `lazygit` config (`docker/rootfs/opt/orcan/lazygit-config.yml`,
  missing-only copy to `~/.config/lazygit/config.yml` on container start,
  same idiom as `/opt/orcan/gitconfig`): `git.paging.useConfig: true` so
  lazygit reuses git's own `delta` pager instead of a separately specified
  one (avoids the two configs drifting apart); `update.method: never` since
  lazygit's version is pinned by the image's `LAZYGIT_VERSION` build arg,
  not upgradable in place; `disableStartupPopups: true`. No nerd-font icons
  set — the image doesn't bundle one, so `gui.nerdFontsVersion` stays unset.
- `orcan-context-review`: best-effort duplicate/conflict pre-check before
  showing pending candidates. One batched `claude -p --model haiku` call
  (in-container only — `claude` isn't guaranteed on whatever host machine
  `orcan` itself runs on) compares every pending candidate against
  `CONTEXT-ASSERTIONS.md`; a flagged candidate gets one extra line
  (`⚠ possibly duplicates existing: "..."` / `⚠ may conflict with existing:
  "..."`) above its usual detail block. Purely informational — decision
  mechanics (`[y]es/[n]o/[s]kip` → `.orcan/context-decisions/*.json` →
  applied by the next `orcan sync`) are unchanged; the check never skips,
  blocks, or decides anything, and silently no-ops if `claude` is missing,
  the call fails/times out, or `CONTEXT-ASSERTIONS.md` doesn't exist yet.
  Skip it with `--no-check`. Tests: `tests/host/test_context_review.py`.
- `orcan-context-review`: consolidation offer, building on the pre-check
  above. The same model call that flags a candidate `duplicate`/`conflict`
  now also drafts a merged replacement (no second call). Accepting that
  candidate triggers one more prompt — queue the drafted merge and flag the
  overlapping existing item for retirement? A "yes" calls
  `orcan-context-propose` twice more (a `--queue` proposal for the merged
  text, tagged `--source consolidation` — new valid value alongside
  `manual`/`reflection` — and a `--flag-existing` on the superseded item),
  going through the same review cycle as any other drop; nothing merges or
  retires immediately. Keeps the store a de-duplicated body of knowledge
  instead of a purely linear log. Tests: `tests/host/test_context_review.py`.
- `orcan sync`: prints a one-line summary per workspace after compiling —
  `context: N assertion(s) compiled into CONTEXT-ASSERTIONS.md for workspace
  '<name>'` (or `context: 0 assertions compiled for workspace '<name>'`).
  Previously the only way to see what the Applicability Layer actually
  matched was `orcan context assert select --workspace NAME --project PATH
  [...]` (still there, still the tool for previewing *before* running sync).
  `scripts/repository/compile_context.py::compile_workspace()`. Tests:
  `tests/host/test_compile_context.py`.
- `orcan-context-review`: reviews fresh, undecided drops straight from
  `.orcan/context-inbox/` too, not only the host-generated
  `context-review-queue.json` — no prior `orcan sync` needed for these,
  since a propose drop already carries its full content. `[y]es/[n]o`
  rewrites the drop's own `"decision"` field in place, exactly what
  interactive `orcan-context-propose` already does by hand
  (`docker/rootfs/usr/local/bin/orcan-context-propose`'s `prompt_decision()`
  → `payload["decision"]`); `compile_context.py::_process_inbox()` already
  honored that field (propose + accept/reject in one pass) — this was
  previously only reachable one candidate at a time via the interactive
  propose prompt, now `orcan-context-review` batches it. Collapses "sync →
  review → sync" into "review → sync" for anything proposed in-container
  (by hand or by the Reflection hook) that hasn't been synced yet. Queue-
  based candidates (already imported, or proposed straight from the host)
  and `reconsider` items are unaffected — those still need the prior sync,
  since the container has no other way to see a store id or an existing
  accepted item's content. Both sources merge into one reviewed list; the
  header names how many came from each when both are present. New functions
  in `orcan-context-review` itself: `load_inbox_candidates()`,
  `write_inbox_decision()`. Tests: `tests/host/test_context_review.py`.

### Fixed

- `orcan context hook enable|disable|status`: retargeted from a project
  checkout's `.claude/settings.json` to the workspace's generated root
  `.claude/settings.json` (`scripts/repository/claude_hook.py`). Claude Code
  loads hooks once, at launch, from the directory it was started in — and
  every `orcan up` tmux window starts at the workspace root
  (`cursor-tmux-workspace-attach -c "${WORKSPACE_ROOT}"`), never inside a
  project checkout. The old per-project placement meant the `Stop` hook
  (`orcan-context-reflect`, batched Reflection) never actually fired in the
  default multi-window workflow. Command now takes workspace name(s)
  (`--all` for every workspace) resolved via `.orcan/workspace.manifest.json`
  instead of project paths; requires `orcan sync` to have run at least once
  for that workspace. `orcan up`'s post-start summary now reports one
  workspace-level hook status instead of a per-project list. Output lines
  now also print the workspace's full generated-root path, not just its
  name. With no `WORKSPACE`/`--all` given, the command now first tries to
  infer the workspace from `cwd` (matching it against registered
  `projects[].path` in the manifest — same idea as `orcan-context-reflect`'s
  own project inference), so running it from inside a project checkout
  scopes to just that project's workspace. If `cwd` matches nothing:
  `status` (read-only) falls back to showing every configured workspace,
  with an explicit `Note:` line so the listing never reads as if it were
  about `cwd`; `enable`/`disable` (mutating) still require an explicit
  target once there's more than one workspace, to avoid toggling the hook
  everywhere by accident.

## [0.4.1] - 2026-08-04

### Added

- `/do <rough draft>` slash command + `prompt-refiner` subagent, seeded into
  every workspace's `~/.claude/{agents,commands}` at container start
  (`docker/rootfs/opt/claude-defaults/`, copied by the new
  `init-claude-home`, missing-only — same idiom as `init-cursor-home`).
  `/do` hands your raw draft to the cheap `prompt-refiner` subagent (haiku),
  which compiles it into a minimal `Goal:`/`Constraints:`/`Validation:`
  prompt preserving intent exactly (no invented requirements, no scope
  changes, defers to "inspect the repository" instead of guessing), then
  executes the compiled version in the same turn — the raw draft is treated
  as non-authoritative once refined. Not a token-saving mechanism (the raw
  draft still enters the orchestrating agent's context the moment `/do`
  fires) — see `orcan-prompt-clean` below for that case.
- `orcan-prompt-clean` (container CLI): manual, out-of-session variant of
  the same prompt-compiler instruction — pipe or type a rough draft, get
  the compiled prompt on stdout, paste it yourself. Exists because Claude
  Code's `UserPromptSubmit` hook can only add context alongside a prompt,
  not replace it (anthropics/claude-code#27365), so true token savings need
  the draft to never enter an interactive session's context at all.
- `orcan init`/wizard: `uv init`/`poetry init`-style default — when the
  current directory isn't already mounted anywhere in the config, it's
  suggested as the workspace name and project path (Enter-Enter accepts it).
  Pure logic in `suggest_cwd_project()` (`scripts/repository/config-wizard.py`),
  wired into "create new config", "add workspace" and "add another
  workspace" — never re-suggested once cwd is already registered in the
  in-progress config.
- `orcan init`/wizard: when the current directory *is* already registered,
  it says so in one line (workspace/project name + path) and exits — `orcan
  init` still runs `sync` right after, but doesn't force you through a
  reconfigure flow. Answering "y" to "Change anything?" falls through to the
  normal edit menu as before. (`find_cwd_match()`.)

- `orcan context hook enable|disable|status [PATH ...] [--all] [--dry-run]`
  (`scripts/repository/claude_hook.py`): host-side, stdlib-only toggle for
  the optional Claude Code `Stop` hook (`orcan-context-reflect`, batched
  Reflection). Merges/removes `hooks.Stop` in a project's
  `.claude/settings.json` idempotently, backs up the file before writing,
  takes effect immediately — no `orcan sync` needed, no container required.
  Claude-only by design (Cursor CLI's own `stop` hook is not reliably wired
  in headless mode as of this writing, and Cursor already sees Reflection's
  output passively via the `AGENTS.md`/`CLAUDE.md` pack — see
  `docs/en/ideas/context-assertions.md`). Replaces the old manual copy of
  `docker/rootfs/opt/cursor-defaults/templates/claude/hooks.example.json`
  (removed).

### Changed

- **Breaking:** `orcan context wizard` is gone. `orcan init` is now the one
  entry point: with no `PATH` it launches the interactive config wizard
  (create a new `orcan.config.json`, or edit an existing one — same as the
  old `context wizard`); `orcan init PATH` keeps the previous non-interactive
  scaffold for scripts/CI. Running `orcan context wizard` prints a pointer to
  `orcan init` and exits non-zero.

## [0.4.0] - 2026-08-04

### Added

- Default ttyd font size `19` (was `22`).
- ttyd reconnect resilience: `agent-launcher` auto-reattaches to the last
  workspace after a WebSocket drop (2s countdown; Enter → menu;
  `ORCAN_AUTO_REATTACH=0` to disable). `TTYD_PING_INTERVAL` /
  `ttyd.ping_interval` defaults to 20s (was ttyd's built-in 5s).
- Context Assertions (RFC-0001): `orcan context assert propose|list|show|accept|reject|retire|select` —
  human-approved, conditional statements the Context Compiler may fold into a
  workspace's Context Pack. Each assertion is anchored to a project (storage
  only) and carries an applicability predicate (workspace / repo-set /
  branch / date window) evaluated fresh per workspace at `orcan sync` time —
  so the same repo can carry different, non-conflicting assertions across
  different workspaces. No automatic acceptance; store is git-versioned
  under `$ORCAN_DATA/context/<project-id>/`. `orcan sync` compiles matches
  into `CONTEXT-ASSERTIONS.md` at the workspace root, surfaced from
  `AGENTS.md`/`CLAUDE.md` when present. Identity is keyed by each repo's git
  common-dir, not its working-copy path, so a branch worktree
  (`orcan context worktree create`) shares its store with the main
  checkout — refined by the existing `branch` applicability atom — instead
  of starting from an empty one. `orcan-context-propose` / `orcan-context-review`
  (in-container) let you draft and decide without a host terminal: they drop
  JSON files into a mounted inbox (`<workspace_root>/.orcan/context-inbox/`,
  `context-decisions/`); `orcan sync` imports them (quarantining anything
  malformed or unresolvable instead of failing) and regenerates
  `context-review-queue.json` before compiling. Proposing — interactively or
  from an automated post-task reflection step — never implies acceptance;
  only a human decision (immediate or queued) does.
  `orcan-context-propose --flag-existing ID --reason TEXT` marks an
  already-`accepted` assertion for reconsideration without touching the
  store; `orcan-context-review` offers `[k]eep`/`[r]etire` for it — retiring
  is always a human decision, never automatic.
  `orcan-context-reflect` adds batched, automated Reflection: an opt-in
  Claude Code `Stop` hook (template:
  `docker/rootfs/opt/cursor-defaults/templates/claude/hooks.example.json`,
  not applied by default) that tracks a per-session turn counter and
  transcript offset in `reflection-state.json`, stays a near-zero-cost no-op
  below the threshold (default 20 turns), and at the threshold asks a
  lightweight model (`claude -p --model haiku`) to compare recent activity
  against the workspace's current `CONTEXT-ASSERTIONS.md` and queue
  candidates/flags through the same propose tool — never accepting anything
  itself. `--force` runs it on demand regardless of the counter.
  RFC-0002 extends the Context Assertion record itself: `epistemic_status`
  (`fact`/`interpretation`/`hypothesis`/`conclusion`), `criticality`
  (`normal`/`high`), and typed `relations` (`depends_on`/`risk_of`/
  `supersedes`/`conflicts_with`) to an existing accepted assertion — all
  proposable (including by `orcan-context-reflect`) but only human-correctable
  at accept time, never system-inferred. The Applicability Layer does one
  bounded 1-hop traversal: a matched assertion's `accepted` relation targets
  are pulled in too, but only when the target's project is mounted in the
  same workspace, and never past the existing item-count limit. See
  [docs/en/ideas/context-assertions.md](docs/en/ideas/context-assertions.md).

### Fixed

- Git worktree projects (`orcan context worktree create`, or any project
  path that happens to be a linked worktree) now also bind-mount their main
  repo's `.git` directory. A worktree's own `.git` is only a pointer file
  into that shared git dir (object database, refs, per-worktree metadata);
  without it mounted too, every git command inside the worktree failed with
  `fatal: not a git repository`. `apply-config.py` resolves this by reading
  the worktree's `.git` pointer directly (no `git` subprocess needed, since
  git isn't usable there yet) — works for any worktree regardless of how it
  was created, not only ones Orcan itself tracked. Deliberately mounts only
  `<main-repo>/.git`, never the main checkout's working-tree files — a
  feature-branch worktree must not also expose the main branch's checked-out
  files, or `orcan context worktree create`'s isolation would be pointless.

## [0.3.2] - 2026-07-29

### Added

- `orcan enter` (alias `go-in`): local terminal into the running container — launcher / `--shell` / `--tmux`
- User **dotfiles** under `$ORCAN_DATA/dotfiles` (aliases, zsh/bashrc snippets, tmux/vim/starship/git overlays); image defaults stay

### Changed

- Rename workspace picker to `agent-launcher` (`cursor-launcher` remains a compatibility symlink)
- Docs: local attach alongside ttyd (`orcan enter`, workflows, quickstart, FAQ)

## [0.3.1] - 2026-07-28

### Added

- Image tooling for agents: `gh`, `openssh-client`, `rsync`, `sqlite3`, `ast-grep` (`sg`); `USE_BUILTIN_RIPGREP=0` so Claude prefers system `rg`

### Fixed

- `orcan sync`: `DOCKER_GID` (and host UID/GID) no longer stuck at stale `.env` values — re-detect after sourcing `.env` (socket GID was overwritten by `999` from `.env.example`)

## [0.3.0] - 2026-07-28

### Added

- In-container git identity matches the host: `orcan sync` copies global `user.name` / `user.email` into `GIT_AUTHOR_*` / `GIT_COMMITTER_*`
- `orcan up --with-git`: mount host `~/.ssh` (and SSH agent when `SSH_AUTH_SOCK` is set) for push/pull — same pattern as `--with-docker`; both flags print a security warning (agents inside can use the mounted socket/keys)
- Git worktree helpers for context: `orcan context worktrees`, `add --from-worktree`, `worktree create`; wizard can offer existing worktrees
- Managed worktrees under `$ORCAN_DATA/worktrees/<workspace>/<project>/` (`orcan context worktree`; wizard mounts paths by default with optional worktree help)
- Wizard worktree create: detect branch/path conflicts, explain, then retry / use existing / mount original

### Changed

- Config wizard UX: quick map + numbered menus; Enter mounts as-is; mid-flow project list; next steps (`sync` / `down && up`) after save
- Wizard labels: drop `[1]` / step numbers — use `› Project` / section titles; numbers only in choice menus
- Compose container name is `orcan-1` (not `orcan-orcan-1` / folder-based); optional `ORCAN_INSTANCE` for `orcan-2`, …
- Wizard prompts: after project path ask for **project name** (not “workspace”) so labels stay clear
- Drop `orcan context feature` — use wizard / `orcan context worktree` (incl. `remove --workspace`)

## [0.2.1] - 2026-07-28

### Changed

- Config wizard UX: numbered steps, clearer summary, fewer confirmation prompts (path errors re-prompt directly; optional tmux/ttyd behind one question)
- Soft update hint on `orcan up` when a newer release tag exists (cached ~12h; `ORCAN_NO_UPDATE_CHECK=1` to skip)
- `orcan update` checks out the newest SemVer release tag (`vX.Y.Z`); use `--main` for bleeding edge
- `install.sh`: numbered progress steps; appends `~/.local/bin` to shell rc automatically (idempotent; `ORCAN_SKIP_PATH=1` to skip)

## [0.2.0] - 2026-07-28

### Added

- **`orcan` CLI** (`bin/orcan`, `cli/`, `install.sh`): `init`, `sync`, `context`, `up` / `up --with-docker`, `down`, `build`, `pull`, `publish`, `seed`, `update`, `doctor`, `uninstall` — public UX no longer requires Make
- `orcan build`: both agents → `orcan:latest` + `orcan:<VERSION>`; `--claude`/`--cursor` → `orcan:<VERSION>-claude|cursor` (no pull, no overwrite of `latest`)
- Container devtool hygiene: no `__pycache__` / `.pyc` in projects; ruff/mypy/pip/uv/pytest (and related) caches under `$HOME/.cache` (`$ORCAN_DATA/cache` on the host)
- Persist Claude Code login across restarts: `CLAUDE_CONFIG_DIR` → mounted `~/.claude`, chown that volume, migrate legacy `~/.claude.json`
- tmux: prefix `u` picks/copies http(s) URLs with soft-wrap joined (`capture-pane -J`); enable OSC 8 `hyperlinks` terminal-features

### Fixed

- Claude deny templates: drop obsolete `Write(path)` rules (use `Edit` only; removes startup warnings)
- Docs mike deploy: re-sync `gh-pages` before push + retry; serialize CI `dev` and Release on concurrency group `docs-gh-pages`

### Changed

- GitHub Release notes: `install.sh` → `orcan init` → `orcan build` → `orcan up` (no Makefile)
- `orcan build` never publishes (pull → local build only); `orcan publish` is manual
- `orcan seed` demoted in help; user docs no longer treat it as a ritual step
- User-facing EN/PL docs: Make → `orcan` CLI
- Docs / help / installer: **Python 3 on the host** required for `sync` / wizard / `init`
- User config home defaults to `~/.config/orcan/home` (`ORCAN_HOME`); install clone at `~/.local/share/orcan`
- Makefile is maintainer-oriented; deprecated user targets forward to `./bin/orcan`
- Default container resources: **2** CPU / **4g** RAM (shm/tmpfs **512m**); raise via `resources` in config
- Docs: first-run flow uses `orcan sync` to materialise `.env` / `.orcan/*` for Compose
- Docs: remove historical product-name migration notes; **Orcan** is the only documented product name
- Docs storytelling rewrite: Why Orcan / Core Ideas / Mental Model; Home and Architecture narrative-first; Reference last in nav
- tmux status bar at bottom (tabs above, metrics below); metric icons instead of text labels; Starship separates path and git with `│`

## [0.1.1] - 2026-07-23

### Fixed

- `docs-mike.sh`: put `.venv-docs/bin` on `PATH` so `mike` can find `mkdocs` in CI

### Added

- Docs style guide (`docs/STYLE_GUIDE.md`)
- `orcan.config.schema.json` for editor / tooling validation
- FAQ and workflows: uninstall, bug report, contribute
- Mermaid runtime diagram; OG/meta descriptions; image-variant tabs

### Changed

- `make bump-*` also syncs `mkdocs.yml` / README / Home docs version strings
- Quickstart trimmed to first-run only
- Renamed docs “Public interface” → “Host and container interface” (`interface.md`)
- `.env.example` resource defaults aligned with config (8 CPU / 16g)
- Makefile reference covers all `##` help targets
- Docs social links: GitHub / Issues / Releases (Discussions deferred until enabled)
- Documentation restructured for MkDocs (Getting started / Guides / Concepts / Reference / Development / AI)
- Product display name standardized to **Orcan**; README shortened to an entry page
- Docs build uses `requirements-docs.txt`; Make targets `docs-check` and `docs-publish`
- Release/CI no longer publish container images (clone + `make build`)
- Bilingual docs: English (default) + Polish via `mkdocs-static-i18n` (`docs/en/`, `docs/pl/`)
- Versioned docs with **mike** (`latest` / SemVer / `dev`); CI uses mike instead of orphan gh-pages deploys

## [0.1.0] — 2026-07-23

### Added

- Context orchestrator for Cursor CLI (`agent`) and Claude Code (`claude`) in Docker
- Image variants: `full` (Claude+Cursor) and `claude` (Claude only)
- JSON config (`orcan.config.json`), config wizard, path-parity mounts
- Browser terminal (ttyd) → tmux → zsh workspace launcher
- GitHub Actions CI (validate + MkDocs → `gh-pages`)
- SemVer releases via `VERSION` + git tags → GitHub Releases (no image registry)

[Unreleased]: https://github.com/aKyther/orcan/compare/v0.4.2...HEAD
[0.4.2]: https://github.com/aKyther/orcan/releases/tag/v0.4.2
[0.4.1]: https://github.com/aKyther/orcan/releases/tag/v0.4.1
[0.4.0]: https://github.com/aKyther/orcan/releases/tag/v0.4.0
[0.3.2]: https://github.com/aKyther/orcan/releases/tag/v0.3.2
[0.3.1]: https://github.com/aKyther/orcan/releases/tag/v0.3.1
[0.3.0]: https://github.com/aKyther/orcan/releases/tag/v0.3.0
[0.2.1]: https://github.com/aKyther/orcan/releases/tag/v0.2.1
[0.2.0]: https://github.com/aKyther/orcan/releases/tag/v0.2.0
[0.1.1]: https://github.com/aKyther/orcan/releases/tag/v0.1.1
[0.1.0]: https://github.com/aKyther/orcan/releases/tag/v0.1.0
