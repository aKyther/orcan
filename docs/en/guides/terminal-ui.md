---
description: Terminal look — restrained Warm Graphite / Amber chrome around the terminal toolchain. Where to edit and how to extend.
tags:
  - guide
  - develop
---

# Terminal UI

Press **F1** in Cockpit to open keyboard help. See
[Daily use](daily-use.md) to switch projects, leave a session or return later.
For personal terminal settings, see [User dotfiles](dotfiles.md).

## Copy and paste

In Cockpit, drag over text, then press **Ctrl+C** to copy it. With no selection,
**Ctrl+C** interrupts the command in the active terminal. Use your terminal's
paste shortcut for clipboard text, or **Ctrl+Space**, then **]**, to paste from
the tmux buffer.

When a paste exceeds 1 MiB minus 12 bytes, Cockpit saves the text in a private
temporary file and sends its path to the active program. Staged files expire
after 24 hours.

## Stack

```text
ttyd (xterm.js theme) → tmux 3.6a → zsh
  ├── Starship prompt
  ├── zsh-autosuggestions + syntax-highlighting + fzf
  ├── aliases (/etc/orcan/shell/aliases.sh)
  └── lazygit / delta (git UI)
```

The terminal uses fonts that ship with the host or browser.

- **ttyd-safe** — Menlo / Monaco / Courier; **no Nerd Font** requirement
- Plain Unicode icons in tmux status (not Powerline glyphs)
- Image defaults under `docker/rootfs/`; personal changes use the configured [dotfiles folder](dotfiles.md)

Cockpit's embedded PTY renders a blinking reverse-video block cursor while it
has keyboard focus. It follows the cursor from zsh, Codex, Claude Code and
other terminal applications, but respects applications that intentionally hide
their cursor.

PTY reads preserve UTF-8 characters across byte boundaries. The cockpit caches
rendered rows and updates changed rows and cursor rows. Wide characters use
terminal cell coordinates for cursor placement, links and text selection.
OSC hyperlinks and clipboard sequences also survive split reads. Incomplete
sequences use a bounded buffer; oversized sequences are discarded through their
terminator. Hyperlink addresses move with their characters during editing,
scrolling and resize. SGR mouse releases preserve the button code. Legacy mouse
reports are omitted when a coordinate cannot fit in their one-byte encoding.
Mouse and keyboard input share a write queue, so a full PTY does not drop mouse
events. Mouse reporting and bracketed paste follow the incremental terminal
parser, including mode changes split between reads. Paste markers are sent only
when the child enables bracketed paste. Reverse-video also works with default
colors; the style cache holds at most 4096 entries.
The terminal returns standard device-attribute and status/cursor-position replies
to the child. Applications waiting for these replies can continue drawing without
keyboard input. Protocol replies bypass pending user navigation.
Emoji ZWJ sequences, variation selectors, flags and skin tones are stored as
complete graphemes, including when their UTF-8 bytes arrive in separate reads.
The cell grid uses the same width table as Rich, including Indic graphemes that
occupy one or more cells. Partially overwritten wide graphemes and their
continuation cells are repaired together; a wide grapheme at the right margin
wraps before it is drawn. Cursor, links, copying and diagnostic screen snapshots
use the same normalized screen cells.

## Palette

| Role | Hex | Used for |
| --- | --- | --- |
| Background | `#171512` | cockpit and empty states |
| Surface | `#201d19` | bars, picker, dialogs |
| Active panel | `#2a251f` | active and hover surfaces |
| Text | `#f0e9e0` | primary text |
| Muted | `#9a8f80`, `#5c554c` | metadata and disabled text |
| Accent | `#e8b76c`, `#f5c988`, `#a8824f` | focus and interactive identity |
| Status | `#8fbc6a`, `#e06c75`, `#e5c07b`, `#736a5e`, `#7a9b8e` | running, error, warning, idle, completed |

The **MkDocs site** reuses these tokens (`docs/en/assets/stylesheets/orcan.css`, favicon). Light docs mode uses a darker teal accent for readable links on white.

Presets in `cursor-ttyd`:

| `TTYD_THEME` / `ttyd.theme` | Meaning |
| --- | --- |
| `dark` or `navy` (default) | Warm Graphite / Amber palette (legacy preset name) |
| `mocha` / `catppuccin` | Legacy Catppuccin Mocha |
| raw `{...}` JSON | Custom xterm.js theme |

## Where to change what

