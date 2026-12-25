"""Model tools that read only the datasource roots selected for a Run."""

import fnmatch
import json
import os
import re
import stat
from contextlib import ExitStack
from pathlib import Path

from wcmatch import glob

from ....path_rules import SIDECAR_SUFFIX
from ....workspace import (
    converted_source_path,
    is_retrieval_path_allowed,
    retrieval_path,
    target_scope,
)

MAX_FILE_ENTRIES = 20_000
MAX_LIST_RESULTS = 80
MAX_SCAN_BYTES = 32 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024
MAX_LINE_CHARS = 1000
MAX_LINE_COUNT = 120
LINE_ENDING = re.compile(rb"\r\n?|\n")


def _tool(name, description, properties, required):
    """Declare a single read-only function in the gateway wire format."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


SOURCE_TOOLS = [
    _tool(
        "list_source_files",
        "List files under the selected code sources. Match relative paths or filenames with a glob.",
        {"pattern": {"type": "string"}},
        [],
    ),
    _tool(
        "read_source_file",
        "Read up to 120 numbered lines from start_line. Use a relative path from list_source_files. "
        "If truncated, continue after the last returned line unless scan_limit_reached is true.",
        {"path": {"type": "string"}, "start_line": {"type": "integer"}},
        ["path"],
    ),
]


def _read_line_window(source, start):
    """Scan to a line window while bounding bytes scanned and memory per line."""
    remaining = MAX_SCAN_BYTES
    line_number = 1
    prefix = bytearray()
    lines = []

    def append_line():
        text = prefix.decode("utf-8", errors="replace")
        lines.append(f"{line_number}: {text[:MAX_LINE_CHARS]}")

    while remaining:
        chunk = source.read(min(READ_CHUNK_BYTES, remaining))
        if not chunk:
            break
        # Consume the LF of a CRLF pair split across reads, within the byte budget.
        if chunk.endswith(b"\r") and len(chunk) < remaining and source.peek(1).startswith(b"\n"):
            chunk += source.read(1)
        remaining -= len(chunk)
        offset = 0
        for ending in LINE_ENDING.finditer(chunk):
            if line_number >= start:
                stop = min(ending.start(), offset + 4 * MAX_LINE_CHARS - len(prefix))
                prefix.extend(chunk[offset:stop])
                append_line()
                prefix.clear()
                if len(lines) == MAX_LINE_COUNT:
                    end = ending.end()
                    if b"\x00" in chunk[:end]:
                        raise ValueError("Binary source")
                    more_in_chunk = end < len(chunk)
                    more = more_in_chunk or bool(source.peek(1))
                    return lines, more, more and not more_in_chunk and remaining == 0
            line_number += 1
            offset = ending.end()
        if b"\x00" in chunk:
            raise ValueError("Binary source")
        if line_number >= start:
            prefix.extend(chunk[offset : offset + 4 * MAX_LINE_CHARS - len(prefix)])

    more = bool(source.peek(1))
    if not more and prefix:
        append_line()
    return lines, more, more and remaining == 0


class SourceWorkspace:
    """Expose only relative paths from materialized Run datasource roots."""

    def __init__(self, command):
        """Resolve trusted mount links; reject internal links during file reads."""
        self.policy = (command.get("settings") or {}).get("retrieval_policy") or {}
        roots = {}
        for item in command["target_dirs"]:
            raw_name = str(item.get("name") or "").strip()
            base = raw_name or ("documents" if item.get("material_role") == "subject" else "source")
            alias = base
            suffix = 2
            while alias in roots:
                alias = f"{base}-{suffix}"
                suffix += 1
            roots[alias] = (Path(item["path"]).resolve(strict=True), target_scope(item))
        self.roots = roots

    def call(self, name, arguments):
        """Execute a fixed read-only function, returning model-safe JSON."""
        try:
            args = json.loads(arguments)
            if name == "list_source_files":
                result = self.list_files(args.get("pattern") or "*")
            elif name == "read_source_file":
                result = self.read_file(args["path"], args.get("start_line", 1))
            else:
                raise ValueError("Unsupported function")
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            result = {"error": "Invalid request or source file unavailable."}
        return json.dumps(result, ensure_ascii=False)

    def list_files(self, pattern):
        """List bounded relative filenames without walking repository links."""
        if not isinstance(pattern, str) or len(pattern) > 200:
            raise ValueError("Invalid glob")
        recursive = glob.compile(pattern, flags=glob.GLOBSTAR) if "**" in pattern.split("/") else None
        matches = []
        scanned = 0
        for alias, (root, scope) in self.roots.items():
            for directory, subdirs, files in os.walk(root, followlinks=False):
                subdirs[:] = sorted(
                    name
                    for name in subdirs
                    if not name.startswith(".")
                    and not name.endswith(SIDECAR_SUFFIX)
                    and not (Path(directory) / name).is_symlink()
                )
                scanned += len(subdirs) + len(files)
                for name in sorted(files):
                    if name.startswith(".") or name.endswith(SIDECAR_SUFFIX):
                        continue
                    path = Path(directory) / name
                    relative = path.relative_to(root).as_posix()
                    if (
                        (
                            fnmatch.fnmatchcase(relative, pattern)
                            or fnmatch.fnmatchcase(name, pattern)
                            or (recursive is not None and recursive.match(relative))
                        )
                        and not path.is_symlink()
                        and is_retrieval_path_allowed(root, path, scope, self.policy)
                    ):
                        matches.append(f"{alias}/{relative}")
                        if len(matches) >= MAX_LIST_RESULTS:
                            return {"paths": matches, "truncated": True}
                if scanned >= MAX_FILE_ENTRIES:
                    return {"paths": matches, "truncated": True}
        return {"paths": matches, "truncated": False}

    def read_file(self, path, start):
        """Read a bounded line window using directory-relative no-follow opens."""
        if not isinstance(path, str) or len(path) > 1000 or "\\" in path or type(start) is not int or start < 1:
            raise ValueError("Invalid input")
        alias, *parts = path.split("/")
        if not parts or any(
            not part
            or part in {".", ".."}
            or part.startswith(".")
            or part.endswith(SIDECAR_SUFFIX)
            for part in parts
        ):
            raise ValueError("Invalid source path")
        root, scope = self.roots[alias]
        source_path = root.joinpath(*parts)
        if converted_source_path(source_path) is not None:
            raise ValueError("Invalid source path")
        if not is_retrieval_path_allowed(root, source_path, scope, self.policy):
            raise ValueError("Unavailable source path")
        actual_path = retrieval_path(source_path)
        if actual_path != source_path and not is_retrieval_path_allowed(
            root, actual_path, scope, self.policy
        ):
            raise ValueError("Unavailable source path")
        actual_parts = actual_path.relative_to(root).parts
        with ExitStack() as stack:
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, directory)
            for part in actual_parts[:-1]:
                directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                stack.callback(os.close, directory)
            file_fd = os.open(actual_parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stack.callback(os.close, file_fd)
            if not stat.S_ISREG(os.fstat(file_fd).st_mode):
                raise ValueError("Unavailable source path")
            with os.fdopen(file_fd, "rb", closefd=False) as source:
                lines, more, scan_limit_reached = _read_line_window(source, start)
        return {"path": path, "lines": lines, "truncated": more, "scan_limit_reached": scan_limit_reached}
