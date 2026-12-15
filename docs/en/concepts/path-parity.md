---
description: Why Orcan gives a project the same full path on your computer and inside Orcan.
---

# Path parity

Say your app is at `/home/alex/code/app` and a tool inside Orcan asks Docker on
your computer to open that folder. Docker needs the path that exists on your
computer. Orcan connects the app at that same full path inside the container.
This is **path parity**.

The workspace also gives you a short name such as `app` so you can find the folder
without typing the full path. The short name and full path open the same files.

## How it works

`orcan sync` prepares the generated Docker mounts using each project's full
path. For a Git worktree, it also makes the main repository's shared Git
metadata visible at its original path so Git works in the linked copy. That
additional mount contains the Git metadata.

Edit project paths in [Configuration](../getting-started/configuration.md).
Run `orcan context show` on your computer to check which folders are connected.

See [Workspaces](workspaces.md) for separate working copies and
[Testing](../development/testing.md#path-parity) for the Docker integration check.
