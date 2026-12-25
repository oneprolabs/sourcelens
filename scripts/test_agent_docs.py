"""Regression tests keeping agent-facing docs aligned with repository configuration."""

import ast
import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative):
    """Read one UTF-8 repository file."""

    return (ROOT / relative).read_text(encoding="utf-8")


def extract_assignment(path, name):
    """Read a literal string assignment from a Python file without importing it."""

    tree = ast.parse(read(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise AssertionError(f"{path} does not define string {name}")


class AgentDocumentationConsistencyTests(unittest.TestCase):
    """Catch documented constants and commands drifting from executable config."""

    def test_python_line_length_matches_tool_configs_and_docs(self):
        pyproject = tomllib.loads(read("pyproject.toml"))
        black = pyproject["tool"]["black"]["line-length"]
        isort = pyproject["tool"]["isort"]["line_length"]
        flake8 = int(re.search(r"max-line-length\s*=\s*(\d+)", read("backend/.flake8")).group(1))
        self.assertEqual({black, isort, flake8}, {black})
        pr_workflow = read("PR_WORKFLOW.md")
        self.assertIn(f"line length {black}", pr_workflow)
        self.assertNotIn("line length 79", pr_workflow)
        self.assertIn(f"每行最多 {black} 字符", read("AGENTS.md"))

    def test_repository_urls_use_canonical_slug(self):
        files = [
            "AGENTS.md",
            "PR_WORKFLOW.md",
            "README.md",
            "README.zh-CN.md",
            ".github/workflows/build_and_deploy.yml",
        ]
        for path in files:
            with self.subTest(path=path):
                self.assertNotIn("HyperBDR/sourcelens", read(path))
        for path in ("AGENTS.md", ".github/workflows/build_and_deploy.yml"):
            with self.subTest(path=path):
                self.assertIn("raw.githubusercontent.com/oneprolabs/sourcelens/", read(path))
        for path in ("README.md", "README.zh-CN.md"):
            with self.subTest(path=path):
                self.assertIn("raw.githubusercontent.com/oneprolabs/sourcelens/main/install.sh", read(path))

    def test_sourcelensctl_commands_match_script_usage(self):
        script = read("scripts/sourcelensctl.sh")
        usage = re.search(r"Usage: \$0 \{([^}]+)\}", script).group(1).split("|")
        agent_usage = re.search(r"scripts/sourcelensctl\.sh \{([^}]+)\}", read("AGENTS.md")).group(1).split("|")
        self.assertEqual(set(usage), set(agent_usage))

    def test_testplanit_package_hash_constants_match_docs(self):
        package = extract_assignment("backend/lens/execution_profiles.py", "TESTPLANIT_PACKAGE")
        backend_hash = extract_assignment("backend/lens/execution_profiles.py", "TESTPLANIT_PACKAGE_HASH")
        lensnode_package = extract_assignment("lensnode/lensnode/agent_runtime/testplanit_automation.py", "PACKAGE")
        lensnode_hash = extract_assignment("lensnode/lensnode/agent_runtime/testplanit_automation.py", "PACKAGE_HASH")
        self.assertEqual(package, lensnode_package)
        self.assertEqual(backend_hash, lensnode_hash)
        doc = read("docs/testplanit-scheduled-report.md")
        self.assertIn(f"`{package}`", doc)
        documented_prefix = re.search(rf"`{re.escape(package)}` package `([0-9a-f]+)`", doc).group(1)
        self.assertTrue(backend_hash.startswith(documented_prefix))

    def test_frontend_read_only_lint_command_is_documented(self):
        scripts = json.loads(read("frontend/package.json"))["scripts"]
        self.assertIn("--fix", scripts["lint"])
        self.assertNotIn("--fix", scripts["lint:check"])
        self.assertIn("eslint", scripts["lint:check"])
        for path in ("AGENTS.md", "PR_WORKFLOW.md"):
            with self.subTest(path=path):
                self.assertIn("npm run lint:check", read(path))

    def test_engineering_report_format_and_renderer_paths_stay_in_sync(self):
        output_format = read("skills/engineering-report/OUTPUT_FORMAT.md")
        self.assertIn("每人固定五项", output_format)
        self.assertNotIn("固定四段结构", output_format)
        self.assertEqual(len(re.findall(r"^\d+\. \*\*", output_format, re.MULTILINE)), 5)
        skill = read("skills/engineering-report/SKILL.md")
        for field in (
            '"title"',
            '"coverage"',
            '"people"',
            '"name"',
            '"completed"',
            '"in_progress"',
            '"risks"',
            '"comment"',
            '"observed_completion"',
        ):
            self.assertIn(field, skill)
        for path in (
            "skills/engineering-report/scripts/render_report.py",
            "skills/engineering-report/templates/report.html",
            "skills/engineering-report/templates/person.html",
        ):
            self.assertTrue((ROOT / path).is_file(), path)

    def test_builtin_skill_guides_have_valid_frontmatter_and_resources(self):
        skill_docs = sorted((ROOT / "backend/lens/skills").glob("*/SKILL.md"))
        self.assertTrue(skill_docs)
        for path in skill_docs:
            text = path.read_text(encoding="utf-8")
            with self.subTest(skill=path.parent.name):
                self.assertTrue(text.startswith("---\n"))
                frontmatter = text.split("\n---", 1)[0]
                name = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE).group(1).strip()
                description = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE).group(1).strip()
                self.assertEqual(name, path.parent.name)
                self.assertRegex(name, r"^[a-z0-9][a-z0-9_-]{0,63}$")
                self.assertTrue(description)
                for relative in re.findall(r"(?<![\w/])(?:scripts|references|assets)/[A-Za-z0-9][A-Za-z0-9._-]*", text):
                    self.assertTrue((path.parent / relative).exists(), f"{path}: missing {relative}")

    def test_skill_creator_guide_has_no_dangling_upstream_paths(self):
        text = read("backend/lens/skills/skill-creator/SKILL.md")
        for stale in (
            "$CODEX_HOME",
            "agents/openai.yaml",
            "init_skill.py",
            "quick_validate.py",
            "generate_openai_yaml.py",
            "references/openai_yaml.md",
        ):
            self.assertNotIn(stale, text)
        self.assertIn("run_skill_script", text)
        self.assertIn("read_skill_file", text)

    def test_local_markdown_links_exist(self):
        documents = set(ROOT.glob("*.md"))
        for pattern in ("docs/**/*.md", "skills/**/*.md", "backend/lens/skills/**/*.md"):
            documents.update(ROOT.glob(pattern))
        for document in sorted(documents):
            for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
                raw = target.strip().split()[0].strip("<>")
                if raw.startswith(("http://", "https://", "mailto:", "#", "/")):
                    continue
                relative = raw.split("#", 1)[0]
                if not relative:
                    continue
                with self.subTest(document=document.relative_to(ROOT), target=raw):
                    self.assertTrue((document.parent / relative).resolve().exists(), raw)


if __name__ == "__main__":
    unittest.main()
