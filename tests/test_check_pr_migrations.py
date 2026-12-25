"""Policy tests for scripts/check_pr_migrations.py."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.check_pr_migrations import check_migrations, parse_migration


def migration_source(dependencies=(), replaces=()):
    """Build a minimal migration file with literal dependency and replaces entries."""

    lines = ["from django.db import migrations, models", "", "", "class Migration(migrations.Migration):"]
    lines.append(f"    dependencies = {list(dependencies)!r}")
    if replaces:
        lines.append(f"    replaces = {list(replaces)!r}")
    lines.append("    operations = []")
    return "\n".join(lines) + "\n"


def base_files():
    """Return a small valid target-branch migration graph."""

    return {
        "backend/lens/migrations/__init__.py": "",
        "backend/lens/migrations/0001_initial.py": migration_source(),
        "backend/lens/migrations/0002_next.py": migration_source([("lens", "0001_initial")]),
    }


class MigrationPolicyTests(unittest.TestCase):
    """Cover the mechanical migration rules from PR_WORKFLOW.md."""

    def test_valid_changes_pass(self):
        base = base_files()
        for added_path, source in (
            ("backend/lens/migrations/0003_add_field.py", migration_source([("lens", "0002_next")])),
            ("backend/reports/migrations/0001_initial.py", migration_source()),
        ):
            with self.subTest(added_path=added_path):
                head = {**base, added_path: source}
                self.assertEqual(check_migrations(base, head), [])

    def test_existing_migration_must_not_be_modified_or_deleted(self):
        base = base_files()
        modified = {**base, "backend/lens/migrations/0001_initial.py": migration_source([("auth", "0001")])}
        deleted = {path: source for path, source in base.items() if path != "backend/lens/migrations/0002_next.py"}
        self.assertTrue(any("must not be modified" in item for item in check_migrations(base, modified)))
        self.assertTrue(any("must not be deleted or renamed" in item for item in check_migrations(base, deleted)))

    def test_one_new_migration_per_application(self):
        base = base_files()
        head = {
            **base,
            "backend/lens/migrations/0003_first.py": migration_source([("lens", "0002_next")]),
            "backend/lens/migrations/0004_second.py": migration_source([("lens", "0003_first")]),
        }
        violations = check_migrations(base, head)
        self.assertTrue(any("adds 2 migrations" in item for item in violations))

    def test_new_migration_must_depend_on_target_branch_leaf(self):
        base = base_files()
        old_leaf = {**base, "backend/lens/migrations/0003_old.py": migration_source([("lens", "0001_initial")])}
        missing = {**base, "backend/lens/migrations/0003_missing.py": migration_source()}
        merge = {
            **base,
            "backend/lens/migrations/0003_merge.py": migration_source(
                [("lens", "0001_initial"), ("lens", "0002_next")]
            ),
        }
        for head in (old_leaf, missing, merge):
            with self.subTest(head=sorted(head)[-1]):
                violations = check_migrations(base, head)
                self.assertTrue(any("must depend on target-branch leaf" in item for item in violations))

    def test_new_app_first_migration_cannot_depend_on_missing_migration(self):
        base = base_files()
        head = {
            **base,
            "backend/reports/migrations/0001_initial.py": migration_source([("reports", "0000_missing")]),
        }
        violations = check_migrations(base, head)
        self.assertTrue(any("first migration for reports" in item for item in violations))

    def test_new_dependency_must_exist(self):
        base = {
            **base_files(),
            "backend/accounts/migrations/0001_initial.py": migration_source(),
        }
        head = {
            **base,
            "backend/lens/migrations/0003_cross.py": migration_source(
                [("lens", "0002_next"), ("accounts", "0099_missing")]
            ),
        }
        violations = check_migrations(base, head)
        self.assertTrue(any("dependency (accounts, 0099_missing) does not exist" in item for item in violations))

    def test_squashed_replaces_redirects_dependencies_for_leaf_detection(self):
        base = {
            "backend/lens/migrations/0001_initial.py": migration_source(),
            "backend/lens/migrations/0001_squashed.py": migration_source(
                replaces=[("lens", "0001_initial")]
            ),
            "backend/lens/migrations/0002_next.py": migration_source([("lens", "0001_initial")]),
        }
        head = {**base, "backend/lens/migrations/0003_add.py": migration_source([("lens", "0002_next")])}
        self.assertEqual(check_migrations(base, head), [])

    def test_parse_migration_extracts_literal_pairs_and_skips_calls(self):
        source = """from django.db import migrations
from django.conf import settings

class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("lens", "0001_initial"),
    ]
    replaces = [("lens", "0001_initial")]
"""
        info = parse_migration(source, "backend/lens/migrations/0002_next.py")
        self.assertEqual(info.dependencies, (("lens", "0001_initial"),))
        self.assertEqual(info.replaces, (("lens", "0001_initial"),))


class MigrationPolicyCliTests(unittest.TestCase):
    """Exercise the checker through git history like the PR workflow does."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.write_migrations(base_files())
        self.commit("base")
        self.base_sha = self.git("rev-parse", "HEAD").strip()
        self.script = ROOT / "scripts" / "check_pr_migrations.py"

    def git(self, *args):
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(self.repo),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return completed.stdout

    def write_migrations(self, files):
        for path, content in files.items():
            target = self.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)

    def run_checker(self, head="HEAD"):
        return subprocess.run(
            [sys.executable, str(self.script), "--base", self.base_sha, "--head", head, "--repo", str(self.repo)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_valid_pull_request_passes_cli(self):
        self.write_migrations(
            {**base_files(), "backend/lens/migrations/0003_add_field.py": migration_source([("lens", "0002_next")])}
        )
        self.commit("valid migration")
        completed = self.run_checker()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("Migration policy passed", completed.stdout)

    def test_modified_target_migration_fails_cli(self):
        modified = migration_source([("x", "y")])
        self.write_migrations({**base_files(), "backend/lens/migrations/0001_initial.py": modified})
        self.commit("modify target migration")
        completed = self.run_checker()
        self.assertEqual(completed.returncode, 1)
        self.assertIn("must not be modified", completed.stdout)


if __name__ == "__main__":
    unittest.main()
