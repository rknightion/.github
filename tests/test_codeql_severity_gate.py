"""Execute the CodeQL severity-gate step from `.github/workflows/codeql.yml`."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/codeql.yml"


def severity_gate_script() -> str:
    """Extract the `run` block for the CodeQL severity-threshold step."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    step_index = next(
        idx
        for idx, line in enumerate(lines)
        if line.startswith("      - name: ") and "security-severity" in line
    )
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
    raise AssertionError("severity-gate step has no run block")


def run_gate(
    sarif_dir: Path | str | None,
    threshold: str = "high",
) -> subprocess.CompletedProcess[str]:
    """Run the embedded severity-gate script against `sarif_dir`."""
    script = severity_gate_script()
    env = {"PATH": os.environ["PATH"], "THRESHOLD": threshold}
    if sarif_dir is not None:
        env["SARIF_DIR"] = str(sarif_dir)
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def sarif_rule(
    rule_id: str,
    *,
    severity: str | None = None,
    level: str = "warning",
    guid: str | None = None,
) -> dict[str, Any]:
    """Build a CodeQL-shaped SARIF reportingDescriptor."""
    properties: dict[str, Any] = {"tags": ["security"]}
    if severity is not None:
        properties["security-severity"] = severity
    rule: dict[str, Any] = {
        "id": rule_id,
        "name": rule_id,
        "defaultConfiguration": {"level": level},
        "properties": properties,
    }
    if guid is not None:
        rule["guid"] = guid
    return rule


def sarif_doc(
    *,
    driver_rules: list[dict[str, Any]] | None = None,
    extensions: list[dict[str, Any]] | None = None,
    results: list[dict[str, Any]] | None = None,
    driver_name: str = "CodeQL",
    driver_guid: str | None = None,
) -> dict[str, Any]:
    """Build a CodeQL-shaped SARIF 2.1.0 document."""
    driver: dict[str, Any] = {
        "name": driver_name,
        "organization": "GitHub",
        "semanticVersion": "2.20.0",
        "rules": driver_rules if driver_rules is not None else [],
    }
    if driver_guid is not None:
        driver["guid"] = driver_guid
    tool: dict[str, Any] = {"driver": driver}
    if extensions is not None:
        tool["extensions"] = extensions
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": tool,
                "results": results if results is not None else [],
            }
        ],
    }


