---
description: Return to your project, switch workspaces, leave a session, and stop Orcan.
tags:
  - guide
---

# Daily use

After your [first session](../getting-started/quickstart.md), you can return to
the same **workspace**, a named group of project folders.

## Return to your work

Open your computer's terminal and run `orcan enter`. If Orcan is stopped,
start it before entering. Use `orcan up` to use saved configuration or
`orcan up --resume` to reuse the previous startup choices, such as a browser
terminal or SSH access. Supply any required authentication again. See
[Startup flags](../reference/cli.md#orcan-up-flags) for details.
If you changed settings while Orcan was stopped, run `orcan sync` before starting.

Orcan reopens the last workspace when available or asks you to choose one.
If your assistant is still running, continue in its terminal. Otherwise, [open your project and
start the assistant](../getting-started/quickstart.md#5-open-the-project-and-talk-to-your-agent).
Your assistant handles how to resume an earlier conversation.

## Switch workspaces or open another project

| Goal | What to do |
| --- | --- |
| Check which agent requested permission or ended a turn | Press **Ctrl+Space**, then **A**, then **Ctrl+A** for [interactive signals](terminal-ui.md#interactive-agent-signals). |
| Find outstanding tasks or return to recent work | Press **Ctrl+Space**, then **A** to open [Orcan Attention](terminal-ui.md#orcan-attention). |
| Open a different workspace | Press **Ctrl+Space**, then **s**. A workspace marked **(new)** starts a new session. |
| Pick a workspace from your computer's terminal | Run `orcan enter --choose`. |
| Pick a workspace in Cockpit, Orcan's terminal menu | Open it with `orcan enter --launcher`, then press **F4**. |
| Open another folder in the same workspace | Run `cd ..` from your current project folder, `ls` to see the folder names, and `cd folder-name` to open one. |

To connect a new folder, [leave the session](#leave-without-stopping-work) and
follow [Change settings without editing files](../getting-started/configuration.md#change-settings-without-editing-files).

## Change terminal windows and history { #adjust-tmux }

Open **Terminal layout** in `orcan settings` to change the windows in a new
session and how far you can scroll back. Choose **Use assistant, coder,
reviewer** for those three tabs in that order. Choose **Custom ordered names**
to enter one to nine names as a JSON array, for example
`["coder", "QA, checks", "reviewer"]`. The names must be distinct and printable.
Recognized names select the existing role instructions when you launch a
supported agent. Other names work as ordinary shell tabs.

Orcan saves the list as `tmux.initial_window_names`. The list supplies the
count and order. **Use count and prefix** removes the list and restores
`tmux.initial_windows` and `tmux.window_prefix`. The sequential
`orcan settings --cli` wizard offers the same choices.

Save, then run `orcan sync`. The layout applies when Orcan creates a workspace
session with an image that supports named tabs. Attaching to a session that
already exists preserves its windows and pane directories.
For personal shortcuts or status bar settings, see [User dotfiles](dotfiles.md).

## Leave without stopping work

Press **Ctrl+Space**, then **d**. In Cockpit, use **Exit** in the top bar.
Your sessions keep running. Use `orcan enter` to return.

Closing a browser tab disconnects that view; it does not stop the container.
Turning off the computer or stopping Docker interrupts running work.

## Stop Orcan

Finish or save active work first. In the host terminal:

```bash
orcan down
```

This removes the running container and ends its processes. Your project files,
settings and saved assistant data remain. Follow [Return to your work](#return-to-your-work)
when you want to open Orcan again.

## Find your files

Orcan connects the project folder you selected during setup. Changes inside that
folder are visible on your computer too. Keep project work there; do not rely on
arbitrary files elsewhere inside the container surviving its removal.

Run `orcan context show` in your computer's terminal to see connected folders.
For settings, logins and managed project locations, see [Configuration and
data directories](../getting-started/configuration.md#configuration-and-data-directories).

## Cache space

Orcan periodically clears old tool downloads. See [Automatic cache
maintenance](orcan-flow.md#automatic-cache-maintenance) for timing and settings.

## Get help

| Need | Where to go |
| --- | --- |
| Keyboard shortcuts | Press **F1** in Cockpit |
| Command overview | Run `orcan help` in the host terminal |
| Help for a command | For example, `orcan enter --help` |
| Something is broken | [Troubleshooting](troubleshooting.md) |
| Browser, SSH, Git or advanced workflows | [Advanced workflows](workflows.md) |
| Change installed agents or tools | [Image profiles](image-profiles.md) |
