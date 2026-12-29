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


def run_caller(work: Path, event: dict[str, str], merge: str) -> subprocess.CompletedProcess:
    """Run the template's `run` steps up to the collector, with the event values GitHub would give."""
    dump = "puts JSON.generate(Psych.safe_load(File.read(ARGV[0])))"
    command = ["ruby", "-rjson", "-rpsych", "-e", dump, str(TEMPLATE)]
    job = json.loads(subprocess.check_output(command))["jobs"]["workflow-policy"]
    temp = work / "temp"
    temp.mkdir()
    exported = work / "github_env"
    exported.touch()
    values = {f"${{{{ {name} }}}}": value for name, value in event.items()}
    env = {**os.environ, "RUNNER_TEMP": str(temp), "GITHUB_ENV": str(exported), "GITHUB_SHA": merge}
    env.update({key: values[value] for key, value in job.get("env", {}).items()})

    for step in job["steps"]:
        if "run" not in step:
            continue
        lines = exported.read_text(encoding="utf-8").splitlines()
        env.update(dict(line.split("=", 1) for line in lines))
        step_env = {key: values[value] for key, value in step.get("env", {}).items()}
        result = subprocess.run(
            ["bash", "-e", "-c", step["run"]],
            cwd=work,
            env={**env, **step_env},
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or step["name"].startswith("Collect "):
            return result
    raise AssertionError("the template has no collector step")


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

    def merged_pull_request(self) -> tuple[dict[str, str], str]:
        """A pull request whose base branch moved after GitHub recorded its base.sha."""
        files = {
            f".github/workflow-policy/{name}": (ENGINE / name).read_text(encoding="utf-8")
            for name in ("collect.rb", "self-test")
        }
        files[DECLARATION] = json.dumps({"audited_workflows": {}, "runners": {}})
        files[".github/arbitre.yaml"] = "profile: correctness\n"
        # A pull request that runs the check holds at least the caller itself.
        files[".github/workflows/workflow-policy.yml"] = TEMPLATE.read_text(encoding="utf-8")
        recorded = commit(self.candidate, files)
        head = commit(self.candidate, {"proposed": "change\n"})
        git(self.candidate, "checkout", "--quiet", "--detach", recorded)
        moved = commit(self.candidate, {"landed": "since\n"})
        tree = git(self.candidate, "merge-tree", "--write-tree", moved, head)
        merge = git(self.candidate, "commit-tree", tree, "-p", moved, "-p", head, "-m", "Merge")
        git(self.candidate, "checkout", "--quiet", "--detach", merge)
        event = {
            "github.event.pull_request.base.sha": recorded,
            "github.event.pull_request.head.sha": head,
        }
        return event, merge

    def test_caller_accepts_a_pull_request_after_its_base_has_moved(self) -> None:
        event, merge = self.merged_pull_request()

        result = run_caller(self.work, event, merge)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_caller_refuses_a_checkout_that_is_not_the_events_merge_commit(self) -> None:
        event, merge = self.merged_pull_request()
        head = "github.event.pull_request.head.sha"
        for label, values, commit_sha in [
            ("another head", {**event, head: merge}, merge),
            ("another merge commit", event, event[head]),
        ]:
            with self.subTest(label), tempfile.TemporaryDirectory() as scratch:
                work = Path(scratch)
                (work / "candidate").symlink_to(self.candidate)

                result = run_caller(work, values, commit_sha)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Expected the pull request merge commit", result.stderr)

    def test_caller_runs_again_when_the_base_branch_changes(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")

        self.assertIn("\n    types: [opened, edited, reopened, synchronize]\n", template)
        # A skipped job counts as a passed required check, so no event may skip this one.
        self.assertNotIn("\n    if:", template)

    def test_caller_refuses_a_base_commit_that_is_not_on_the_base_branch(self) -> None:
        script = run_block("Require the base commit to be on the base branch")
        with tempfile.TemporaryDirectory() as temp:
            gh = Path(temp) / "gh"
            gh.write_text("#!/bin/sh\nprintf '%s\\n' \"$COMPARE_STATUS\"\n", encoding="utf-8")
            gh.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{temp}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_REPOSITORY": "example/repository",
                "BASE": "0" * 40,
                "BASE_REF": "main",
            }
            for status, accepted in (
                ("identical", True),
                ("ahead", True),
                ("behind", False),
                ("diverged", False),
            ):
                with self.subTest(status=status):
                    result = subprocess.run(
                        ["bash", "-e", "-c", script],
                        env={**env, "COMPARE_STATUS": status},
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_caller_keeps_the_required_check_name_and_runs_nothing_from_the_checkout(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")

        self.assertIn("\n    name: Trusted workflow lint\n", template)
        for command in ('ruby "$RUNNER_TEMP/', 'python3 -I "$RUNNER_TEMP/'):
            self.assertIn(command, template)
        self.assertNotIn("candidate/.github", template)

    def test_template_pins_arbitre_and_checks_unknown_action_input_rule(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")

        self.assertIn("ARBITRE_VERSION: '3.2.0'", template)
        self.assertIn("--profile correctness", template)
        self.assertIn("[unknown-action-input]", template)
        for key in (
            "ARBITRE_LINUX_AMD64_SHA256",
            "ARBITRE_LINUX_ARM64_SHA256",
            "ARBITRE_LINUX_AMD64_BIN_SHA256",
            "ARBITRE_LINUX_ARM64_BIN_SHA256",
        ):
            self.assertRegex(template, rf"{key}: '[0-9a-f]{{64}}'")


if __name__ == "__main__":
    unittest.main()
