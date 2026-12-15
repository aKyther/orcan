---
description: Return to your project, switch workspaces, leave a session, and stop Orcan.
tags:
  - guide
---

# Daily use

After your [first session](../getting-started/quickstart.md), you can return to
the same **workspace**, a named group of project folders.

## Return to your work

Open your computer's terminal (your WSL2 Linux terminal on Windows). Run:

```bash
orcan up
orcan enter
```

If you changed settings, run `orcan sync` before starting. Orcan reopens the
last workspace when available, or asks you to choose one. If your assistant is
still running, continue in its terminal. Otherwise, [open your project and
start the assistant](../getting-started/quickstart.md#5-open-the-project-and-talk-to-your-agent).
Your assistant handles how to resume an earlier conversation.

## Switch workspaces or open another project

| Goal | What to do |
| --- | --- |
| Open a different workspace | Press **Ctrl+Space**, then **s**. A workspace marked **(new)** starts a new session. |
| Pick a workspace from your computer's terminal | Run `orcan enter --choose`. |
| Pick a workspace in Cockpit, Orcan's terminal menu | Open it with `orcan enter --launcher`, then press **F4**. |
| Open another folder in the same workspace | Run `cd ..` from your current project folder, `ls` to see the folder names, and `cd folder-name` to open one. |

To connect a new folder, [leave the session](#leave-without-stopping-work) and
follow [Change settings without editing files](../getting-started/configuration.md#change-settings-without-editing-files).

## Adjust tmux

Use `orcan settings` to change the number and names of initial windows and the
scrollback limit. Run `orcan sync` after saving. Initial windows are set when a
workspace session is created. New sessions start with one window by default.

For personal key bindings or status bar settings, edit `tmux.conf.local` in
your [Orcan dotfiles](dotfiles.md). Reload it in tmux with
`tmux source-file ~/.tmux.conf`.

## Leave without stopping work

Detach with **Ctrl+Space**, then **d**. In Cockpit, use **Exit** in the top bar.
Your sessions keep running. Use `orcan enter` to return.

Closing a browser tab disconnects that view; it does not stop the container.
Turning off the computer or stopping Docker interrupts running work.

## Stop Orcan

Finish or save active work first. In the host terminal:

```bash
orcan down
```

This removes the running container and ends its processes. Your project files,
configuration and saved agent data remain. Run `orcan up` and `orcan enter` next
time; launch your agent again if needed.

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
