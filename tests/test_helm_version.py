"""Both reusable Helm jobs install a fixed version rather than resolving latest."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HelmVersionTests(unittest.TestCase):
    def test_helm_version_is_pinned_and_tracked(self):
        managers = json.loads((ROOT / "renovate.json").read_text())["customManagers"]
        for workflow in ("helm-validate", "container-publish"):
            path = f".github/workflows/{workflow}.yml"
            with self.subTest(workflow=workflow):
                text = (ROOT / path).read_text()
                pin = re.search(r"^      helm-version:\n((?:^        .+\n)+)", text, re.MULTILINE)
                if pin is None:
                    self.fail(f"{workflow} does not declare a helm-version input")
                default = re.search(r'^        default: "(v\d+\.\d+\.\d+)"$', pin[1], re.MULTILINE)
                if default is None:
                    self.fail(f"{workflow} does not default to a fixed Helm release")
                setup = re.search(
                    r"^        uses: azure/setup-helm@.+\n((?:^        .+\n)*)", text, re.MULTILINE
                )
                if setup is None:
                    self.fail(f"{workflow} does not set up Helm")
                self.assertRegex(
                    setup[1], r"(?m)^          version: \$\{\{ inputs\.helm-version \}\}$"
                )

                updates = [
                    match.groupdict()
                    for manager in managers
                    if any(
                        re.search(pattern[1:-1], path) for pattern in manager["managerFilePatterns"]
                    )
                    for pattern in manager["matchStrings"]
                    # Translate Renovate's RE2 named captures to Python's syntax.
                    for match in re.finditer(re.sub(r"\(\?<(\w+)>", r"(?P<\1>", pattern), pin[1])
                ]
                self.assertIn(
                    {
                        "datasource": "github-releases",
                        "depName": "helm/helm",
                        "currentValue": default[1],
                    },
                    updates,
                )
