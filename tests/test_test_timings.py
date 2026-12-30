"""Run the test-timings composite action's own shell over real reports from each runner.

The fixtures in tests/fixtures/test-timings were written by `go test -json`, pytest
`--junit-xml`, vitest's junit reporter and `bun test --reporter=junit`, with host names
replaced.
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/test-timings"
FIXTURES = ROOT / "tests/fixtures/test-timings"
STEP = "    - name: Summarise the slowest tests"


def step_script():
    lines = (ACTION / "action.yml").read_text().splitlines()
    start = lines.index(STEP)
    run = next(i for i in range(start, len(lines)) if lines[i].startswith("      run: |"))
    block = []
    for line in lines[run + 1 :]:
        if line and not line.startswith("        "):
            break
        block.append(line[8:])
    return "\n".join(block) + "\n"


class TestTimings(unittest.TestCase):
    def setUp(self):
        self.assertTrue((ACTION / "action.yml").is_file(), "test-timings action is missing")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)

    def run_action(
        self,
        paths,
        top="10",
        title="Slowest tests",
        *,
        env_extra=None,
    ):
        summary = self.tmp / "summary.md"
        summary.write_text("")
        env = dict(os.environ)
        for key in (
            "RESULTS_PATH",
            "SHARD",
            "GITHUB_SHA",
            "GITHUB_OUTPUT",
            "RUNNER_TEMP",
            "RUNNER_ENVIRONMENT",
            "RUNNER_OS",
            "RUNNER_ARCH",
        ):
            env.pop(key, None)
        env.update(
            GITHUB_ACTION_PATH=str(ACTION),
            GITHUB_STEP_SUMMARY=str(summary),
            REPORT_PATHS=paths,
            TOP=top,
            TITLE=title,
        )
        if env_extra:
            env.update(env_extra)
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step_script()],
            cwd=FIXTURES,
            env=env,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout, summary.read_text()

    def names(self, summary):
        """The name column of every table row, slowest first."""
        return [
            line.split(" | ")[1].removesuffix(" |")
            for line in summary.splitlines()
            if line.startswith("| ") and line[2].isdigit()
        ]

    def test_go_json_lists_tests_and_packages(self):
        _, summary = self.run_action("go.json")
        tests, packages = summary.split("### Slowest packages")
        package = "example.test/timings"
        self.assertEqual(
            self.names(tests),
            [
                f"{package} &gt; TestSlow",
                f"{package} &gt; TestTable",
                f"{package} &gt; TestTable/slower",
                f"{package} &gt; TestTable/quick",
            ],
        )
        self.assertIn("| 0.120s |", tests)
        self.assertEqual(self.names(packages), [package])

    def test_pytest_junit(self):
        _, summary = self.run_action("pytest.xml")
        self.assertEqual(
            self.names(summary),
            ["tests.test_sample.TestGroup &gt; test_slow", "tests.test_sample &gt; test_quick"],
        )
        self.assertNotIn("Slowest packages", summary)

    def test_vitest_junit(self):
        _, summary = self.run_action("vitest.xml")
        self.assertEqual(
            self.names(summary),
            ["sample.test.ts &gt; group &gt; slow", "sample.test.ts &gt; group &gt; quick"],
        )

    def test_bun_junit(self):
        _, summary = self.run_action("bun.xml")
        self.assertEqual(
            self.names(summary),
            ["sample.test.ts &gt; group &gt; slow", "sample.test.ts &gt; group &gt; quick"],
        )

    def test_many_paths_and_top(self):
        _, summary = self.run_action("*.xml\ngo.json\n", top="3", title="Unit")
        self.assertIn("### Unit", summary)
        tests = summary.split("### Slowest packages")[0]
        self.assertEqual(len(self.names(tests)), 3)

    def test_keeps_only_ten_by_default_and_escapes_names(self):
        cases = "".join(f'<testcase name="t{i}" time="{i}"/>' for i in range(12))
        report = self.tmp / "many.xml"
        report.write_text(
            f'<testsuite>{cases}<testcase name="a|b&#10;&lt;img&gt;" time="99"/></testsuite>'
        )
        _, summary = self.run_action(str(report))
        names = self.names(summary.replace("\\|", "PIPE"))
        self.assertEqual(len(names), 10)
        self.assertEqual(names[0], "aPIPEb &lt;img&gt;")
        self.assertEqual(names[-1], "t3")

    def test_bad_or_missing_reports_never_fail(self):
        broken = self.tmp / "broken.xml"
        broken.write_text("<testsuite><testcase")
        stdout, summary = self.run_action(f"{broken}\nabsent/**/*.xml\npytest.xml")
        self.assertIn("::warning::", stdout)
        self.assertIn("test_slow", summary)
        stdout, summary = self.run_action("absent.json")
        self.assertIn("No test timings found", summary)

    def test_a_crash_in_the_summary_is_only_a_warning(self):
        stdout, _ = self.run_action("pytest.xml", top="not-a-number")
        self.assertIn("::warning::", stdout)

    def test_go_fail_then_pass_and_skip_recorded_without_output(self):
        package = "example.test/flaky"
        events = [
            {"Action": "start", "Package": package},
            {
                "Action": "output",
                "Package": package,
                "Test": "TestFlaky",
                "Output": "SECRET_GO_OUTPUT\n",
            },
            {"Action": "fail", "Package": package, "Test": "TestFlaky", "Elapsed": 0.15},
            {"Action": "pass", "Package": package, "Test": "TestFlaky", "Elapsed": 0.05},
            {
                "Action": "output",
                "Package": package,
                "Test": "TestSkipped",
                "Output": "SECRET_SKIP_OUTPUT\n",
            },
            {"Action": "skip", "Package": package, "Test": "TestSkipped", "Elapsed": 0.0},
            {
                "Action": "pass",
                "Package": package,
                "Test": "TestParam[secret_param]",
                "Elapsed": 0.01,
            },
            {"Action": "pass", "Package": package, "Elapsed": 0.25},
        ]
        report = self.tmp / "go-rerun.json"
        report.write_text("\n".join(json.dumps(e) for e in events) + "\n")
        runner_temp = self.tmp / "runner-temp"
        runner_temp.mkdir()
        github_output = self.tmp / "github-output.txt"
        github_output.write_text("")
        sha = "a" * 40
        stdout, summary = self.run_action(
            str(report),
            env_extra={
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_OUTPUT": str(github_output),
                "GITHUB_SHA": sha,
                "RUNNER_ENVIRONMENT": "github-hosted",
                "RUNNER_OS": "Linux",
                "RUNNER_ARCH": "X64",
            },
        )
        results_file = runner_temp / "test-timings-slowest-tests.json"
        self.assertTrue(results_file.is_file(), f"missing JSON results file at {results_file}")
        data = json.loads(results_file.read_text())
        self.assertEqual(data["possible_flakes"], [f"{package} > TestFlaky"])
        self.assertEqual(data["missing_reports"], [])
        self.assertEqual(
            data["results"],
            [
                {
                    "test_id": f"{package} > TestFlaky",
                    "result": "fail",
                    "attempt": 1,
                    "duration_s": 0.15,
                    "shard": None,
                    "runner_type": "github-hosted/Linux/X64",
                    "commit": sha,
                    "possible_flake": True,
                },
                {
                    "test_id": f"{package} > TestFlaky",
                    "result": "pass",
                    "attempt": 2,
                    "duration_s": 0.05,
                    "shard": None,
                    "runner_type": "github-hosted/Linux/X64",
                    "commit": sha,
                    "possible_flake": True,
                },
                {
                    "test_id": f"{package} > TestSkipped",
                    "result": "skip",
                    "attempt": 1,
                    "duration_s": 0.0,
                    "shard": None,
                    "runner_type": "github-hosted/Linux/X64",
                    "commit": sha,
                    "possible_flake": False,
                },
                {
                    "test_id": f"{package} > TestParam",
                    "result": "pass",
                    "attempt": 1,
                    "duration_s": 0.01,
                    "shard": None,
                    "runner_type": "github-hosted/Linux/X64",
                    "commit": sha,
                    "possible_flake": False,
                },
            ],
        )
        self.assertIn(f"results-path={results_file}", github_output.read_text().splitlines())
        self.assertIn("### Possible flakes", summary)
        self.assertIn(f"{package} &gt; TestFlaky", summary.split("### Possible flakes")[1])
        self.assertIn("### Skipped tests", summary)
        self.assertIn(f"{package} &gt; TestSkipped", summary.split("### Skipped tests")[1])
        slowest_section = summary.split("### Slowest packages")[0]
        self.assertNotIn("TestSkipped", slowest_section)
        for forbidden in ("SECRET_GO_OUTPUT", "SECRET_SKIP_OUTPUT", "secret_param"):
            self.assertNotIn(forbidden, summary)
            self.assertNotIn(forbidden, results_file.read_text())
            self.assertNotIn(forbidden, stdout)

    def test_junit_reruns_skips_errors_params_and_missing_reports(self):
        report = self.tmp / "junit-rerun.xml"
        report.write_text(
            "<testsuites><testsuite name='pytest'>"
            "<testcase classname='tests.test_app' name='test_flaky[tok=secret]' time='0.20'>"
            "<failure message='FAIL_MSG'>FAIL_OUTPUT</failure>"
            "<system-out>STDOUT_SECRET</system-out>"
            "<system-err>STDERR_SECRET</system-err>"
            "</testcase>"
            "<testcase classname='tests.test_app' name='test_flaky[tok=secret]' time='0.10' />"
            "<testcase classname='tests.test_app' name='test_distinct[a]' time='0.05'>"
            "<failure message='DISTINCT_FAIL'>DISTINCT_OUT</failure>"
            "</testcase>"
            "<testcase classname='tests.test_app' name='test_distinct[b]' time='0.05' />"
            "<testcase classname='tests.test_app' name='test_setup_flake' time='0.30'>"
            "<flakyError message='ERR_MSG'>ERR_OUTPUT</flakyError>"
            "</testcase>"
            "<testcase classname='tests.test_app' name='test_skipped' time='0.0'>"
            "<skipped message='SKIP_REASON'>SKIP_BODY</skipped>"
            "</testcase>"
            "</testsuite></testsuites>"
        )
        results_file = self.tmp / "out" / "results.json"
        sha = "b" * 40
        stdout, summary = self.run_action(
            f"{report}\nmissing/report.xml",
            env_extra={
                "RESULTS_PATH": str(results_file),
                "SHARD": "2/4",
                "GITHUB_SHA": sha,
                "RUNNER_ENVIRONMENT": "self-hosted",
                "RUNNER_OS": "Linux",
                "RUNNER_ARCH": "ARM64",
            },
        )
        self.assertTrue(results_file.is_file(), f"missing JSON results file at {results_file}")
        raw_json = results_file.read_text()
        data = json.loads(raw_json)
        self.assertEqual(data["missing_reports"], ["missing/report.xml"])
        self.assertEqual(
            data["possible_flakes"],
            ["tests.test_app > test_flaky", "tests.test_app > test_setup_flake"],
        )
        self.assertEqual(
            [
                (r["test_id"], r["result"], r["attempt"], r["possible_flake"])
                for r in data["results"]
            ],
            [
                ("tests.test_app > test_flaky", "fail", 1, True),
                ("tests.test_app > test_flaky", "pass", 2, True),
                ("tests.test_app > test_distinct", "fail", 1, False),
                ("tests.test_app > test_distinct", "pass", 1, False),
                ("tests.test_app > test_setup_flake", "error", 1, True),
                ("tests.test_app > test_setup_flake", "pass", 2, True),
                ("tests.test_app > test_skipped", "skip", 1, False),
            ],
        )
        self.assertTrue(all(r["shard"] == "2/4" for r in data["results"]))
        self.assertTrue(all(r["commit"] == sha for r in data["results"]))
        self.assertTrue(all(r["runner_type"] == "self-hosted/Linux/ARM64" for r in data["results"]))
        self.assertIn("::warning::", stdout)
        self.assertIn("missing/report.xml", stdout)
        self.assertIn("### Possible flakes", summary)
        self.assertIn("### Skipped tests", summary)
        self.assertIn("### Missing reports", summary)
        self.assertIn("missing/report.xml", summary.split("### Missing reports")[1])
        slowest_section = summary.split("### Possible flakes")[0]
        self.assertNotIn("test_skipped", slowest_section)
        for forbidden in (
            "tok=secret",
            "FAIL_MSG",
            "FAIL_OUTPUT",
            "STDOUT_SECRET",
            "STDERR_SECRET",
            "DISTINCT_FAIL",
            "DISTINCT_OUT",
            "ERR_MSG",
            "ERR_OUTPUT",
            "SKIP_REASON",
            "SKIP_BODY",
        ):
            self.assertNotIn(forbidden, summary)
            self.assertNotIn(forbidden, raw_json)
            self.assertNotIn(forbidden, stdout)

    def test_missing_only_report_is_shown_as_missing(self):
        runner_temp = self.tmp / "runner-temp"
        runner_temp.mkdir()
        stdout, summary = self.run_action(
            "absent.json",
            env_extra={"RUNNER_TEMP": str(runner_temp)},
        )
        self.assertIn("::warning::", stdout)
        self.assertIn("### Missing reports", summary)
        self.assertIn("absent.json", summary.split("### Missing reports")[1])
        results_file = runner_temp / "test-timings-slowest-tests.json"
        self.assertTrue(results_file.is_file(), f"missing JSON results file at {results_file}")
        data = json.loads(results_file.read_text())
        self.assertEqual(data["results"], [])
        self.assertEqual(data["missing_reports"], ["absent.json"])

    def test_failing_test_step_keeps_real_exit_status(self):
        report = self.tmp / "failed.xml"
        report.write_text(
            "<testsuite><testcase classname='pkg' name='test_boom' time='0.1'>"
            "<failure>boom</failure></testcase></testsuite>"
        )
        summary = self.tmp / "summary.md"
        summary.write_text("")
        results_file = self.tmp / "results.json"
        wrapper = (
            "status=0\n"
            "(exit 7) || status=$?\n"
            'bash --noprofile --norc -eo pipefail -c "$STEP_SCRIPT"\n'
            'exit "$status"\n'
        )
        env = dict(os.environ)
        env.update(
            GITHUB_ACTION_PATH=str(ACTION),
            GITHUB_STEP_SUMMARY=str(summary),
            REPORT_PATHS=f"{report}\nmissing.xml",
            TOP="10",
            TITLE="Slowest tests",
            RESULTS_PATH=str(results_file),
            STEP_SCRIPT=step_script(),
        )
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", wrapper],
            cwd=FIXTURES,
            env=env,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertTrue(results_file.is_file(), f"missing JSON results file at {results_file}")
        data = json.loads(results_file.read_text())
        self.assertEqual(data["results"][0]["result"], "fail")
        self.assertEqual(data["missing_reports"], ["missing.xml"])


if __name__ == "__main__":
    unittest.main()
