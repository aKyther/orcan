# Startup plugins

A **startup plugin** adds a capability such as a browser terminal or
background jobs. To turn one on whenever Orcan starts, run `orcan settings`,
open **Optional services**, and choose the service. Review and save your
changes, then follow the commands shown by [Settings](settings.md#review-and-apply-changes).

## Plugin list in settings

| Group | Packages | What you configure |
| --- | --- | --- |
| Access | `git`, `ssh`, `github`, `gitlab`, `docker`, `network` | Git identity defaults, SSH forwarding, hosting access, Docker socket or network |
| Services | [`desktop`](#virtual-desktop) | Shared virtual screen, resolution and loopback port |
| Services | `redis` | Background executor workers, queues, timeouts and dashboard port |
| Interface | `ttyd` | Browser terminal activation, ports, appearance and authentication mode |

The Git identity plugin starts enabled to preserve existing behavior. Other
startup plugins are disabled by default. Cockpit is listed as an installed
interface; it does not add a startup capability.

Open **Setup help and examples** for instructions on the service you chose.
You can also run `orcan plugins help --plugin NAME` in your terminal.

## One configuration file

Settings saves plugin choices under `plugins` in `orcan.config.json`. For
example, browser terminal options are under `plugins.ttyd`, and background
job options are under `plugins.redis`. Follow
[Browser access](workflows.md#browser-access) or
[Background executor](background-executor.md#enable-the-plugin) for setup.

The `network` plugin needs the name of an existing network and cannot be used
with the `docker` socket plugin. For browser authentication options, see
[Security](../reference/security.md#browser-terminal).

## One-start overrides

Existing flags still work and select their owning package:

| Flag | Package |
| --- | --- |
| `--with-redis`, `--with-executor` | `redis` |
| `--with-docker`, `--docker-socket` | `docker` |
| `--with-ssh`, `--ssh`, `--with-git` | `ssh` |
| `--github`, `--with-github` | `github` |
| `--gitlab`, `--with-gitlab` | `gitlab` |
| `--network NAME`, `--with-network NAME` | `network` |
| `--web-terminal`, `--with-ttyd` | `ttyd` |
| `--web-terminal-auth USER:PASS`, `--with-ttyd-auth USER:PASS` | `ttyd`, transient auth mode |
| `--with-git-identity` | `git` |

Generic overrides use the same catalog:

```bash
orcan up --without github
orcan up --with redis
```

These do not rewrite JSON. Package defaults apply first, then saved configuration,
then explicit flags. Unknown plugins, unknown fields and incompatible selections
fail before container lifecycle changes.

`--with git` selects Git identity. The old hyphenated `--with-git` keeps its SSH
meaning for compatibility.

`orcan up --resume` uses the validated selection and settings from the last
successful start. It reacquires hosting authentication and never restores saved
passwords; an explicit terminal auth argument must be supplied again.

## Virtual Desktop

An agent can run a graphical application inside Orcan while you watch it
in a browser. Switch to **Play** to use the keyboard and mouse in that same
window. There is one screen per instance. Changing modes leaves the game
running and preserves its state. Use noVNC for development and short GUI or
Godot checks. Play the finished game and measure frame rate and latency
on the target laptop with its GPU. Software rendering and browser transport
change both measurements.

### Enable the desktop

1. Open `orcan settings` and choose **Optional services**.
2. Highlight **Virtual Desktop (noVNC)** and press **Space**. Use **Enter**
   to change the resolution or loopback host port if needed.
3. Press **r** to review. Choose **Save and sync reviewed settings** and
   confirm. This runs the regular sync for the entire selected configuration,
   including workspace reconciliation and normal ownership rules. It does
   not build an image, start Orcan or recreate a container. A sync failure
   leaves the JSON saved. Fix the reported problem and retry `orcan sync`
   with the same instance and config before starting.
4. Finish active work before running **`orcan up`**. Startup can recreate
   the container. A prepared installation with a compatible image needs
   no extra flags. For an older image, first run `orcan build` with the
   updated source. Startup checks the image capability before replacement.
5. Open the exact address from `orcan url --desktop`, normally
   `http://127.0.0.1:6080/`. Enter **orcan** as the username. Reveal the
   password with `orcan url --desktop --password` in a private host
   terminal. Keep it out of recordings, shared terminals and agent prompts.

To disable the desktop, toggle it off and repeat the review, sync and
plain startup. The saved choice applies to future starts. The CLI wizard
`orcan settings --cli` also asks for confirmation. Use `orcan up --plan`
for a read-only preview. For one start, `--with desktop` and
`--without desktop` override the selection. `--resume` restores the last
launch settings. Each desktop service start generates new credentials.
If your browser reuses an old password, close the private browsing session
and sign in again.

Use the same selector throughout for named instances, for example
`orcan --instance lab settings`, `orcan --instance lab up` and
`orcan --instance lab url --desktop`. Give each active instance a free
host port. Settings stores `enabled`, `resolution` and `host_port` under
`plugins.desktop`. Available sizes are 1024x768, **1280x720** (default),
1600x900 and 1920x1080. The host bind is fixed at 127.0.0.1.

### Watch and play

Start the application yourself or ask the agent to start it once. New
shells, agents, tmux panes and normal container execs use the same virtual
display. Refreshing or reconnecting opens in **Watch**. **Play** gives
that browser input control. Click the game for focus. Switch back to
**Watch** before the agent resumes input. Browsers and operating systems
may capture shortcuts or limit pointer locking.

Watch is a client-side precaution. Anyone with the password can control
the desktop. Focus, input and visible windows are shared with other viewers,
agents and all workspaces in the instance. Use a separate trusted instance
for isolation. Keep other access paths secure, especially the browser
terminal. Shell access as the container user also gives desktop access.

### Godot and rendering

The image supplies Xvfb, Openbox, Mesa software OpenGL, x11vnc, websockify
and noVNC. Godot and the game must already be available in the instance.
No game starts automatically. For a compatible Godot 4 project, enter the
workspace and start the project from its directory using this command.

```bash
godot --path . --display-driver x11 --rendering-method gl_compatibility --rendering-driver opengl3
```

Use `glxinfo -B` inside the instance to check the renderer. Software
rendering uses CPU and memory. Lower the resolution for slower machines.
Vulkan-only effects and projects requiring a physical GPU may fail.
There is no audio streaming or separate game copy.

### Access and troubleshooting

The plugin uses a private X cookie, disables X TCP, keeps VNC and its
WebSocket bridge on container loopback and publishes only the authenticated
HTTP gateway on host IPv4 loopback. The gateway checks the host and requires
the matching origin on WebSocket upgrades. Clipboard synchronization and
file transfer are off. Do not expose the service through a public proxy.
HTTP Basic credentials need a protected transport beyond loopback.

For a remote host, use an SSH tunnel with the **same port** at both ends.
For example, run this on the viewing computer, then open
`http://127.0.0.1:6080/` there.

```bash
ssh -N -L 127.0.0.1:6080:127.0.0.1:6080 user@orcan-host
```

Use `orcan plugins doctor --plugin desktop` for readiness. Check the image,
available memory and port selection if startup fails. The external network
plugin conflicts with the desktop. The browser terminal must avoid container
ports 5900, 6080 and 6081. Supervisor limits retries during startup. If a
component exits later, the desktop stops together and its applications lose
their display. Finish other work before restarting the instance.

## Package rules and diagnostics

Every integration lives in `plugins/<id>/`, grouping:

- `plugin.json`: fields, defaults, aliases, flags, dependencies and conflicts;
- `runtime.sh`: preparation, verification and reporting hooks for startup integrations;
- `compose.yml`, when needed: static container additions;
- `README.md`: operating rules and authentication sources.

The browser terminal package declares its published port fields and selects its
Compose overlay through the startup plan. `orcan up --plan` shows the host and
container ports. The same container port is used for publishing and health checks.

The shared lifecycle validates selection, prepares enabled plugins, starts the
container, verifies their runtime additions, then saves a secret-free launch
record. Disabled plugins do not acquire tokens or add mounts and ports. Only
bundled packages are loaded; user JSON cannot supply executable hook paths.

```bash
orcan plugins list
orcan plugins validate
orcan plugins doctor
orcan plugins doctor --plugin redis
```

Availability, activation and readiness are separate. Diagnostics do not attempt
remote authentication, invoke models or retry failed procedures.

## Host commands

Enable **Workspace manifest export** in **Optional services** and save. Run
`orcan plugins run workspace-export WORKSPACE` to print the generated workspace
manifest as JSON. The **Indent JSON** setting controls its format. The command
uses the saved setting immediately and runs on the host. If the manifest is
missing, run `orcan sync` to generate it.

A bundled package can declare a `host_command` naming a Python file inside its
own directory. The file implements `run(settings, workspaces, arguments)` and
returns a command exit code. Orcan passes the validated settings for that
package, the instance's workspace metadata root, and the remaining CLI
arguments. Host commands are enabled in Settings and invoked on demand.
`orcan plugins schema` prints the complete generated plugin section of the JSON
schema. Host command fields apply when the command runs. Keep startup flags
and exported runtime variables in startup plugin packages.

## Existing configuration

Legacy top-level `executor`, `executor_port` and `ttyd` settings remain readable.
They configure values without enabling a plugin. Explicit `plugins` fields win.
A reviewed plugin save in `orcan settings` moves those values into the package
sections and removes the old sections. A normal `up` does not edit configuration.

The [startup preview](settings.md#preview-startup) shows service requirements.
Settings selects required plugins when you enable a service and asks before
changing a conflicting selection. One-start flags validate the choices for
that launch.
