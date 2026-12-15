---
description: Prepare your computer, install Orcan and check that it is ready.
tags:
  - guide
---

# Installation

Install Orcan on the computer where you want it to run.

## 1. Prepare your computer

A **terminal** is the app where you type commands. Choose your operating
system below. Copy each command into the indicated terminal and press Enter.

=== "Linux"

    Open **Terminal** from your apps menu. Follow the [Docker Engine guide](https://docs.docker.com/engine/install/)
    for your Linux distribution, including the Docker Compose plugin. If Docker
    is running but your account gets an access error, see [Docker access](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied).

=== "Windows (WSL2)"

    Follow [Install WSL](https://learn.microsoft.com/windows/wsl/install) to
    set up Ubuntu on Windows. Open **Ubuntu** from the Start menu and finish
    creating your Linux user if asked. Install and start [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
    on Windows. In Docker Desktop, open **Settings → Resources → WSL Integration**,
    enable integration for Ubuntu and apply the change. Use the **Ubuntu**
    terminal for the Orcan commands below. See [Docker's WSL setup guide](https://docs.docker.com/desktop/features/wsl/).

=== "macOS"

    Press **Command+Space**, type **Terminal**, and press Enter. Install and
    open [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/).
    Check `bash --version` in Terminal. If it shows Bash 3.2, install
    [Homebrew](https://brew.sh/) and complete its **Next steps**. Then paste
    this command into Terminal.

    ```bash
    brew install bash
    ```

    Open a new Terminal window and check `bash --version` again. Continue once it lists the newer Bash, such as version 5.x.
    See the [Homebrew Bash package](https://formulae.brew.sh/formula/bash).

In that terminal, paste this block and press Enter to check Docker and Compose.
The second check runs only if the first succeeds.

```bash
docker version && docker compose version
```

- `docker version` should show both **Client** and **Server**. If it shows
  only **Client** or an error, see [Docker problems](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied).
- `docker compose version` should print a version. Current Docker releases
  can report [Compose v2 or v5](https://docs.docker.com/compose/intro/history/).
  If the command fails on Linux, [install the Compose plugin](https://docs.docker.com/compose/install/linux/).
  On macOS or Windows, open Docker Desktop and install any available update.
  Then repeat `docker compose version`. This check also applies if Orcan says
  `docker compose (v2) is required`.
When both checks pass, paste this block to check the other tools.

```bash
git --version && python3 --version && bash --version && curl --version
```

You should see four versions. If the block stops at `command not found`,
install the named tool for your operating system and paste the block again.

## 2. Install Orcan

```bash
curl -fsSL https://raw.githubusercontent.com/aKyther/orcan/main/install.sh | bash
```

The installer downloads Orcan from GitHub and makes the `orcan` command
available in new terminals.

Look for `Installation complete.` Then open a **new terminal window**
(the **Ubuntu** terminal on Windows) so it can find the newly installed command.

## 3. Check the installation

```bash
orcan doctor
```

Read **Readiness** and **Next step** at the end of the report. If the
verdict is **Blocked**, fix the prerequisite it names. **Ready for setup**
means you can continue to your first session. A missing configuration, image,
or running container is expected along the way.

Doctor exits with status 1 when checks fail, including checks for missing
first-session files or optional features. Use the verdict to decide what to
do next.

If `orcan` is not found, see
[command not found](../guides/troubleshooting.md#orcan-command-not-found).

## Next: open your project

Continue with **[Your first session](quickstart.md)** to connect a project and
start your assistant.

For removal instructions, see [Uninstall](../guides/workflows.md#uninstall).
