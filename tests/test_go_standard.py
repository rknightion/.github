"""Contract tests for the canonical Go v2 golangci-lint baseline and guide.

Run: uv run --locked python -m unittest tests/test_go_standard.py
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "docs" / "go" / ".golangci.yml"
DOC = ROOT / "docs" / "go-standard.md"

EXPECTED_EXTRA_LINTERS = {"bodyclose", "errorlint", "gosec", "misspell", "unconvert"}
EXPECTED_FORMATTERS = {"gofmt", "goimports"}
FORBIDDEN_DASHES = ("\u2013", "\u2014")


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif (
            ch == "#" and not in_single and not in_double and (idx == 0 or line[idx - 1].isspace())
        ):
            return line[:idx].rstrip()
    return line.rstrip()


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_baseline(text: str) -> dict[str, object]:
    """Extract top-level version, linters.default, linters.enable and formatters.enable."""
    version: str | None = None
    linters_default: str | None = None
    linters_enable: list[str] = []
    formatters_enable: list[str] = []

    section: str | None = None
    subsection: str | None = None

    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.lstrip(" ")

        if indent == 0:
            subsection = None
            key, sep, rest = stripped.partition(":")
            if not sep:
                continue
            section = key.strip()
            if section == "version":
                version = _unquote(rest)
            continue

        if indent == 2 and not stripped.startswith("- "):
            key, sep, rest = stripped.partition(":")
            if not sep:
                continue
            subsection = key.strip()
            if section == "linters" and subsection == "default":
                linters_default = _unquote(rest)
            continue

        if indent >= 4 and stripped.startswith("- "):
            item = _unquote(stripped[2:])
            if section == "linters" and subsection == "enable":
                linters_enable.append(item)
            elif section == "formatters" and subsection == "enable":
                formatters_enable.append(item)

    return {
        "version": version,
        "linters_default": linters_default,
        "linters_enable": linters_enable,
        "formatters_enable": formatters_enable,
    }


def _yaml_blocks(markdown: str) -> list[str]:
    return re.findall(r"```yaml\n(.*?)```", markdown, flags=re.DOTALL)


class GoStandard(unittest.TestCase):
    def test_golangci_baseline_config_contract(self) -> None:
        self.assertTrue(CONFIG.is_file(), f"missing {CONFIG}")
        text = CONFIG.read_text(encoding="utf-8")
        for dash in FORBIDDEN_DASHES:
            self.assertNotIn(dash, text, f"forbidden dash U+{ord(dash):04X} in {CONFIG}")

        parsed = _parse_baseline(text)
        self.assertEqual(parsed["version"], "2")
        self.assertEqual(parsed["linters_default"], "standard")

        linters = parsed["linters_enable"]
        assert isinstance(linters, list)
        self.assertTrue(
            set(linters) >= EXPECTED_EXTRA_LINTERS,
            f"missing baseline linters: {sorted(EXPECTED_EXTRA_LINTERS - set(linters))}",
        )
        self.assertFalse(
            EXPECTED_FORMATTERS & set(linters),
            "formatters must be enabled under formatters.enable, not linters.enable",
        )

        formatters = parsed["formatters_enable"]
        assert isinstance(formatters, list)
        self.assertEqual(set(formatters), EXPECTED_FORMATTERS)

    def test_go_standard_doc_contract(self) -> None:
        self.assertTrue(DOC.is_file(), f"missing {DOC}")
        text = DOC.read_text(encoding="utf-8")
        for dash in FORBIDDEN_DASHES:
            self.assertNotIn(dash, text, f"forbidden dash U+{ord(dash):04X} in {DOC}")
        self.assertIsNone(
            re.search(r'\bGOBIN=(?!["\']?(?:/|\$|\{\{))', text),
            f"GOBIN must be an absolute path in {DOC}",
        )
        for required in (
            "go/.golangci.yml",
            "depguard",
            "forbidigo",
            "golang.org/x/tools/cmd/deadcode",
            "deadcode -test ./...",
            "bodyclose",
            "errorlint",
            "gosec",
            "misspell",
            "unconvert",
            "gofmt",
            "goimports",
        ):
            self.assertIn(required, text, f"expected {required!r} in {DOC}")

    def test_golangci_config_verify_when_installed(self) -> None:
        binary = shutil.which("golangci-lint")
        if binary is None:
            self.skipTest("golangci-lint is not installed in this environment")

        result = subprocess.run(
            [binary, "config", "verify", "-c", str(CONFIG)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"golangci-lint config verify failed:\n{result.stdout}\n{result.stderr}",
        )

        # Validate every full v2 YAML snippet published in docs/go-standard.md too.
        doc_text = DOC.read_text(encoding="utf-8")
        v2_blocks = [b for b in _yaml_blocks(doc_text) if b.lstrip().startswith('version: "2"')]
        self.assertGreaterEqual(
            len(v2_blocks),
            2,
            "expected copy-pasteable v2 YAML templates for depguard and forbidigo",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for idx, block in enumerate(v2_blocks):
                cfg = Path(tmp) / f"snippet-{idx}.yml"
                cfg.write_text(block, encoding="utf-8")
                res = subprocess.run(
                    [binary, "config", "verify", "-c", str(cfg)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    res.returncode,
                    0,
                    f"docs/go-standard.md YAML snippet #{idx} failed config verify:\n"
                    f"{res.stdout}\n{res.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
