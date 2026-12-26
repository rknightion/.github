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


def render(tag, *, checked_out_short_sha="", **overrides):
    context = {
        f"inputs.{name}": default == "true"
        for name, default in re.findall(
            r"^      ([\w-]+):\n        description: .*\n        type: boolean\n        default: (true|false)$",
            WORKFLOW,
            re.MULTILINE,
        )
    }
    context["inputs.release-tag"] = tag
    context["inputs.checkout-ref"] = ""
    context["steps.branch-sha.outputs.short"] = checked_out_short_sha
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
    def test_branch_sha_tags(self):
        workflow_sha = "0123456789abcdef0123456789abcdef01234567"
        tested_sha = "fedcba9876543210fedcba9876543210fedcba98"
        length = re.search(r'DOCKER_METADATA_SHORT_SHA_LENGTH: "(\d+)"', MERGE)
        assert length is not None
        workflow_short_sha = workflow_sha[: int(length[1])]

        for checkout_ref, expected in (
            ("", "main-0123456789ab"),
            ("tested-ref", "main-fedcba987654"),
        ):
            with self.subTest(checkout_ref=checkout_ref):
                tags = set()
                for line in render(
                    "", checked_out_short_sha=tested_sha[:12], **{"checkout-ref": checkout_ref}
                ).splitlines():
                    rule = dict(field.split("=", 1) for field in line.strip().split(","))
                    if rule["enable"] == "false":
                        continue
                    match rule["type"]:
                        case "ref":
                            tags.add("main")
                        case "sha" | "raw":
                            value = workflow_short_sha if rule["type"] == "sha" else rule["value"]
                            tags.add(rule["prefix"].replace("{{branch}}", "main") + value)
                        case _:
                            self.fail(f"Unexpected edge tag rule: {rule}")
                self.assertEqual(tags, {"main", expected}, f"checkout-ref={checkout_ref!r}")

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
