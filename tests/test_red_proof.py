"""Exercise the workflow shells with actual test runners and no remote services."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/red-proof.yml"


def step(name, cwd, **inputs):
    lines = WORKFLOW.read_text().splitlines()
    start = lines.index("        run: |", lines.index(f"      - name: {name}")) + 1
    script = []
    for line in lines[start:]:
        if line and not line.startswith("          "):
            break
        script.append(line[10:])
    return subprocess.run(
        ["bash", "-eo", "pipefail", "-c", "\n".join(script)],
        cwd=cwd,
        env={**os.environ, **inputs},
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


class RedProof(unittest.TestCase):
    def test_selector_confines_paths(self):
        def select(package):
            return step(
                "Check the selector",
                ROOT,
                TARGET="work/bug",
                RUNTIME="go",
                PACKAGE=package,
                PATTERN="^TestBug$",
            )

        self.assertEqual(select("./internal/pkg").returncode, 0)
        for invalid in ["./../other", "-exec=helper", "/tmp/tests"]:
            self.assertNotEqual(select(invalid).returncode, 0)

    def test_go_requires_a_passing_test_and_preserves_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "go.mod").write_text("module example.test/proof\n")
            (project / "proof_test.go").write_text(
                'package proof\nimport "testing"\n'
                "func TestPass(t *testing.T) {}\n"
                'func TestFail(t *testing.T) { t.Fatal("wrong result") }\n'
                "func TestSkip(t *testing.T) { t.Skip() }\n"
                'func TestParent(t *testing.T) { t.Run("Child", TestSkip); t.Run("Passing", TestPass) }\n'
            )

            def run(pattern):
                return step("Run selected Go tests", project, PACKAGE=".", PATTERN=pattern)

            result = run("^TestPass$")
            self.assertEqual(result.returncode, 0, result.stderr)
            child = run("TestParent/Passing")
            self.assertEqual(child.returncode, 0, child.stderr)
            for pattern in ["TestParent/Passing/Missing", "TestAbsent|TestParent/Passing/Missing"]:
                with self.subTest(pattern=pattern):
                    missing = run(pattern)
                    self.assertNotEqual(missing.returncode, 0, missing.stdout)
            failure = run("Test(Pass|Fail)")
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("wrong result", failure.stdout)
            for pattern in ["TestMissing", "TestSkip", "TestParent/Missing", "TestParent/Child"]:
                self.assertNotEqual(run(pattern).returncode, 0)

    def test_pytest_requires_a_passing_test(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "test_example.py"
            file.write_text(
                "import pytest\n"
                "def test_ok(): pass\n"
                "def test_failure(): assert False, 'wrong result'\n"
                "def test_skipped(): pytest.skip()\n"
            )

            def run(pattern):
                return step(
                    "Run selected Python tests",
                    ROOT,
                    PACKAGE=str(file),
                    PATTERN=pattern,
                    GROUP="dev",
                    RUNNER_TEMP=directory,
                )

            result = run("test_ok")
            self.assertEqual(result.returncode, 0, result.stderr)
            failure = run("test_failure or test_ok")
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("wrong result", failure.stdout)
            for pattern in ["test_missing", "test_skipped"]:
                self.assertNotEqual(run(pattern).returncode, 0)
