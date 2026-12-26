"""Execute the Helm chart push and signing steps from container-publish.yml."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from gh_expr import evaluate

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/container-publish.yml"
VALID_DIGEST = "sha256:" + "0123456789abcdef" * 4

FAKE_HELM = """#!/bin/bash
set -euo pipefail
case "$1" in
  package)
    while (($#)); do
      if [ "$1" = --destination ]; then
        mkdir -p "$2"
        touch "$2/chart-1.2.3.tgz"
      fi
      shift
    done
    ;;
  push)
    printf '%b' "$PUSH_OUTPUT"
    ;;
  show)
    echo "name: chart"
    ;;
esac
"""

FAKE_COSIGN = """#!/bin/bash
set -euo pipefail
echo "cosign $*" >> "$CALLS"
"""


def helm_step(name: str) -> tuple[str | None, str]:
    """Return `(if_expr, run_script)` for one step in the `helm` job."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    job_start = lines.index("  helm:")
    step_start = lines.index(f"      - name: {name}", job_start)
    step_lines: list[str] = []
    for line in lines[step_start + 1 :]:
        if line.startswith("      - name:") or (line and not line.startswith("        ")):
            break
        step_lines.append(line)

    if_expr: str | None = None
    for line in step_lines:
        if line.startswith("        if: "):
            if_expr = line.removeprefix("        if: ").strip()
            break

    for index, line in enumerate(step_lines):
        if line == "        run: |":
            block = [
                body[10:] if body.startswith("          ") else ""
                for body in step_lines[index + 1 :]
            ]
            # Stop at the first non-blank line outside the 10-space block, if any.
            trimmed: list[str] = []
            for raw, dedented in zip(step_lines[index + 1 :], block, strict=True):
                if raw and not raw.startswith("          "):
                    break
                trimmed.append(dedented)
            return if_expr, "\n".join(trimmed)
        if line.startswith("        run: "):
            return if_expr, line.removeprefix("        run: ")

    raise AssertionError(f"missing run script in step {name!r}")


def parse_github_output(text: str) -> dict[str, str]:
    outputs: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            outputs[key] = value
    return outputs


