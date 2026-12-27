"""Execute the CodeQL config-builder step from `.github/workflows/codeql.yml`."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/codeql.yml"

EXPECTED_HEADER_LINES = [
    'name: "rknightion standard CodeQL config"',
    "queries:",
    "  - uses: security-extended",
    "query-filters:",
    "  - exclude:",
    "      tags contain: experimental",
    "paths-ignore:",
]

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


def workflow_text() -> str:
    """Read `.github/workflows/codeql.yml`."""
    return WORKFLOW.read_text(encoding="utf-8")


def config_step_block() -> str:
    """Extract the `Build CodeQL configuration` step block from the workflow."""
    text = workflow_text()
    match = re.search(
        r"^      - name: Build CodeQL configuration\n(.*?)(?=^      - name: |\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError("missing 'Build CodeQL configuration' step in codeql.yml")
    return match.group(1)


def config_step_script() -> str:
    """Extract the `run` script for the `Build CodeQL configuration` step."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    try:
        step_index = next(
            idx
            for idx, line in enumerate(lines)
            if line == "      - name: Build CodeQL configuration"
        )
    except StopIteration as exc:
        raise AssertionError("missing 'Build CodeQL configuration' step in codeql.yml") from exc
    for idx in range(step_index + 1, len(lines)):
        line = lines[idx]
        if line.startswith("      - name:") or (line and not line.startswith("        ")):
            break
        if line == "        run: |":
            block: list[str] = []
            for body in lines[idx + 1 :]:
                if body and not body.startswith("          "):
                    break
                block.append(body[10:] if body.startswith("          ") else "")
            return "\n".join(block)
    raise AssertionError("'Build CodeQL configuration' step has no run block")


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
    """Verify the generated CodeQL config header and return decoded `paths-ignore` entries."""
    lines = yaml_text.splitlines()
    header_len = len(EXPECTED_HEADER_LINES)
    if lines[:header_len] != EXPECTED_HEADER_LINES:
        raise AssertionError(
            f"unexpected CodeQL config header:\n{lines[:header_len]!r}\nexpected:\n{EXPECTED_HEADER_LINES!r}"
        )
    return [decode_single_quoted_yaml_item(line) for line in lines[header_len:]]


def run_config_builder(
    extra_paths_ignore: str | None,
) -> tuple[subprocess.CompletedProcess[str], str]:
    """Run the embedded `Build CodeQL configuration` script against `extra_paths_ignore`."""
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


class CodeqlExtraPathsIgnoreTests(unittest.TestCase):
    def test_workflow_declares_input_and_wires_env_and_init_config(self) -> None:
        text = workflow_text()
        inputs_match = re.search(
            r"^    inputs:\n(.*?)(?=^permissions:)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(inputs_match, "missing workflow_call inputs section")
        inputs_block = inputs_match.group(1) if inputs_match else ""
        self.assertRegex(
            inputs_block,
            r"(?m)^      extra-paths-ignore:\n",
            "missing extra-paths-ignore workflow_call input",
        )
        input_match = re.search(
            r"^      extra-paths-ignore:\n((?:^        .*\n)*)",
            inputs_block,
            re.MULTILINE,
        )
        self.assertIsNotNone(input_match)
        input_body = input_match.group(1) if input_match else ""
        self.assertIn("type: string", input_body)
        self.assertIn("required: false", input_body)
        self.assertIn('default: ""', input_body)

        step = config_step_block()
        self.assertIn("id: config", step)
        self.assertIn("if: ${{ steps.scope.outputs.analyze == 'true' }}", step)
        self.assertIn("EXTRA_PATHS_IGNORE: ${{ inputs.extra-paths-ignore }}", step)

        script = config_step_script()
        self.assertNotIn("${{", script, "workflow expressions must not appear inside run:")

        init_match = re.search(
            r"^      - name: Initialize CodeQL\n(.*?)(?=^      - name: |\Z)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(init_match, "missing Initialize CodeQL step")
        init_body = init_match.group(1) if init_match else ""
        self.assertIn("config: ${{ steps.config.outputs.yaml }}", init_body)
        self.assertNotIn("config-file:", init_body)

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
