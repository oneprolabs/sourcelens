"""Enforce the mechanical Django migration rules from PR_WORKFLOW.md."""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
from dataclasses import dataclass
from pathlib import PurePosixPath

MIGRATION_PATH = re.compile(r"^backend/(?P<app>[^/]+)/migrations/(?P<name>[^/]+)\.py$")


@dataclass(frozen=True)
class MigrationInfo:
    """Declared dependencies and squash replacements of one migration file."""

    dependencies: tuple[tuple[str, str], ...]
    replaces: tuple[tuple[str, str], ...]


def migration_app(path: str) -> str | None:
    """Return the Django app directory for a migration file path."""

    match = MIGRATION_PATH.match(path)
    if not match or match.group("name") == "__init__":
        return None
    return match.group("app")


def _literal_pairs(node: ast.AST) -> tuple[tuple[str, str], ...]:
    """Extract literal (app, migration) pairs and ignore dynamic dependencies."""

    if not isinstance(node, (ast.List, ast.Tuple)):
        return ()
    pairs = []
    for element in node.elts:
        if not isinstance(element, (ast.Tuple, ast.List)) or len(element.elts) != 2:
            continue
        app, name = element.elts
        if (
            isinstance(app, ast.Constant)
            and isinstance(app.value, str)
            and isinstance(name, ast.Constant)
            and isinstance(name.value, str)
        ):
            pairs.append((app.value, name.value))
    return tuple(pairs)


def parse_migration(source: str, path: str) -> MigrationInfo:
    """Parse dependencies and replaces from a migration without importing Django."""

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise ValueError(f"{path}: invalid Python syntax: {exc.msg}") from exc
    dependencies: tuple[tuple[str, str], ...] = ()
    replaces: tuple[tuple[str, str], ...] = ()
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != "Migration":
            continue
        for statement in node.body:
            if not isinstance(statement, ast.Assign):
                continue
            for target in statement.targets:
                if not isinstance(target, ast.Name):
                    continue
                if target.id == "dependencies":
                    dependencies = _literal_pairs(statement.value)
                elif target.id == "replaces":
                    replaces = _literal_pairs(statement.value)
        return MigrationInfo(dependencies=dependencies, replaces=replaces)
    raise ValueError(f"{path}: missing Migration class")


def migration_leaves(nodes_by_app: dict[str, dict[str, MigrationInfo]]) -> dict[str, set[str]]:
    """Return effective leaf migrations per app, honoring squash replaces mappings."""

    leaves: dict[str, set[str]] = {}
    for app, nodes in nodes_by_app.items():
        redirect: dict[str, str] = {}
        for name, info in nodes.items():
            for replaced_app, replaced_name in info.replaces:
                if replaced_app == app:
                    redirect[replaced_name] = name
        effective = {name for name in nodes if name not in redirect or redirect[name] == name}
        children: set[str] = set()
        for name in effective:
            for dep_app, dep_name in nodes[name].dependencies:
                if dep_app != app:
                    continue
                target = redirect.get(dep_name, dep_name)
                if target in effective:
                    children.add(target)
        leaves[app] = effective - children
    return leaves


def _parse_files(files: dict[str, str], violations: list[str]) -> dict[str, dict[str, MigrationInfo]]:
    """Parse migration files, recording syntax or structure failures as violations."""

    parsed: dict[str, dict[str, MigrationInfo]] = {}
    for path, source in sorted(files.items()):
        app = migration_app(path)
        if app is None:
            continue
        try:
            info = parse_migration(source, path)
        except ValueError as exc:
            violations.append(str(exc))
            continue
        parsed.setdefault(app, {})[PurePosixPath(path).stem] = info
    return parsed


