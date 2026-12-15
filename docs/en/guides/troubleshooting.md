# Troubleshooting

Start with the symptom below. Unless a section says otherwise, run commands in
your computer's terminal, outside Orcan (the **host terminal**). Use Cockpit's
**Exit** button to return there. On Windows, use your WSL2 Linux terminal.

## Start with a simple check

```bash
orcan doctor
orcan status
```

These reports help identify missing tools, configuration, images and runtime
state. You can run them from any folder; no Orcan source checkout is needed.
For an unfinished setup, return to the failed step in
[Your first session](../getting-started/quickstart.md).

## `orcan: command not found` { #orcan-command-not-found }

After installation, open a new terminal and try `orcan doctor` again. If the
command is still missing, try in that terminal:

```bash
export PATH="$HOME/.local/bin:$PATH"
orcan doctor
```

If that works, your shell was not finding the install folder. If it still fails,
review the installer result and follow [Installation](../getting-started/installation.md).

## Docker is not running or access is denied

Start Docker, then run `docker version` in the same terminal as Orcan.
On Windows, check that Docker is available to the selected WSL2 distribution.

An access-denied error means your user cannot use Docker. Follow your Docker
installation's user-access instructions (rootless Docker or Docker group access
on Linux). Ask the person who manages the computer if you cannot change this.

## Orcan will not start