class CodeqlSeverityGateTests(unittest.TestCase):
    def _run_with_files(
        self,
        files: dict[str, bytes | str | dict[str, Any]],
        *,
        threshold: str = "high",
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(content, bytes):
                    target.write_bytes(content)
                elif isinstance(content, str):
                    target.write_text(content, encoding="utf-8")
                else:
                    target.write_text(json.dumps(content), encoding="utf-8")
            return run_gate(root, threshold=threshold)

    def test_extension_rule_via_tool_component_index_triggers_failure(self) -> None:
        doc = sarif_doc(
            driver_rules=[],
            extensions=[
                {
                    "name": "codeql/python-queries",
                    "semanticVersion": "1.4.0",
                    "rules": [
                        sarif_rule("py/sql-injection", severity="8.8", level="error"),
                        sarif_rule("py/code-injection", severity="9.3", level="error"),
                    ],
                }
            ],
            results=[
                {
                    "ruleId": "py/sql-injection",
                    "rule": {
                        "id": "py/sql-injection",
                        "index": 0,
                        "toolComponent": {"index": 0},
                    },
                    "message": {"text": "Unsanitized SQL query"},
                }
            ],
        )

        high_res = self._run_with_files({"python.sarif": doc}, threshold="high")
        self.assertNotEqual(
            high_res.returncode,
            0,
            f"expected high threshold failure for extension rule: {high_res.stdout}{high_res.stderr}",
        )
        self.assertIn("py/sql-injection", high_res.stdout)
        self.assertIn("8.8", high_res.stdout)

        crit_res = self._run_with_files({"python.sarif": doc}, threshold="critical")
        self.assertEqual(crit_res.returncode, 0, crit_res.stdout + crit_res.stderr)

        doc["runs"][0]["results"] = [
            {
                "ruleId": "py/code-injection",
                "rule": {
                    "id": "py/code-injection",
                    "index": 1,
                    "toolComponent": {"index": 0},
                },
                "message": {"text": "Dynamic code execution"},
            }
        ]
        crit_fail = self._run_with_files({"python.sarif": doc}, threshold="critical")
        self.assertNotEqual(
            crit_fail.returncode,
            0,
            f"expected critical threshold failure for 9.3 extension rule: {crit_fail.stdout}{crit_fail.stderr}",
        )
        self.assertIn("py/code-injection", crit_fail.stdout)

    def test_extension_rule_index_does_not_collide_with_driver_rules(self) -> None:
        doc = sarif_doc(
            driver_rules=[sarif_rule("driver/low-info", severity="2.0", level="note")],
            extensions=[
                {
                    "name": "codeql/python-queries",
                    "rules": [sarif_rule("py/command-injection", severity="9.8", level="error")],
                }
            ],
            results=[
                {
                    "ruleId": "py/command-injection",
                    "ruleIndex": 0,
                    "rule": {
                        "id": "py/command-injection",
                        "index": 0,
                        "toolComponent": {"index": 0},
                    },
                    "message": {"text": "Shell command built from user input"},
                }
            ],
        )

        res = self._run_with_files({"python.sarif": doc}, threshold="critical")
        self.assertNotEqual(
            res.returncode,
            0,
            f"extension rule collided with driver rule index 0: {res.stdout}{res.stderr}",
        )
        self.assertIn("py/command-injection", res.stdout)

    def test_extension_rule_via_tool_component_guid_and_name(self) -> None:
        low_guid = "11111111-1111-4111-8111-111111111111"
        high_guid = "22222222-2222-4222-8222-222222222222"
        extensions = [
            {
                "name": "pack/low",
                "guid": low_guid,
                "rules": [sarif_rule("shared/check", severity="3.1", level="note")],
            },
            {
                "name": "pack/high",
                "guid": high_guid,
                "rules": [sarif_rule("shared/check", severity="8.4", level="error")],
            },
        ]

        cases: list[tuple[str, dict[str, Any], bool]] = [
            ("guid_high_fails", {"guid": high_guid.upper()}, True),
            ("guid_low_passes", {"guid": low_guid}, False),
            ("name_high_fails", {"name": "pack/high"}, True),
            ("name_low_passes", {"name": "pack/low"}, False),
            ("neg_index_falls_back_to_name", {"index": -1, "name": "pack/high"}, True),
        ]
        for label, tc_ref, expect_fail in cases:
            with self.subTest(case=label):
                doc = sarif_doc(
                    driver_rules=[],
                    extensions=extensions,
                    results=[
                        {
                            "ruleId": "shared/check",
                            "rule": {
                                "id": "shared/check",
                                "toolComponent": tc_ref,
                            },
                            "message": {"text": "Disambiguated extension finding"},
                        }
                    ],
                )
                res = self._run_with_files({"go.sarif": doc}, threshold="high")
                if expect_fail:
                    self.assertNotEqual(
                        res.returncode,
                        0,
                        f"expected failure for {label}: {res.stdout}{res.stderr}",
                    )
                    self.assertIn("shared/check", res.stdout)
                else:
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_extension_rule_via_rule_id_fallback_without_rule_object(self) -> None:
        doc = sarif_doc(
            driver_rules=[],
            extensions=[
                {
                    "name": "codeql/go-queries",
                    "rules": [sarif_rule("go/ssrf", severity="7.5", level="error")],
                }
            ],
            results=[{"ruleId": "go/ssrf", "message": {"text": "Server-side request forgery"}}],
        )

        res = self._run_with_files({"go.sarif": doc}, threshold="high")
        self.assertNotEqual(
            res.returncode,
            0,
            f"expected ruleId fallback to find extension rule: {res.stdout}{res.stderr}",
        )
        self.assertIn("go/ssrf", res.stdout)

    def test_extension_rule_without_top_level_rule_id_reports_descriptor_id(self) -> None:
        doc = sarif_doc(
            driver_rules=[],
            extensions=[
                {
                    "name": "codeql/python-queries",
                    "rules": [
                        sarif_rule("py/unsafe-deserialization", severity="9.1", level="error")
                    ],
                }
            ],
            results=[
                {
                    "rule": {"index": 0, "toolComponent": {"index": 0}},
                    "message": {"text": "Unsafe pickle load"},
                }
            ],
        )

        res = self._run_with_files({"python.sarif": doc}, threshold="high")
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("py/unsafe-deserialization", res.stdout)

    def test_driver_defined_rules_continue_to_work(self) -> None:
        driver_rules = [
            sarif_rule("js/xss", severity="7.8", level="error"),
            sarif_rule("js/minor", severity="3.0", level="note"),
        ]
        cases: list[tuple[str, dict[str, Any], bool]] = [
            ("rule_id_and_index", {"ruleId": "js/xss", "ruleIndex": 0}, True),
            ("rule_id_only", {"ruleId": "js/xss"}, True),
            ("rule_index_only", {"ruleIndex": 0}, True),
            (
                "explicit_driver_component",
                {
                    "ruleId": "js/xss",
                    "rule": {"id": "js/xss", "toolComponent": {"index": -1, "name": "CodeQL"}},
                },
                True,
            ),
            ("low_driver_rule", {"ruleId": "js/minor", "ruleIndex": 1}, False),
        ]
        for label, result_obj, expect_fail in cases:
            with self.subTest(case=label):
                doc = sarif_doc(driver_rules=driver_rules, results=[result_obj])
                res = self._run_with_files({"javascript.sarif": doc}, threshold="high")
                if expect_fail:
                    self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertIn("js/xss", res.stdout)
                else:
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_low_medium_and_non_security_extension_rules_pass(self) -> None:
        doc = sarif_doc(
            driver_rules=[],
            extensions=[
                {
                    "name": "codeql/python-queries",
                    "rules": [
                        sarif_rule("py/low-finding", severity="3.5", level="note"),
                        sarif_rule("py/medium-finding", severity="6.9", level="error"),
                        sarif_rule("py/quality-only", severity=None, level="error"),
                    ],
                }
            ],
            results=[
                {
                    "ruleId": "py/low-finding",
                    "rule": {"id": "py/low-finding", "index": 0, "toolComponent": {"index": 0}},
                },
                {
                    "ruleId": "py/medium-finding",
                    "rule": {"id": "py/medium-finding", "index": 1, "toolComponent": {"index": 0}},
                },
                {
                    "ruleId": "py/quality-only",
                    "rule": {"id": "py/quality-only", "index": 2, "toolComponent": {"index": 0}},
                },
            ],
        )

        res = self._run_with_files({"python.sarif": doc}, threshold="high")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        empty_results = sarif_doc(driver_rules=[], extensions=doc["runs"][0]["tool"]["extensions"])
        clean = self._run_with_files({"python.sarif": empty_results}, threshold="high")
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)

    def test_missing_or_empty_sarif_dir_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "does-not-exist"
            empty_dir = root / "empty"
            empty_dir.mkdir()
            non_sarif_dir = root / "non-sarif"
            non_sarif_dir.mkdir()
            (non_sarif_dir / "report.json").write_text("{}", encoding="utf-8")
            (non_sarif_dir / "nested.sarif").mkdir()

            cases: list[tuple[str, Path | str | None]] = [
                ("unset_env", None),
                ("empty_env", ""),
                ("missing_dir", missing),
                ("empty_dir", empty_dir),
                ("non_sarif_files_only", non_sarif_dir),
            ]
            for label, target in cases:
                with self.subTest(case=label):
                    res = run_gate(target, threshold="high")
                    self.assertNotEqual(
                        res.returncode,
                        0,
                        f"expected non-zero exit for {label}: {res.stdout}{res.stderr}",
                    )
                    self.assertTrue(
                        (res.stdout + res.stderr).strip(),
                        f"expected diagnostic output for {label}",
                    )

    def test_malformed_unreadable_or_unresolved_sarif_fails_nonzero(self) -> None:
        cases: list[tuple[str, bytes | str | dict[str, Any]]] = [
            ("invalid_json", "{not valid json"),
            ("invalid_utf8", b"\xff\xfe\x00"),
            ("top_level_list", "[]"),
            ("missing_runs", {"version": "2.1.0"}),
            (
                "non_list_extensions",
                {
                    "version": "2.1.0",
                    "runs": [{"tool": {"driver": {}, "extensions": "bad"}, "results": []}],
                },
            ),
            (
                "unresolved_rule",
                sarif_doc(
                    driver_rules=[],
                    extensions=[],
                    results=[{"ruleId": "missing/rule", "message": {"text": "orphan"}}],
                ),
            ),
        ]
        for label, payload in cases:
            with self.subTest(case=label):
                res = self._run_with_files({"broken.sarif": payload}, threshold="high")
                self.assertNotEqual(
                    res.returncode,
                    0,
                    f"expected failure for malformed case {label}: {res.stdout}{res.stderr}",
                )
                self.assertTrue(
                    (res.stdout + res.stderr).strip(),
                    f"expected diagnostic message for {label}",
                )

    def test_invalid_threshold_fails_nonzero(self) -> None:
        res = self._run_with_files({"python.sarif": sarif_doc()}, threshold="medium")
        self.assertNotEqual(res.returncode, 0)

    def test_multiple_sarif_files_scans_all(self) -> None:
        clean = sarif_doc(driver_rules=[], extensions=[], results=[])
        dirty = sarif_doc(
            driver_rules=[],
            extensions=[
                {
                    "name": "codeql/actions-queries",
                    "rules": [sarif_rule("actions/code-injection", severity="8.6", level="error")],
                }
            ],
            results=[
                {
                    "ruleId": "actions/code-injection",
                    "rule": {
                        "id": "actions/code-injection",
                        "index": 0,
                        "toolComponent": {"index": 0},
                    },
                }
            ],
        )
        res = self._run_with_files({"a.sarif": clean, "b.sarif": dirty}, threshold="high")
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("actions/code-injection", res.stdout)


if __name__ == "__main__":
    unittest.main()
