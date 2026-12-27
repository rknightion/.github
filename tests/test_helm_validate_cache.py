"""Contract and shell tests for persistent kubeconform schema caching in helm-validate."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/helm-validate.yml"
SETUP_GO_PATH = ROOT / ".github/actions/setup-go/action.yml"

KEY_STEP_NAME = "Work out Kubernetes schema cache key"  # hygiene-allow: copied-wording step name
VALIDATE_STEP_NAME = (
    "Helm template + kubeconform validate"  # hygiene-allow: copied-wording step name
)


def workflow_text() -> str:
    return WORKFLOW_PATH.read_text(encoding="utf-8")


def step_block(name: str) -> str:
    text = workflow_text()
    marker = f"      - name: {name}\n"
    start = text.index(marker) + len(marker)
    rest = text[start:]
    next_step = re.search(r"^      - name: ", rest, re.MULTILINE)
    return rest[: next_step.start()] if next_step else rest


def step_script(name: str) -> str:
    lines = step_block(name).splitlines()
    start = lines.index("        run: |") + 1
    block = []
    for line in lines[start:]:
        if line and not line.startswith("          "):
            break
        block.append(line[10:])
    return "\n".join(block) + "\n"


def parse_github_output(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    lines = iter(text.splitlines())
    for line in lines:
        if "<<" in line:
            name, delimiter = line.split("<<", 1)
            values[name] = "\n".join(iter(lambda: next(lines), delimiter))
        else:
            name, value = line.split("=", 1)
            values[name] = value
    return values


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

# Fake kubeconform that honours -cache <dir> so tests exercise persistent disk caching
# across retries and subsequent CI runs when raw.githubusercontent.com returns 503.
FAKE_KUBECONFORM = """#!/bin/bash
set -euo pipefail
echo "kubeconform $*" >> "$CALLS"
cat >/dev/null

cache_dir=""
args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
  if [ "${args[$i]}" = "-cache" ]; then
    cache_dir="${args[$((i+1))]}"
  fi
done

if [ -z "$cache_dir" ] || [ ! -d "$cache_dir" ]; then
  echo "missing or non-existent -cache directory: '$cache_dir'" >&2
  exit 2
fi

schema_file="$cache_dir/servicemonitor_v1.json"
if [ -f "$schema_file" ]; then
  echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
  exit 0
fi

if [ "${UPSTREAM_503:-false}" = "true" ]; then
  echo "stdin - ServiceMonitor demo failed validation: error while downloading schema at https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/monitoring.coreos.com/servicemonitor_v1.json - received HTTP status 503"
  echo "Summary: 1 resource found parsing stdin - Valid: 0, Invalid: 0, Errors: 1, Skipped: 0"
  exit 1
fi

