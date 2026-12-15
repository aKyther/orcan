---
description: Open your first project in Orcan and start a conversation with a coding agent.
tags:
  - guide
---

# First session

Complete [Installation](installation.md) and keep Docker running. Choose where
you want to start.

- [Scratch practice folder](#start-without-a-project) opens a managed folder
  for trying Codex and requires no project path.
- [Existing project](#1-choose-your-project) opens a folder you already use.
  A **workspace** is Orcan's name for one or more connected folders.

Run this from your computer's terminal any time you want to check where you
left off.

```bash
orcan setup
```

Look for **Next step**. After saving configuration with `init`, it points you
to `sync`. After `sync`, it tells you whether you need to prepare an image.
With no saved agent selection, its build command prepares Codex. For other
agent choices, see [Prepare your agent](#3-prepare-your-agent). After preparing
the image, setup points you to `up`.

## Where to type commands

Run steps 1–4 in the same kind of terminal you used to install Orcan. On
Windows, open **Ubuntu** from the Start menu. Copy one code block at a time,
press Enter, and wait for it to finish. Step 5 starts inside Orcan.

## 1. Choose your project

Run the setup questions to connect your existing project.

```bash
orcan init --cli
```

1. At **Workspace name**, type `my-workspace` and press Enter.
2. At **Project path**, paste the location of your folder and press Enter.
   Use the instructions below to find the location.
3. At **Project name**, type `my-app` and press Enter. This is the name you
   will look for when you open Orcan.
4. Choose how Orcan opens the folder. **Mount as-is** means edits change files
   in your original folder. For a Git repository, the default **new worktree**
   creates a separate checkout on its own branch. A folder without Git is
   mounted as-is.
5. Press Enter to accept **No** when asked to add another project or workspace.
   At **Save?**, press Enter to save. Look for `init done`.

| On your computer | How to find the folder location |
| --- | --- |
| macOS | In Finder, right-click the folder, hold **Option**, and choose **Copy as Pathname**. A typical path is `/Users/alex/Documents/my-app`. See [Apple's Terminal guide](https://support.apple.com/guide/terminal/apd3cf6fe02-3ec8-48f1-951f-866e52955fc8/mac). |
| Windows | Open the folder in File Explorer and copy the location shown in its address bar. In the Ubuntu terminal, use the Linux form. For example, `C:\Users\Alex\Documents\my-app` becomes `/mnt/c/Users/Alex/Documents/my-app`. See [Microsoft's WSL file guide](https://learn.microsoft.com/windows/wsl/filesystems). |
| Linux | Open the folder in your file manager and copy its full location from the address bar. A typical path is `/home/alex/Documents/my-app`. |

## 2. Apply your choices

```bash
orcan sync
```

Continue when you see `sync complete`. Step 4 shows what to run if Orcan asks
you to sync again before starting.

## 3. Prepare your agent

For a first try with a ChatGPT account that can use Codex, choose **Codex**.
If you already use Claude Code or Cursor CLI, choose that tab instead.
Run the command from one tab only.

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
connection and computer. Continue when Orcan reports `built` followed by an
image name, or `configured image is already built`. If it reports an error,
see [troubleshooting image preparation](../guides/troubleshooting.md#orcan-will-not-start)
before moving to step 4. You do not need to repeat this step each day.

Other clients and tool choices are covered in [Image profiles](../guides/image-profiles.md).

## 4. Start and open Orcan

```bash
orcan up
```

On a fresh setup, look for `container ready`. If Orcan says the configuration
changed since the last sync, paste the following block to sync and retry.
The start runs only if sync succeeds.

```bash
orcan sync && orcan up
```

Once Orcan is ready, paste this block to open it.

```bash
orcan enter
```

If you see `Workspace number:`, enter the number next to `my-workspace`.
A new session for a workspace with one project opens in that project's folder.
A workspace with several projects opens at its workspace root. When you return
to an existing session, your terminal keeps its current folder. Run step 5
inside the Orcan terminal.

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

In the Orcan terminal, paste the block for the assistant you installed.

=== "Codex"

    ```bash
    codex
    ```

=== "Claude Code"

    ```bash
    claude
    ```

=== "Cursor CLI"

    ```bash
    agent
    ```

If Codex asks you to sign in, follow [Sign in to Codex](../guides/troubleshooting.md#sign-in-to-codex).
For other assistants, follow the sign-in options they show.

When the assistant is ready for a message, paste this request into its input
area and press Enter.

```text
Explain what this project does and how to run it. Do not change files yet.
```

**Expected result:** your agent responds about the selected project.

## Finish and come back later

See [Daily use](../guides/daily-use.md#leave-without-stopping-work) to leave the
terminal, return later or stop Orcan.

## Start without a project

On a fresh installation, paste the blocks below in order. Start in your
computer's terminal (**Ubuntu** on Windows). This route requires no project
path or answers to the setup questions.

1. Prepare the practice folder configuration and its runtime files.

    ```bash
    orcan init --scratch && orcan sync
    ```

2. Prepare Codex. Wait for `built` or `configured image is already built`.

    ```bash
    orcan build --agent codex
    ```

3. Start Orcan and open the practice folder. The folder opens only if startup
   succeeds.

    ```bash
    orcan up && orcan enter --scratch
    ```

Continue at [Send your first message](#send-your-first-message).

### Open the practice folder on an existing installation

If Orcan is already configured, keep that configuration. If Codex is missing,
follow [Agent missing](../guides/troubleshooting.md#agent-or-claude-missing)
to prepare it. If you rebuild the image while Orcan is running, finish active
work and stop the old container before starting the new one. If Orcan is
stopped, choose a [start command](../guides/daily-use.md#return-to-your-work),
including `orcan up --resume` if you want to keep your last startup choices.
Once Orcan is running with Codex, open the practice folder directly from your
computer's terminal.

```bash
orcan enter --scratch
```

### Send your first message

Paste this block into the practice terminal that Orcan opened.

```bash
codex
```

Follow [Sign in to Codex](../guides/troubleshooting.md#sign-in-to-codex) if
prompted. When Codex is ready for a message, paste the text below into its
message field and press Enter.

```text
Give me one example of something you can help me with. Please leave my files untouched.
```

When you see a reply, you have finished your first session. You can
[connect a project](configuration.md#change-settings-without-editing-files) later.

## Custom setups

Run `orcan setup` to see which configuration you are using and what comes next.
Its suggested commands preserve custom configuration paths and named instances
when copied to another shell. The image agents row describes the selected local
image using its labels. If the labels are unavailable, the agent list is unknown.
Use the same [instance and path selectors](../reference/cli.md#select-an-instance)
throughout. For a fresh setup in a custom directory on the default instance,
use `ORCAN_HOME`. If you already use `CONFIG` to select an existing JSON file,
open Settings with that selector and choose **Workspaces and projects** in place
of step 1. See the [workspace editor](../guides/settings.md#workspace-editor),
and keep `CONFIG` for sync, build and startup.

## Common problems

| What you see | Next step |
| --- | --- |
| `orcan: command not found` | Open a new terminal; see [command not found](../guides/troubleshooting.md#orcan-command-not-found) |
| Docker is unavailable | Start Docker; see [Docker problems](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied) |
| No project in the picker | See [missing projects](../guides/troubleshooting.md#launcher-is-empty-wrong-projects) |
| Agent command not found | See [missing agent](../guides/troubleshooting.md#agent-or-claude-missing) |
| Agent asks for login | Follow its sign-in instructions; see [login help](../guides/troubleshooting.md#the-agent-asks-me-to-sign-in) |
