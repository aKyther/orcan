# Settings terminal UI

Run `orcan settings` in your computer's terminal to change how Orcan starts
or which tools it installs. Your changes stay in a draft until you review and
save them.

## Sections

| To change | Open |
| --- | --- |
| Connected project folders | **Workspaces and projects** |
| Installed assistants and programming tools | **Agents and tools** |
| Browser access and other integrations | **Optional services** |
| Memory, CPU and time zone | **Resources** |
| Terminal windows and history | **Terminal layout** |
| Where Orcan saves its files | **Host paths** or **Artifact storage** |
| Options without a dedicated form | **Edit all settings as JSON** |

For a service, open **Setup help and examples** to see how to configure it.
Turn the service on to edit its options. For installed tools, use **Tool
descriptions and build help**. See [Image profiles](image-profiles.md) for what
gets installed when you choose a tool.

## Keys

| Key | Action |
| --- | --- |
| **Up** / **Down** or **j** / **k** | Move between choices |
| **Enter** | Open a section or edit a value |
| **Space** | Turn a service or tool on and off |
| **Escape** | Return to the previous screen |
| **r** | Review the draft |
| **s** | Open review, then press again to save and confirm |
| **q** | Exit and choose whether to discard an unsaved draft |

Use `orcan settings --cli` to answer sequential prompts for terminal layout
and optional services.

## Review and apply changes

Choose **Review and save**. Check the changes and select **Save reviewed
settings**, **Back to editing**, or **Discard changes and close**. If settings
changed in another terminal, reload the file before saving again.

After saving, follow the commands shown by Settings. A change to installed
tools needs a new image. A startup change may need you to finish active work
and restart Orcan. Setting a value already in effect may only need
`orcan sync`. Window layout applies to new sessions. Changes to how much terminal history
you can scroll through take effect when Orcan recreates the container.

## Preview startup

Run `orcan up --plan` to see which image, services, ports and paths Orcan would
use. The preview reads saved settings without starting Docker or asking for
logins. It also shows whether you need to run `orcan sync` first.

Use `orcan up --plan --json` for script output. The same [startup flags](plugins.md#one-start-overrides)
work in a preview, including `--resume` to inspect the last startup choices.
For service setup details without opening Settings, use, for example,
`orcan plugins help --plugin ssh`.

## Workspace editor

Save or discard your Settings draft before opening **Workspaces and projects**.
It has its own draft and save step. A **workspace** is a named group of project
folders.

1. Choose **Create workspace** and give it a name, or open an existing workspace.
2. Choose **Add projects**. Press **Enter** or **Right** to open a folder,
   **Left** to go up, and **Space** to mark a folder as a project.
3. Choose **Add selected projects** to return to the draft. You can mark folders
   in several places before returning.
4. Open a selected project to edit its name or how Orcan uses it. Git projects
   start with **Worktree**, a separate working copy. Choose **Mount as-is**
   to use the original folder. For a worktree, check the suggested branch name.
5. Choose **Save changes**. Orcan validates the draft and creates the requested
   worktrees. Run `orcan sync` from your terminal to apply the saved changes.

Press **Escape** to return to the workspace list with the draft open. Choose
**Close / discard draft** to leave without saving. A failed save can leave
working copies already created on disk. Check the error before closing the draft.

Removing a workspace removes its project entries. Removing a managed worktree
from disk is a separate choice, and local changes block removal.

## Artifact storage and temporary files

Choose **Artifact storage** to provide an existing canonical host directory.
For a directory inside SSHFS, also specify the host mountpoint; leave that field
empty when the storage path is itself the mountpoint. Keep **Require a mounted
filesystem** enabled for SSHFS. **Use local artifact storage** clears the path.

Saving changes configuration only. Run `orcan sync`, inspect `orcan up --plan`,
and recreate after active jobs finish. The selected path is mounted read/write
at the same absolute path. Missing storage stops startup; no replacement host
folder is created. Existing artifact files are not migrated automatically.

Executor logs/reports use the path. SQLite and locks remain local. Larger dumps
and screenshots can use `ORCAN_SCRATCH_DIR`; it is separate from the default
512 MiB `/tmp` RAM filesystem. Adjust **Resources → Temporary /tmp size (RAM)**
only when more local temporary space is needed. The artifact setting does not
redirect global `TMPDIR` or move builds/tests to SSHFS.

See [mounted artifact storage](background-executor.md#optional-host-mounted-artifact-storage)
for layout, permissions and retention.


After sync/reconcile, the managed workspace `AGENTS.md` (and generated `CLAUDE.md`
when Claude is installed) includes the configured storage and scratch paths,
mount requirement and use rules, even when the executor is disabled. The workspace
`.manifest.json` also describes these paths. Project-owned instructions are not
rewritten. Context describes configured storage; agents must still confirm the
running bind and scratch path are available before use.

Use scratch for task-specific dumps, screenshots and explicit exports. Keep source,
worktrees, build/test working directories, databases, locks and caches local. Read
bounded diagnostic fragments instead of scanning shared storage or loading whole
logs into context. Remove only your own disposable scratch files when finished.
The sequential wizard accepts `-` to clear the external path or optional mountpoint.

External-storage instructions and manifest paths are generated only when
`storage.path` is non-empty. With no storage configured, or after choosing local
storage, workspace instructions contain no SSHFS/scratch-path guidance. This
also applies when the executor is enabled or an old storage environment remains.
