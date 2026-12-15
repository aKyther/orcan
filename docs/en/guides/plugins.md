# Startup plugins

A **startup plugin** adds a capability such as a browser terminal or
background jobs. To turn one on whenever Orcan starts, run `orcan settings`,
open **Optional services**, and choose the service. Review and save your
changes, then follow the commands shown by [Settings](settings.md#review-and-apply-changes).

## Plugin list in settings

| Group | Packages | What you configure |
| --- | --- | --- |
| Access | `git`, `ssh`, `github`, `gitlab`, `docker`, `network` | Git identity defaults, SSH forwarding, hosting access, Docker socket or network |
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
