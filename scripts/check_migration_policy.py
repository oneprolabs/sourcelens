"""Check database migration policy for a base-to-head pull request range."""

import argparse
import re
import subprocess
import sys
from collections import defaultdict

MIGRATION_PATH_RE = re.compile(r"^(?P<prefix>.+)/migrations/(?P<filename>[^/]+)\.py$")
TUPLE_RE = re.compile(r"\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)")
DEPENDENCIES_RE = re.compile(r"dependencies\s*=\s*\[(.*?)\]", re.DOTALL)
REPLACES_RE = re.compile(r"replaces\s*=\s*\[(.*?)\]", re.DOTALL)


def run_git(repo, *args):
    """Run a Git command and return stdout, raising on failure."""

    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def parse_migration(text):
    """Read dependencies and squashed replacements from one migration source."""

    dependencies = DEPENDENCIES_RE.search(text)
    replaces = REPLACES_RE.search(text)
    return {
        "dependencies": set(TUPLE_RE.findall(dependencies.group(1))) if dependencies else set(),
        "replaces": set(TUPLE_RE.findall(replaces.group(1))) if replaces else set(),
    }


def migration_location(path):
    """Return the app path and migration filename for a migrations module."""

    match = MIGRATION_PATH_RE.match(path)
    if not match or match.group("filename") == "__init__":
        return None
    return match.group("prefix"), match.group("filename")


def read_tree_migrations(repo, revision):
    """Return parsed migration files keyed by app path and revision."""

    paths = run_git(repo, "ls-tree", "-r", "--name-only", revision).splitlines()
    migrations = defaultdict(dict)
    for path in paths:
        location = migration_location(path)
        if location is None:
            continue
        prefix, filename = location
        text = run_git(repo, "show", f"{revision}:{path}")
        migrations[prefix][filename] = parse_migration(text)
    return migrations


def graph_leaves(migrations):
    """Return remaining leaf migrations for each app after applying squash replacements."""

    leaves = {}
    for prefix, nodes in migrations.items():
        app_label = prefix.rstrip("/").split("/")[-1]
        replaced = {}
        for squash_name, parsed in nodes.items():
            for replace_app, replace_name in parsed["replaces"]:
                if replace_app == app_label and replace_name in nodes:
                    replaced[replace_name] = squash_name
        effective = {name for name in nodes if name not in replaced}
        children = {name: set() for name in effective}
        for name in effective:
            for dep_app, dep_name in nodes[name]["dependencies"]:
                if dep_app != app_label:
                    continue
                target = dep_name if dep_name in effective else replaced.get(dep_name)
                if target in effective:
                    children[target].add(name)
        leaves[prefix] = sorted(name for name in effective if not children[name])
    return leaves


def check_migration_policy(repo, base, head):
    """Return policy violations for migrations changed between base and head."""

    base_migrations = read_tree_migrations(repo, base)
    head_migrations = read_tree_migrations(repo, head)
    base_paths = {
        f"{app}/migrations/{filename}.py"
        for app, nodes in base_migrations.items()
        for filename in nodes
    }
    issues = []
    new_migrations = defaultdict(list)
    diff = run_git(repo, "diff", "--name-status", "--no-renames", base, head, "--", ".")
    for line in diff.splitlines():
        if not line.strip():
            continue
        status, path = line.split("\t", 1)
        location = migration_location(path)
        if location is None:
            continue
        app, filename = location
        if status == "A":
            new_migrations[app].append(filename)
        elif path in base_paths:
            issues.append(f"Base migration must not be modified or deleted: {path} ({status})")

    base_leaves = graph_leaves(base_migrations)
    for app, names in sorted(new_migrations.items()):
        app_label = app.rstrip("/").split("/")[-1]
        if len(names) > 1:
            joined = ", ".join(sorted(names))
            issues.append(f"{app_label} introduces {len(names)} new migrations; at most one is allowed: {joined}")
        for name in sorted(names):
            parsed = head_migrations.get(app, {}).get(name)
            if parsed is None:
                continue
            required = {(app_label, leaf) for leaf in base_leaves.get(app, [])}
            missing = required - parsed["dependencies"]
            if missing:
                missing_text = ", ".join(f"({dep_app}, {dep_name})" for dep_app, dep_name in sorted(missing))
                issues.append(f"New migration {app_label}/{name} must depend on target-branch leaf: {missing_text}")

    head_leaves = graph_leaves(head_migrations)
    for app, leaves in sorted(head_leaves.items()):
        if len(leaves) > 1:
            issues.append(f"{app} has parallel migration leaves: {', '.join(leaves)}")
    return issues


def main(argv=None):
    """Parse arguments, run the policy check, and report violations."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="target-branch base revision")
    parser.add_argument("--head", default="HEAD", help="pull-request head revision")
    parser.add_argument("--repo", default=".", help="repository path")
    args = parser.parse_args(argv)
    issues = check_migration_policy(args.repo, args.base, args.head)
    for issue in issues:
        print(f"MIGRATION POLICY VIOLATION: {issue}")
    if issues:
        return 1
    print("Migration policy check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
