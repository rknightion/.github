"""Exercise the reusable's extensionless Python preparation without CodeQL or the network."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from gh_expr import evaluate
from test_codeql_extra_paths_ignore import (
    parse_github_output,
    parse_workflow_inputs,
    parse_workflow_steps,
)


def run_step(step, root, **env):
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=root,
        env={"PATH": os.environ["PATH"], **env},
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )


class CodeqlPythonExtraPaths(unittest.TestCase):
    def setUp(self):
        self.steps = parse_workflow_steps()
        self.validate = self.require_step("python-paths")
        self.prepare = self.require_step("python-copies")
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def require_step(self, step_id):
        for step in self.steps:
            if step.get("id") == step_id:
                return step
        self.fail(f"missing step {step_id}")

    def git(self, *args):
        subprocess.run(
            ["git", *args],
            cwd=self.root,
            env={
                "PATH": os.environ["PATH"],
                "HOME": str(self.root),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
            capture_output=True,
            check=True,
            timeout=20,
        )

    def checkout_fixture(self):
        self.git("init", "-q")
        self.git("add", "--all")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture", "commit", "-qm", "fixture")

    def validated_paths(self, names):
        output = self.root / "output"
        result = run_step(
            self.validate,
            self.root,
            PYTHON_EXTRA_PATHS=json.dumps(names),
            GITHUB_OUTPUT=str(output),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return parse_github_output(output.read_text())["paths"]

    def test_input_is_optional_and_preparation_is_only_before_python_init(self):
        entry = parse_workflow_inputs()["python-extra-paths"]
        self.assertEqual(entry["type"], "string")
        self.assertEqual(entry["required"], "false")
        self.assertEqual(entry["default"], '""')
        scope = next(step for step in self.steps if step.get("id") == "scope")
        checkout = next(step for step in self.steps if step["name"] == "Checkout repository")
        init = next(step for step in self.steps if step["name"] == "Initialize CodeQL")
        indices = [
            self.steps.index(s) for s in (self.validate, scope, checkout, self.prepare, init)
        ]
        self.assertEqual(indices, sorted(indices))
        self.assertEqual(
            self.validate["env"]["PYTHON_EXTRA_PATHS"], "${{ inputs.python-extra-paths }}"
        )
        for step in (scope, self.prepare):
            self.assertEqual(
                step["env"]["PYTHON_EXTRA_PATHS"], "${{ steps.python-paths.outputs.paths }}"
            )
        paths = '["tools/runner"]'
        for language, raw, analyze, expected in (
            ("python", paths, "true", True),
            ("python", paths, "false", False),
            ("python", "", "true", False),
            ("python", "[]", "true", False),
            ("actions", paths, "true", False),
        ):
            with self.subTest(language=language, raw=raw, analyze=analyze):
                ctx = {
                    "matrix.language": language,
                    "inputs.python-extra-paths": raw,
                    "steps.scope.outputs.analyze": analyze,
                    "steps.python-paths.outputs.paths": raw,
                }
                self.assertEqual(bool(evaluate(self.prepare["if"], ctx)), expected)
                self.assertEqual(
                    bool(evaluate(self.validate["if"], ctx)), language == "python" and bool(raw)
                )

    def test_copies_are_byte_exact_regular_siblings_without_editing_launchers(self):
        (self.root / "tools").mkdir()
        files = {"tools/runner": b'#!/bin/sh\n""":\nexit 0\n":"""\nprint(1)\n', "worker": b"pass\n"}
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        launcher = self.root / "tools/runner"
        launcher.chmod(0o755)
        self.checkout_fixture()
        (self.root / "json.py").write_text('raise RuntimeError("caller module imported")\n')
        paths = self.validated_paths(list(files))
        result = run_step(self.prepare, self.root, PYTHON_EXTRA_PATHS=paths)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, data in files.items():
            source = self.root / name
            copy = self.root / f"{name}.py"
            self.assertEqual(source.read_bytes(), data)
            self.assertEqual(copy.read_bytes(), data)
            self.assertFalse(copy.is_symlink())
        self.assertEqual(launcher.stat().st_mode & 0o777, 0o755)
        self.git("diff", "--exit-code", "HEAD", "--")

    def test_invalid_path_lists_fail_before_the_scope_decision(self):
        for raw in (
            "not json",
            '"tool"',
            *map(
                json.dumps,
                (
                    [1],
                    [""],
                    ["../tool"],
                    ["/tool"],
                    ["a//tool"],
                    ["a/./tool"],
                    [".git/config"],
                    ["a\\tool"],
                    ["a/*"],
                    ["tool.py"],
                    ["a\ntool"],
                    ["tool", "tool"],
                ),
            ),
        ):
            with self.subTest(raw=raw):
                output = self.root / "output"
                result = run_step(
                    self.validate, self.root, PYTHON_EXTRA_PATHS=raw, GITHUB_OUTPUT=str(output)
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("python-extra-paths", result.stderr)
                self.assertFalse(output.exists())

    def test_unsafe_sources_or_destinations_do_not_create_copies(self):
        (self.root / "safe").write_text("pass\n")
        (self.root / "collision").write_text("pass\n")
        (self.root / "collision.py").write_text("existing = True\n")
        (self.root / "shadow").write_text("pass\n")
        (self.root / "shadow.py").mkdir()
        (self.root / "shadow.py/child").touch()
        (self.root / "dangling").write_text("pass\n")
        (self.root / "link").symlink_to("safe")
        (self.root / "tools").mkdir()
        (self.root / "tools/worker").write_text("pass\n")
        self.checkout_fixture()
        (self.root / "shadow.py").rename(self.root / "moved")
        (self.root / "dangling.py").symlink_to("absent")
        (self.root / "untracked").write_text("pass\n")
        (self.root / "tools").rename(self.root / "redirected")
        (self.root / "tools").symlink_to("redirected", target_is_directory=True)
        for name in (
            "untracked",
            "absent",
            "redirected",
            "link",
            "tools/worker",
            "collision",
            "shadow",
            "dangling",
        ):
            with self.subTest(name=name):
                paths = self.validated_paths(["safe", name])
                result = run_step(self.prepare, self.root, PYTHON_EXTRA_PATHS=paths)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("python-extra-paths", result.stderr)
                self.assertFalse((self.root / "safe.py").exists())
        self.assertEqual((self.root / "collision.py").read_text(), "existing = True\n")
        self.assertEqual(os.readlink(self.root / "dangling.py"), "absent")
        self.assertFalse((self.root / "redirected/worker.py").exists())
