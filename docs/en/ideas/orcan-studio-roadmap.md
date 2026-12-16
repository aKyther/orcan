# Studio server and container roadmap

The roadmap lives with [Orcan Studio's desktop documentation](https://github.com/aKyther/orcan-studio/blob/main/docs/orcan-studio-roadmap.md).

## Planned Orcan work for portable project notes

Orcan will export selected project notes as versioned JSON. SQLite remains the
project store, shared by a repository's linked worktrees through its Git
common directory. The transfer preserves note IDs, titles, text, tags and
source references. Session briefs and workspace manifests are outside this
scope.

Import will require an explicit target project. The plan will identify new
notes, identical notes and conflicting IDs. Identical notes require no
write. Conflicts require an explicit decision before any replacement.
Orcan will validate the document and its schema version, reject a stale plan
if the target changes, and use the shared store's guarded writes in a single
transaction so failed imports leave the target intact.

The CLI and a compatible structured Studio bridge will call the same Orcan
operations for preview and apply. Studio can present the plan and collect
approval without reading or writing SQLite directly.

Before implementation, audit the SQLite schema, Git common-directory
resolution, guarded writes and current CLI and bridge contracts. Acceptance
will export from one worktree, import into a separate clone, and read the
notes from that clone's linked worktree. Repeat the import to verify
idempotency, then test conflicting IDs, a stale plan and invalid inputs with
the target unchanged.
See [Orcan Studio](orcan-studio.md) for how the desktop application connects to Orcan.