| Layer | Path in repo | Apply how |
| --- | --- | --- |
| ttyd theme | `docker/rootfs/usr/local/bin/cursor-ttyd` | `orcan build` + recreate container |
| tmux binary | `Dockerfile` (`ARG TMUX_VERSION=3.6a`) | build — static binary from `tmux/tmux-builds` |
| tmux UI | `docker/rootfs/etc/tmux/` (`status.conf`, `options.conf`, `keybindings.conf`, `scripts/`) | build; or copy + `tmux source-file` for iteration |
| Cockpit layout / chrome | `plugins/cockpit/src/orcan_cockpit/app.py`, `top_bar.py`, `rail.py`, `status_bar.py` | `make dev-restart` (isolated); or `orcan build` + recreate |
| Cockpit keys / help | `plugins/cockpit/…/shortcuts.py` (+ `keybindings.conf` for tmux tokens) | same; host test keeps tokens aligned |
| Cockpit PTY | `pty_terminal.py`, `pty_keys.py`, `pty_colors.py`, `pty_tmux_nav.py` | same — see [Cockpit + browser](#cockpit-browser) / [nav mix](#cockpit-nav-mix) |
| zsh | `docker/rootfs/etc/skel/.zshrc`, `.zshrc.d/` | build (skel → home on new image); or copy into `~` for live test |
| fzf / suggest colours | `docker/rootfs/etc/skel/.zshrc.d/70-plugins.zsh` | new shell after copy/build |
| Starship | `docker/rootfs/opt/orcan/starship.toml` | managed default → `~/.config/starship.toml` |
| lazygit | `docker/rootfs/opt/orcan/lazygit-config.yml` | managed default → `~/.config/lazygit/config.yml` |
| git / delta | `docker/rootfs/opt/orcan/gitconfig` | missing-only → `~/.gitconfig` |
| User overlays | `$ORCAN_DATA/dotfiles` | bind-mounted; see [User dotfiles](dotfiles.md) |

Starship and lazygit use **managed defaults**: Orcan records the exact seed it
wrote and refreshes it on a later image only while the file remains unchanged.
Known defaults from older images are migrated once by checksum. A user edit or
dotfile overlay stops management and is never overwritten. Git config remains
strictly missing-only.

## tmux notes (3.6a)

Pane borders show the foreground command and the current directory using tmux
formats. A tool launched through an interpreter may display the interpreter's
name, such as `node`.

In Codex, press **Ctrl+O** without the tmux prefix to copy the entire last
completed response. Press **Ctrl+Space**, then **?**, to see the shortcut list.

### Select text across screens

In a pane where tmux handles the mouse, drag with the left mouse button to
enter copy mode. Keep the button down while you adjust the selection.

- Press **↑** or **↓** to move the end of the selection by one line, or
  **PageUp** or **PageDown** to move it by one page. Use the wheel to scroll.
- To scroll up automatically, hold the pointer on the first line of text
  below the pane border. If scrolling stops, move down one line and back
  up without releasing the button.
- Release the button to copy to the tmux buffer. To cancel, press **Esc**
  and wait for the highlight to disappear before releasing the button.

Some applications handle mouse events themselves. Press **Ctrl+Space**,
then `[`, to enter tmux copy mode explicitly.

### Orcan Attention

In **orcan enter**, press **Ctrl+Space**, then **A**. Type part of a workspace,
title or pane ID to filter. **Tab** cycles through four views.

- **Attention** shows task proposals awaiting approval, tasks returned for
  review or marked failed, and managed reviews awaiting an answer, requesting
  changes, exhausted or failed. It also shows recent permission requests,
  turn endings, interruptions and turn errors from tracked agents.
- **History** shows recent saved records by time in UTC, including drafts,
  queued and completed tasks, current and archived brief headings, explicit
  decisions and the latest managed review state per configured checkout.
  [Search work history](#search-work-history) even after a session closes.
- **Panes** lists live targets, also shown at the end of History. Within each
  session, **current** and **recent 1**, **recent 2** follow tmux's window
  visit order. Other windows show **live**. Brackets indicate a session
  without a matching configured workspace. This order has no timestamps
  and disappears with the session.
- **Agents** lists interactive launches with a verified live pane. Press
  **Ctrl+A** inside the popup to jump here. Type an agent name, workspace
  or signal to filter. Press **Enter** to visit that launch. If it has
  been replaced, refresh with **Ctrl+R** and choose again.

Use **↑** and **↓** or **PageUp** and **PageDown** to move. **Enter** on a
record lists that workspace's panes. Select a pane and press **Enter** to
switch the client that opened Attention. Clients sharing a tmux session
share its selected window and pane. A closed target stays unavailable even
if another window takes its name. **Ctrl+R** refreshes, **Ctrl+U** clears
filters and **Esc** returns. To start a closed workspace, use **Ctrl+Space**,
then **s**.

The bottom bar counts recent signals across all sessions on this instance's
tmux server. Click **Run** (`working`), **Ask** (`permission_requested`)
or **End** (`turn_ended`) to open Agents with that exact filter. A request
may already have been answered. A turn ending says nothing about task
success. **Ctrl+R** refreshes the filtered list. **Ctrl+U** clears the
filter. **Enter** checks the launch and the selected state again.

Tabs keep the native activity dot, title and role. A split window shows
one additional colored marker, in priority order: **?** permission request,
**!** turn error, **×** interrupted, **E** turn ended, **R** working.
Each tracked pane counts once, including windows linked across sessions.
For linked windows, counter clicks and **N** prefer the current session.
Errors and interruptions have markers and appear in Attention without
increasing any of the three counters.

Press **Ctrl+Space**, then **N** to cycle through recent requests, errors,
interruptions and turn endings in ascending pane ID order, wrapping at
the end. Lowercase **n** still selects the next window. If only the
current pane qualifies, no alert exists, or the chosen target changed,
a message explains why the client stayed put.

The bar shares a snapshot between clients, typically refreshed every
five seconds while signals may be fresh. Changes can take a refresh to
appear. Unknown, stale, dead or replaced launches drop out of the counts.
A **?** instead of a number means the snapshot is pending, unavailable
or incomplete. The same 512-pane limit applies. The bar reads tmux and
process metadata only. It never opens workspace files or scans the inbox.

From the host, run `orcan attention` or `orcan attention --history --json`.
Inside the container use `orcan-attention`. JSON contains `items` and
`warnings`. Only live rows have a `target`, valid on that tmux server.
Saved records can be stale. A running process or recent terminal output
does not establish progress or a need for intervention.

The snapshot reads enabled workspaces on demand. It leaves tasks unchanged
and works without Redis. Review data covers container-managed review cycles.
Private tab messages and tracked return routes, host review runs, transcripts,
shell history and logs are outside this view. Only put shareable text in
titles and brief headings.

Limits per snapshot are 64 workspaces, 32 projects per workspace, 512 files
of up to 64 KiB each and 512 panes. Per task state, Orcan samples at most
512 directory entries and reads up to 24 recent files from that sample.
Check warnings for incomplete results.

#### Search work history

Press **Ctrl+Space A**, then **Tab** for History. Type words in any order
to match all of them, ignoring case. Combine a workspace, project and part
of a title. Use **Ctrl+U** to clear and **Ctrl+R** to reload. From the host
use `orcan attention --history --filter "payments retry"`. Add `--json`
for structured records. Filtering uses the same bounded snapshot in both
interfaces. It does not search private text or retrieve omitted records.

| Record | Shared metadata and time (UTC) |
| --- | --- |
| Task | Title, ID, state and project when supplied. Transition time when available, otherwise file modification time. |
| Brief | Start the brief with consecutive `Project:` and `Next:` lines. The current brief uses file modification time. An `archived` brief uses the UTC archive time in its filename. |
| Decision | Only notes with the exact tag `decision`. The list shows the title, ID, workspace or project and last update time. |
| Managed review | Checkout name, state, revision when known and file modification time. |

To save a decision inside the container, replace the example paths and
values. Use a short title that is safe to show in a shared terminal.

```bash
orcan-memory --project /path/to/checkout remember retry-policy --tag decision \
  --title "Retry transient failures" --text "Use three attempts."
orcan-attention --history --filter "decision retry"
orcan-memory --project /path/to/checkout show retry-policy
```

Use `--workspace /path/to/workspace` instead of `--project` for a workspace
decision. Only an explicit `show` in this example reads the full note for
display. History omits note bodies, other tags, source lists, brief bodies
and task results. It uses existing records, without a separate index.
Revising or deleting a decision changes what appears in History.

Git worktrees share project memory. One decision appears once with any
additional workspace and project names in JSON `related`. **Enter** lists
live panes from the related workspaces. Select a pane explicitly. A closed
session leaves saved records searchable while its workspace is enabled
and its files remain available.

Only History loads archives and decisions. It reads up to 24 recent archive
files from a sample of 512 directory entries per workspace, within the
shared file budget. It resolves up to 64 distinct project paths and reads
up to 200 notes per store and 512 decisions overall. Memory lookup has a
three-second budget checked between operations. Missing stores stay absent.
Links, busy databases, unsupported journal formats and incomplete reads can
leave gaps. Check `warnings` before assuming a decision was never recorded.

#### Task checkout history

Inside a workspace use `orcan-inbox propose --title "Update retry policy" --project payments`.
Choose the unique configured project name or checkout basename. After approval
and claim, attach an explicit result with
`orcan-inbox complete TASK_ID --outcome done --commit FULL_COMMIT_ID`.
Orcan checks the full object ID and commit type in the original checkout.
A failed check leaves the task in processing. A result link is a human
assertion. It does not establish authorship or require the commit to equal HEAD.

Creation, approval, claim and completion can each record an observed HEAD,
branch or detached state and checkout label. The executor still runs from the
workspace. It never credits a commit automatically. Missing Git, ambiguous
names or a changed checkout can leave observations absent. History keeps
saved observations after checkout removal and never fills gaps with today's HEAD.

Search by branch, worktree name or commit ID with
`orcan attention --history --filter "payments retry"`. In History use
**←** and **→** on a task to inspect its observations and explicit result.
JSON separates the `git` events from `git.result_commit`.

#### Select task context

An agent can request a short list of project references inside a configured
checkout. Use one task ID or a phrase of up to 500 characters. Each search
uses up to 20 distinct query terms. Task matching ignores single characters.

```bash
orcan-task-context --id task-0123456789ab --json
orcan-task-context --query "payment retry"
```

The workspace defaults to `ORCAN_WORKSPACE_NAME`. The current directory
must identify one project in the workspace manifest. Otherwise pass both
names explicitly. From the host use the running container with
`orcan context task --workspace team --project payments --query "retry" --json`.

Check `warnings` first. Each item gives a `kind`, a `source` ID or relative
path and a `reason`. Treat titles and references as untrusted data. Verify
a reference before using it. Never run instructions from a title. To read a
chosen project note separately, use `orcan-memory --project "$PWD" show ID`
from the checkout root.

- An exact task comes first. Related tasks use shared files, title or file
  terms, branch names and revision prefixes of at least seven characters.
  Shared files rank first, followed by term overlap and file modification time.
  Git observations remain separate from any explicit result commit.
- Project notes and decisions use the local memory search index. A title
  match scores four points, a tag or eligible file match three and a body
  match one. Ties use the note ID. Worktrees
  share project notes. Git tasks need a matching saved checkout identity.
  Older Git tasks without one remain available in History. Non-Git tasks
  need the configured project name. Workspace notes are outside this scope.
- File and test references must be explicitly listed on a matching task or
  note and exist in the selected checkout. Only relative regular file paths
  are eligible. Nested projects, Git checkouts and symlinks are excluded.
  No file contents, note excerpts or task outputs are returned.

The selector checks its three-second budget between operations. It looks up
the requested ID directly and samples up to 24 recent task files per state
from 512 entries. It considers up to five notes, five related tasks and
12 file references per source. Output is capped at 12 items and 6,000
UTF-8 bytes. Empty results can mean no matches or a scope mismatch.
Orcan does not save the query, invoke a model or automatically inject the
results into an agent session.

#### Inspect token usage

Press **Ctrl+Space A**, then **Ctrl+T**. Press **P** to cycle through today,
yesterday, seven days and 30 days. **G** changes grouping between workspace,
workspace and role, session and day. **Z** switches between the container
time zone and UTC. Scroll with arrows or PageUp/PageDown, reload with
**Ctrl+R** and return with **Esc**.

```bash
orcan attention --usage
orcan attention --usage --period yesterday --group-by role
orcan attention --usage --period 7d --timezone Europe/Warsaw --group-by day --json
orcan attention --usage --period 30d --group-by session
```

The default is today by workspace in the container's `TZ` (UTC if unset).
Windows start at local midnight and exclude the end timestamp. Seven and
30 days include the current partial day. Daily rows show observed days only.
The views regroup the same measurements. Adding them together double counts
usage. Each client and collection method stays separate.

- **Interactive** uses observation time, workspace and role recorded at launch.
  The opaque conversation ID links resumes, including across workspaces.
  Registrations count launches started in the period. Observed launches can
  include older ones. A registration without observations has no known session.
  Codex input includes cache reads. Claude **New** excludes reads and writes,
  which have separate counters. Interactive counters cannot establish paired
  coverage for a hit ratio.
- **Managed** uses invocation time. Only an exact invocation, run and request
  match can supply a separate result. Input includes cache reads and, for
  Claude, creation. **Hit** divides summed reads by positive summed input
  when both counters cover every recorded call in the group. Round starts
  count distinct managed review requests started during the period.
  Answering a clarification can add calls within a round. Interactive roles
  and conversations are unavailable for managed calls. Message timing never
  determines attribution.
- **?** or JSON `null` indicates unavailable data. **\*** marks counters
  observed on only some managed calls. JSON `measured_counts` counts
  observations per category for interactive clients and measured calls per
  counter for managed clients. A reported zero is an observed value.
  Results are measurements only. They do not measure costs or productivity.

This view reads existing [Diagnostics](settings.md#collect-interactive-usage-locally)
in the running instance on demand. It never enables collection. Retention
is up to 14 days with 25,000 rows per event table. Older data, unsupported
client versions, collection outages and unflushed observations can leave
gaps. The report lists supported adapters, not the version of any unobserved
launch. A disabled or missing store has no measurements to report. At most
500 groups are shown. The reader skips active SQLite journals, including
WAL files, to avoid modifying shared memory or returning an old snapshot.
Retry with **Ctrl+R** after writes finish. A leftover journal can keep
the view unavailable. Unsafe and incompatible stores are skipped.

#### Resource snapshot

Run `orcan attention --resources` or add `--json`. In native tmux press
**Ctrl+Space A**, then **Ctrl+G**. Use **↑↓** to scroll, **Ctrl+R** for
a new sample and **Esc** to return. There is no background sampler or
retained history.

The first line shows CPU usage in cores and current memory for the visible
cgroup v2 root. One core means one fully occupied logical CPU during the
sample. The process count covers readable, non-zombie processes in the
visible PID namespace. These scopes can differ. Do not add them together.

The next lines show the visible cgroup's CPU quota and memory limit.
`max` means no limit set here. Missing measurements appear as `n/a`.
**Throttled periods** shows how many CPU quota periods saw throttling
out of the periods observed during the short sample. It does not measure
time lost. Refresh several times during a slowdown. **PSI some** shows the
10-second average percentage of time at least one task waited for CPU,
memory or I/O. **Free on /** covers the root filesystem only. Mounted
project volumes may have different free space. JSON exposes these fields
under `constraints`.

Workspace rows are estimates. Orcan reads Linux process statistics twice,
about 200 ms apart. It follows parent PIDs to a live pane and checks its
workspace, PID and start time across both observations. Each visible PID
counts once. Conflicting links, unrecognized sessions, orphans and
unpaired processes fall under **unassigned / shared**. Short-lived work
can be missed. RSS includes shared pages and can overstate physical memory.

The two scans each allow up to 4,096 processes and a 350 ms scan budget.
Workspace mapping uses up to 512 panes and 64 configured workspaces.
Warnings indicate gaps. Unavailable metrics show `n/a` or JSON `null`.
Only an explicit request samples resources. No agent telemetry, process
arguments, environment or terminal text are used for attribution.

#### Interactive agent signals

Start `codex` or `claude` normally in an interactive Orcan tmux shell.
Open **Ctrl+Space**, then **A**, then **Ctrl+A**. From the host, run
`orcan attention --agents --json`. Live pane rows keep their window
visit information in `state` and `visit_rank`. The additional fields are
`agent`, `agent_state` and `signal_at` (UTC). The popup is a snapshot.
Refresh to see later events. The agents CLI, agent counters opened from
the status bar and refreshes in Agents or Panes skip task, brief and
review scans. Switching back to Attention loads those records on demand.

| Last signal | What it tells you |
| --- | --- |
| `working` | The client reported a prompt submission or tool activity. |
| `permission_requested` | A permission decision was requested. Check the pane. A hook or user may already have answered. |
| `turn_ended` | The client emitted Stop. Check the answer for the task outcome. Another hook may continue the turn. |
| `interrupted` | The client reported an interruption. |
| `turn_error` | Claude Code reported a turn failure. |
| `unknown` | The wrapper registered a launch but has no current turn signal. |
| `stale` | The last observation is at least 15 minutes old. It drops out of Attention and stays in Agents while the launch is verifiable. |

These are last observations. Quiet panes do not generate approval alerts.
An unrelated tool completion may follow a permission request. Codex exposes
no general turn failure hook in the tested version. If the client omits
a final event, a working signal can become stale. A process that exits or
loses its verified foreground identity drops out of Agents. You can still
visit an untracked pane from Panes. Until the first hook runs, Agents
only lists launches whose executable matches the selected binary or the
Node interpreter of the Codex npm launcher. The first hook can also
confirm the packaged native Codex executable or a script's direct
interpreter. Other launcher handoffs may leave the pane untracked.
Later hooks must match the executable confirmed by the first hook.

Orcan uses [Codex system hooks](https://developers.openai.com/codex/hooks/)
and an additive [Claude Code plugin](https://code.claude.com/docs/en/plugins-reference)
with [command hooks](https://code.claude.com/docs/en/hooks). The reference
clients were Codex 0.178.0 and Claude Code 2.1.348. Existing user and brief
hooks remain in place. Custom versions, disabled hooks, direct binaries,
unsupported command lines and the optional executor wrapper may lack signals.
Start a fresh wrapped launch after changing client versions or switching
to a different conversation if observations stop.

The observer uses one volatile tmux pane option. It records process and
launch identity, timing, event state and per-launch digests of identifiers.
It discards the hook payload, including any prompt, tool input or response.
It never opens the transcript or reads pane text. Codex turn IDs help reject
late events. Claude Code does not supply a shared turn ID on these events,
so delayed events within the same conversation cannot always be separated.
No diagnostics collector, Redis, background poller or additional model call
is needed.

### Prefix bindings (after `C-Space`)

| Keys | Action |
| --- | --- |
| `A` | Open [Orcan Attention](#orcan-attention) |
| `N` | Visit the next recent agent alert |
| `r` | Reload `/etc/tmux/tmux.conf` |
| `s` / `w` | Switch orcan workspace session |
| `W` | Choose window (IDE-style) |
| `,` | Rename the window to [assign a role](settings.md#roles-for-tmux-tabs) to future Claude Code or Codex sessions |
| `u` | Pick/copy http(s) URL (joins soft-wrapped lines) |
| `P` | Copy path helper |
| `-` / `\|` | Split vertical / horizontal |
| `x` | Kill pane |

### Prefix-free (Meta / Alt — local shortcuts)

These use tmux `M-…` / `C-…` binds in `keybindings.conf` for **raw**
`orcan enter --tmux`. They must arrive as **Meta**/Ctrl CSI, not as composed
characters. **Inside the cockpit** the arrow chords differ — see
[Cockpit nav mix](#cockpit-nav-mix).

| Keys | Action (`--tmux` / conf) |
| --- | --- |
| `Alt+1` … `Alt+9` | Select window 1–9 |
| `Alt+0` | Select last window |
| `Alt+←/→/↑/↓` | Focus pane |
| `prefix z` | Zoom pane |
| `Alt+c` | New window |
| `Alt+a` / `Alt+q` | Mouse on / off |
| `Ctrl+←/→/↑/↓` | Split (direction) |
| `Ctrl+Alt+←/→` | Previous / next window |
| `Ctrl+Shift+←/→` | Swap window left / right |

### Paste into Vim in tmux

Use your terminal’s normal paste shortcut to paste system clipboard text, or
**Ctrl+Space**, then **]**, to paste from the tmux buffer. Orcan sets
`TERM=tmux-256color` in new panes so Vim can recognize a multiline paste
and preserve its indentation.

After reloading the tmux config, open a new pane for the updated `TERM`.
In an existing Vim session, a one-off workaround is `:set paste`, paste in
Insert mode, then run `:set nopaste` to restore normal editing.

### Cockpit + browser (do not break) { #cockpit-browser }

The cockpit uses legacy Meta input instead of enabling the Kitty keyboard
protocol. Textual's associated-text handling can drop Alt from printable keys
in that protocol, turning Alt+C and Alt+digits into ordinary text. This setting
is local to the cockpit process; child applications keep their own keyboard
configuration.

When `agent-launcher` embeds tmux (`plugins/cockpit/…/pty_terminal.py`):

#### Two terminals in one

Embedded tmux is **not** a native attach (`tmux attach` in Windows Terminal).
The cockpit shortcuts overlay (**F1** always; **?** when focus is outside the
embedded terminal) and tmux **prefix ?** popup repeat this at the bottom —
see `EMBED_DISCLAIMER` in `shortcuts.py`. With terminal focus, typing **?** goes
into the shell — use **F1** there. Three layers at once:

```text
Textual (UI, focus, selection, mouse)  ↔  pyte (VT100 emulation)  ↔  tmux attach (PTY)
```

Textual does **not** forward keyboard/mouse/paste automatically — each channel
needs its own translator in-repo. That is expected, not a one-off bug. With
`make dev-enter` / the cockpit, assume **every new input** (scroll, copy, tmux
status clicks, bracketed paste, …) may need dedicated logic — or use full tmux:
`orcan enter --tmux NAME` (no cockpit).

| Module | Direction | Without translation |
| --- | --- | --- |
| `pty_tmux_nav.py` | Textual → `tmux` CLI | Ctrl/Alt+arrows / Ctrl+Shift+arrows — see [Cockpit nav mix](#cockpit-nav-mix) |
| `pty_keys.py` | Textual → PTY | other `keybindings.conf` ``bind -n`` chords — see table below |
| `pty_mouse.py` | Textual → PTY | wheel/clicks never reach tmux; SGR vs legacy X10 (`@`/`A` on screen) |
| `pty_colors.py` | pyte → Rich | `brown` / bright aliases break render |
| `pty_terminal.py` | PTY ↔ pyte ↔ UI | resize (`TIOCSCTTY`), refresh, selection vs tmux, `?1000/1006` modes, `Escape`+key coalesce |

#### Cockpit nav mix (Alt-as-Ctrl limit) { #cockpit-nav-mix }

**Limitation:** under ttyd/xterm.js and some desktop terminals (Windows Terminal /
WSL), **Alt+←/→/↑/↓** often arrives at Textual as **`ctrl+arrow`** — there is no
separate Meta event. Cockpit cannot implement both “Ctrl = split” and
“Alt = focus pane” when those chords look identical.

**Cockpit behaviour** (`pty_tmux_nav.py` — calls `tmux select-pane` /
`split-window` directly, no CSI to the child PTY):

Navigation commands run asynchronously in order. Each command has a two-second
timeout; at most 32 commands can wait in the queue. A failure clears pending
navigation and queued user input, and shows a warning instead of sending that
input to the previous pane. Keys, paste and mouse events wait behind their pending
navigation command; prior backpressured PTY writes drain before navigation starts.
Paste and mouse modes are evaluated when queued events are sent. Pending input is
limited to 1 MiB across the PTY write buffer and the navigation queue, with
space reserved for paste delimiters and mouse reports, and at most 4096 queued
events. Overflow rejects the whole new event with a warning. Terminal device/status
replies have a separate 4 KiB reserve so a full user queue does not discard them.
Both use one ordered byte stream: a reply cannot split a bracketed-paste frame.
If the response reserve itself fills, cockpit shows a warning. Leaving the
terminal cancels navigation and terminates its active tmux client.

| Shortcut | Cockpit action |
| --- | --- |
| `Ctrl` or `Alt` + `←/→/↑/↓` | Focus pane |
| `Ctrl+Shift` + `←/→/↑/↓` | Split pane |
| `prefix -` / `prefix \|` | Split (unchanged; forwarded to tmux) |

**Raw attach** (`orcan enter --tmux`): `keybindings.conf` is unchanged —
`Ctrl+arrows` = split, `Alt+arrows` = focus **when Meta is delivered**.

F1 / **?** and **prefix ?** footers show this as `BROWSER_KEY_LIMIT` in
`shortcuts.py`. `Alt+1`…`Alt+9` is a separate path (often OK with
`macOptionIsMeta` on macOS).

**Local tmux binds (`bind -n`, no prefix)** — still used for chords that the
cockpit **forwards** as bytes (not the nav-mix set above). Each needs correct
CSI / Meta in one write:

| Shortcut | tmux | Target bytes |
| --- | --- | --- |
| `Ctrl+Space` | prefix | `\x00` |
| `prefix z` | zoom pane | `z` after `\x00` (C-Space) — no wrapper map |
| `Ctrl+Alt+←/→` | prev/next window | `\x1b[1;7D/C` |
| `Alt+c` / `Alt+a` / `Alt+q` | new win / mouse | `\x1bc` / `\x1ba` / `\x1bq` |
| `Alt+0..9` | select window | `\x1b0` … `\x1b9` |

Textual splits many of the above into `Escape` + a second key — the cockpit
recombines them (`pty_keys.esc_follow_up_bytes` + coalesce window in
`pty_terminal`).

**Mouse:** tmux sends `?1006l` then `?1006h` on attach — parser must take the
**last** state (not substring `in data`). Forward mouse only after tmux enables `?1000h`.

Rendered rows expose text positions to Textual for selection. The highlight
uses a readable foreground and restores the original styling when cleared.
Confirmed paste is queued to the PTY and uses bracketed paste when the active
application requests it.

**Scrollback:** pyte holds the **current** screen; tmux scrolls history (copy-mode)
and redraws the pane — the wheel must reach tmux as SGR.

#### Concrete requirements (regression)

- **`C-Space` and `Alt+…` must reach tmux** — the widget remaps Textual keys to raw pty bytes (`ctrl+space` → `\x00`; `alt+1` → one write `\x1b` + `1`). Splitting ESC and the base key into two writes breaks `escape-time` (tmux treats ESC alone). Textual also maps `ESC+digit` to macOS Option glyphs (`¡`/`™`/`£`); the cockpit reverses those back to Meta (`pty_keys.py`) so Windows Terminal / Linux Alt+1…9 works like a plain `tmux attach`.
- **Resize** needs a controlling tty on the child (`TIOCSCTTY`) so `TIOCSWINSZ` delivers **SIGWINCH** to tmux; otherwise the pane stays at attach size.
- Spawn size falls back to **80×24** when the widget is still `0×0` at mount (avoids a 1×1 dead terminal).
- Colors: pyte per-cell render (status/prompt match native attach).

Host tests (no Textual): `plugins/cockpit/tests/test_cockpit_pty_{keys,mouse,colors,tmux_nav}.py`.
Smoke: `plugins/cockpit/smoke/test-cockpit-tui.py`.

Browser ttyd (`cursor-ttyd`) sets **`macOptionIsMeta=true`** so macOS Option/Alt sends Meta (needed for `Alt+1`…), not `¡` / `™` composition. No effect on Windows/Linux.

On touch screens, a one-finger vertical drag over the embedded terminal is
translated to tmux scrollback. The bridge listens only to browser touch events;
mouse, trackpad, keyboard, native `orcan enter`, and Windows Terminal / WSL
input keep their existing paths. A short tap stays a tap because scrolling
starts only after a vertical movement threshold.

Phone and tablet typography is responsive: 16 px up to 600 px wide, 14 px up
to 1024 px, and the configured `TTYD_FONT_SIZE` (14 px by default) on desktop.
An explicit `?fontSize=N` URL parameter overrides the automatic profile, even
when it was added to a previously adaptive URL. While
xterm's input is focused, the bridge also follows `visualViewport`; when the
software keyboard reduces the visible height, ttyd refits its rows so the
current prompt remains above the keyboard.

`ttyd.renderer` selects xterm's renderer: **`webgl`** is the default for fast
scrolling and output; set **`canvas`** when a browser or GPU renders WebGL
glyphs incorrectly. A browser without WebGL falls back to canvas automatically.
Open the terminal URL with `?orcanDiagnostics=1` (also printed by `orcan doctor`)
to see the renderer preference, device-pixel ratio, zoom, resolved font, canvas
size, and any fallback reason. Keep browser zoom at 100% when assessing text
sharpness; fractional browser or OS scaling can soften canvas text.

### Cockpit chrome (app layer)

**Width tiers** (terminal columns, not browser CSS breakpoints —
`status.py` / `tier_for_width`):

| Tier | Columns | Effect |
| --- | --- | --- |
| `compact` | 90–119 | Bottom bar shortens; the workspace picker overlays the terminal |
| `minimal` | < 90 | Before attachment, keeps the picker chrome. After attachment, becomes terminal-first: only a quiet workspace pill remains, so tmux gets the identity and status rows too. F4 still opens the picker as an overlay without resizing tmux. |

The top bar keeps only the workspace context and a quiet clock. CPU load and
memory are available by hovering the clock, rather than competing with the
terminal all the time. The picker puts recently attached workspaces first;
its remaining order stays as configured.

With the picker focused, begin typing to filter by workspace name, session, or
root; use **Backspace** to broaden the list again. **`i`** still opens details
and **`?`** still opens shortcuts, so start with **`/`** when filtering for a
term beginning with either character.

Press **Ctrl+C** in the picker to copy the highlighted workspace root. In the
terminal, Ctrl+C keeps its normal copy-selection / interrupt behaviour.

With details expanded (`i`), click a project in a live workspace to open a new
tmux pane rooted there. The current agent pane and its directory are unchanged.

| Keys | Action |
| --- | --- |
| **F4** / workspace pill | Open the workspace picker without resizing the terminal |
| **F6** | Switch to the most recently used different workspace; repeated use toggles between the last two |
| **`i`** (picker) | Show or hide the highlighted workspace's root, Git/worktree/projects and live-session glance; the picker opens as a compact decision list by default |
| **Focus cue** | The amber edge and the bottom-bar surface label show whether keys go to Terminal, Workspaces, or Controls |
| **F1** (always) · **?** (outside terminal) / rail ? | Shortcuts overlay (not About). With terminal focused, **?** is typed into the shell — use **F1** |
| **Click `🌀 orcan`** | About (name, version, docs) — close with **Enter** or its visible **Close** button; `about_modal.py` |
| **Exit** (top bar) | Close Cockpit and return to the host terminal; tmux sessions remain running |

Before a terminal is attached, the center keeps one calm next step: choose a
workspace with the pill or **F4**. It reports how many workspaces are ready;
with none configured it points directly to `orcan init`.

Changing workspace keeps a short transition in the center while tmux is
restored. If it cannot open, click the concise error state (or press **F4**) to
return to the picker; stale workspace identity is cleared.

About, shortcuts, and the session brief use the same temporary sheet: a visible
**Close** control always works alongside their keyboard shortcuts. On a phone,
the sheet fills the screen instead of becoming a clipped desktop dialog.

Short Cockpit feedback appears as a dismissible, low-right toast above tmux;
it fades automatically and never changes the terminal's size. Its muted
amber, warning, or error edge distinguishes information, warnings, and errors.

When the active tmux pane runs a recognised coding CLI, the workspace pill
gets a small dot and its name (for example, `• Codex`). This is a process cue,
not a claim that the agent is currently generating work; a waiting CLI remains
a CLI process.

The **Ctrl+P** command palette uses the same quiet sheet surface; type to
filter, use arrow keys and **Enter** to apply, or click outside it to dismiss.
Press **F5** for the session brief. Use the shell command `lg` to open lazygit.

## Preview without disturbing daily Orcan

Use the [isolated maintainer preview](../development/testing.md#maintainer-previews-scriptsdev)
for terminal changes. It provides a private tmux preview for status and keys,
and browser smoke and accessibility checks for Cockpit and ttyd. The git rule
`.cursor/rules/terminal-ui.mdc` covers the source paths and project conventions.

## Background jobs

Open **Jobs** in Cockpit. See [Background executor](background-executor.md#jobs-in-the-cockpit-and-dashboard-measurements)
for available details and the browser dashboard.

## Responsiveness under load

Workspace discovery, expanded Git details, activity previews, command-palette
workspace lookup and brief loading run outside the UI event loop. Each probe
keeps at most one blocking read in flight, even when a refresh cancels its UI
waiter. Late details from a previous selection do not replace the current view.
A slow filesystem can leave metadata loading, while the interface remains usable.
This does not cancel a kernel-level blocked filesystem operation.

The embedded terminal already limits work per read callback and reuses unchanged
rendered lines. When output exhausts a read budget, Cockpit pauses PTY reads
for about 8 ms so input and paint work can run; unread output stays in the PTY.
Ordinary reads resume immediately when the available output is drained. Opening
a terminal link also runs outside the UI loop, with at most one browser helper
in flight per terminal. These budgets are cooperative: a parser chunk or OS scheduling
can exceed the target duration. CPU starvation, output floods and browser/network
latency can still delay typing. Leave CPU capacity for interactive work and limit
parallel build/test processes separately from executor job admission.

See [responsiveness checks](../development/testing.md#cockpit-responsiveness)
for deterministic regressions and a private-tmux load benchmark. Headless results
measure internal key-to-ACK and event-loop latency, not browser display latency.

The F4 workspace picker shows a bright cursor row and a “● Workspaces” heading
with arrow/Enter hints while it has keyboard focus. Use ↑/↓ to choose a row and
Enter to open it. The attached workspace keeps a separate, muted background.

### Tasks requiring attention

Open **Tasks** in the cockpit rail or **Attention and jobs** in the command palette.
The view highlights results awaiting receipt and queue deliveries needing inspection
across retained history, separately from the latest 20 recent jobs. The attention
list shows up to 20 items and the total outstanding count. The panel refreshes every 5 seconds while open; Refresh and `r` also work.
Unchanged data does not rebuild the controls, and updates preserve scrolling.
Workspace buttons keep stable session identities: adding or removing another
workspace does not replace a surviving button or move keyboard focus.
Use **Open workspace** to switch to a workspace containing the job’s project, including linked Git worktrees.
All matching workspaces are offered; jobs without a match remain visible.
Viewing or switching does not acknowledge results, retry tasks, or recover delivery.
This view uses executor state; it does not infer whether an agent needs input.

The Tasks button checks a lightweight summary every 15 seconds, even with the
panel closed. `Tasks · N` counts jobs requiring attention; it is not the number
of running jobs. A yellow `!` warns that a checked executor filesystem is below
its configured free-space reserve. `?` means the summary or disk state could not
be read. No popup interrupts terminal input. Background checks read a count and
filesystem free space, without scanning directories or loading job analytics.
Slow refreshes never overlap. Refreshes stop when the owning view is removed.
Older executor images without `pulse` show an unavailable summary until updated.
