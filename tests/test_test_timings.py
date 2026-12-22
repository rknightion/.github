"""Run the test-timings composite action's own shell over real reports from each runner.

The fixtures in tests/fixtures/test-timings were written by `go test -json`, pytest
`--junit-xml`, vitest's junit reporter and `bun test --reporter=junit`, with host names
replaced.
"""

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

    def run_action(self, paths, top="10", title="Slowest tests"):
        summary = self.tmp / "summary.md"
        summary.write_text("")
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step_script()],
            cwd=FIXTURES,
            env=dict(
                os.environ,
                GITHUB_ACTION_PATH=str(ACTION),
                GITHUB_STEP_SUMMARY=str(summary),
                REPORT_PATHS=paths,
                TOP=top,
                TITLE=title,
            ),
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


if __name__ == "__main__":
    unittest.main()
