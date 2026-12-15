---
description: Open your first project in Orcan and start a conversation with a coding agent.
tags:
  - guide
---

# First session

This guide takes you from an installed Orcan to a conversation with an agent in
one project. You do not need to learn Docker commands or edit configuration files.

## Before you start

Complete [Installation](installation.md) first. You need Docker running, Orcan
installed, a project folder on your computer, and an account for the agent you
choose. Orcan does not include an AI subscription or sign you in automatically.

A **project** is the folder containing your code. A **workspace** is a named group
of projects; start with just one. Orcan runs the tools in a **container**, a separate
running environment. Your connected project files remain on your computer.
Changes made by an agent affect those files too.

## Where to type commands

Open your computer's terminal. On Windows, use the terminal of your WSL2 Linux
distribution, rather than PowerShell. This is the **host terminal**.

Copy one code block at a time, press Enter, and wait for the command to finish.
Do not continue if it reports an error: use [Troubleshooting](../guides/troubleshooting.md).
Commands in steps 1–4 run in this host terminal.

## 1. Choose your project

```bash
orcan init --cli
```

The `--cli` option asks questions one at a time. Without it, `orcan init` opens
a keyboard-controlled folder picker. This guide uses the questions.

1. Give your workspace a short name, such as `my-workspace`.
2. Enter the full path to your project folder. Use your own path in place of
   `/home/alex/projects/my-app`. Your file manager can help you find it.
3. Give the project a short name, such as `my-app`. This is the folder name
   you will see inside Orcan.
4. If asked, choose **Worktree** to work on a separate Git branch in another
   folder, or **Mount as-is** to work in the folder you selected.
5. Choose **No** when asked to add another project or workspace. Confirm to
   save your choices.

Use letters, numbers, hyphens or underscores for names. Start each name with
a letter or number.

If you want to start without a project, use `orcan init --scratch` in place of
the workspace setup above. Continue with the same steps below. The first
`orcan enter` will open a scratch shell in tmux, and its files will stay under
`.orcan-scratch` in the managed projects folder. You can connect projects later
with `orcan init PATH` followed by `orcan sync`.

## 2. Apply your choices

```bash
orcan sync
```

**Expected result:** Orcan prepares the files needed to connect your project.
Repeat this step whenever you change your workspace configuration.

## 3. Prepare your agent

Choose **one** example below for the agent account you already use:

=== "Codex"

    ```bash
    orcan build --agent codex
    ```

=== "Claude Code"

    ```bash
    orcan build --agent claude
    ```

=== "Cursor CLI"

    ```bash
    orcan build --agent cursor
    ```

This prepares an **image**, the reusable package of tools used to start Orcan.
The first preparation can take several minutes or longer, depending on your
connection and computer. Wait until the command finishes successfully.
You do not need to repeat it each day.

Other clients and tool choices are covered in [Image profiles](../guides/image-profiles.md).

## 4. Start and open Orcan

```bash
orcan up
```

When it finishes, open the working environment:

```bash
orcan enter
```

**Expected result:** a workspace shell opens in tmux. Select a workspace
by number if prompted. Run `orcan enter --launcher` from the host to open
Cockpit, where **F4** opens the workspace picker and **F1** opens keyboard help.

## 5. Open the project and talk to your agent

You are now **inside Orcan**. The tmux pane accepts shell commands.
A returning terminal can already be inside a project folder. Check your current
location and list its contents:

```bash
pwd
ls
```

If you see your project's folder label, open it using that name, for example:

```bash
cd my-app
```

If you already see your project files, stay in that folder.

Then type the command for the agent you prepared: `codex`, `claude`, or `agent`
(Cursor CLI). Follow that agent's sign-in instructions. The agent may ask you to
open a browser or approve access to the project. Login and billing belong to the
agent provider; Orcan does not manage them.

Start with a small request, such as:

> Explain what this project does and how to run it. Do not change files yet.

**Expected result:** your agent responds about the selected project.

## Finish and come back later

Press **Ctrl+Space**, then **d**, to return to your computer's terminal. If you
opened Cockpit, choose **Exit**. Your assistant can keep running in Orcan.

See [Daily use](../guides/daily-use.md) to return, switch projects or stop Orcan.

## Common problems

| What you see | Next step |
| --- | --- |
| `orcan: command not found` | Open a new terminal; see [command not found](../guides/troubleshooting.md#orcan-command-not-found) |
| Docker is unavailable | Start Docker; see [Docker problems](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied) |
| No project in the picker | See [missing projects](../guides/troubleshooting.md#launcher-is-empty-wrong-projects) |
| Agent command not found | See [missing agent](../guides/troubleshooting.md#agent-or-claude-missing) |
| Agent asks for login | Follow its sign-in instructions; see [login help](../guides/troubleshooting.md#the-agent-asks-me-to-sign-in) |
