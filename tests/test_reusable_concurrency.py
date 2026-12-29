"""Concurrency contracts for reusable checks that must not cancel push runs."""

import re
import unittest
from pathlib import Path

from gh_expr import evaluate

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


def render_group(template: str, context: dict[str, str]) -> str:
    return re.sub(r"\$\{\{.*?\}\}", lambda match: str(evaluate(match[0], context)), template)


class ReusableConcurrencyTests(unittest.TestCase):
    def test_push_runs_have_isolated_concurrency(self):
        branch = "refs/heads/example"
        pull_ref = "refs/pull/42/merge"
        runs = (
            ("push", branch, "101", "101", False),
            ("push", branch, "102", "102", False),
            ("schedule", branch, "103", branch, True),
            ("pull_request", pull_ref, "104", pull_ref, True),
        )
        for workflow, inputs, suffix in (
            ("actionlint", {}, ""),
            ("docker-security", {}, ""),
            ("just-check", {"inputs.recipe": "check"}, "-check"),
            ("just-check", {"inputs.recipe": "lint"}, "-lint"),
            ("helm-validate", {"inputs.concurrency-suffix": ""}, ""),
            ("helm-validate", {"inputs.concurrency-suffix": "example-chart"}, "-example-chart"),
        ):
            text = (WORKFLOWS / f"{workflow}.yml").read_text(encoding="utf-8")
            match = re.search(r"^concurrency:\n((?:  .+\n)+)", text, re.MULTILINE)
            assert match is not None, f"{workflow} is missing its top-level concurrency block"
            settings = dict(line.strip().split(": ", 1) for line in match[1].splitlines())
            for event, ref, run_id, group_key, should_cancel in runs:
                context = {
                    "github.workflow": "Example CI",
                    "github.event_name": event,
                    "github.ref": ref,
                    "github.run_id": run_id,
                    **inputs,
                }
                with self.subTest(workflow=workflow, run_id=run_id, suffix=suffix, setting="group"):
                    self.assertEqual(
                        render_group(settings["group"], context),
                        f"{workflow}-Example CI-{group_key}{suffix}",
                        "Each push must have its own group; other events must use the ref",
                    )
                with self.subTest(
                    workflow=workflow, run_id=run_id, suffix=suffix, setting="cancel"
                ):
                    self.assertIs(
                        evaluate(settings["cancel-in-progress"], context),
                        should_cancel,
                        "Push runs must not cancel; non-push runs still cancel",
                    )
