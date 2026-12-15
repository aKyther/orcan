# Workspace manifest export

Enable **Workspace manifest export** in **Optional services** in
`orcan settings`. **Indent JSON** is enabled by default.

## Operating rules

Run `orcan plugins run workspace-export WORKSPACE` from the host. The command
prints the generated workspace manifest, including project paths, to standard
output. Redirect the output to a file to keep a copy. Run `orcan sync` if
the workspace has no generated manifest.
