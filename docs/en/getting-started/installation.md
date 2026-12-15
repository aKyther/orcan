---
description: Prepare your computer, install Orcan and check that it is ready.
tags:
  - guide
---

# Installation

Install Orcan on the computer where you want it to run.

## 1. Prepare your computer

Open the **terminal**, the application where you type commands. Set up Docker
with Compose v2 for your operating system.

=== "Linux"

    Install and start [Docker Engine](https://docs.docker.com/engine/install/).

=== "Windows (WSL2)"

    Set up [WSL2](https://learn.microsoft.com/en-us/windows/wsl/install) to run
    Linux on Windows, then open your Linux distribution's terminal. If you use
    [Docker Desktop](https://docs.docker.com/desktop/), turn on WSL integration
    for that distribution. Use this Linux terminal for all Orcan commands.

=== "macOS"

    Open Terminal. Install and start [Docker Desktop](https://docs.docker.com/desktop/).

You also need Git, Python 3, Bash and curl in the same terminal.

Check the tools, one command at a time:

```bash
docker version
docker compose version
git --version
python3 --version
bash --version
curl --version
```

Each command should report a version. If `docker version` cannot reach Docker, see
[Docker problems](../guides/troubleshooting.md#docker-is-not-running-or-access-is-denied).

## 2. Install Orcan

```bash
curl -fsSL https://raw.githubusercontent.com/aKyther/orcan/main/install.sh | bash
```

The installer downloads Orcan from GitHub and makes the `orcan` command
available in new terminals.

When the installer finishes, **open a new terminal** (your Linux terminal on
Windows). This lets it find the newly installed command.

## 3. Check the installation

```bash
orcan doctor
```

Start with the **Dependencies** section of the report. Fix any missing tools
there before continuing. On a fresh installation, the report also shows that
you still need to choose a project and prepare Orcan for your first session.

If `orcan` is not found, see
[command not found](../guides/troubleshooting.md#orcan-command-not-found).

## Next: open your project

Continue with **[Your first session](quickstart.md)** to connect a project and
start your assistant.

For removal instructions, see [Uninstall](../guides/workflows.md#uninstall).
