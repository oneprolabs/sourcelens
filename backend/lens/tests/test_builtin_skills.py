"""Validate bundled SKILL.md packages and their referenced package files."""

import re
from pathlib import Path

from django.test import SimpleTestCase

from lens.skill_packages import SKILL_NAME_RE, _parse_skill_md

REPO_ROOT = Path(__file__).resolve().parents[3]
BUILTIN_SKILLS = Path(__file__).resolve().parents[1] / "skills"
REPORT_SKILL = REPO_ROOT / "skills" / "engineering-report"
PACKAGE_FILE_REFERENCE_RE = re.compile(r"`((?:scripts|references|templates)/[A-Za-z0-9_./-]+\.[a-z0-9]+)`")
SIBLING_DOCUMENT_RE = re.compile(r"`([A-Z][A-Z0-9_]+\.md)`")


class BuiltinSkillTests(SimpleTestCase):
    """Parse shipped skills with the real package parser and check references."""

    def skill_packages(self):
        """Return every shipped Skill package directory."""

        packages = [path for path in sorted(BUILTIN_SKILLS.iterdir()) if path.is_dir()]
        return [*packages, REPORT_SKILL]

    def test_shipped_skills_parse_and_match_their_directories(self):
        for package in self.skill_packages():
            with self.subTest(skill=package.name):
                parsed = _parse_skill_md(package / "SKILL.md")
                self.assertEqual(parsed["name"], package.name)
                self.assertRegex(parsed["name"], SKILL_NAME_RE)
                self.assertTrue(parsed["description"])
                self.assertTrue(parsed["content"])

    def test_shipped_skills_only_reference_bundled_files(self):
        for package in self.skill_packages():
            text = (package / "SKILL.md").read_text(encoding="utf-8")
            references = set(PACKAGE_FILE_REFERENCE_RE.findall(text))
            references.update(SIBLING_DOCUMENT_RE.findall(text))
            for relative in sorted(references):
                with self.subTest(skill=package.name, reference=relative):
                    self.assertTrue((package / relative).is_file())