If the error says configuration or generated files are missing, follow
[First session, steps 1–2](../getting-started/quickstart.md#1-choose-your-project).
If it says the image is missing, complete step 3. `orcan up` starts prepared
files and an existing image; it does not configure or build them automatically.

If Docker is ready and setup is complete, inspect `orcan logs` for the startup
error. Share only the relevant error when requesting help.

## The agent asks me to sign in

Start the installed agent inside your project folder and follow its sign-in
prompts. Your Orcan installation and agent account are separate. Account access,
subscription and usage limits belong to that provider.

If the agent needs a browser, use the link or code it provides. Never post
sign-in codes, tokens or passwords in a bug report.

## Launcher is empty / wrong projects

Run `orcan context show` in the host terminal. Check that your workspace lists
the folder you intended to connect. To add or correct it, follow
[Configuration](../getting-started/configuration.md#change-settings-without-editing-files),
then run `orcan sync`.

If Orcan reports that the folder is not visible in the container, finish active
work, run `orcan down`, then `orcan up` and `orcan enter`.
In Cockpit, press **F4** to choose the configured workspace.

For existing installations with a misplaced checkout inside workspace metadata,
see [Project folder locations](workflows.md#scenario-optional-git-worktree).

## Agent or Claude missing

Run `orcan status` in the host terminal to check which agents are installed.
If yours is missing, prepare it using
[First session, step 3](../getting-started/quickstart.md#3-prepare-your-agent).

A running container still uses its previous image. Finish active work and stop
it with `orcan down`, then run `orcan up` and `orcan enter`. Launch the agent
inside your project folder. See [Daily use](daily-use.md) for stopping and returning.

## Ask for help

If you still need help, open an
[Orcan issue](https://github.com/aKyther/orcan/issues). Include your operating
system, the command you ran, what you expected, the relevant error and your
Orcan version from `orcan status`. Mention whether you are on WSL2 or a remote host.
Review diagnostic output before sharing it; omit credentials and private paths.

## Browser terminal will not open

For the terminal on your computer, use `orcan enter`. Browser access needs
the [browser terminal plugin](plugins.md#one-start-overrides).

1. Run `orcan url` on the computer running Orcan.
2. Open the address it shows. If it reports that browser access is disabled,
   start Orcan with the browser terminal enabled.
3. If Orcan reports that the port is already in use, open `orcan settings`
   and change the browser terminal port. Save, run `orcan sync`, then
   [restart Orcan](daily-use.md#stop-orcan) with browser access enabled.

## Frequent “reconnecting” on phone / mobile network

A brief connection drop can disconnect your browser while the assistant keeps
running on your computer. Reopen the browser terminal. If you land on the
workspace picker, choose your workspace again.

## Layout glitches when the on-screen keyboard opens (phone / tablet)

Try switching to landscape or using a physical keyboard. If the screen is
still blank or misaligned after closing the keyboard, tap the terminal or
reload the page.

## `orcan sync` / `require-generated` fails

| Message | Fix |
| --- | --- |
| Runtime JSON missing | `orcan sync` (after saving configuration with `orcan init` if needed) |
| Generated files stale | Config is newer than `mounts/*` — run `orcan sync` |
| Invalid `PROJECT_DIR` | Absolute path; avoid `/`, `/home`, `/etc` |

## Docker socket errors inside the container

Use `orcan up --docker-socket`. Plain `orcan up` does not mount the socket.

If `docker` needs `sudo` inside the container, the host socket GID must match the detected `DOCKER_GID`:

```bash
stat -c '%g' /var/run/docker.sock
orcan sync && orcan down && orcan up --docker-socket
```

The CLI detects the socket GID from the host at launch; no dotenv value is used.

## Path parity / nested Compose fails

See [Path parity](../concepts/path-parity.md). Confirm mounts with `orcan context show`.

## tmux keys do not work in the browser

Press **F1** in Cockpit for supported shortcuts. Browser shortcuts can intercept
terminal keys; see [Terminal UI](terminal-ui.md#cockpit-nav-mix) for alternatives.

## Embedded tmux does not resize with the browser

Reload the page. If the terminal still stays the same size, follow
[Update Orcan](workflows.md#upgrade-downgrade-orcan) and restart your session.
See [Terminal UI](terminal-ui.md#cockpit-browser) for details.

## Long URL wraps and is hard to click

Press **Ctrl+Space**, then **u**, to copy the full URL. If several links appear,
choose the one you need. Paste it into your browser's address bar.

## “Disable tmux” / plain shell only

Orcan uses tmux to keep terminals available between visits. You can open
[additional terminal windows](daily-use.md#adjust-tmux) in your session.

## Host `~/.gitconfig` became a directory

An older layout could create a root-owned directory. Fix ownership or replace with a normal file, then update Orcan and recreate the container.

Orcan does **not** mount host `~/.gitconfig`. Instead `orcan sync` copies `user.name` / `user.email` into generated host settings. Compose forwards the identity as `ORCAN_GIT_USER_NAME` / `ORCAN_GIT_USER_EMAIL`; startup writes global Git defaults without forcing commit environment variables.

For separate GitHub and GitLab identities, run these commands in each repository:

```bash
git config --local user.name "Your Name"
git config --local user.email "you@example.com"
git var GIT_AUTHOR_IDENT
git var GIT_COMMITTER_IDENT
```

Conditional includes in the container Git configuration also work. Host `~/.gitconfig` includes are not copied automatically. This change requires an updated runtime image and a recreated container; restarting an old image is not enough. Existing terminal sessions keep their old environment.

For remote Git access, see [Git push and pull](workflows.md#scenario-git-pushpull-from-inside-the-container).

## Leftover `space/` is `root:root` after upgrading to 2.0

v2.0 renamed the managed projects root `space/` → `sandbox/`. If `projects_root` in JSON still
points at `…/space` after the rename, the next `orcan up`
bind-mounts a **missing** host path and the Docker daemon creates it as
`root:root`. `orcan doctor` flags this (legacy `space/` check).

```bash
orcan down
# empty leftover (typical):
sudo rmdir "${ORCAN_DATA:-$HOME/.config/orcan}/space"
# or, if it still has your checkouts:
bash "${ORCAN_ROOT}/scripts/migrations/rename-space-to-sandbox.sh"
orcan sync && orcan down && orcan up
```

## Diagnostics checklist

```bash
orcan doctor
orcan context show
docker compose -f docker-compose.yml -f mounts/compose-projects.generated.yml config
orcan logs
```