def check_migrations(base_files: dict[str, str], head_files: dict[str, str]) -> list[str]:
    """Return policy violations comparing base and head migration file contents."""

    violations: list[str] = []
    base_paths = {path for path in base_files if migration_app(path)}
    head_paths = {path for path in head_files if migration_app(path)}

    for path in sorted(base_paths - head_paths):
        violations.append(f"{path}: existing migration must not be deleted or renamed")
    for path in sorted(base_paths & head_paths):
        if base_files[path] != head_files[path]:
            violations.append(f"{path}: existing migration must not be modified")

    added_paths = sorted(head_paths - base_paths)
    added_by_app: dict[str, list[str]] = {}
    for path in added_paths:
        added_by_app.setdefault(migration_app(path), []).append(path)
    for app, paths in sorted(added_by_app.items()):
        if len(paths) > 1:
            violations.append(
                f"backend/{app}/migrations: pull request adds {len(paths)} migrations ({', '.join(paths)}); "
                "at most one new migration per application is allowed"
            )

    base_nodes = _parse_files(base_files, violations)
    head_nodes = {app: dict(nodes) for app, nodes in base_nodes.items()}
    added_nodes: dict[str, dict[str, MigrationInfo]] = {}
    for path in added_paths:
        app = migration_app(path)
        try:
            info = parse_migration(head_files[path], path)
        except ValueError as exc:
            violations.append(str(exc))
            continue
        added_nodes.setdefault(app, {})[PurePosixPath(path).stem] = info
        head_nodes.setdefault(app, {})[PurePosixPath(path).stem] = info

    base_leaves = migration_leaves(base_nodes)
    for app, leaves in sorted(base_leaves.items()):
        if len(leaves) != 1:
            violations.append(
                f"backend/{app}/migrations: target branch must have one leaf migration; found {sorted(leaves)}"
            )

    for path in added_paths:
        app = migration_app(path)
        name = PurePosixPath(path).stem
        info = added_nodes.get(app, {}).get(name)
        if info is None:
            continue
        own_dependencies = [dep_name for dep_app, dep_name in info.dependencies if dep_app == app]
        base_app_leaves = base_leaves.get(app, set())
        if base_app_leaves:
            expected = next(iter(base_app_leaves))
            if own_dependencies != [expected]:
                violations.append(
                    f"{path}: new migration must depend on target-branch leaf ({app}, {expected}); "
                    f"found {own_dependencies}"
                )
        elif own_dependencies:
            violations.append(
                f"{path}: first migration for {app} must not depend on missing migrations {own_dependencies}"
            )
        for dep_app, dep_name in info.dependencies:
            if dep_app in head_nodes and dep_name not in head_nodes[dep_app]:
                violations.append(
                    f"{path}: dependency ({dep_app}, {dep_name}) does not exist on the target branch or in this PR"
                )

    head_leaves = migration_leaves(head_nodes)
    for app, leaves in sorted(head_leaves.items()):
        if len(leaves) != 1 and app in added_by_app:
            violations.append(
                f"backend/{app}/migrations: pull request leaves parallel migration leaves {sorted(leaves)}"
            )
    return violations


def _git(repo: str, *args: str) -> str:
    """Run one git command against the repository and return stdout."""

    completed = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout


def load_migrations(repo: str, revision: str) -> dict[str, str]:
    """Read all tracked Django migration files at one git revision."""

    output = _git(repo, "ls-tree", "-r", "--name-only", revision, "--", "backend")
    files: dict[str, str] = {}
    for path in sorted(output.splitlines()):
        if migration_app(path) is None:
            continue
        files[path] = _git(repo, "show", f"{revision}:{path}")
    return files


def main(argv: list[str] | None = None) -> int:
    """Run migration policy checks against base and head git revisions."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Target branch revision")
    parser.add_argument("--head", default="HEAD", help="Pull request head revision")
    parser.add_argument("--repo", default=".", help="Repository path")
    args = parser.parse_args(argv)
    try:
        base_files = load_migrations(args.repo, args.base)
        head_files = load_migrations(args.repo, args.head)
    except (RuntimeError, OSError) as exc:
        print(f"Migration policy check failed to read git history: {exc}")
        return 2
    violations = check_migrations(base_files, head_files)
    if violations:
        for violation in violations:
            print(f"MIGRATION POLICY: {violation}")
        return 1
    print("Migration policy passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
