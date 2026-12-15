---
description: Open your first project in Orcan and start a conversation with a coding agent.
tags:
  - guide
---

# First session

Complete [Installation](installation.md), keep Docker running and choose a
project folder and an AI assistant account. A **workspace** is a named group
of project folders. Start with one folder. Edits your assistant makes in the
connected folder also affect the files on your computer.

## Where to type commands

Run steps 1–4 in your computer's terminal. On Windows, use the Linux terminal
you set up during installation. Copy one code block at a time, press Enter, and
wait for it to finish. If a command fails, see [Troubleshooting](../guides/troubleshooting.md).

Run `orcan setup` to see where this instance stores its configuration and
workspace data, and which step comes next. You can run it again after startup
to check the running instance. Use `orcan settings` to change saved settings.
For a named instance or a custom configuration directory, keep the same
[instance and path selectors](../reference/cli.md#select-an-instance) on each
command you run. To start fresh in a custom directory on the default instance,
use `ORCAN_HOME` to select that directory.

## 1. Choose your project

Use the workspace editor to manage workspace names, project folders and
worktrees.

```bash
orcan init --cli
```

If you already use `CONFIG` to select a specific JSON file, open
`orcan settings` with that selector and choose **Workspaces and projects**
instead. Use the [workspace editor](../guides/settings.md#workspace-editor),
then keep `CONFIG` for sync, build and startup.

Press **Enter** to accept a suggested answer. For a numbered menu, type the
number you want and press **Enter**.

1. Give your workspace a short name, such as `my-workspace`.
2. Enter the full path to your project folder, starting with `/`. Use your own path in place of
   `/home/alex/projects/my-app`. Your file manager can help you find it.
   On Windows, use the path as it appears in Linux.
3. Give the project a short name, such as `my-app`. This is the folder name
   you will see inside Orcan.
4. If asked, choose **new worktree** to work on a separate branch in another
   folder, or **mount as-is** to work in the folder you selected.
5. Choose **No** when asked to add another project or workspace. Confirm to
   save your choices.

Use letters, numbers, hyphens or underscores for names. Start each name with
a letter or number.

If you want to try Orcan without connecting a folder, see
[Start without a project](#start-without-a-project).

## 2. Apply your choices

```bash
orcan sync
```

**Expected result:** Orcan prepares the files needed to connect your project.
Repeat this step whenever you change your workspace configuration. If `orcan up`
later reports that `orcan.config.json` changed since the last sync, run
`orcan sync` again and retry `orcan up`. The first sync can add the default
[ownership exclusion](../reference/configuration.md#persistent-ownership-exclusions)
after preparing the runtime files.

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

Orcan opens a terminal for your workspace. Select a workspace by number if
asked.

## 5. Open the project and talk to your agent

You are now **inside Orcan**. List the files and folders you can see.

```bash
ls
```

If you see your project's folder label, open it using that name, for example:

```bash
cd my-app
```

If you already see your project files, stay in that folder.

Type the command for the assistant you prepared and follow its sign-in prompts.

| Assistant | Command |
| --- | --- |
| Codex | `codex` |
| Claude Code | `claude` |
| Cursor CLI | `agent` |

Your assistant provider handles sign-in and billing.

Start with a small request, such as:

> Explain what this project does and how to run it. Do not change files yet.

**Expected result:** your agent responds about the selected project.

## Finish and come back later

See [Daily use](../guides/daily-use.md#leave-without-stopping-work) to leave the
terminal, return later or stop Orcan.

## Start without a project

Use `orcan init --scratch` instead of step 1, then continue with steps 2–4.
Start your assistant directly in the terminal Orcan opens. Files you create
there are saved in `.orcan-scratch` under the
[managed projects folder](configuration.md#configuration-and-data-directories).
You can [connect a project](configuration.md#change-settings-without-editing-files)
later.

## Common problems

| What you see | Next step |
| --- | --- |
| `orcan: command not found` | Open a new terminal; see [command not found](../guides/troubleshooting.md#orcan-command-not-found) |
| Docker is unavailable | Start Docker; see [Docker problems](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied) |
| No project in the picker | See [missing projects](../guides/troubleshooting.md#launcher-is-empty-wrong-projects) |
| Agent command not found | See [missing agent](../guides/troubleshooting.md#agent-or-claude-missing) |
| Agent asks for login | Follow its sign-in instructions; see [login help](../guides/troubleshooting.md#the-agent-asks-me-to-sign-in) |
