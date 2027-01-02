"""Keep the scanner pins and diagnostic lock in step with the lint toolchain."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ZizmorPinsTest(unittest.TestCase):
    def pin(self, path: str, pattern: str) -> str:
        pins = re.findall(pattern, (ROOT / path).read_text(), re.MULTILINE)
        self.assertEqual(len(pins), 1, f"{path} must declare one literal Zizmor pin")
        return pins[0]

    def setUp(self):
        self.local_pin = self.pin("justfile", r'^zizmor_version := "([0-9.]+)"$')

    def test_cloud_zizmor_matches_justfile(self):
        cloud_pin = self.pin(
            "scripts/cloud-environment-setup.sh", r'^readonly ZIZMOR_VERSION="([0-9.]+)"$'
        )
        self.assertEqual(cloud_pin, self.local_pin, "cloud zizmor must match justfile")

    def test_zizmor_workflow_versions_match_justfile(self):
        action_version = (
            r"^        uses: zizmorcore/zizmor-action@[^\n]+\n"
            r"        with:\n          version: ([0-9.]+)$"
        )
        for path, pattern in (
            (".github/workflows/zizmor.yml", r"^      ZIZMOR_VERSION: '([0-9.]+)'$"),
            (".github/workflows/pr-metadata.yml", action_version),
            ("docs/workflow-policy/workflow-policy.yml", action_version),
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    self.pin(path, pattern), self.local_pin, f"{path} must match justfile"
                )

    def test_zizmor_diagnostic_lock_uses_the_action_commit(self):
        workflow = ".github/workflows/zizmor.yml"
        action_sha = self.pin(workflow, r"^[ ]+uses: zizmorcore/zizmor-action@([0-9a-f]{40}) ")
        lock_sha = self.pin(
            workflow,
            r"https://raw\.githubusercontent\.com/zizmorcore/zizmor-action/([0-9a-f]{40})/"
            r"support/locks/zizmor-\$ZIZMOR_VERSION\.tsv",
        )
        self.assertEqual(lock_sha, action_sha, "both paths must install from the same wheel lock")
