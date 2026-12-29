"""Execute the CodeQL config-builder step from `.github/workflows/codeql.yml`."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/codeql.yml"

DEFAULT_PATHS_IGNORE = [
    "**/node_modules",
    "**/vendor",
    "**/third_party",
    "**/dist",
    "**/build",
    "**/*.min.js",
    "**/*.test.*",
    "**/*.spec.*",
    "test",
    "tests",
    "docs",
    "examples",
]


def workflow_lines() -> list[str]:
    """Read `.github/workflows/codeql.yml` as lines."""
    return WORKFLOW.read_text(encoding="utf-8").splitlines()


def parse_workflow_inputs() -> dict[str, dict[str, str]]:
    """Parse `on.workflow_call.inputs` from `.github/workflows/codeql.yml`."""
    lines = workflow_lines()
    try:
        inputs_idx = lines.index("    inputs:")
    except ValueError as exc:
        raise AssertionError("missing workflow_call inputs section") from exc

    inputs: dict[str, dict[str, str]] = {}
    current_name: str | None = None
    for line in lines[inputs_idx + 1 :]:
        if line and not line.startswith("      "):
            break
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("      ") and not line.startswith("        "):
            key, sep, _ = line[6:].partition(":")
            if sep:
                current_name = key.strip()
                inputs[current_name] = {}
        elif line.startswith("        ") and not line.startswith("          ") and current_name:
            key, sep, val = line[8:].partition(":")
            if sep:
                inputs[current_name][key.strip()] = val.strip()
    return inputs


def parse_workflow_steps() -> list[dict[str, Any]]:
    """Parse `jobs.analyze.steps` from `.github/workflows/codeql.yml`."""
    lines = workflow_lines()
    try:
        steps_idx = lines.index("    steps:")
    except ValueError as exc:
        raise AssertionError("missing analyze steps section") from exc

    raw_steps: list[list[str]] = []
    for line in lines[steps_idx + 1 :]:
        if line and not line.startswith("      "):
            break
        if line.startswith("      - "):
            raw_steps.append([line[8:]])
        elif raw_steps:
            raw_steps[-1].append(line)

    parsed_steps: list[dict[str, Any]] = []
    for block in raw_steps:
        step: dict[str, Any] = {"env": {}, "with": {}, "run": ""}
        first_key, sep, first_val = block[0].partition(":")
        if sep:
            step[first_key.strip()] = first_val.strip()

        idx = 1
        while idx < len(block):
            line = block[idx]
            if not line.strip() or line.lstrip().startswith("#"):
                idx += 1
                continue
            if not line.startswith("        ") or line.startswith("          "):
                idx += 1
                continue
            key, sep, val = line[8:].partition(":")
            if not sep:
                idx += 1
                continue
            key = key.strip()
            val = val.strip()
            if key == "run" and val in ("|", "|-"):
                run_lines: list[str] = []
                idx += 1
                while idx < len(block):
                    body = block[idx]
                    if body and not body.startswith("          "):
                        break
                    run_lines.append(body[10:] if body.startswith("          ") else "")
                    idx += 1
                step["run"] = "\n".join(run_lines)
                continue
            if key in ("env", "with") and not val:
                mapping: dict[str, str] = {}
                idx += 1
                while idx < len(block):
                    nested = block[idx]
                    if not nested.strip() or nested.lstrip().startswith("#"):
                        idx += 1
                        continue
                    if not nested.startswith("          "):
                        break
                    if not nested.startswith("            "):
                        nkey, nsep, nval = nested[10:].partition(":")
                        if nsep:
                            mapping[nkey.strip()] = nval.strip()
                    idx += 1
                step[key] = mapping
                continue
            step[key] = val
            idx += 1
        parsed_steps.append(step)
    return parsed_steps


def config_step_script() -> str:
    """Extract the `run` script for the `id: config` step."""
    for step in parse_workflow_steps():
        if step.get("id") == "config":
            script = str(step.get("run", ""))
            if not script:
                raise AssertionError("config step has no run block")
            return script
    raise AssertionError("missing config step in codeql.yml")


def parse_github_output(raw: str) -> dict[str, str]:
    """Parse a `GITHUB_OUTPUT` file supporting single-line and heredoc outputs."""
    outputs: dict[str, str] = {}
    lines = raw.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if "<<" in line:
            key, delimiter = line.split("<<", 1)
            idx += 1
            body: list[str] = []
            while idx < len(lines) and lines[idx] != delimiter:
                body.append(lines[idx])
                idx += 1
            if idx >= len(lines):
                raise AssertionError(f"unterminated GITHUB_OUTPUT heredoc for {key}")
            outputs[key] = "\n".join(body)
        elif "=" in line:
            key, val = line.split("=", 1)
            outputs[key] = val
        idx += 1
    return outputs


def decode_single_quoted_yaml_item(line: str) -> str:
    """Decode one `  - '...'` entry from `paths-ignore`."""
    if not line.startswith("  - '") or not line.endswith("'"):
        raise AssertionError(f"expected single-quoted YAML list item, got: {line!r}")
    inner = line[5:-1]
    # Single-quoted YAML strings escape literal apostrophes only by doubling them (`''`).
    stripped = inner.replace("''", "")
    if "'" in stripped:
        raise AssertionError(f"unescaped single quote in YAML item: {line!r}")
    return inner.replace("''", "'")


def parse_generated_config(yaml_text: str) -> list[str]:
    """Verify the generated CodeQL config structure and return decoded `paths-ignore` entries."""
    sections: list[tuple[str, str, list[str]]] = []
    for line in yaml_text.splitlines():
        if not line.startswith(" "):
            key, sep, val = line.partition(":")
            if not sep:
                raise AssertionError(f"expected top-level YAML mapping entry, got: {line!r}")
            sections.append((key, val.strip(), []))
        else:
            if not sections:
                raise AssertionError(f"unexpected indented YAML line before key: {line!r}")
            sections[-1][2].append(line)

    keys = [key for key, _, _ in sections]
    if keys != ["name", "queries", "query-filters", "paths-ignore"]:
        raise AssertionError(f"unexpected CodeQL config keys: {keys!r}")

    name_val, name_body = sections[0][1], sections[0][2]
    if (
        name_body
        or not (name_val.startswith('"') and name_val.endswith('"') and len(name_val) > 2)
        or "CodeQL" not in name_val
    ):
        raise AssertionError(f"unexpected CodeQL config name: {name_val!r}")

    if sections[1][1] or sections[1][2] != ["  - uses: security-extended"]:
        raise AssertionError(f"unexpected CodeQL queries section: {sections[1]!r}")

    if sections[2][1] or sections[2][2] != [
        "  - exclude:",
        "      tags contain: experimental",
    ]:
        raise AssertionError(f"unexpected CodeQL query-filters section: {sections[2]!r}")

    if sections[3][1]:
        raise AssertionError(f"unexpected inline value on paths-ignore: {sections[3][1]!r}")

    return [decode_single_quoted_yaml_item(line) for line in sections[3][2]]


def run_config_builder(
    extra_paths_ignore: str | None,
) -> tuple[subprocess.CompletedProcess[str], str]:
    """Run the embedded `id: config` script against `extra_paths_ignore`."""
    script = config_step_script()
    with tempfile.TemporaryDirectory() as tmp:
        output_file = Path(tmp) / "github_output"
        output_file.touch()
        env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output_file)}
        if extra_paths_ignore is not None:
            env["EXTRA_PATHS_IGNORE"] = extra_paths_ignore
        proc = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        return proc, output_file.read_text(encoding="utf-8")


class CodeqlPythonTests(unittest.TestCase):
    def test_steps_resolve_standard_library_json(self) -> None:
        python_command = re.compile(r"\bpython3(?=[ \t])")
        steps = [step for step in parse_workflow_steps() if python_command.search(step["run"])]
        self.assertTrue(steps, "no embedded Python commands found")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "json.py").touch()
            (root / "results.sarif").write_text('{"runs": []}', encoding="utf-8")
            (root / "runner").write_text("pass\n", encoding="utf-8")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            # Probe with the command's interpreter flags without changing its stdin, stdout or exit.
            for name, body in {
                "python3": r"""set -e
