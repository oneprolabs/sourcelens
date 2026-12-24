"""Exercise the migration policy against real Git history in a temporary repository."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_migration_policy import check_migration_policy


class MigrationPolicyTests(unittest.TestCase):
    """Build isolated migration histories and assert policy outcomes."""

    def setUp(self):
        """Create a base commit with accounts and lens migrations."""

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.write(
            "backend/accounts/migrations/0001_initial.py",
            "class Migration:\n    dependencies = []\n",
        )
        self.write(
            "backend/lens/migrations/0001_initial.py",
            'class Migration:\n    dependencies = [("accounts", "0001_initial")]\n',
        )
        self.write("backend/lens/migrations/__init__.py", "")
        self.commit("base")
        self.base = self.rev("HEAD")

    def git(self, *args):
        """Run Git in the fixture repository."""

        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def rev(self, ref):
        """Resolve a revision to a commit hash."""

        return self.git("rev-parse", ref)

    def write(self, relative, content):
        """Create a fixture file and its parent directories."""

        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def commit(self, message):
        """Commit all fixture changes."""

        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            message,
        )

    def lens_migration(self, name, dependencies):
        """Write a lens migration source with the given dependencies."""

        deps = ", ".join(f'("{app}", "{dep}")' for app, dep in dependencies)
        self.write(f"backend/lens/migrations/{name}.py", f"class Migration:\n    dependencies = [{deps}]\n")

    def test_valid_new_migration_passes(self):
        self.lens_migration("0002_feature", [("accounts", "0001_initial"), ("lens", "0001_initial")])
        self.commit("valid migration")
        self.assertEqual(check_migration_policy(self.repo, self.base, "HEAD"), [])

    def test_modified_base_migration_fails(self):
        self.write(
            "backend/lens/migrations/0001_initial.py",
            'class Migration:\n    dependencies = [("accounts", "0001_initial")]\n# edited\n',
        )
        self.commit("edit base migration")
        issues = check_migration_policy(self.repo, self.base, "HEAD")
        self.assertTrue(any("must not be modified or deleted" in issue for issue in issues), issues)

    def test_deleted_base_migration_fails(self):
        (self.repo / "backend/lens/migrations/0001_initial.py").unlink()
        self.commit("delete base migration")
        issues = check_migration_policy(self.repo, self.base, "HEAD")
        self.assertTrue(any("must not be modified or deleted" in issue for issue in issues), issues)

    def test_two_new_migrations_in_one_app_fail(self):
        self.lens_migration("0002_first", [("accounts", "0001_initial"), ("lens", "0001_initial")])
        self.lens_migration("0003_second", [("accounts", "0001_initial"), ("lens", "0001_initial")])
        self.commit("two migrations")
        issues = check_migration_policy(self.repo, self.base, "HEAD")
        self.assertTrue(any("at most one is allowed" in issue for issue in issues), issues)

    def test_new_migration_must_depend_on_target_leaf(self):
        self.lens_migration("0002_feature", [("accounts", "0001_initial"), ("lens", "0001_initial")])
        self.commit("add second migration")
        second_base = self.rev("HEAD")
        self.lens_migration("0003_followup", [("lens", "0001_initial")])
        self.commit("bypass leaf")
        issues = check_migration_policy(self.repo, second_base, "HEAD")
        self.assertTrue(any("must depend on target-branch leaf" in issue for issue in issues), issues)


if __name__ == "__main__":
    unittest.main()
