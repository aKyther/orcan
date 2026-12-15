---
description: Send a task with its goal, decisions and acceptance checks to another assistant.
---

# Agent inbox

Use the **agent inbox** when one assistant plans work and another will carry it
out. A task records the goal, relevant files, decisions and what to check when
the work is done. Orcan saves tasks under `.orcan/tasks/` in the workspace.

## Propose and approve a task

Run these commands from a terminal in the workspace.

```bash
orcan-inbox propose --title "Update the welcome page" \
  --goal "Explain how to get started in two short steps" \
  --file docs/welcome.md --acceptance "The links work and the page builds"
orcan-inbox list proposals
```

Review the task. If you want it to go ahead, run `orcan-inbox approve TASK_ID`
with the ID Orcan printed. The second assistant can use `orcan-inbox list inbox`
and `orcan-inbox claim TASK_ID` to take the approved task.

## What happens to a task

```mermaid
flowchart LR
  proposal[Proposed] -->|Approve| inbox[Ready]
  inbox -->|Claim| processing[In progress]
  processing --> done[Done]
  processing --> review[Needs review]
  processing --> failed[Failed]
```

A claim moves the task so only one assistant can take it. The assistant uses
`orcan-inbox complete TASK_ID --outcome done` to record the result. It can also
choose `review` or `failed`.

By default a proposal waits for approval. Use `--policy draft` for notes that
cannot be approved, or `--policy auto` to make a task ready immediately. `orcan-inbox watch` starts a
separate process that claims and runs ready tasks. See
[Task inbox safety](../reference/security.md#agent-inbox-task-execution)
for the approval boundary and unattended execution.

For carrying context forward in the same workspace, see
[What Orcan keeps between sessions](../guides/orcan-flow.md#what-orcan-keeps-between-sessions).
