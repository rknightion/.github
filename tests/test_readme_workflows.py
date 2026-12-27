"""README.md lists every reusable workflow and pins every caller snippet by SHA.

Run: python3 -m unittest discover -s tests -p 'test_*.py'
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
WORKFLOWS_DIR = ROOT / ".github" / "workflows"

WORKFLOW_CALL_RE = re.compile(r"^  workflow_call(?::|\s*$)", re.MULTILINE)
TABLE_ROW_RE = re.compile(r"^\|\s*`([^`]+\.yml)`\s*\|", re.MULTILINE)
HUB_USES_RE = re.compile(r"uses:\s*rknightion/\.github/[^\s@]+@(\S+)")


def reusable_workflows() -> list[str]:
    return sorted(
        path.name
        for path in WORKFLOWS_DIR.glob("*.yml")
        if WORKFLOW_CALL_RE.search(path.read_text(encoding="utf-8"))
    )


def readme_workflow_table_entries(readme_text: str) -> set[str]:
    section_match = re.search(
        r"^## Reusable workflows.*?(?=^## |\Z)",
        readme_text,
        re.MULTILINE | re.DOTALL,
    )
    if section_match is None:
        return set()
    return set(TABLE_ROW_RE.findall(section_match.group(0)))


class ReadmeWorkflows(unittest.TestCase):
    def test_every_reusable_workflow_is_listed_in_readme_table(self) -> None:
        readme_text = README.read_text(encoding="utf-8")
        listed = readme_workflow_table_entries(readme_text)
        missing = [name for name in reusable_workflows() if name not in listed]
        self.assertEqual(missing, [], f"Missing reusable workflows in README.md: {missing}")

    def test_no_readme_caller_snippet_uses_floating_branch_ref(self) -> None:
        readme_text = README.read_text(encoding="utf-8")
        refs = HUB_USES_RE.findall(readme_text)
        self.assertTrue(
            refs, "Expected at least one rknightion/.github caller snippet in README.md"
        )
        floating = [ref for ref in refs if ref in {"main", "master"}]
        self.assertEqual(floating, [], f"Floating branch ref(s) in README.md: {floating}")


if __name__ == "__main__":
    unittest.main()
