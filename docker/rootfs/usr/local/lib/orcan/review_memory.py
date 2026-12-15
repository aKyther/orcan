"""Stage review suggestions and save only an explicitly selected note."""

import hashlib
import json
import re
import subprocess
from pathlib import PurePosixPath

from orcan.memory import project_store, remember

GIT_TIMEOUT_SECONDS = 5
MARKER = re.compile(r"^ORCAN_MEMORY(?:[ 	]+|$)", re.MULTILINE)
PROMPT = (
    "After a verdict, you may append a final line starting with ORCAN_MEMORY followed by a JSON "
    "array of up to three objects with id, title, text, and source. Propose only durable project facts "
    "evidenced by the patch. Use a lowercase hyphenated id, a short title, at most 1000 UTF-8 bytes of "
    "text, and the exact repository-relative path in source. Put any line shown in the patch in a "
    "separate integer field named line. Omit sensitive data. "
    "Skip the line when there is nothing worth saving.\n\n"
)


def split_trailer(answer):
    marker = MARKER.search(answer)
    if not marker:
        return answer, None
    visible = answer[: marker.start()].rstrip()
    trailer = answer[marker.end() :]
    return visible, trailer if "\n" not in trailer else None


def patch_sections(root, patch):
    result = subprocess.run(
        ["git", "apply", "-p1", "--numstat", "-z"],
        cwd=root,
        input=patch,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if result.returncode:
        return {}
    files = [record.split(b"\t", 2) for record in result.stdout.split(b"\0")[:-1]]
    sections = re.split(rb"^diff --git ", patch, flags=re.MULTILINE)[1:]
    if len(files) != len(sections) or any(len(fields) != 3 for fields in files):
        return {}
    return {fields[2]: section for fields, section in zip(files, sections, strict=True)}


def line_in_section(line, section):
    for match in re.finditer(
        rb"^@@ -[0-9,]+ \+([0-9]+)(?:,([0-9]+))? @@", section, re.MULTILINE
    ):
        start = int(match[1])
        count = int(match[2] or b"1")
        if start <= line < start + count:
            return True
    return False


def extract(trailer, root, head, base, patch):
    if trailer is None or len(trailer.encode()) > 8192:
        return []
    try:
        items = json.loads(trailer)
    except (ValueError, RecursionError):
        return []
    if not isinstance(items, list) or not 1 <= len(items) <= 3:
        return []

    sections = patch_sections(root, patch)
    proposals = []
    identifiers = set()
    for item in items:
        fields = ("id", "title", "text", "source")
        if not isinstance(item, dict) or any(
            not isinstance(item.get(key), str) for key in fields
        ):
            continue
        identifier, title, body = (item[key].strip() for key in fields[:3])
        source = item["source"]
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", identifier)
            or identifier in identifiers
            or not 1 <= len(title) <= 120
            or not body
            or not all(char.isprintable() for char in title + source)
            or not all(char.isprintable() or char in "\n\t" for char in body)
            or len(body.encode()) > 1000
            or len(source) > 220
        ):
            continue
        line = item.get("line")
        if "line" in item and (type(line) is not int or line < 1):
            continue
        path = PurePosixPath(source)
        if not path.parts or path.is_absolute() or ".." in path.parts:
            continue
        section = sections.get(source.encode())
        if section is None or (line is not None and not line_in_section(line, section)):
            continue
        result = subprocess.run(
            ["git", "cat-file", "-t", f"{head}:{source}"],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if result.stdout != b"blob\n":
            continue
        reference = f"{head}:{json.dumps(source, ensure_ascii=False)}"
        if line is not None:
            reference += f":{line}"
        if len(reference) > 300:
            continue
        note = {
            "id": identifier,
            "title": title,
            "text": body,
            "sources": [reference],
            "revision": head,
            "base": base,
        }
        proposals.append(note)
        identifiers.add(identifier)
    return proposals


def approval_token(note):
    return hashlib.sha256(json.dumps(note, sort_keys=True).encode()).hexdigest()


def manage(args, root, state):
    notes = (
        state.get("memory_proposals", [])
        if state.get("status") in ("approved", "exhausted", "closed")
        else []
    )
    if args.memory_action == "list":
        print(
            json.dumps(
                [note | {"token": approval_token(note)} for note in notes],
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    for note in notes:
        if approval_token(note) == args.token:
            saved = remember(
                project_store(root, require_git=True),
                note["id"],
                note["title"],
                note["text"],
                ["review"],
                note["sources"],
                args.expected_sha256,
            )
            print(json.dumps(saved, ensure_ascii=False, indent=2))
            return
    raise ValueError("No matching proposal in the finished cycle; use memory list")
