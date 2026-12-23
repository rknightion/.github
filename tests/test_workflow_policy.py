"""The vended workflow policy: the engine's own cases, and the caller that reads it from the base."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "vended" / "workflow-policy"
TEMPLATE = ROOT / "docs" / "workflow-policy" / "workflow-policy.yml"
DECLARATION = ".github/workflow-policy/policy.json"
# One of each shape a repository declares: a fixed image, a matrix and a manually run workflow.
RUNNERS = {
    ".github/workflows/ci.yml": {
        "darwin": "xcode-27",
        "native": "ubuntu-24.04-arm",
        "matrix": {
            "matrix": {
                "include": [
                    {"arch": "amd64", "runner": "ubuntu-24.04"},
                    {"arch": "arm64", "runner": "ubuntu-24.04-arm"},
                ]
            }
        },
    },
    ".github/workflows/red-proof.yml": {"red-proof": "macos-26"},
}


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid"]
    command = ["git", "-C", str(repo), *identity, *args]
    return subprocess.check_output(command, text=True).strip()


def commit(repo: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "--allow-empty", "-m", "Fixture")
    return git(repo, "rev-parse", "HEAD")


def run_block(step: str) -> str:
    """The `run: |` script of the template's step of that name."""
    body = TEMPLATE.read_text(encoding="utf-8").split(f"- name: {step}\n", 1)[1]
    lines = body.split("run: |\n", 1)[1].splitlines()
    end = next(
        (i for i, line in enumerate(lines) if line and len(line) - len(line.lstrip()) < 10), None
    )
    return textwrap.dedent("\n".join(lines[:end]))


class WorkflowPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)
        self.candidate = self.work / "candidate"
        self.candidate.mkdir()
        git(self.candidate, "init", "--quiet", "--template=")

    def test_engine_cases_hold_with_every_shape_of_declaration(self) -> None:
        policy = {"audited_workflows": {}, "runners": RUNNERS}
        base = commit(self.candidate, {DECLARATION: json.dumps(policy)})

        result = subprocess.run(
            [sys.executable, "-I", ENGINE / "self-test"],
            cwd=self.work,
            env={**os.environ, "BASE": base},
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path, jobs in RUNNERS.items():
            for job in jobs:
                self.assertIn(f"declared runner: {path} {job}: passed", result.stdout)

    def test_engine_refuses_a_repository_without_its_policy_file(self) -> None:
        base = commit(self.candidate, {".github/workflows/ci.yml": "on: push\njobs: {}\n"})
        commit(self.candidate, {DECLARATION: "{}"})

        result = subprocess.run(
            ["ruby", ENGINE / "collect.rb"],
            cwd=self.work,
            env={**os.environ, "BASE": base},
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"Missing {DECLARATION} on the base branch", result.stderr)

    def test_caller_takes_the_engine_from_the_base_commit(self) -> None:
        names = ("collect.rb", "self-test")
        base = commit(
            self.candidate, {f".github/workflow-policy/{name}": f"base {name}\n" for name in names}
        )
        commit(self.candidate, {f".github/workflow-policy/{name}": "changed\n" for name in names})
        temp = self.work / "temp"
        temp.mkdir()

        subprocess.run(
            ["bash", "-c", run_block("Read the policy engine from the base commit")],
            cwd=self.work,
            env={**os.environ, "BASE": base, "RUNNER_TEMP": str(temp)},
            check=True,
        )

        for name in names:
            self.assertEqual((temp / "workflow-policy" / name).read_text("utf-8"), f"base {name}\n")

    def test_caller_keeps_the_required_check_name_and_runs_nothing_from_the_checkout(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")

        self.assertIn("\n    name: Trusted workflow lint\n", template)
        for command in ('ruby "$RUNNER_TEMP/', 'python3 -I "$RUNNER_TEMP/'):
            self.assertIn(command, template)
        self.assertNotIn("candidate/.github", template)


if __name__ == "__main__":
    unittest.main()
