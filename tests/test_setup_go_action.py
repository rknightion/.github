"""Execute the key step of the setup-go action with synthetic inputs and a stubbed `go`."""

import os
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from test_action_shell import ACTIONS, step_script

KEY_STEP = "    - name: Work out the cache keys and turn off test result caching"

GO_STUB = """#!/bin/bash
case "$2" in
  GOFLAGS) printf '%s\\n' "${GOFLAGS:-}" ;;
  GOVERSION) echo go1.99.0 ;;
  GOCACHE) echo /synthetic/build ;;
  GOMODCACHE) echo /synthetic/mod ;;
esac
"""


def lines_to_dict(text):
    """Read a GitHub environment file, including its delimited multi-line form."""
    values = {}
    lines = iter(text.splitlines())
    for line in lines:
        if "<<" in line:
            name, end = line.split("<<", 1)
            values[name] = "\n".join(iter(lambda: next(lines), end))
        else:
            name, value = line.split("=", 1)
            values[name] = value
    return values


def run_keys(vendored=None, **overrides):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        if vendored:
            (root / vendored).mkdir(parents=True)
        stub = root / "go"
        stub.write_text(GO_STUB)
        stub.chmod(0o755)
        env_file, output_file = root / "env", root / "output"
        env_file.touch()
        output_file.touch()
        env = {
            "PATH": str(root) + os.pathsep + os.environ["PATH"],
            "GITHUB_ENV": str(env_file),
            "GITHUB_OUTPUT": str(output_file),
            "RUNNER_OS": "Linux",
            "RUNNER_ARCH": "X64",
            "ImageOS": "ubuntu99",
            "SCOPE": "test",
            "SAVE": "true",
            "GO_MOD_HASH": "modhash",
            "GO_SUM_HASH": "sumhash",
            "EVENT": "push",
            "REF": "refs/heads/main",
            "DEFAULT_BRANCH": "main",
            "GO_MOD_FILE": "go.mod",
        } | overrides
        result = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-eo",
                "pipefail",
                "-c",
                step_script("setup-go", KEY_STEP),
            ],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        return (
            result,
            lines_to_dict(env_file.read_text()),
            lines_to_dict(output_file.read_text()),
        )


class SetupGoKeysTest(unittest.TestCase):
    def test_keys_name_the_platform_toolchain_scope_module_and_day(self):
        before = datetime.now(UTC).date().isoformat()
        result, _, outputs = run_keys()
        after = datetime.now(UTC).date().isoformat()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        prefix = "gobuild-Linux-X64-ubuntu99-go1.99.0-test@"
        self.assertIn(outputs["build-key"], {f"{prefix}modhash-{day}" for day in (before, after)})
        self.assertEqual(outputs["build-restore-keys"], f"{prefix}modhash-\n{prefix}")
        self.assertEqual(outputs["mod-key"], "gomod-Linux-X64-sumhash")
        self.assertEqual(outputs["gocache"], "/synthetic/build")
        self.assertEqual(outputs["gomodcache"], "/synthetic/mod")

    def test_one_scope_cannot_restore_a_longer_scope_name(self):
        short = run_keys(SCOPE="test")[2]
        longer = run_keys(SCOPE="test-race")[2]
        for restore_key in short["build-restore-keys"].splitlines():
            self.assertFalse(longer["build-key"].startswith(restore_key), restore_key)

    def test_count_is_appended_and_existing_goflags_are_kept(self):
        for flags, expected in (
            ("", "-mod=readonly -count=1"),
            ("-mod=readonly", "-mod=readonly -count=1"),
            ("-mod=vendor -tags=integration", "-mod=vendor -tags=integration -count=1"),
        ):
            with self.subTest(flags=flags):
                result, exported, _ = run_keys(GOFLAGS=flags)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(exported, {"GOFLAGS": expected})

    def test_a_vendored_module_is_left_to_go_to_select(self):
        # go picks -mod=vendor by itself; -mod=readonly would override that.
        for vendored, go_mod in (
            ("vendor", "go.mod"),
            ("tools/vendor", "tools/go.mod"),
            ("vendor", "tools/go.mod"),
        ):
            with self.subTest(vendored=vendored, go_mod=go_mod):
                result, exported, _ = run_keys(vendored=vendored, GO_MOD_FILE=go_mod)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(exported, {"GOFLAGS": "-count=1"})

    def test_only_an_opted_in_default_branch_run_saves(self):
        for overrides, expected in (
            ({}, "true"),
            ({"EVENT": "schedule"}, "true"),
            ({"EVENT": "workflow_dispatch"}, "true"),
            ({"SAVE": "false"}, "false"),
            ({"REF": "refs/heads/feature"}, "false"),
            ({"EVENT": "pull_request", "REF": "refs/pull/1/merge"}, "false"),
            ({"EVENT": "pull_request_target"}, "false"),
            ({"EVENT": "merge_group", "REF": "refs/heads/gh-readonly-queue/main/pr-1"}, "false"),
        ):
            with self.subTest(overrides=overrides):
                result, _, outputs = run_keys(**overrides)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(outputs["save"], expected)

    def test_bad_inputs_are_refused_before_anything_is_written(self):
        for overrides in (
            {"SCOPE": ""},
            {"SCOPE": "a@b"},
            {"SCOPE": "a,b"},
            {"SCOPE": "a\nb"},
            {"SAVE": "yes"},
            {"GOFLAGS": "-mod=readonly\nOTHER=1"},
        ):
            with self.subTest(overrides=overrides):
                result, exported, outputs = run_keys(**overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((exported, outputs), ({}, {}))


class SetupGoStepsTest(unittest.TestCase):
    def test_only_the_saving_path_uses_a_cache_action_that_writes(self):
        text = (ACTIONS / "setup-go/action.yml").read_text()
        self.assertIn("        cache: false\n", text)
        steps = text.split("\n    - name: ")
        writers = [step for step in steps if "uses: actions/cache@" in step]
        readers = [step for step in steps if "uses: actions/cache/restore@" in step]
        self.assertEqual((len(writers), len(readers)), (2, 2))
        for step in writers:
            self.assertIn("if: steps.keys.outputs.save == 'true'\n", step)
        for step in readers:
            self.assertIn("if: steps.keys.outputs.save != 'true'\n", step)


if __name__ == "__main__":
    unittest.main()
