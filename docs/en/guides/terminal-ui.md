---
description: Terminal look — restrained Warm Graphite / Amber chrome around the terminal toolchain. Where to edit and how to extend.
tags:
  - guide
  - develop
---

# Terminal UI

Orcan’s cockpit uses a quiet **Warm Graphite / Amber** palette. A
single amber accent marks interaction; colour is otherwise reserved for
state. Tmux chrome follows the same hierarchy while programs inside panes
retain their terminal-native palette. This page is the map for humans and
agents changing that stack.

## Stack

```text
ttyd (xterm.js theme) → tmux 3.6a → zsh
  ├── Starship prompt
  ├── zsh-autosuggestions + syntax-highlighting + fzf
  ├── aliases (/etc/orcan/shell/aliases.sh)
  └── lazygit / delta (git UI)
```

Constraints (do not break these):

- **ttyd-safe** — Menlo / Monaco / Courier; **no Nerd Font** requirement
- Plain Unicode icons in tmux status (not Powerline glyphs)
- Image defaults under `docker/rootfs/`; personal overlays in `$ORCAN_DATA/dotfiles`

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

### Prefix bindings (after `C-Space`)

| Keys | Action |
| --- | --- |
| `r` | Reload `/etc/tmux/tmux.conf` |
| `s` / `w` | Switch orcan workspace session |
| `W` | Choose window (IDE-style) |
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

**Copy:** drag normally to select individual lines in the cockpit; Shift is not
required. Rendered rows expose text positions to Textual, so a drag selects text
rather than the whole terminal container. Selection uses contrasting text when the
theme leaves its foreground transparent, and overrides reverse-video or hidden
text inside the highlight. Clearing it restores the original terminal styling.
Selection is Textual (not xterm). `Ctrl+C` with selection → clipboard;
without selection → SIGINT. Paste is queued to the non-blocking PTY, so a
confirmed large paste is delivered in full rather than being cut at the PTY
buffer boundary.

Pastes up to **1 MiB minus 12 bytes** reach the active application unchanged,
with bracketed-paste delimiters when it requests them. This lets an agent show
its own collapsed multiline-paste preview, just as with a direct tmux attach.
Larger pastes are staged instead of being injected into the active agent. Orcan writes a private `0600` file under `/tmp/orcan-paste-*.md`
and types a short instruction with its path. The agent can read the complete
request without losing its terminal context. Staged files expire after 24 hours.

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
| **Click current workspace** | Open/close the workspace browser without losing the active workspace identity |
| **F5** | Peek the current workspace session brief |
| **Ctrl+P** | Command palette (outside the terminal focus) |
| **i** | Expand/collapse workspace details (list focused) |
| **prefix ?** | Standalone tmux shortcuts popup (works without cockpit) |
| **`lg`** (in shell) | lazygit — not a cockpit F-key |

Daily enter flow: [Workflows — local terminal](workflows.md#local-terminal).

Verify after UX edits: `make dev-restart`, then `make dev-smoke` (and `make dev-visual` when chrome/layout screenshots matter); try `Alt+1` / resize the browser; or `./scripts/dev/terminal-ui-preview` for chrome-only.

## Preview without disturbing daily Orcan

From a git checkout (not the public CLI):

| Need | Command | Notes |
| --- | --- | --- |
| tmux status / keys / layout only | `./scripts/dev/terminal-ui-preview` | Isolated tmux socket; **C-Space r** reloads checkout files |
| Full browser UX (ttyd + cockpit + image) | `make dev-start` | Own image `orcan:dev-ux`, port/home under `.orcan-dev-ux/` |
| After UX edits | `make dev-restart` | Refresh cockpit from checkout; recreate; wait until healthy |
| Automated checks | `make dev-smoke` / `dev-a11y` / `dev-visual` | Textual+PTY; Playwright a11y + screenshots (preview must be up) |
| Pre-merge list | `make dev-checklist` | Prints automated targets + manual browser flow |
| Verify isolation | `make dev-doctor` | Docker identity, health, HTTP |

Details, flags, and isolation rules: [Testing — maintainer previews](../development/testing.md).

## Extending the look (checklist for agents)

1. Pick the layer table row; edit the **repo** path.
2. Keep the palette hex values aligned (or update this doc + all layers together).
3. Do **not** add TPM / Catppuccin-tmux / Oh My Zsh / Powerlevel10k unless product decision says so.
4. Iterate with `./scripts/dev/terminal-ui-preview` (tmux) or `make dev-restart` (full UX); verify with `make dev-smoke` / `make dev-visual` as needed.
5. Update English docs and `CHANGELOG.md` `[Unreleased]`.
6. `make validate` and `make docs-check`.
7. For Dockerfile / rootfs that ships in the image: `orcan build && orcan down && orcan up`.

Cursor rule (auto when touching these paths): `.cursor/rules/terminal-ui.mdc`.

## Related

- [User dotfiles](dotfiles.md) — personal overrides without rebuilding
- [Testing](../development/testing.md) — `make dev-*` / `scripts/dev/`
- [Docker reference](../reference/docker.md) — image contents including tmux 3.6a
- [Environment variables](../reference/environment.md) — `TTYD_THEME`, fonts
- [AI project context](../ai/project-context.md) — agent ritual

## Background jobs

The utility rail's **Jobs** button and command palette's **Background jobs** open
an on-demand executor overview. It shows queue readiness, the global job cap and
recent instance jobs with repository, SHA, profile, lane and step. Press `r` to
refresh and Escape to return to tmux. No task is acknowledged by displaying it.
Use `orcan-executor result JOB` for results and `cancel JOB` for obsolete queued
work. The browser dashboard adds historical charts and measured byte comparisons;
see [Background executor](background-executor.md).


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
