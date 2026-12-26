"""Execute the binaries workflow's pre-cmd step against multi-line shell inputs.

GitHub Actions' default bash wrapper runs with errexit and pipefail, whereas an
inner `bash -c "$PRE_CMD"` resets shell options unless `-eo pipefail` is passed
explicitly. These tests extract the real `Pre-release setup` step from
`.github/workflows/binaries.yml` and run it as GitHub Actions does.
"""

import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/binaries.yml"


def pre_release_run_script() -> str:
    """Return the `run` command of the `Pre-release setup` step."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = lines.index("      - name: Pre-release setup")
    for idx in range(start + 1, len(lines)):
        line = lines[idx]
        if line.startswith("      - "):
            break
        if line.startswith("        run: |"):
            block: list[str] = []
            for body in lines[idx + 1 :]:
                if body and not body.startswith("          "):
                    break
                block.append(body[10:])
            return "\n".join(block)
        if line.startswith("        run:"):
            return line.split(":", 1)[1].strip()
    raise AssertionError("Pre-release setup step has no run command")


def run_pre_release_step(pre_cmd: str) -> subprocess.CompletedProcess[str]:
    """Run the extracted step under GitHub Actions' default bash wrapper."""
    script = pre_release_run_script()
    env = {"PATH": os.environ["PATH"], "PRE_CMD": pre_cmd}
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


class BinariesPreCmdTests(unittest.TestCase):
    def test_early_line_failure_aborts_step(self) -> None:
        result = run_pre_release_step("false\necho continued\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("continued", result.stdout)

    def test_pipeline_failure_aborts_step(self) -> None:
        result = run_pre_release_step("false | true\necho continued\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("continued", result.stdout)

    def test_explicitly_ignored_failure_and_unset_var_succeed(self) -> None:
        for pre_cmd in (
            "false || true\ntrue && echo ok\n",
            'echo "${UNSET_OPTIONAL_VAR}ok"\n',
        ):
            with self.subTest(pre_cmd=pre_cmd):
                result = run_pre_release_step(pre_cmd)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
