"""Execute the helm-validate kubeconform step against fake helm and kubeconform binaries.

Downloading CRD schemas from raw.githubusercontent.com can fail transiently with
HTTP or network errors even though every rendered manifest is valid. These tests
run the embedded step shell with fake tools to check that transient schema
download errors retry with bounded backoff while genuine validation and
non-transient errors fail immediately without retrying.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def step_script(name: str) -> str:
    lines = (ROOT / ".github/workflows/helm-validate.yml").read_text().splitlines()
    start = lines.index(f"      - name: {name}")
    start = lines.index("        run: |", start) + 1
    block = []
    for line in lines[start:]:
        if line and not line.startswith("          "):
            break
        block.append(line[10:])
    return "\n".join(block)


FAKE_HELM = """#!/bin/bash
set -euo pipefail
echo "helm $*" >> "$CALLS"
cat <<'YAML'
---
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: demo
YAML
"""

FAKE_KUBECONFORM = """#!/bin/bash
set -euo pipefail
echo "kubeconform $*" >> "$CALLS"
body=$(cat)
if ! grep -q "kind: ServiceMonitor" <<< "$body"; then
  echo "missing rendered YAML on stdin" >&2
  exit 2
fi
n=$(grep -c "^kubeconform " "$CALLS")
case "$KC_MODE" in
  ok)
    echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
    exit 0
    ;;
  transient_http)
    if [ "$n" -le "$FAIL_TIMES" ]; then
      echo "stdin - ServiceMonitor demo failed validation: error while downloading schema at https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json - received HTTP status 503"
      echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
      exit 1
    fi
    echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
    exit 0
    ;;
  transient_network)
    if [ "$n" -le "$FAIL_TIMES" ]; then
      echo 'stdin - ServiceMonitor demo failed validation: failed downloading schema at https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json: Get "https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json": dial tcp: i/o timeout'
      echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
      exit 1
    fi
    echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
    exit 0
    ;;
  transient_read)
    if [ "$n" -le "$FAIL_TIMES" ]; then
      echo "stdin - ServiceMonitor demo failed validation: failed parsing schema from https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json: unexpected EOF"
      echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
      exit 1
    fi
    echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
    exit 0
    ;;
  invalid)
    echo "stdin - Deployment demo is invalid: problem validating schema. Check JSON formatting: missing property 'selector'"
    echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 1, Errors: 0, Skipped: 0"
    exit 1
    ;;
  invalid_and_transient)
    echo "stdin - Deployment demo is invalid: problem validating schema. Check JSON formatting: missing property 'selector'"
    echo "stdin - ServiceMonitor demo failed validation: failed downloading schema at https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json: dial tcp: i/o timeout"
    echo "Summary: 2 resources found parsing stdin - Valid: 0, Invalid: 1, Errors: 1, Skipped: 0"
    exit 1
    ;;
  missing_schema)
    echo "stdin - Widget demo failed validation: could not find schema for Widget"
    echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
    exit 1
    ;;
  http_forbidden)
    echo "stdin - ServiceMonitor demo failed validation: error while downloading schema at https://raw.githubusercontent.com/example/schema.json - received HTTP status 403"
    echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
    exit 1
    ;;
  *)
    echo "unknown KC_MODE=$KC_MODE" >&2
    exit 2
    ;;
esac
"""


class HelmValidateRetryTests(unittest.TestCase):
    def run_step(
        self,
        *,
        mode: str,
        fail_times: int = 1,
        k8s_versions: str = "1.29.0",
    ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "fake"
            fake.mkdir()
            (fake / "helm").write_text(FAKE_HELM)
            (fake / "helm").chmod(0o755)
            (fake / "kubeconform").write_text(FAKE_KUBECONFORM)
            (fake / "kubeconform").chmod(0o755)
            # sleep is an external command, so the fake records the backoff without waiting.
            (fake / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> "$CALLS"\n')
            (fake / "sleep").chmod(0o755)

            calls = root / "calls"
            calls.touch()
            script = step_script(
                "Helm template + kubeconform validate"
            )  # hygiene-allow: copied-wording selects the workflow step under test
            env = dict(
                os.environ,
                PATH=str(fake) + ":" + os.environ["PATH"],
                CALLS=str(calls),
                KC_MODE=mode,
                FAIL_TIMES=str(fail_times),
                CHART="charts/demo",
                RELEASE="demo",
                K8S_VERSIONS=k8s_versions,
                PERMUTATIONS="",
                VALUES_GLOB="",
                SCHEMA_LOCATIONS="default https://schemas.example.test/crds/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json",
                IGNORE_MISSING="false",
            )
            result = subprocess.run(
                ["bash", "-e", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            return result, calls.read_text().splitlines()

    @staticmethod
    def calls(log: list[str], prefix: str) -> list[str]:
        return [line for line in log if line.startswith(prefix)]

    def test_transient_schema_download_recovers_on_retry(self):
        for mode in ("transient_http", "transient_network", "transient_read"):
            with self.subTest(mode=mode):
                result, log = self.run_step(mode=mode, fail_times=1)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(len(self.calls(log, "kubeconform ")), 2)
                self.assertEqual(len(self.calls(log, "helm template ")), 1)
                self.assertEqual(self.calls(log, "sleep "), ["sleep 5"])
                self.assertIn("::warning::", result.stdout)
                self.assertIn("failed validation:", result.stdout)

    def test_transient_schema_download_fails_after_bounded_attempts(self):
        result, log = self.run_step(mode="transient_http", fail_times=99)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls(log, "kubeconform ")), 4)
        self.assertEqual(self.calls(log, "sleep "), ["sleep 5", "sleep 15", "sleep 30"])
        self.assertIn("::warning::", result.stdout)
        self.assertIn("::error::", result.stdout)

    def test_genuine_invalid_manifest_fails_immediately_without_retry(self):
        for mode in ("invalid", "invalid_and_transient", "missing_schema", "http_forbidden"):
            with self.subTest(mode=mode):
                result, log = self.run_step(mode=mode, fail_times=99)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(len(self.calls(log, "kubeconform ")), 1)
                self.assertEqual(self.calls(log, "sleep "), [])
                self.assertNotIn("::warning::", result.stdout)
                self.assertIn("::error::", result.stdout)

    def test_succeeding_first_time_does_not_sleep(self):
        result, log = self.run_step(mode="ok", fail_times=0)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.calls(log, "kubeconform ")), 1)
        self.assertEqual(self.calls(log, "sleep "), [])

    def test_multiple_kubernetes_versions_still_run_when_one_fails(self):
        result, log = self.run_step(mode="invalid", fail_times=99, k8s_versions="1.29.0 1.32.0")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls(log, "kubeconform ")), 2)
        self.assertEqual(self.calls(log, "sleep "), [])


if __name__ == "__main__":
    unittest.main()
