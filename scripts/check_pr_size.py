"""Check oversized pull requests against PR_WORKFLOW.md thresholds."""

from __future__ import annotations

import argparse
import subprocess
from dataclasses import dataclass

MAX_CHANGED_LINES = 1000
MAX_CHANGED_FILES = 20
RUNTIME_UNITS = {"backend", "lensnode", "frontend"}
ACCEPTED_LABEL = "oversized-pr-accepted"


@dataclass(frozen=True)
class FileChange:
    """One changed file from a git numstat entry."""

    path: str
    added: int
    deleted: int

    @property
    def changed_lines(self) -> int:
        """Total added and deleted lines for this file."""

        return self.added + self.deleted


@dataclass(frozen=True)
class ChangePolicyResult:
    """Outcome of applying pull request size thresholds."""

    changed_lines: int
    changed_files: int
    runtime_units: tuple[str, ...]
    reasons: tuple[str, ...]
    accepted: bool

    @property
    def ok(self) -> bool:
        """Whether the pull request may proceed without an exception label."""

        return not self.reasons or self.accepted


def runtime_unit(path: str) -> str | None:
    """Map a repository path to one of the primary runtime units."""

    unit = path.split("/", 1)[0]
    return unit if unit in RUNTIME_UNITS else None


def evaluate_change_policy(files: list[FileChange], labels: set[str] | list[str] = ()) -> ChangePolicyResult:
    """Evaluate changed-line, changed-file, and multi-unit thresholds."""

    changed_lines = sum(item.changed_lines for item in files)
    changed_files = len(files)
    units = tuple(sorted({unit for item in files if (unit := runtime_unit(item.path))}))
    reasons = []
    if changed_lines > MAX_CHANGED_LINES:
        reasons.append(f"{changed_lines} changed lines exceeds {MAX_CHANGED_LINES}")
    if changed_files > MAX_CHANGED_FILES and len(units) > 1:
        reasons.append(f"{changed_files} changed files spans {len(units)} runtime units ({', '.join(units)})")
    label_set = set(labels)
    return ChangePolicyResult(
        changed_lines=changed_lines,
        changed_files=changed_files,
        runtime_units=units,
        reasons=tuple(reasons),
        accepted=ACCEPTED_LABEL in label_set,
    )


def parse_numstat(output: str) -> list[FileChange]:
    """Parse NUL-delimited `git diff --numstat` output."""

    changes = []
    for record in output.split("\0"):
        if not record:
            continue
        fields = record.split("\t", 2)
        if len(fields) != 3:
            raise ValueError(f"unexpected numstat record: {record!r}")
        added = 0 if fields[0] == "-" else int(fields[0])
        deleted = 0 if fields[1] == "-" else int(fields[1])
        changes.append(FileChange(path=fields[2], added=added, deleted=deleted))
    return changes


def load_changes(repo: str, base: str, head: str) -> list[FileChange]:
    """Read changed files between the merge base and head revision."""

    completed = subprocess.run(
        ["git", "-C", repo, "diff", "--numstat", "--no-renames", "-z", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip() or "git diff failed")
    return parse_numstat(completed.stdout)


def parse_labels(value: str) -> set[str]:
    """Parse comma-separated pull request labels."""

    return {label.strip() for label in value.split(",") if label.strip()}


def main(argv: list[str] | None = None) -> int:
    """Apply pull request size policy to the supplied git revisions."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Target branch revision")
    parser.add_argument("--head", default="HEAD", help="Pull request head revision")
    parser.add_argument("--repo", default=".", help="Repository path")
    parser.add_argument("--labels", default="", help="Comma-separated pull request labels")
    args = parser.parse_args(argv)
    try:
        changes = load_changes(args.repo, args.base, args.head)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"PR size policy check failed to read git history: {exc}")
        return 2
    result = evaluate_change_policy(changes, parse_labels(args.labels))
    summary = (
        f"{result.changed_files} files, {result.changed_lines} changed lines, "
        f"runtime units: {', '.join(result.runtime_units) or 'none'}"
    )
    if not result.ok:
        for reason in result.reasons:
            print(f"PR SIZE POLICY: {reason}; add label {ACCEPTED_LABEL} only with maintainer acceptance")
        return 1
    if result.reasons:
        print(f"PR size policy accepted by {ACCEPTED_LABEL}: {summary}")
    else:
        print(f"PR size policy passed: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
