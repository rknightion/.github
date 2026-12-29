"""Keep the cloud scanner in step with the repository's lint toolchain."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ZizmorPinsTest(unittest.TestCase):
    def test_cloud_zizmor_matches_justfile(self):
        justfile = (ROOT / "justfile").read_text()
        cloud_setup = (ROOT / "scripts/cloud-environment-setup.sh").read_text()
        (local_pin,) = re.findall(r'^zizmor_version := "([0-9.]+)"$', justfile, re.MULTILINE)
        (cloud_pin,) = re.findall(
            r'^readonly ZIZMOR_VERSION="([0-9.]+)"$', cloud_setup, re.MULTILINE
        )
        self.assertEqual(cloud_pin, local_pin, "cloud zizmor must match justfile")