flags=()
for arg; do
    [[ "$arg" != - && "$arg" != -c ]] || break
    flags+=("$arg")
done
"$REAL_PYTHON" "${flags[@]}" -c 'import importlib.util; print(importlib.util.find_spec("json").origin)' >> "$PYTHON_ORIGINS"
exec "$REAL_PYTHON" "$@"
""",
                "gh": "printf '%s\\n' '[\"runner\",null]'\n",
                "git": "printf '100644 blob fixture\\trunner\\000'\n",
            }.items():
                command = bin_dir / name
                command.write_text(f"#!/bin/bash\n{body}", encoding="utf-8")
                command.chmod(0o755)
            origins = root / "origins"
            env = {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "REAL_PYTHON": sys.executable,
                "PYTHON_ORIGINS": str(origins),
                "GITHUB_OUTPUT": str(root / "output"),
                "EXTRA_PATHS_IGNORE": "[]",
                "SARIF_DIR": tmp,
                "THRESHOLD": "high",
                "PYTHON_EXTRA_PATHS": '["runner"]',
                "EVENT": "push",
                "INPUT_REF": "",
                "GH_REPO": "o/r",
                "BEFORE": "a" * 40,
                "AFTER": "b" * 40,
                "LANGUAGE": "python",
            }
            for step in steps:
                with self.subTest(step=step["name"]):
                    origins.write_text("", encoding="utf-8")
                    proc = subprocess.run(
                        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
                        cwd=tmp,
                        env=env,
                        text=True,
                        capture_output=True,
                        timeout=20,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    resolved = origins.read_text(encoding="utf-8").splitlines()
                    self.assertEqual(len(resolved), len(python_command.findall(step["run"])))
                    for path in resolved:
                        self.assertEqual(Path(path).parts[-2:], ("json", "__init__.py"))


class CodeqlExtraPathsIgnoreTests(unittest.TestCase):
    def test_workflow_declares_input_and_wires_env_and_init_config(self) -> None:
        inputs = parse_workflow_inputs()
        extra_input = inputs.get("extra-paths-ignore")
        self.assertIsNotNone(extra_input, "missing extra-paths-ignore workflow_call input")
        assert extra_input is not None
        self.assertEqual(extra_input.get("type"), "string")
        self.assertEqual(extra_input.get("required"), "false")
        self.assertEqual(extra_input.get("default"), '""')

        steps = parse_workflow_steps()
        config_step = next((step for step in steps if step.get("id") == "config"), None)
        self.assertIsNotNone(config_step, "missing config step in codeql.yml")
        assert config_step is not None

        init_step = next(
            (
                step
                for step in steps
                if str(step.get("uses", "")).startswith("github/codeql-action/init@")
            ),
            None,
        )
        self.assertIsNotNone(init_step, "missing CodeQL init step in codeql.yml")
        assert init_step is not None

        self.assertEqual(config_step.get("if"), init_step.get("if"))
        self.assertRegex(
            str(config_step.get("if", "")),
            r"^\$\{\{\s*steps\.scope\.outputs\.analyze\s*==\s*'true'\s*\}\}$",
        )
        self.assertEqual(
            config_step["env"].get("EXTRA_PATHS_IGNORE"),
            "${{ inputs.extra-paths-ignore }}",
        )
        self.assertNotIn("${{", config_step["run"], "workflow expressions must not appear in run:")

        self.assertEqual(init_step["with"].get("config"), "${{ steps.config.outputs.yaml }}")
        self.assertNotIn("config-file", init_step["with"])

    def test_default_empty_input_preserves_standard_config(self) -> None:
        for raw in (None, "", "[]", "  []\n"):
            with self.subTest(raw=raw):
                proc, output_raw = run_config_builder(raw)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                outputs = parse_github_output(output_raw)
                self.assertIn("yaml", outputs)
                paths_ignore = parse_generated_config(outputs["yaml"])
                self.assertEqual(paths_ignore, DEFAULT_PATHS_IGNORE)

    def test_valid_extra_paths_ignore_appends_to_defaults(self) -> None:
        proc, output_raw = run_config_builder('["design/console-v2", "fixtures/**"]')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        outputs = parse_github_output(output_raw)
        paths_ignore = parse_generated_config(outputs["yaml"])
        self.assertEqual(
            paths_ignore,
            [*DEFAULT_PATHS_IGNORE, "design/console-v2", "fixtures/**"],
        )

    def test_valid_globs_with_dots_and_yaml_characters_are_safely_encoded(self) -> None:
        entries = ["a..b", "foo/*.min.js", "dir/[id]/**", "a: b", "foo's/bar"]
        proc, output_raw = run_config_builder(json.dumps(entries))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        outputs = parse_github_output(output_raw)
        paths_ignore = parse_generated_config(outputs["yaml"])
        self.assertEqual(paths_ignore, [*DEFAULT_PATHS_IGNORE, *entries])

    def test_invalid_inputs_fail_closed(self) -> None:
        cases = [
            ("non-json", "not-json"),
            ("whitespace-only-raw", "   "),
            ("unclosed-json", "[unclosed"),
            ("trailing-comma", '["a",]'),
            ("object", '{"path": "design/console-v2"}'),
            ("string-scalar", '"design/console-v2"'),
            ("number-scalar", "123"),
            ("boolean-scalar", "true"),
            ("null-scalar", "null"),
            ("int-item", "[123]"),
            ("null-item", "[null]"),
            ("bool-item", "[true]"),
            ("nested-list-item", '[["a"]]'),
            ("object-item", '[{"a": "b"}]'),
            ("empty-item", '[""]'),
            ("whitespace-item", '["   "]'),
            ("leading-space-item", '[" design/console-v2"]'),
            ("trailing-space-item", '["design/console-v2 "]'),
            ("newline-injection", '["design/console-v2\\nqueries:\\n  - uses: evil"]'),
            ("cr-injection", '["a\\rb"]'),
            ("tab-injection", '["a\\tb"]'),
            ("nul-injection", '["a\\u0000b"]'),
            ("del-injection", '["a\\u007fb"]'),
            ("nel-injection", '["a\\u0085b"]'),
            ("line-sep-injection", '["a\\u2028b"]'),
            ("para-sep-injection", '["a\\u2029b"]'),
            ("absolute-unix", '["/etc/passwd"]'),
            ("leading-backslash", '["\\\\windows"]'),
            ("dotdot-only", '[".."]'),
            ("dotdot-prefix", '["../secret"]'),
            ("dotdot-middle", '["a/../b"]'),
            ("dotdot-suffix", '["a/.."]'),
            ("dotdot-backslash", '["a\\\\..\\\\b"]'),
        ]
        for label, raw in cases:
            with self.subTest(label=label, raw=raw):
                proc, output_raw = run_config_builder(raw)
                self.assertNotEqual(proc.returncode, 0, f"{label} unexpectedly succeeded")
                self.assertEqual(output_raw, "", f"{label} wrote GITHUB_OUTPUT on failure")
                self.assertTrue(
                    (proc.stderr or proc.stdout).strip(),
                    f"{label} exited non-zero without diagnostic output",
                )


if __name__ == "__main__":
    unittest.main()