printf '{"type":"object"}\n' > "$schema_file"
echo "Summary: 1 resource found parsing stdin - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"
"""


class HelmValidateCacheContractTests(unittest.TestCase):
    def test_workflow_pins_actions_cache_with_least_privilege_permissions(self):
        text = workflow_text()
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\n")
        self.assertRegex(text, r"(?m)^    permissions:\n      contents: read\n")

        key_block = step_block(KEY_STEP_NAME)
        self.assertIn("        id: schema-cache-key\n", key_block)
        self.assertIn(
            "          KUBECONFORM_VERSION: ${{ inputs.kubeconform-version }}\n",
            key_block,
        )
        self.assertIn(
            "          K8S_VERSIONS: ${{ inputs.kubernetes-versions }}\n",
            key_block,
        )
        self.assertIn(
            "          SCHEMA_LOCATIONS: ${{ inputs.schema-locations }}\n",
            key_block,
        )

        setup_go_match = re.search(
            r"uses:\s+(actions/cache@[0-9a-f]{40})\b",
            SETUP_GO_PATH.read_text(encoding="utf-8"),
        )
        assert setup_go_match is not None
        expected_cache_uses = setup_go_match[1]

        cache_uses = re.findall(r"^\s+uses:\s+(actions/cache@\S+)", text, re.MULTILINE)
        self.assertEqual(cache_uses, [expected_cache_uses])

        cache_block = step_block("Cache Kubernetes schemas")
        self.assertIn(f"        uses: {expected_cache_uses}", cache_block)
        self.assertIn("          path: ${{ steps.schema-cache-key.outputs.dir }}\n", cache_block)
        self.assertIn("          key: ${{ steps.schema-cache-key.outputs.key }}\n", cache_block)
        self.assertIn(
            "          restore-keys: ${{ steps.schema-cache-key.outputs.restore-keys }}\n",
            cache_block,
        )

        validate_block = step_block(VALIDATE_STEP_NAME)
        self.assertIn(
            "          KUBECONFORM_CACHE_DIR: ${{ steps.schema-cache-key.outputs.dir }}\n",
            validate_block,
        )
        self.assertIn("mkdir -p", validate_block)
        self.assertIn("-cache", validate_block)


class HelmValidateCacheKeyTests(unittest.TestCase):
    def run_key_step(
        self, **overrides: str
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
        script = step_script(KEY_STEP_NAME)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner_temp = root / "runner-temp"
            output_file = root / "github_output"
            output_file.touch()
            env = {
                **os.environ,
                "RUNNER_TEMP": str(runner_temp),
                "RUNNER_OS": "Linux",
                "RUNNER_ARCH": "X64",
                "GITHUB_OUTPUT": str(output_file),
                "KUBECONFORM_VERSION": "0.8.0",
                "K8S_VERSIONS": "1.29.0",
                "SCHEMA_LOCATIONS": "default",
            } | overrides
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            outputs = parse_github_output(output_file.read_text(encoding="utf-8"))
            self.assertTrue((runner_temp / "kubeconform-cache").is_dir())
            return result, outputs

    def test_key_includes_versions_and_locations_and_creates_cache_dir(self):
        result, base = self.run_key_step()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(base["dir"].endswith("/kubeconform-cache"))
        self.assertTrue(base["key"].startswith("kubeconform-Linux-X64-0.8.0-1.29.0-"))

        restore_lines = base["restore-keys"].splitlines()
        self.assertEqual(
            restore_lines,
            [
                "kubeconform-Linux-X64-0.8.0-1.29.0-",
                "kubeconform-Linux-X64-0.8.0-",
                "kubeconform-Linux-X64-",
            ],
        )
        for prefix in restore_lines:
            self.assertTrue(base["key"].startswith(prefix), prefix)

    def test_distinct_versions_and_schema_locations_do_not_collide(self):
        _, base = self.run_key_step()
        _, other_k8s = self.run_key_step(K8S_VERSIONS="1.29.0 1.32.0")
        _, other_loc = self.run_key_step(
            SCHEMA_LOCATIONS=(
                "default https://schemas.example.test/crds/"
                "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json,\n"
                "https://schemas.example.test/extra/{{.ResourceKind}}.json"
            )
        )
        _, other_kc = self.run_key_step(KUBECONFORM_VERSION="0.9.0")

        keys = [base["key"], other_k8s["key"], other_loc["key"], other_kc["key"]]
        self.assertEqual(len(set(keys)), 4, keys)
        for key in keys:
            self.assertNotRegex(key, r"[\s,]")


class HelmValidateCachePersistenceTests(unittest.TestCase):
    def run_validate_step(
        self,
        *,
        cache_dir: Path,
        upstream_503: bool,
    ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        script = step_script(VALIDATE_STEP_NAME)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "fake"
            fake.mkdir()
            (fake / "helm").write_text(FAKE_HELM, encoding="utf-8")
            (fake / "helm").chmod(0o755)
            (fake / "kubeconform").write_text(FAKE_KUBECONFORM, encoding="utf-8")
            (fake / "kubeconform").chmod(0o755)
            (fake / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> "$CALLS"\n')
            (fake / "sleep").chmod(0o755)

            calls = root / "calls"
            calls.touch()
            env = {
                **os.environ,
                "PATH": str(fake) + os.pathsep + os.environ["PATH"],
                "CALLS": str(calls),
                "UPSTREAM_503": "true" if upstream_503 else "false",
                "CHART": "charts/demo",
                "RELEASE": "demo",
                "K8S_VERSIONS": "1.29.0",
                "PERMUTATIONS": "",
                "VALUES_GLOB": "",
                "SCHEMA_LOCATIONS": "default https://schemas.example.test/crds/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json",
                "IGNORE_MISSING": "false",
                "KUBECONFORM_CACHE_DIR": str(cache_dir),
            }
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            return result, calls.read_text(encoding="utf-8").splitlines()

    def test_persistent_cache_dir_is_created_and_survives_for_503_outage_run(self):
        with tempfile.TemporaryDirectory() as directory:
            cache_dir = Path(directory) / "nested" / "kubeconform-cache"
            self.assertFalse(cache_dir.exists())

            first, first_calls = self.run_validate_step(cache_dir=cache_dir, upstream_503=False)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertTrue(cache_dir.is_dir())
            self.assertTrue((cache_dir / "servicemonitor_v1.json").is_file())
            self.assertTrue(
                any(
                    f"-cache {cache_dir}" in line
                    for line in first_calls
                    if line.startswith("kubeconform ")
                )
            )

            # Second run with cached schema passes immediately even when upstream returns 503.
            second, second_calls = self.run_validate_step(cache_dir=cache_dir, upstream_503=True)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertEqual(
                len([line for line in second_calls if line.startswith("kubeconform ")]), 1
            )
            self.assertEqual([line for line in second_calls if line.startswith("sleep ")], [])


if __name__ == "__main__":
    unittest.main()
