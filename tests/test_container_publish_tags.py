"""Render the publisher's metadata-action tag rules for a default-branch push."""

import re
import unittest
from pathlib import Path

from gh_expr import evaluate

WORKFLOW = (
    Path(__file__).resolve().parents[1] / ".github/workflows/container-publish.yml"
).read_text()
MERGE = WORKFLOW.split("\n  merge:\n", 1)[1].split("\n  helm:\n", 1)[0]
BRANCH = {"type=ref,event=branch", "type=sha,prefix={{branch}}-"}


def render(tag, **overrides):
    context = {
        f"inputs.{name}": default == "true"
        for name, default in re.findall(
            r"^      ([\w-]+):\n        description: .*\n        type: boolean\n        default: (true|false)$",
            WORKFLOW,
            re.MULTILINE,
        )
    }
    context["inputs.release-tag"] = tag
    context.update({f"inputs.{key}": value for key, value in overrides.items()})
    policy = re.search(r"^      PUBLISH_BRANCH_TAGS: (.+)$", MERGE, re.MULTILINE)
    if policy:
        context["env.PUBLISH_BRANCH_TAGS"] = str(evaluate(policy[1], context)).lower()

    def substitute(match):
        value = evaluate(match[0], context)
        return str(value).lower() if isinstance(value, bool) else value

    rules = MERGE.split("          tags: |\n", 1)[1].split("\n\n", 1)[0]
    return re.sub(r"\$\{\{ .*? \}\}", substitute, rules).replace("{{is_default_branch}}", "true")


class PublishTags(unittest.TestCase):
    def test_metadata_tag_sets(self):
        for tag in ("v1.2.3", "v1.2.3-rc.1", ""):
            release = (
                {
                    f"type=semver,pattern={pattern},value={tag}"
                    for pattern in ("{{version}}", "{{major}}.{{minor}}", "{{major}}")
                }
                if tag
                else set()
            )
            if tag == "v1.2.3":
                release.add("type=raw,value=latest")
            for inputs, branch in (
                ({}, True),
                ({"publish-branch-tags-on-prerelease": False}, tag != "v1.2.3-rc.1"),
                ({"release-only-tags": True}, not tag),
            ):
                with self.subTest(tag=tag, inputs=inputs):
                    enabled = set()
                    for line in render(tag, **inputs).splitlines():
                        rule, flag = line.strip().rsplit(",enable=", 1)
                        self.assertIn(flag, ("true", "false"))
                        if flag == "true":
                            enabled.add(rule)
                    self.assertEqual(enabled, release | BRANCH if branch else release)
