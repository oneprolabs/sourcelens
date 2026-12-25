"""Policy tests for scripts/check_pr_size.py."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.check_pr_size import ACCEPTED_LABEL, FileChange, evaluate_change_policy, parse_numstat


class ChangePolicyTests(unittest.TestCase):
    """Apply the PR_WORKFLOW size thresholds to synthetic change sets."""

    def test_thresholds_are_inclusive_at_the_limit_and_exclusive_above(self):
        at_limit = [FileChange("backend/lens/file.py", 600, 400)]
        over_limit = [FileChange("backend/lens/file.py", 601, 400)]
        self.assertTrue(evaluate_change_policy(at_limit).ok)
        result = evaluate_change_policy(over_limit)
        self.assertFalse(result.ok)
        self.assertEqual(result.reasons, ("1001 changed lines exceeds 1000",))

    def test_many_files_only_triggers_across_multiple_runtime_units(self):
        one_unit = [FileChange(f"backend/lens/file_{index}.py", 1, 0) for index in range(21)]
        multi_unit = one_unit + [FileChange("frontend/src/file.js", 1, 0)]
        self.assertTrue(evaluate_change_policy(one_unit).ok)
        result = evaluate_change_policy(multi_unit)
        self.assertFalse(result.ok)
        self.assertEqual(result.runtime_units, ("backend", "frontend"))
        self.assertTrue(any("22 changed files spans 2 runtime units" in item for item in result.reasons))
        docs_only = [FileChange(f"docs/file_{index}.md", 1, 0) for index in range(21)]
        self.assertTrue(evaluate_change_policy(docs_only).ok)

    def test_exception_label_accepts_oversized_change(self):
        files = [FileChange("backend/lens/file.py", 1001, 0)]
        result = evaluate_change_policy(files, [ACCEPTED_LABEL])
        self.assertTrue(result.accepted)
        self.assertTrue(result.ok)
        self.assertTrue(result.reasons)

    def test_parse_numstat_handles_text_and_binary_records(self):
        output = "3\t2\tbackend/lens/file.py\0-\t-\tfrontend/logo.png\0"
        changes = parse_numstat(output)
        self.assertEqual([item.path for item in changes], ["backend/lens/file.py", "frontend/logo.png"])
        self.assertEqual(changes[0].changed_lines, 5)
        self.assertEqual(changes[1].changed_lines, 0)


class ChangePolicyCliTests(unittest.TestCase):
    """Exercise the size checker against git history."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        (self.repo / "backend").mkdir()
        (self.repo / "backend" / "file.py").write_text("base\n", encoding="utf-8")
        self.commit("base")
        self.base_sha = self.git("rev-parse", "HEAD").strip()
        self.script = ROOT / "scripts" / "check_pr_size.py"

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

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)

    def run_checker(self, *extra):
        return subprocess.run(
            [sys.executable, str(self.script), "--base", self.base_sha, "--repo", str(self.repo), *extra],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_oversized_change_requires_label_in_cli(self):
        (self.repo / "backend" / "file.py").write_text("line\n" * 1001, encoding="utf-8")
        self.commit("oversized")
        failed = self.run_checker()
        self.assertEqual(failed.returncode, 1)
        self.assertIn("changed lines exceeds 1000", failed.stdout)
        accepted = self.run_checker("--labels", ACCEPTED_LABEL)
        self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
        self.assertIn(f"accepted by {ACCEPTED_LABEL}", accepted.stdout)


if __name__ == "__main__":
    unittest.main()
