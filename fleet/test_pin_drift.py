import contextlib
import importlib.util
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location(
    "pin_drift", pathlib.Path(__file__).with_name("pin-drift.py")
)
if spec is None or spec.loader is None:
    raise ImportError("cannot load the pin-drift fixture target")
pd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pd)

SAMPLE = """\
jobs:
  a:
    uses: rknightion/.github/.github/workflows/actionlint.yml@aaaaaaaa # v1.35.0
  b:
    steps:
      - uses: rknightion/.github/.github/actions/broker-token@bbbbbbbb # v1.23.0
      - uses: rknightion/.github/.github/workflows/zizmor.yml@cccccccc
      - uses: actions/checkout@dddddddd # v7.0.1
      - uses: rknightion/.github/.github/workflows/x.yml@v1.30.2
"""


class PinDrift(unittest.TestCase):
    def test_scan_finds_only_hub_refs(self):
        refs = pd.scan(SAMPLE)
        self.assertEqual([r["version"] for r in refs], ["v1.35.0", "v1.23.0", None, "v1.30.2"])
        self.assertEqual(refs[0]["path"], ".github/workflows/actionlint.yml")

    def test_stale_reports_older_and_unreadable(self):
        old = pd.stale(pd.scan(SAMPLE), "v1.35.0")
        self.assertEqual([r["version"] for r in old], ["v1.23.0", None, "v1.30.2"])

    def test_numeric_not_lexical_compare(self):
        self.assertTrue(pd.version("v1.9.9") < pd.version("v1.10.0"))

    def test_summary_counts(self):
        rows = [{"repo": "o/a", **r} for r in pd.scan(SAMPLE)]
        text = pd.summary("v1.35.0", rows, pd.stale(rows, "v1.35.0"))
        self.assertIn("3 of 4 hub references", text)
        self.assertIn("| o/a | 3 | v1.23.0 |", text)


def fake_run(failing):
    """Stand in for the gh CLI. Paths containing a string in failing answer HTTP 503."""

    def run(cmd, **_):
        path = cmd[2]
        if any(f in path for f in failing):
            return subprocess.CompletedProcess(cmd, 1, "", "gh: Service Unavailable (HTTP 503)")
        if path.endswith("/releases/latest"):
            body = json.dumps({"tag_name": "v1.35.0"})
        elif path.endswith(".github/workflows"):
            body = json.dumps([{"name": "ci.yml", "path": ".github/workflows/ci.yml"}])
        else:
            body = "    uses: rknightion/.github/.github/workflows/x.yml@aaaaaaaa # v1.35.0\n"
        return subprocess.CompletedProcess(cmd, 0, body, "")

    return run


class FleetOwners(unittest.TestCase):
    def run_fleet(self, unavailable=None):
        def run(cmd, **kwargs):
            if cmd[1:3] == ["repo", "list"]:
                if cmd[3] == unavailable:
                    return subprocess.CompletedProcess(cmd, 1, "", "HTTP 503")
                public = {
                    "name": "shared",
                    "isArchived": False,
                    "isFork": False,
                    "visibility": "PUBLIC",
                }
                repos = [
                    public,
                    dict(public, name="archived", isArchived=True),
                    dict(public, name="fork", isFork=True),
                    dict(public, name="hidden", visibility="PRIVATE"),
                ]
                return subprocess.CompletedProcess(cmd, 0, json.dumps(repos), "")
            if cmd[2].endswith("ci.yml"):
                return subprocess.CompletedProcess(cmd, 0, SAMPLE, "")
            return fake_run([])(cmd, **kwargs)

        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "repo-settings-standard.json").write_text(
                json.dumps({"owners": {"first": {}, "second": {}}})
            )
            out, summary = root / "report.json", root / "summary.md"
            with (
                mock.patch.object(pd, "__file__", str(root / "pin-drift.py")),
                mock.patch.object(pd.subprocess, "run", run),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = pd.main(["--out", str(out), "--summary", str(summary)])
            return code, json.loads(out.read_text()), summary.read_text()

    def test_scans_public_callers_for_each_declared_owner(self):
        code, data, text = self.run_fleet()
        self.assertEqual(code, 0)
        self.assertEqual(data["references"], 8)
        self.assertEqual({r["repo"] for r in data["stale"]}, {"first/shared", "second/shared"})
        self.assertIn("| second/shared | 3 |", text)

    def test_failed_owner_listing_keeps_other_results_but_fails(self):
        code, data, text = self.run_fleet(unavailable="first")
        self.assertEqual(code, 1)
        self.assertEqual(data["fetch_failures"][0]["repo"], "first")
        self.assertEqual(data["fetch_failures"][0]["status"], "HTTP 503")
        self.assertEqual({r["repo"] for r in data["stale"]}, {"second/shared"})
        self.assertIn("INCOMPLETE", text)


class FetchFailures(unittest.TestCase):
    def run_main(self, failing):
        with tempfile.TemporaryDirectory() as d:
            out, summ = pathlib.Path(d, "o.json"), pathlib.Path(d, "s.md")
            pathlib.Path(d, "repo-settings-standard.json").write_text(
                json.dumps({"owners": {pd.HUB.split("/")[0]: {}}})
            )
            with (
                mock.patch.object(pd.subprocess, "run", fake_run(failing)),
                mock.patch.object(pd, "__file__", str(pathlib.Path(d, "pin-drift.py"))),
                mock.patch.object(pd, "repos", return_value=["a", "b"]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = pd.main(["--out", str(out), "--summary", str(summ)])
            return code, json.loads(out.read_text()), summ.read_text()

    def test_clean_run_exits_zero(self):
        code, data, text = self.run_main([])
        self.assertEqual(code, 0)
        self.assertEqual(data["fetch_failures"], [])
        self.assertNotIn("INCOMPLETE", text)

    def test_failed_content_fetch_is_not_a_clean_report(self):
        code, data, text = self.run_main(["repos/rknightion/b/contents/"])
        self.assertNotEqual(code, 0)
        self.assertEqual([f["repo"] for f in data["fetch_failures"]], ["rknightion/b"])
        self.assertIn("unreadable (fetch failed: HTTP 503)", text)
        self.assertIn("INCOMPLETE", text)

    def test_missing_workflows_directory_is_not_a_failure(self):
        def run(cmd, **kw):
            if cmd[2].endswith(".github/workflows") and "/a/" in cmd[2]:
                return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)")
            return fake_run([])(cmd, **kw)

        with mock.patch.object(pd.subprocess, "run", run):
            rows, failures = pd.collect("first/a")
        self.assertEqual((rows, failures), ([], []))


if __name__ == "__main__":
    unittest.main()
