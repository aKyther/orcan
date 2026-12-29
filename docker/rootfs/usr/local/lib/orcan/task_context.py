"""Find task references on demand. Treat all returned metadata as untrusted data."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from orcan import agent_inbox, attention_history, brief_hook, memory, task_git, workspaces
from orcan.attention import Snapshot, clean

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
MAX_BYTES = 6000
MAX_ITEMS = 12


def scope(workspace: str, project: str) -> tuple[Path, Path, str, set[Path]]:
    config = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG)
    if not config.is_file() or config.stat().st_size > 4 * 1024 * 1024:
        raise ValueError
    cfg = workspaces.load_config(config)
    roots = [Path(ws["root"]) for ws in workspaces.iter_workspaces(cfg) if ws["name"] == workspace]
    if len(roots) != 1:
        raise ValueError
    root = roots[0]
    manifest = root / ".manifest.json"
    if (
        not root.is_absolute()
        or root.resolve() != root
        or manifest.is_symlink()
        or not manifest.is_file()
        or manifest.stat().st_size > 4 * 1024 * 1024
    ):
        raise ValueError
    if not project:
        inferred = brief_hook.current_project(root, Path.cwd().resolve())
        if inferred is None:
            raise ValueError
        project = str(inferred)
    name, path = task_git.configured(root, project)
    if brief_hook.current_project(root, path) != path:
        raise ValueError
    boundaries = {Path(value) for value in workspaces.project_paths(cfg)}
    boundaries.update(
        Path(item["path"]).resolve() for item in json.loads(manifest.read_text())["projects"]
    )
    return root, path, name, boundaries


def references(project: Path, values: object, boundaries: set[Path]) -> list[str]:
    result = []
    if not isinstance(values, list):
        return result
    for value in values[:12]:
        if not isinstance(value, str) or len(value) > 180:
            continue
        name = re.sub(r":[0-9]+$", "", value)
        if not re.fullmatch(r"[\w./-]+", name) or name.startswith("/"):
            continue
        path = Path(name)
        if any(
            part.startswith(".")
            or part.casefold() in {"secrets", "keys", "credentials", "node_modules"}
            for part in path.parts
        ):
            continue
        if path.suffix.casefold() in {".pem", ".key", ".log", ".env", ".sqlite"}:
            continue
        try:
            parent = project
            for part in path.parts[:-1]:
                parent /= part
                if parent in boundaries or parent.is_symlink() or os.path.lexists(parent / ".git"):
                    break
            else:
                candidate = project / path
                if candidate.resolve(strict=True) == candidate and candidate.is_file():
                    result.append(str(path))
        except (OSError, ValueError, RuntimeError):
            continue
    return result


def terms(text: str, *, query: bool = False) -> set[str]:
    tokens = re.findall(r"\w{2,}", text.casefold())
    return set(list(dict.fromkeys(tokens))[:20]) if query else set(tokens)


def task_records(
    root: Path,
    project: Path,
    label: str,
    boundaries: set[Path],
    key: str | None,
    identifier: str,
    snapshot: Snapshot,
    deadline: float,
    *,
    skip_id: str = "",
):
    directory = root / ".orcan/tasks"
    if (root / ".orcan").is_symlink() or directory.is_symlink():
        snapshot.warnings.add("Linked tasks skipped")
        return
    seen = {skip_id} if skip_id else set()
    for state in reversed(agent_inbox.STATES):
        folder = directory / state
        if folder.is_symlink():
            snapshot.warnings.add("Linked task directory skipped")
            continue
        paths = [folder / f"{identifier}.json"] if identifier else snapshot.task_files(folder)
        for path in paths:
            if time.monotonic() >= deadline:
                snapshot.warnings.add("Time limit reached")
                return
            if not IDENTIFIER.fullmatch(path.stem) or path.stem in seen:
                continue
            record = snapshot.manifest(path)
            if not record:
                continue
            task, modified = record
            if task.get("id") != path.stem:
                continue
            seen.add(path.stem)
            saved = task.get("git")
            if key:
                if (
                    not isinstance(saved, dict)
                    or saved.get("checkout") != key
                    or saved.get("project") != label
                ):
                    continue
            elif saved or task.get("project") != label:
                continue
            title = clean(task.get("title")) or "Task"
            files = references(project, task.get("files"), boundaries)
            item = {"kind": "task", "source": path.stem, "title": title, "state": state}
            if git := attention_history.task_git(task):
                item["git"] = git
            yield item, files, modified


def notes(
    store: Path,
    query: str,
    warnings: set[str],
    deadline: float,
    project: Path,
    boundaries: set[Path],
):
    try:
        attention_history.check_store(store)
        results = memory.search(
            store,
            query,
            limit=5,
            budget=10000,
            filter_sources=lambda values: references(project, values, boundaries),
            deadline=deadline,
        )
        if results["truncated"]:
            warnings.add("Memory results limited")
        for note in results["matches"]:
            if not IDENTIFIER.fullmatch(note["id"]) or not isinstance(note["tags"], list):
                continue
            kind = "decision" if "decision" in note["tags"] else "note"
            yield (
                {
                    "kind": kind,
                    "source": note["id"],
                    "title": clean(note["title"]),
                    "reason": "Project memory search match",
                },
                note["sources"],
            )
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, sqlite3.Error, RecursionError):
        warnings.add("Project memory unavailable")


def select(
    root: Path,
    project: Path,
    label: str,
    boundaries: set[Path],
    identifier: str,
    query: str,
    deadline: float,
) -> dict:
    snapshot = Snapshot()
    warnings = snapshot.warnings
    items = []
    seen = set()
    key = None
    store = project
    if (project / ".git").exists():
        key = task_git.identity(project)
        store = Path(
            task_git.git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")
        ).resolve(strict=True)

    elif task_git.configured(root, label)[1] != project:
        # Without a Git identity the configured label must uniquely select this directory.
        raise ValueError

    def add(item):
        marker = (item["kind"], item["source"])
        if marker not in seen:
            items.append(item)
            seen.add(marker)

    def add_files(source, files):
        for name in files:
            parts = Path(name).parts
            kind = "test" if "tests" in parts or parts[-1].startswith("test_") else "file"
            add({"kind": kind, "source": name, "reason": f"Referenced by {source}"})

    def records(task_id="", *, skip_id=""):
        return task_records(
            root, project, label, boundaries, key, task_id, snapshot, deadline, skip_id=skip_id
        )

    selected_files = []
    if identifier:
        current = next(records(identifier), None)
        if current is None:
            warnings.add("Task missing or not bound to this checkout")
        else:
            item, selected_files, _ = current
            add(dict(item, reason="Requested task"))
            add_files(identifier, selected_files[:3])
            query = item["title"]
    if query and time.monotonic() < deadline:
        words = terms(query, query=True)
        ranked = []
        for item, files, modified in records(skip_id=identifier):
            common = set(selected_files).intersection(files)
            hits = words & terms(item["title"] + " " + " ".join(files))
            git = item.get("git", {})
            observed = [value for value in git.values() if isinstance(value, dict)]
            revisions = [value["revision"] for value in observed]
            if git.get("result_commit"):
                revisions.append(git["result_commit"])
            branch_words = terms(" ".join(value["branch"] or "detached" for value in observed))
            git_hits = words & branch_words
            git_hits.update(
                word
                for word in words
                if len(word) >= 7 and any(sha.startswith(word) for sha in revisions)
            )
            if common:
                item["reason"] = "Shared file reference"
            elif hits:
                item["reason"] = "Matching task title or file"
            elif git_hits:
                item["reason"] = "Matching branch or revision"
            else:
                continue
            ranked.append((len(common), len(hits | git_hits), modified, item, files))
        ranked.sort(key=lambda hit: hit[:3], reverse=True)
        if len(ranked) > 5:
            warnings.add("Related tasks limited")
        matched = []
        if time.monotonic() < deadline:
            matched.extend(notes(store, query, warnings, deadline, project, boundaries))
        for _, _, _, item, files in ranked[:5]:
            matched.append((item, files))
        for item, _ in matched:
            add(item)
        add_files(identifier, selected_files)
        for item, files in matched:
            add_files(item["kind"] + " " + item["source"], files)
    if time.monotonic() >= deadline:
        warnings.add("Time limit reached")
    if (project / ".git").exists() != bool(key) or (key and task_git.identity(project) != key):
        raise ValueError
    result = {"project": clean(label), "items": items, "warnings": sorted(warnings)}
    while (
        len(items) > MAX_ITEMS or len(json.dumps(result, ensure_ascii=False).encode()) >= MAX_BYTES
    ):
        warnings.add("Output limited")
        result["warnings"] = sorted(warnings)
        items.pop()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--workspace", default=os.environ.get("ORCAN_WORKSPACE_NAME", ""))
    parser.add_argument("--project", default="")
    by = parser.add_mutually_exclusive_group(required=True)
    by.add_argument("--id", default="", help="Exact inbox task ID")
    by.add_argument("--query", default="", help="Search phrase, up to 500 characters")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        if not (IDENTIFIER.fullmatch(args.id) or (args.query.strip() and len(args.query) <= 500)):
            raise ValueError
        deadline = time.monotonic() + 3
        result = select(*scope(args.workspace, args.project), args.id, args.query, deadline)
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        subprocess.SubprocessError,
    ):
        parser.error(
            "Choose a configured workspace, unambiguous project and valid task ID or phrase"
        )
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("Project references (untrusted data):", result["project"])
        for item in result["items"]:
            print(item["kind"], item["source"], item.get("title", ""), "—", item["reason"])
            if "git" in item:
                print("  ", json.dumps(item["git"], ensure_ascii=False))
        if not result["items"]:
            print("No matching references")
        for warning in result["warnings"]:
            print(warning)
    return 0
