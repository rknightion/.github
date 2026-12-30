"""Run the finaliser against fixture publishers and a local release record."""

import json
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
FAKE_GH = """#!/bin/bash
set -eu
case "$1 $2" in
  'release view') jq . release.json ;;
  'api --method')
    test "$3 $4 $5 $6" = 'PATCH repos/owner/product/releases/42 --input -'
    jq . > patch.json
    ;;
  *) exit 2 ;;
esac
"""


class DraftRelease(unittest.TestCase):
    def publish(self, tag, *, fail=False, prefixed=""):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "gh").write_text(FAKE_GH)
            (root / "gh").chmod(0o755)
            assets = []
            results = []
            for publisher in ("binary.zip", "chart.tgz"):
                if fail and publisher == "chart.tgz":
                    results.append("failure")
                else:
                    assets.append({"name": publisher, "state": "uploaded"})
                    results.append("success")
            release = {
                "databaseId": 42,
                "tagName": tag,
                "isDraft": True,
                "isPrerelease": "-rc." in tag,
                "body": "Original notes",
                "assets": assets,
            }
            (root / "release.json").write_text(json.dumps(release))
            workflow = (WORKFLOWS / "finalise-release.yml").read_text()
            script = textwrap.dedent(workflow.split("        run: |\n")[1])
            run = subprocess.run(
                ["bash", "-c", script],
                env={
                    "PATH": f"{root}:{os.environ['PATH']}",
                    "GH_REPO": "owner/product",
                    "RESULTS": ",".join(results),
                    "TAG": tag,
                    "REGISTRY_PATHS": "registry/product\n",
                    "PREFIXED_REGISTRY_PATHS": prefixed,
                },
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            patch = root / "patch.json"
            if fail:
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("Not every publisher succeeded", run.stdout)
                self.assertFalse(patch.exists())
            else:
                self.assertEqual(run.returncode, 0, run.stderr)
                update = json.loads(patch.read_text())
                self.assertIs(update["draft"], False)
                self.assertEqual(update["prerelease"], release["isPrerelease"])
                self.assertEqual(
                    update["body"],
                    "Original notes\n\n## Artefacts\n\n- `binary.zip`\n- `chart.tgz`\n"
                    + (f"- `registry/plugin:{tag}`\n" if prefixed else "")
                    + f"- `registry/product:{tag[1:]}`",
                )

    def test_stable_release(self):
        self.publish("v1.0.0")
        self.publish("v1.0.0", fail=True)

    def test_uploads_require_a_draft_only_when_requested(self):
        for workflow, step in (
            # hygiene-allow: copied-wording selects the workflow step whose script this test runs
            ("binaries", "Attach provenance to the Release"),
            # hygiene-allow: copied-wording selects the workflow step whose script this test runs
            ("container-publish", "Attach SBOMs to the release"),
            # hygiene-allow: copied-wording selects the workflow step whose script this test runs
            ("container-publish", "Attach chart to the release"),
        ):
            script = (WORKFLOWS / f"{workflow}.yml").read_text().split(f"- name: {step}\n")[1]
            script = script.split("        run: |\n")[1].split("\n\n")[0]
            for require, draft in (("true", "true"), ("true", "false"), ("false", "false")):
                with (
                    self.subTest(step=step, require=require, draft=draft),
                    tempfile.TemporaryDirectory() as folder,
                ):
                    root = Path(folder)
                    (root / "bundle").touch()
                    (root / "gh").write_text(
                        '#!/bin/bash\ncase "$2" in\n'
                        ' view) echo "$DRAFT" ;;\n upload) touch uploaded ;;\n *) exit 2 ;;\nesac\n'
                    )
                    (root / "gh").chmod(0o755)
                    run = subprocess.run(
                        ["bash", "-c", textwrap.dedent(script)],
                        cwd=root,
                        env={
                            "PATH": f"{root}:{os.environ['PATH']}",
                            "RELEASE_TAG": "v1.0.0",
                            "GITHUB_REPOSITORY": "owner/product",
                            "PKG": "chart.tgz",
                            "IMAGE": "registry/product",
                            "BUNDLE_PATH": "bundle",
                            "CHECKSUMS_PATH": "sums",
                            "DRAFT": draft,
                            "REQUIRE_DRAFT": require,
                        },
                        check=False,
                        timeout=10,
                    )
                    allowed = require == "false" or draft == "true"
                    self.assertEqual(run.returncode == 0, allowed)
                    self.assertEqual((root / "uploaded").exists(), allowed)

    def test_complete_rc(self):
        self.publish("v1.0.0-rc.1")

    def test_prefixed_registry_path_keeps_the_leading_v(self):
        self.publish("v1.0.0-rc.1", prefixed="registry/plugin\n")

    def test_chart_failure_leaves_rc_private(self):
        self.publish("v1.0.0-rc.1", fail=True)
