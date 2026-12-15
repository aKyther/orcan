---
description: How project folders, workspaces and shared instructions fit together.
tags:
  - concept
---

# Core Ideas

## Project

A **project** is a folder on your computer that you connect to Orcan. It can
contain code, documents or other files you want to work on with your assistant.

## Workspace

A **workspace** is a named group of projects. It has its own terminal session.
For example, you might group a company's website, shared library and handbook
in a workspace named `customer-a`.

```mermaid
flowchart TD
  workspace["Workspace customer-a"] --> website[Website]
  workspace --> library[Shared library]
  workspace --> handbook[Handbook]
```

Open the workspace to find all three folders together. You can also start
with a single project and add others later.

## Context

**Context** is the setup available when you open a workspace. It includes your
project folders, shortcuts to them, and shared files with instructions for
your assistant. Orcan calls those shared files the **context pack**. You can
also keep a short handoff note so the next session can pick up where you left off.

- [Your first session](../getting-started/quickstart.md) shows how to connect a project.
- [Workspaces](../concepts/workspaces.md) explains where your files appear and how to use a separate working copy.
