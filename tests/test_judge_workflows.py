"""Structural tests for the reusable pull request judges (ac-evidence.yml, privacy-sweep.yml).

A judge runs pinned code from this repository against a pull request's tree. These tests read the
workflow text (stdlib only, no YAML library) and execute the embedded guard shell, so they prove
that a non-pull_request event fails instead of skipping, and that the pull request tree and the
judge checkout are siblings: neither directory lies inside the other, so nothing the pull request
commits (a file or a symlink) can land on or redirect the judge.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def steps(workflow):
    """Return [(name, block lines)] for every step of the single job in a workflow file."""
    lines = (ROOT / ".github/workflows" / workflow).read_text().splitlines()
    out = []
    for line in lines:
        m = re.match(r"^      - name: (.*)$", line)
        if m:
            out.append((m.group(1), []))
        elif out and (line.startswith("        ") or not line.strip()):
            out[-1][1].append(line)
        elif out and not line.startswith("      "):
            break
    return out


def field(block, key):
    for line in block:
        m = re.match(rf"^\s+{re.escape(key)}: (.*)$", line)
        if m:
            return m.group(1).strip()
    return None


def run_block(block):
    single = field(block, "run")
    if single is not None and single != "|":
        return single
    start = next(i for i, line in enumerate(block) if re.match(r"^\s+run: \|$", line)) + 1
    body = []
    for line in block[start:]:
        if line and not line.startswith("          "):
            break
        body.append(line[10:])
    return "\n".join(body)


def job_header(workflow):
    """The job-level keys (lines indented four spaces) before the first step."""
    lines = (ROOT / ".github/workflows" / workflow).read_text().splitlines()
    start = lines.index("jobs:")
    out = []
    for line in lines[start + 1 :]:
        if line.strip() == "steps:":
            break
        out.append(line)
    return out


def checkouts(workflow):
    return [
        (name, block)
        for name, block in steps(workflow)
        if any("uses: actions/checkout@" in line for line in block)
    ]


def nested(a, b):
    a, b = PurePosixPath(a or "."), PurePosixPath(b or ".")
    return a == b or a in b.parents or b in a.parents or str(a) == "." or str(b) == "."


# The mixin runs only with TestCase. It must not be discovered on its own.
if TYPE_CHECKING:
    JudgeMixinBase = unittest.TestCase
else:
    JudgeMixinBase = object


class JudgeLayout(JudgeMixinBase):
    workflow = None
    guard_step = None

    def guard(self, event):
        block = dict(steps(self.workflow))[self.guard_step]
        env = {
            **os.environ,
            "EVENT_NAME": event,
            "GITHUB_EVENT_NAME": event,
            "PR_NUMBER": "7",
            "PR_HEAD_SHA": SHA,
            "BASE_SHA": SHA,
            "HEAD_SHA": SHA,
            "JOB_WORKFLOW_SHA": SHA,
        }
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", run_block(block)],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            stdin=subprocess.DEVNULL,
        )

    def test_job_is_never_skipped_by_an_event_condition(self):
        # A skipped job reports success to a required check, so the job must run and fail instead.
        self.assertFalse(
            [line for line in job_header(self.workflow) if re.match(r"^    if:", line)]
        )

    def test_guard_is_the_first_step(self):
        names = [name for name, _ in steps(self.workflow)]
        self.assertEqual(names.index(self.guard_step), 0, names)

    def test_non_pull_request_event_fails(self):
        for event in ("push", "pull_request_target", "workflow_dispatch", "merge_group"):
            done = self.guard(event)
            self.assertEqual(done.returncode, 1, (event, done.stdout, done.stderr))
            self.assertIn("::error", done.stdout)

    def test_pull_request_event_passes_the_guard(self):
        done = self.guard("pull_request")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_pull_request_tree_and_judge_are_siblings(self):
        found = checkouts(self.workflow)
        head = [field(b, "path") for _, b in found if field(b, "repository") is None]
        judge = [
            field(b, "path") for _, b in found if field(b, "repository") == "rknightion/.github"
        ]
        self.assertEqual(len(head), 1, found)
        self.assertEqual(len(judge), 1, found)
        self.assertFalse(nested(head[0], judge[0]), (head[0], judge[0]))

    def test_judge_runs_from_its_own_checkout(self):
        judge = next(
            field(b, "path") for _, b in checkouts(self.workflow) if field(b, "repository")
        )
        last = steps(self.workflow)[-1][1]
        self.assertIn(judge + "/", run_block(last))


class AcEvidenceLayoutTest(JudgeLayout, unittest.TestCase):
    workflow = "ac-evidence.yml"
    guard_step = "Refuse anything but a pull request"

    def test_checker_is_told_where_the_pull_request_tree_is(self):
        head = next(
            field(b, "path") for _, b in checkouts(self.workflow) if field(b, "repository") is None
        )
        last = steps(self.workflow)[-1][1]
        self.assertIsNotNone(head)
        self.assertEqual(field(last, "AC_EVIDENCE_TREE"), head)

    def test_checker_is_given_the_external_issue_repos_input(self):
        last = steps(self.workflow)[-1][1]
        self.assertEqual(
            field(last, "AC_EVIDENCE_EXTERNAL_ISSUE_REPOS"), "${{ inputs.external-issue-repos }}"
        )


class AcEvidenceForkTest(unittest.TestCase):
    """Fork pull requests are exempt from acceptance evidence; same-repository ones are not."""

    def scope(self, head_repo):
        block = dict(steps("ac-evidence.yml"))["Skip when nothing is enforced"]
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp) / "gh"
            gh.write_text("#!/bin/sh\necho 'Closes #1'\n")
            gh.chmod(0o755)
            output = Path(tmp) / "output"
            env = {
                **os.environ,
                "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
                "GITHUB_OUTPUT": str(output),
                "REPO": "example-org/project",
                "HEAD_REPO": head_repo,
                "PR_NUMBER": "7",
                "ENFORCE_ALL": "true",
            }
            subprocess.run(
                ["bash", "-euo", "pipefail", "-c", run_block(block)],
                env=env,
                capture_output=True,
                timeout=30,
                check=True,
                stdin=subprocess.DEVNULL,
            )
            return output.read_text().strip()

    def test_fork_pull_request_is_skipped(self):
        self.assertEqual(self.scope("someone/project"), "skip=true")

    def test_deleted_fork_is_skipped(self):
        self.assertEqual(self.scope(""), "skip=true")

    def test_same_repository_pull_request_is_checked(self):
        self.assertEqual(self.scope("example-org/project"), "skip=false")

    def test_both_judges_are_told_the_head_repository(self):
        expected = "github.event.pull_request.head.repo.full_name"
        scope = dict(steps("ac-evidence.yml"))["Skip when nothing is enforced"]
        self.assertEqual(field(scope, "HEAD_REPO"), "${{ " + expected + " }}")
        packed = (ROOT / ".github/workflows/pr-metadata.yml").read_text()
        self.assertEqual(packed.count(expected + " == github.repository"), 2)


class PrivacySweepLayoutTest(JudgeLayout, unittest.TestCase):
    workflow = "privacy-sweep.yml"
    guard_step = "Refuse anything but a pull request with well-formed commits"

    def test_sweep_runs_inside_the_pull_request_tree(self):
        head = next(
            field(b, "path") for _, b in checkouts(self.workflow) if field(b, "repository") is None
        )
        last = steps(self.workflow)[-1][1]
        self.assertIsNotNone(head)
        self.assertEqual(field(last, "working-directory"), head)

    def test_sets_up_python_3_15_before_sweep(self):
        workflow_steps = steps(self.workflow)
        names = [name for name, _ in workflow_steps]
        setup_index = names.index("Set up Python")
        self.assertLess(setup_index, len(workflow_steps) - 1)
        setup_block = workflow_steps[setup_index][1]
        self.assertRegex(
            field(setup_block, "uses") or "",
            r"^actions/setup-python@[0-9a-f]{40}(?:\s+#.*)?$",
        )
        self.assertEqual((field(setup_block, "python-version") or "").strip("'\""), "3.15")

    def test_sweep_step_fails_closed_below_python_3_15(self):
        sweep_block = steps(self.workflow)[-1][1]
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_python = bin_dir / "python3"
            fake_python.write_text("#!/bin/sh\nexit 1\n")
            fake_python.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
                "BASE_SHA": SHA,
                "HEAD_SHA": SHA,
                "STRICT_ADDRESSES": "false",
            }
            done = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", run_block(sweep_block)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("::error", done.stdout)
            self.assertIn("3.15", done.stdout)


class PrMetadataPythonSetupTest(unittest.TestCase):
    workflow = "pr-metadata.yml"

    def test_sets_up_and_verifies_python_3_15_before_python_steps(self):
        workflow_steps = steps(self.workflow)
        names = [name for name, _ in workflow_steps]
        by_name = dict(workflow_steps)
        setup_idx = names.index("Set up Python")
        verify_idx = names.index("Require Python 3.15")
        self.assertLess(setup_idx, verify_idx)

        setup_block = by_name["Set up Python"]
        self.assertEqual(field(setup_block, "id"), "python")
        self.assertRegex(
            field(setup_block, "uses") or "",
            r"^actions/setup-python@[0-9a-f]{40}(?:\s+#.*)?$",
        )
        self.assertEqual((field(setup_block, "python-version") or "").strip("'\""), "3.15")

        verify_block = by_name["Require Python 3.15"]
        self.assertEqual(field(verify_block, "id"), "python_version")

        python_step_indices = [
            i
            for i, (name, block) in enumerate(workflow_steps)
            if field(block, "id") in ("paths", "zizmor_config")
            or name in ("Check repository hygiene", "Run Zizmor")
            or "privacy.sh" in (field(block, "run") or "")
        ]
        self.assertEqual(len(python_step_indices), 5, names)
        for idx in python_step_indices:
            self.assertLess(verify_idx, idx, (names[verify_idx], names[idx]))

        self.assertNotIn("Set up Python for Zizmor", names)
        self.assertNotIn("Check for pip", names)

    def test_python_setup_condition_and_downstream_gates(self):
        workflow_steps = steps(self.workflow)
        by_name = dict(workflow_steps)
        setup_if = field(by_name["Set up Python"], "if") or ""
        for token in (
            "steps.validate.outcome == 'success'",
            "inputs.check-privacy",
            "inputs.check-repo-hygiene",
            "inputs.check-dependency-review",
            "inputs.check-zizmor",
            "inputs.check-actionlint && inputs.skip-actionlint-without-workflow-changes",
        ):
            self.assertIn(token, setup_if)

        dep_block = by_name["Run dependency review"]
        self.assertRegex(
            field(dep_block, "uses") or "",
            r"^actions/dependency-review-action@[0-9a-f]{40}(?:\s+#.*)?$",
        )
        self.assertEqual(field(dep_block, "comment-summary-in-pr"), "never")
        self.assertEqual(field(dep_block, "fail-on-severity"), "high")
        dep_if = field(dep_block, "if") or ""
        self.assertIn("inputs.check-dependency-review", dep_if)
        self.assertIn("steps.paths.outputs.skip-dependency-review != 'true'", dep_if)

        verify_if = field(by_name["Require Python 3.15"], "if") or ""
        self.assertIn("steps.python.outcome == 'success'", verify_if)

        for name, block in workflow_steps:
            if (
                field(block, "id") in ("paths", "zizmor_config")
                or name == "Check repository hygiene"
                or "privacy.sh" in (field(block, "run") or "")
            ):
                step_if = field(block, "if") or ""
                self.assertIn("steps.python_version.outcome == 'success'", step_if, name)

    def test_pr_metadata_shares_one_caller_checkout(self):
        header = "\n".join(job_header(self.workflow))
        self.assertNotIn(": write", header)
        for perm in ("contents: read", "issues: read", "pull-requests: read"):
            self.assertIn(perm, header)

        found = checkouts(self.workflow)
        caller = [field(b, "path") for _, b in found if field(b, "repository") is None]
        judge = [
            field(b, "path") for _, b in found if field(b, "repository") == "rknightion/.github"
        ]
        self.assertEqual(caller, ["head"], found)
        self.assertEqual(judge, ["judge"], found)
        self.assertFalse(nested(caller[0], judge[0]), (caller[0], judge[0]))

        by_name = dict(steps(self.workflow))
        head_block = next(b for _, b in found if field(b, "repository") is None)
        head_if = field(head_block, "if") or ""
        for flag in (
            "inputs.check-acceptance",
            "inputs.check-privacy",
            "inputs.check-repo-hygiene",
            "inputs.check-dependency-review",
            "inputs.check-actionlint",
            "inputs.check-zizmor",
        ):
            self.assertIn(flag, head_if)

        actionlint_block = by_name["Run actionlint"]
        self.assertEqual(field(actionlint_block, "working-directory"), "head")
        self.assertIn("steps.head.outcome == 'success'", field(actionlint_block, "if") or "")

        zizmor_cfg_block = by_name["Select the Zizmor policy"]
        self.assertIn("zizmor-config head", field(zizmor_cfg_block, "run") or "")
        self.assertIn("steps.head.outcome == 'success'", field(zizmor_cfg_block, "if") or "")

        zizmor_block = by_name["Run Zizmor"]
        self.assertEqual(field(zizmor_block, "inputs"), "head")

    def test_require_python_3_15_and_privacy_sh_fail_closed_below_3_15(self):
        verify_script = run_block(dict(steps(self.workflow))["Require Python 3.15"])
        privacy_script = ROOT / "scripts/pr-metadata/privacy.sh"
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_python = bin_dir / "python3"
            fake_python.write_text("#!/bin/sh\nexit 1\n")
            fake_python.chmod(0o755)
            env_old = {
                **os.environ,
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
                "BASE_SHA": SHA,
                "HEAD_SHA": SHA,
                "STRICT_ADDRESSES": "false",
            }
            for label, cmd in (
                ("workflow", ["bash", "-euo", "pipefail", "-c", verify_script]),
                ("privacy.sh", ["bash", str(privacy_script)]),
            ):
                with self.subTest(label=label):
                    done = subprocess.run(
                        cmd,
                        cwd=tmp,
                        env=env_old,
                        capture_output=True,
                        text=True,
                        timeout=30,
                        check=False,
                        stdin=subprocess.DEVNULL,
                    )
                    self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                    self.assertIn("::error", done.stdout)
                    self.assertIn("3.15", done.stdout)

            ok_bin = Path(tmp) / "ok-bin"
            ok_bin.mkdir()
            (ok_bin / "python3").symlink_to(sys.executable)
            env_ok = {**os.environ, "PATH": f"{ok_bin}{os.pathsep}{os.environ['PATH']}"}
            done_ok = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", verify_script],
                cwd=tmp,
                env=env_ok,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            self.assertEqual(done_ok.returncode, 0, done_ok.stdout + done_ok.stderr)


if __name__ == "__main__":
    unittest.main()