class HelmSigningTests(unittest.TestCase):
    def run_flow(
        self,
        push_output: str,
        *,
        sign: bool = True,
    ) -> tuple[
        subprocess.CompletedProcess[str],
        bool,
        subprocess.CompletedProcess[str] | None,
        dict[str, str],
        list[str],
    ]:
        _, package_script = helm_step("Package and push chart")
        sign_if, sign_script = helm_step("Sign the chart")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "fake"
            fake.mkdir()
            (fake / "helm").write_text(FAKE_HELM, encoding="utf-8")
            (fake / "helm").chmod(0o755)
            (fake / "cosign").write_text(FAKE_COSIGN, encoding="utf-8")
            (fake / "cosign").chmod(0o755)
            (fake / "sleep").write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
            (fake / "sleep").chmod(0o755)

            calls = root / "calls"
            calls.touch()
            output_file = root / "github-output"
            output_file.touch()

            package_env = dict(
                os.environ,
                PATH=f"{fake}:{os.environ['PATH']}",
                CALLS=str(calls),
                PUSH_OUTPUT=push_output,
                GITHUB_OUTPUT=str(output_file),
                GITHUB_REPOSITORY_OWNER="owner",
                CHART_PATH="chart",
                RELEASE_TAG="v1.2.3",
                CHARTS_REPO="",
                IMAGE_DIGEST=VALID_DIGEST,
                SHORT_SHA="0123456789abcdef",
                SIGN="true" if sign else "false",
            )
            package_script = package_script.replace("/tmp/helm", str(root / "helm-pkg"))
            package_res = subprocess.run(
                ["bash", "-e", "-c", package_script],
                env=package_env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            outputs = parse_github_output(output_file.read_text(encoding="utf-8"))

            if package_res.returncode != 0:
                return (
                    package_res,
                    False,
                    None,
                    outputs,
                    calls.read_text(encoding="utf-8").splitlines(),
                )

            ctx = {
                "inputs.sign": sign,
                "steps.chart.outputs.chart_digest": outputs.get("chart_digest", ""),
                "steps.chart.outputs.oci_ref": outputs.get("oci_ref", ""),
            }
            should_sign = True if sign_if is None else bool(evaluate(sign_if, ctx))
            if not should_sign:
                return (
                    package_res,
                    False,
                    None,
                    outputs,
                    calls.read_text(encoding="utf-8").splitlines(),
                )

            sign_env = dict(
                os.environ,
                PATH=f"{fake}:{os.environ['PATH']}",
                CALLS=str(calls),
                OCI_REF=outputs.get("oci_ref", ""),
                CHART_DIGEST=outputs.get("chart_digest", ""),
            )
            sign_res = subprocess.run(
                ["bash", "-e", "-c", sign_script],
                env=sign_env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            return (
                package_res,
                True,
                sign_res,
                outputs,
                calls.read_text(encoding="utf-8").splitlines(),
            )

    def run_sign_step(
        self,
        *,
        sign: bool,
        chart_digest: str,
        oci_ref: str = "ghcr.io/owner/charts/chart",
    ) -> tuple[bool, subprocess.CompletedProcess[str] | None, list[str]]:
        sign_if, sign_script = helm_step("Sign the chart")
        ctx = {
            "inputs.sign": sign,
            "steps.chart.outputs.chart_digest": chart_digest,
            "steps.chart.outputs.oci_ref": oci_ref,
        }
        should_sign = True if sign_if is None else bool(evaluate(sign_if, ctx))
        if not should_sign:
            return False, None, []

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "fake"
            fake.mkdir()
            (fake / "cosign").write_text(FAKE_COSIGN, encoding="utf-8")
            (fake / "cosign").chmod(0o755)
            calls = root / "calls"
            calls.touch()
            env = dict(
                os.environ,
                PATH=f"{fake}:{os.environ['PATH']}",
                CALLS=str(calls),
                OCI_REF=oci_ref,
                CHART_DIGEST=chart_digest,
            )
            res = subprocess.run(
                ["bash", "-e", "-c", sign_script],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            return True, res, calls.read_text(encoding="utf-8").splitlines()

    def test_missing_or_malformed_digest_fails_when_signing_enabled(self) -> None:
        bad_outputs = {
            "empty_output": "",
            "no_digest_line": "Pushed: ghcr.io/owner/charts/chart:1.2.3\n",
            "empty_digest_value": "Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest:\n",
            "whitespace_digest_value": "Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest:   \n",
            "non_hex_digest": "Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: sha256:nothex\n",
            "uppercase_hex_digest": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: sha256:{'A' * 64}\n"
            ),
            "short_hex_digest": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: sha256:{'ab' * 31}\n"
            ),
            "long_hex_digest": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: sha256:{'ab' * 32}c\n"
            ),
            "wrong_algorithm": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: sha512:{'ab' * 64}\n"
            ),
            "missing_prefix": (f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: {'ab' * 32}\n"),
            "trailing_token": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: {VALID_DIGEST} extra\n"
            ),
            "duplicate_digest_lines": (
                f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: {VALID_DIGEST}\nDigest: sha256:{'cd' * 32}\n"
            ),
        }
        for case, push_output in bad_outputs.items():
            with self.subTest(case=case):
                pkg_res, signed, sign_res, _, cosign_calls = self.run_flow(push_output, sign=True)
                failed = pkg_res.returncode != 0 or (
                    signed and sign_res is not None and sign_res.returncode != 0
                )
                self.assertTrue(
                    failed,
                    f"expected job failure for {case}, got pkg={pkg_res.returncode}, signed={signed}, sign={sign_res}",
                )
                self.assertEqual(cosign_calls, [])

    def test_sign_step_fails_closed_on_missing_or_malformed_digest(self) -> None:
        bad_digests = (
            "",
            "sha256:nothex",
            f"sha256:{'A' * 64}",
            f"sha256:{'ab' * 31}",
            f"sha256:{'ab' * 32}c",
            f"sha512:{'ab' * 64}",
            "ab" * 32,
        )
        for bad in bad_digests:
            with self.subTest(digest=bad):
                ran, res, cosign_calls = self.run_sign_step(sign=True, chart_digest=bad)
                self.assertTrue(ran, "sign step must not skip silently when signing is enabled")
                assert res is not None
                self.assertNotEqual(res.returncode, 0)
                self.assertEqual(cosign_calls, [])

        ran, res, cosign_calls = self.run_sign_step(
            sign=True,
            chart_digest=VALID_DIGEST,
            oci_ref="",
        )
        self.assertTrue(ran)
        assert res is not None
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(cosign_calls, [])

    def test_valid_digest_signs_chart_when_signing_enabled(self) -> None:
        push_output = f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: {VALID_DIGEST}\n"
        pkg_res, signed, sign_res, outputs, cosign_calls = self.run_flow(push_output, sign=True)
        self.assertEqual(pkg_res.returncode, 0, pkg_res.stdout + pkg_res.stderr)
        self.assertTrue(signed)
        assert sign_res is not None
        self.assertEqual(sign_res.returncode, 0, sign_res.stdout + sign_res.stderr)
        self.assertEqual(outputs.get("chart_digest"), VALID_DIGEST)
        self.assertEqual(
            cosign_calls, [f"cosign sign --yes ghcr.io/owner/charts/chart@{VALID_DIGEST}"]
        )

    def test_signing_disabled_skips_sign_even_without_digest(self) -> None:
        for push_output in (
            "Pushed: ghcr.io/owner/charts/chart:1.2.3\n",
            f"Pushed: ghcr.io/owner/charts/chart:1.2.3\nDigest: {VALID_DIGEST}\n",
        ):
            with self.subTest(push_output=push_output):
                pkg_res, signed, sign_res, _, cosign_calls = self.run_flow(push_output, sign=False)
                self.assertEqual(pkg_res.returncode, 0, pkg_res.stdout + pkg_res.stderr)
                self.assertFalse(signed)
                self.assertIsNone(sign_res)
                self.assertEqual(cosign_calls, [])


if __name__ == "__main__":
    unittest.main()
