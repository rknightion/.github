"""Concurrency contracts for reusable checks that must not cancel push runs."""

import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


class ReusableConcurrencyTests(unittest.TestCase):
    def test_push_runs_have_isolated_concurrency(self):
        for workflow, suffix in (
            ("actionlint", ""),
            ("just-check", "-${{ inputs.recipe }}"),
            (
                "helm-validate",
                "${{ inputs.concurrency-suffix && format('-{0}', inputs.concurrency-suffix) || '' }}",
            ),
            ("docker-security", ""),
        ):
            text = (WORKFLOWS / f"{workflow}.yml").read_text(encoding="utf-8")
            match = re.search(r"^concurrency:\n((?:  .+\n)+)", text, re.MULTILINE)
            assert match is not None, f"{workflow} is missing its top-level concurrency block"
            lines = match[1].splitlines()
            with self.subTest(workflow=workflow, setting="group"):
                self.assertIn(
                    f"  group: {workflow}-${{{{ github.workflow }}}}-"
                    "${{ github.event_name == 'push' && github.run_id || github.ref }}"
                    f"{suffix}",
                    lines,
                    "Each push must have its own group; other events must use the ref",
                )
            with self.subTest(workflow=workflow, setting="cancel-in-progress"):
                self.assertIn(
                    "  cancel-in-progress: ${{ github.event_name != 'push' }}",
                    lines,
                    "Push runs must not cancel an in-progress run",
                )
