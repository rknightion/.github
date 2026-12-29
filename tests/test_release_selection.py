"""Check release train selection with the workflow queries and local records."""

import json
import shlex
import subprocess
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
PREFIX = "release-please--branches--main"


def select(workflow, command, records):
    script = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    query = script.split(f"$(gh {command} list ", 1)[1].split(')"\n', 1)[0]
    args = shlex.split(query.replace("\\\n", "").replace("${PR_PREFIX}", PREFIX))
    fields = args[args.index("--json") + 1].split(",")
    rows = [{k: v for k, v in row.items() if k in fields} for row in records]
    return subprocess.check_output(
        ["jq", "-c", args[args.index("--jq") + 1]], input=json.dumps(rows), text=True
    ).strip()


class ReleaseSelectionTests(unittest.TestCase):
    def test_release_selection_keeps_one_local_request(self):
        requests = [
            {"number": 2, "headRefName": PREFIX, "isCrossRepository": True},
            {"number": 1, "headRefName": PREFIX + "--components--lib", "isCrossRepository": False},
        ]
        for workflow in ("auto-rc.yml", "fleet-release-sweep.yml"):
            with self.subTest(workflow=workflow):
                result = json.loads(select(workflow, "pr", requests))
                rows = result if isinstance(result, list) else [result]
                self.assertEqual([row["number"] for row in rows], [1])

    def test_release_selection_matches_status_title_and_author(self):
        status = {
            "number": 1,
            "title": "Release train status",
            "author": {"login": "app/github-actions"},
        }
        issues = [
            {**status, "number": 3, "author": {"login": "contributor"}},
            {**status, "number": 2, "title": "Release train status update"},
            status,
        ]
        self.assertEqual(select("fleet-release-sweep.yml", "issue", issues), "1")
