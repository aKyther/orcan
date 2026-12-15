# Troubleshooting

Start with the symptom below. Unless a section says otherwise, run commands in
your computer's terminal, outside Orcan. To return there,
[leave the current session](daily-use.md#leave-without-stopping-work).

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
If it says the image is missing, complete step 3. If `orcan build` fails,
check that both `docker version` and `docker compose version` pass the
[installation checks](../getting-started/installation.md#1-prepare-your-computer).
If they pass, keep the build error for [a help request](#ask-for-help).
`orcan up` starts prepared files and an existing image; it does not configure or build them automatically.

If the container started but has a problem, run `orcan logs` to see its messages.
Press **Ctrl+C** to stop following the logs. If it failed to start, keep the error
that `orcan up` printed.

## The agent asks me to sign in

Start the installed agent inside your project folder and follow its sign-in
prompts. Your Orcan installation and agent account are separate. Account access,
subscription and usage limits belong to that provider.

If the agent needs a browser, use the link or code it provides. Never post
sign-in codes, tokens or passwords in a bug report.

### Sign in to Codex

1. Run `codex` in the terminal you opened with `orcan enter`. If a sign-in
   menu appears, select **Sign in with ChatGPT**.
2. Complete sign-in in your computer's web browser. If Codex shows a link
   in the terminal, open it in that browser.
3. Return to the Orcan terminal. When Codex is ready for a message, enter
   your first question.

If the browser cannot open or Codex keeps waiting after you sign in, you can
use a one-time code. First enable device code sign-in in your ChatGPT account's
**Security** settings. For a managed account, ask a workspace administrator
whether device code sign-in is allowed. See [Codex sign-in help](https://learn.chatgpt.com/docs/auth#login-on-headless-devices)
if that option is unavailable.

Open a new terminal on your computer, or **Ubuntu** on Windows. Run this to
open a separate command prompt inside Orcan.

```bash
orcan enter --shell
```

In that prompt, run the following command. Open the link it shows in your
computer's browser, sign in, and enter the one-time code.

```bash
codex login --device-auth
```

After login completes, switch back to the original Orcan terminal so you stay
in the project or practice folder you opened. If Codex is still waiting for the
browser, press **Ctrl+C** to cancel that attempt. If you return to its sign-in
menu, press **Ctrl+C** again to exit Codex. When the original command prompt
returns, type `codex` and press Enter. Use the second terminal only for the
sign-in step.

## Launcher is empty / wrong projects

Run `orcan context show` in your computer's terminal. Check that your workspace lists
the folder you intended to connect. To add or correct it, follow
[Configuration](../getting-started/configuration.md#change-settings-without-editing-files),
then run `orcan sync`.

If Orcan reports that the folder is not visible in the container, finish active
work, run `orcan down`, then `orcan up` and `orcan enter`.
In Cockpit, press **F4** to choose the configured workspace.

For existing installations with a misplaced checkout inside workspace metadata,
see [Project folder locations](workflows.md#scenario-optional-git-worktree).

## Agent or Claude missing

Run `orcan status` in your computer's terminal to check the agent manifest
for the current local image tag. To check a running container, use `orcan enter`
and run the following command there. Replace `codex` with `claude` or `agent`
when checking those clients. This looks for the executable without loading
Orcan's shell aliases.

```bash
bash --noprofile --norc -c 'command -v codex'
```

If the image is missing your client, prepare it using
[First session, step 3](../getting-started/quickstart.md#3-prepare-your-agent).
A running container keeps the image it started with. To use the new image,
finish active work, run `orcan down`, and follow
[Return to your work](daily-use.md#return-to-your-work) to start and enter Orcan.

## Ask for help

If you still need help, open an
[Orcan issue](https://github.com/aKyther/orcan/issues). Include your operating
system, the command you ran, what you expected, the relevant error and your
Orcan version from `orcan status`. Mention whether you are on WSL2 or a remote host.
Review diagnostic output before sharing it; omit credentials and private paths.

## Browser terminal will not open

Follow [Browser access](workflows.md#browser-access) to enable the browser
terminal and find its address. If you only need a local terminal, use `orcan enter`.

If Orcan reports that the port is already in use, open **Optional services**
in `orcan settings` and choose a different browser terminal port. Save and
follow the steps shown there before starting the browser terminal again.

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
