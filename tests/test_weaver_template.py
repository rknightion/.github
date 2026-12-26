from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RENOVATE_CONFIG_PATH = REPO_ROOT / "renovate.json"
WEAVER_DIR = REPO_ROOT / "docs" / "weaver-go"
TEMPLATE_DIR = WEAVER_DIR / "template"
SHARED_REGISTRY_DIR = REPO_ROOT / "telemetry" / "registry"
README_PATH = WEAVER_DIR / "README.md"
SEMCONV_JUST_PATH = TEMPLATE_DIR / "semconv.just"
CI_SNIPPET_PATH = TEMPLATE_DIR / "ci-semconv.yml"

EXPECTED_TEMPLATE_FILES = [
    "semconv.just",
    "ci-semconv.yml",
    "telemetry/registry/manifest.yaml",
    "telemetry/registry/attributes.yaml",
    "telemetry/registry/metrics.yaml",
    "telemetry/registry/spans.yaml",
    "telemetry/templates/registry/go/weaver.yaml",
    "telemetry/templates/registry/go/attributes.go.j2",
    "telemetry/templates/registry/go/metrics.go.j2",
    "telemetry/templates/registry/go/spans.go.j2",
    "telemetry/templates/registry/markdown/weaver.yaml",
    "telemetry/templates/registry/markdown/telemetry.md.j2",
]

DIGEST_PIN_RE = re.compile(
    r"#\s*renovate:\s*datasource=docker\s+depName=otel/weaver\n"
    r'weaver_version\s*:=\s*"v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}"'
)


def _renovate_regex_to_python(pattern: str) -> re.Pattern[str]:
    converted = re.sub(r"\(\?<([A-Za-z_][A-Za-z0-9_]*)>", r"(?P<\1>", pattern)
    return re.compile(converted)


def _renovate_file_pattern_matches(pattern: str, rel_path: str) -> bool:
    if len(pattern) >= 2 and pattern.startswith("/") and pattern.endswith("/"):
        return re.search(pattern[1:-1], rel_path) is not None
    return pattern == rel_path


def _assert_weaver_custom_manager(
    test: unittest.TestCase,
    managers: list[dict[str, Any]],
    *,
    expected_files: list[str],
    semconv_just_text: str,
    expected_tag: str,
    expected_digest: str,
    source_label: str,
) -> None:
    matching = [
        m
        for m in managers
        if m.get("customType") == "regex"
        and all(
            any(
                _renovate_file_pattern_matches(fp, rel_path)
                for fp in m.get("managerFilePatterns", [])
            )
            for rel_path in expected_files
        )
    ]
    test.assertTrue(
        matching,
        f"{source_label} must define a customManagers regex entry matching {expected_files}",
    )
    manager = matching[0]
    test.assertNotIn(
        "extractVersion",
        manager,
        f"{source_label} must not use unsupported extractVersion field",
    )
    match_strings = manager.get("matchStrings", [])
    test.assertTrue(match_strings, f"{source_label} customManager must define matchStrings")

    compiled_patterns = [_renovate_regex_to_python(raw) for raw in match_strings]

    found: re.Match[str] | None = None
    for compiled in compiled_patterns:
        found = compiled.search(semconv_just_text)
        if found is not None:
            break
    test.assertIsNotNone(
        found,
        f"{source_label} matchStrings did not match docs/weaver-go/template/semconv.just",
    )
    assert found is not None
    groups = found.groupdict()
    test.assertEqual(groups.get("datasource"), "docker")
    test.assertEqual(groups.get("depName"), "otel/weaver")
    test.assertEqual(groups.get("currentValue"), expected_tag)
    test.assertEqual(groups.get("currentDigest"), expected_digest)

    # Also verify exact capture extraction on a synthetic future bump fixture so the
    # regex stays tested independently of whichever version is currently pinned.
    synthetic_digest = "sha256:" + "a1b2c3d4" * 8
    synthetic_fixture = (
        "# renovate: datasource=docker depName=otel/weaver\n"
        f'weaver_version := "v9.8.7@{synthetic_digest}"\n'
    )
    synthetic_match: re.Match[str] | None = None
    for compiled in compiled_patterns:
        synthetic_match = compiled.search(synthetic_fixture)
        if synthetic_match is not None:
            break
    test.assertIsNotNone(
        synthetic_match,
        f"{source_label} matchStrings did not match synthetic bump fixture",
    )
    assert synthetic_match is not None
    syn_groups = synthetic_match.groupdict()
    test.assertEqual(syn_groups.get("datasource"), "docker")
    test.assertEqual(syn_groups.get("depName"), "otel/weaver")
    test.assertEqual(syn_groups.get("currentValue"), "v9.8.7")
    test.assertEqual(syn_groups.get("currentDigest"), synthetic_digest)


def _run(
    cmd: list[str],
    *,
    cwd: Path,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _docker_available() -> tuple[bool, str]:
    for tool in ("docker", "just", "go", "gofmt"):
        if shutil.which(tool) is None:
            return False, f"required tool {tool!r} is not on PATH"
    probe = _run(["docker", "info", "--format", "{{.ServerVersion}}"], cwd=REPO_ROOT, timeout=15)
    if probe.returncode != 0:
        detail = (probe.stderr or probe.stdout).strip()
        return False, f"docker daemon is not reachable: {detail}"
    return True, probe.stdout.strip()


class WeaverTemplateStaticTests(unittest.TestCase):
    def test_expected_files_exist_and_are_generic(self) -> None:
        self.assertTrue(README_PATH.is_file(), f"missing {README_PATH}")
        for rel in EXPECTED_TEMPLATE_FILES:
            path = TEMPLATE_DIR / rel
            self.assertTrue(path.is_file(), f"missing template file {path}")
            content = path.read_text(encoding="utf-8")
            self.assertNotIn(
                "rss2torznab",
                content.lower(),
                f"template file {rel} must not hardcode a consumer repository name",
            )

    def test_semconv_just_has_digest_pin_and_recipes(self) -> None:
        content = SEMCONV_JUST_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            content,
            DIGEST_PIN_RE,
            "semconv.just must carry a Renovate-annotated digest pin for otel/weaver",
        )
        for recipe in ("semconv:", "semconv-check:", "semconv-live-check"):
            self.assertIn(recipe, content, f"semconv.just must define {recipe}")
        self.assertNotIn(
            "set shell",
            content,
            "semconv.just should stay importable without clashing with a root justfile shell",
        )
        if shutil.which("just") is not None:
            fmt = _run(
                ["just", "--fmt", "--check", "--justfile", str(SEMCONV_JUST_PATH)],
                cwd=REPO_ROOT,
                timeout=15,
            )
            self.assertEqual(
                fmt.returncode,
                0,
                f"semconv.just is not formatted for just --fmt:\n{fmt.stdout}\n{fmt.stderr}",
            )

    def test_ci_snippet_calls_semconv_check_safely(self) -> None:
        content = CI_SNIPPET_PATH.read_text(encoding="utf-8")
        self.assertIn("just semconv-check </dev/null", content)
        self.assertIn("persist-credentials: false", content)
        self.assertIn("permissions:", content)
        self.assertIn("timeout-minutes:", content)

    def test_manifest_uses_v2_format_and_pinned_upstream_semconv(self) -> None:
        manifest = (TEMPLATE_DIR / "telemetry" / "registry" / "manifest.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("file_format: definition_manifest/2.0", manifest)
        self.assertIn("https://opentelemetry.io/schemas/1.43.0", manifest)
        self.assertIn("v1.43.0.zip[model]", manifest)

    def test_readme_documents_commands_and_uses_plain_dashes(self) -> None:
        readme = README_PATH.read_text(encoding="utf-8")
        for token in (
            "weaver registry check",
            "weaver registry generate",
            "weaver registry live-check",
            "just semconv-check </dev/null",
            "renovate: datasource=docker depName=otel/weaver",
        ):
            self.assertIn(token, readme, f"README must document {token!r}")
        self.assertNotIn("\u2014", readme, "README must not contain em dashes")
        self.assertNotIn("\u2013", readme, "README must not contain en dashes")

    def test_renovate_custom_managers_match_semconv_just(self) -> None:
        semconv_text = SEMCONV_JUST_PATH.read_text(encoding="utf-8")
        live_pin = re.search(
            r'^weaver_version\s*:=\s*"([^"@]+)@(sha256:[0-9a-f]+)"',
            semconv_text,
            flags=re.MULTILINE,
        )
        self.assertIsNotNone(
            live_pin,
            "docs/weaver-go/template/semconv.just must define a digest-pinned weaver_version",
        )
        assert live_pin is not None
        live_tag, live_digest = live_pin.group(1), live_pin.group(2)
        self.assertRegex(live_tag, r"^v\d+\.\d+\.\d+$")
        self.assertRegex(live_digest, r"^sha256:[0-9a-f]{64}$")

        repo_renovate = json.loads(RENOVATE_CONFIG_PATH.read_text(encoding="utf-8"))
        _assert_weaver_custom_manager(
            self,
            repo_renovate.get("customManagers", []),
            expected_files=["docs/weaver-go/template/semconv.just"],
            semconv_just_text=semconv_text,
            expected_tag=live_tag,
            expected_digest=live_digest,
            source_label="renovate.json",
        )

        readme = README_PATH.read_text(encoding="utf-8")
        json_blocks = re.findall(r"```json\n(.*?)\n```", readme, flags=re.DOTALL)
        self.assertTrue(
            json_blocks,
            "docs/weaver-go/README.md must include a JSON Renovate customManagers snippet",
        )
        snippet_managers: list[dict[str, Any]] = []
        for block in json_blocks:
            parsed = json.loads(block)
            if isinstance(parsed, dict) and isinstance(parsed.get("customManagers"), list):
                snippet_managers.extend(parsed["customManagers"])
        _assert_weaver_custom_manager(
            self,
            snippet_managers,
            expected_files=["justfile", "semconv.just"],
            semconv_just_text=semconv_text,
            expected_tag=live_tag,
            expected_digest=live_digest,
            source_label="docs/weaver-go/README.md JSON snippet",
        )

    def test_shared_registry_pins_the_same_upstream_semconv_as_the_template(self) -> None:
        def upstream(path: Path) -> list[str]:
            return re.findall(r"\S*open-telemetry/semantic-conventions\S*", path.read_text())

        shared = upstream(SHARED_REGISTRY_DIR / "manifest.yaml")
        self.assertEqual(len(shared), 1)
        self.assertEqual(
            shared, upstream(TEMPLATE_DIR / "telemetry" / "registry" / "manifest.yaml")
        )


class WeaverTemplateRetryTests(unittest.TestCase):
    def test_semconv_retries_registry_transport_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="weaver-retry-") as temp:
            root = Path(temp)
            shutil.copy2(SEMCONV_JUST_PATH, root / "semconv.just")
            (root / "justfile").write_text("import 'semconv.just'\n")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake_docker = r"""#!/usr/bin/env bash
set -euo pipefail
while [[ "$1" != registry ]]; do shift; done
command=$2
if [[ "$command" == generate ]]; then command="$command $7"; fi
already_called=$(grep -Fxc "$command" calls || true)
echo "$command" >> calls
case "$MODE" in
    wrong_tag)
        echo 'Git error occurred while cloning `https://example.test/registry.git`: ref v0.0.0 does not exist' >&2
        exit 17 ;;
    transient|persistent)
        if [[ "$already_called" == 0 || "$MODE" == persistent ]]; then
            echo '  x Git error occurred while cloning `https://example.test/' >&2
            echo '  │ registry.git`: An IO error occurred when talking to the server' >&2
            exit 17
        fi ;;
esac
if [[ "$2" == generate ]]; then
    output=".${8#/src}"
    mkdir -p "$output"
    case "$7" in
        go) echo 'package semconv' > "$output/attributes.go" ;;
        markdown) echo '# Telemetry' > "$output/telemetry.md" ;;
        *) exit 3 ;;
    esac
fi
"""
            for tool, source in (
                ("docker", fake_docker),
                ("gofmt", "#!/bin/sh\nexit 0\n"),
                ("sleep", "#!/bin/sh\nexit 0\n"),
            ):
                path = bin_dir / tool
                path.write_text(source)
                path.chmod(0o755)

            for recipe, mode, status, expected_calls in (
                ("semconv", "transient", 0, ["check", "generate go", "generate markdown"]),
                ("semconv-check", "transient", 0, ["check", "generate go", "generate markdown"]),
                ("semconv-check", "wrong_tag", 17, ["check"]),
                ("semconv-check", "persistent", 17, ["check", "check", "check"]),
            ):
                with self.subTest(recipe=recipe, mode=mode):
                    (root / "calls").write_text("")
                    result = _run(
                        [
                            "env",
                            f"PATH={bin_dir}{os.pathsep}{os.environ['PATH']}",
                            f"MODE={mode}",
                            "just",
                            recipe,
                        ],
                        cwd=root,
                        timeout=15,
                    )
                    self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                    calls = [
                        call
                        for call in expected_calls
                        for _ in range(2 if mode == "transient" else 1)
                    ]
                    self.assertEqual((root / "calls").read_text().splitlines(), calls)
                    if mode == "wrong_tag":
                        self.assertIn("ref v0.0.0 does not exist", result.stderr)


class WeaverTemplateEndToEndTests(unittest.TestCase):
    def _setup_fixture_repo(self, root: Path) -> None:
        shutil.copytree(TEMPLATE_DIR / "telemetry", root / "telemetry")
        shutil.copy2(SEMCONV_JUST_PATH, root / "semconv.just")
        (root / "justfile").write_text(
            'set shell := ["bash", "-euo", "pipefail", "-c"]\n\nimport \'semconv.just\'\n',
            encoding="utf-8",
        )
        # Provide a local stub for go.opentelemetry.io/otel/attribute so `go build`
        # and `go vet` type-check the generated package without network access.
        stub_dir = root / "stub-otel" / "attribute"
        stub_dir.mkdir(parents=True)
        (root / "stub-otel" / "go.mod").write_text(
            "module go.opentelemetry.io/otel\n\ngo 1.24\n",
            encoding="utf-8",
        )
        (stub_dir / "attribute.go").write_text(
            "package attribute\n\n"
            "type Key string\n\n"
            "type KeyValue struct {\n"
            "\tKey   Key\n"
            "\tValue any\n"
            "}\n\n"
            "func (k Key) String(v string) KeyValue { return KeyValue{Key: k, Value: v} }\n"
            "func (k Key) Int(v int) KeyValue       { return KeyValue{Key: k, Value: v} }\n",
            encoding="utf-8",
        )
        (root / "go.mod").write_text(
            "module example.com/myapp\n\n"
            "go 1.24\n\n"
            "require go.opentelemetry.io/otel v0.0.0\n\n"
            "replace go.opentelemetry.io/otel => ./stub-otel\n",
            encoding="utf-8",
        )

    def test_semconv_generate_compile_check_and_detect_drift(self) -> None:
        ok, detail = _docker_available()
        if not ok:
            if os.environ.get("CI"):
                self.fail(f"end-to-end Weaver test cannot run in CI: {detail}")
            self.skipTest(detail)

        with tempfile.TemporaryDirectory(prefix="weaver-go-template-") as raw_tmp:
            repo = Path(raw_tmp).resolve()
            self._setup_fixture_repo(repo)

            # 1. Generate Go constants and Markdown docs from the starter registry.
            gen = _run(["just", "semconv"], cwd=repo, timeout=180)
            self.assertEqual(
                gen.returncode,
                0,
                f"just semconv failed:\nstdout:\n{gen.stdout}\nstderr:\n{gen.stderr}",
            )

            semconv_dir = repo / "internal" / "telemetry" / "semconv"
            attrs_go = semconv_dir / "attributes.go"
            metrics_go = semconv_dir / "metrics.go"
            spans_go = semconv_dir / "spans.go"
            docs_md = repo / "docs" / "telemetry.md"

            for generated in (attrs_go, metrics_go, spans_go, docs_md):
                self.assertTrue(generated.is_file(), f"expected generated file {generated}")

            attrs_text = attrs_go.read_text(encoding="utf-8")
            self.assertIn('JobNameKey = attribute.Key("myapp.job.name")', attrs_text)
            self.assertIn('JobOutcomeOk = JobOutcomeKey.String("ok")', attrs_text)
            self.assertNotIn(
                "http.request.method",
                attrs_text,
                "upstream dependency attributes must not leak into custom attributes.go",
            )

            # 2. Generated Go files must be gofmt-clean and compile/vet cleanly.
            gofmt = _run(["gofmt", "-l", str(semconv_dir)], cwd=repo, timeout=30)
            self.assertEqual(gofmt.returncode, 0, gofmt.stderr)
            self.assertEqual(gofmt.stdout.strip(), "", f"unformatted Go files: {gofmt.stdout}")

            build = _run(["go", "build", "./internal/telemetry/semconv/..."], cwd=repo, timeout=60)
            self.assertEqual(build.returncode, 0, f"go build failed:\n{build.stderr}")

            vet = _run(["go", "vet", "./internal/telemetry/semconv/..."], cwd=repo, timeout=60)
            self.assertEqual(vet.returncode, 0, f"go vet failed:\n{vet.stderr}")

            # 3. Clean semconv-check must pass and leave no temp directory behind.
            clean_check = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertEqual(
                clean_check.returncode,
                0,
                f"just semconv-check failed on clean output:\n{clean_check.stdout}\n{clean_check.stderr}",
            )
            self.assertIn("semconv: generated files are current", clean_check.stdout)
            tools_dir = repo / ".tools"
            leftover = list(tools_dir.glob("semconv-check*")) if tools_dir.exists() else []
            self.assertEqual(leftover, [], f"semconv-check left temp dirs behind: {leftover}")

            # 4. Mutate a generated Go constant -> semconv-check must fail with diff.
            original_attrs = attrs_text
            drifted_attrs = original_attrs.replace(
                'attribute.Key("myapp.job.name")',
                'attribute.Key("myapp.job.drifted")',
            )
            self.assertNotEqual(original_attrs, drifted_attrs)
            attrs_go.write_text(drifted_attrs, encoding="utf-8")

            go_drift = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertNotEqual(
                go_drift.returncode,
                0,
                "just semconv-check must fail when a generated Go constant drifts",
            )
            combined_go_drift = go_drift.stdout + go_drift.stderr
            self.assertIn("myapp.job.drifted", combined_go_drift)
            attrs_go.write_text(original_attrs, encoding="utf-8")

            # 5. Mutate docs/telemetry.md -> semconv-check must fail with diff.
            original_docs = docs_md.read_text(encoding="utf-8")
            docs_md.write_text(original_docs + "\nstale line\n", encoding="utf-8")

            doc_drift = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertNotEqual(
                doc_drift.returncode,
                0,
                "just semconv-check must fail when docs/telemetry.md drifts",
            )
            combined_doc_drift = doc_drift.stdout + doc_drift.stderr
            self.assertIn("stale line", combined_doc_drift)
            docs_md.write_text(original_docs, encoding="utf-8")

            # 6. Break a registry reference -> semconv-check must fail in weaver registry check.
            metrics_yaml = repo / "telemetry" / "registry" / "metrics.yaml"
            original_metrics_yaml = metrics_yaml.read_text(encoding="utf-8")
            metrics_yaml.write_text(
                original_metrics_yaml.replace("myapp.job.name", "myapp.does.not.exist", 1),
                encoding="utf-8",
            )

            invalid_reg = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertNotEqual(
                invalid_reg.returncode,
                0,
                "just semconv-check must fail when the registry references an unknown attribute",
            )
            metrics_yaml.write_text(original_metrics_yaml, encoding="utf-8")

            # 7. Restoring the clean files must return semconv-check to green.
            restored_check = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertEqual(
                restored_check.returncode,
                0,
                f"just semconv-check failed after restore:\n{restored_check.stdout}\n{restored_check.stderr}",
            )

    def test_consumer_generates_shared_exporter_names(self) -> None:
        """A registry that depends on OpenTelemetry's and on telemetry/registry gets both."""
        ok, detail = _docker_available()
        if not ok:
            if os.environ.get("CI"):
                self.fail(f"end-to-end Weaver test cannot run in CI: {detail}")
            self.skipTest(detail)

        with tempfile.TemporaryDirectory(prefix="weaver-shared-names-") as raw_tmp:
            repo = Path(raw_tmp).resolve()
            self._setup_fixture_repo(repo)
            # The recipes mount only the consumer, so the shared registry is copied inside it.
            shutil.copytree(SHARED_REGISTRY_DIR, repo / "shared-registry")
            readme = README_PATH.read_text(encoding="utf-8")
            dependency = re.search(
                r"^  - schema_url: \S+/rknightion/\S+\n    registry_path: (\S+)$",
                readme,
                re.MULTILINE,
            )
            self.assertIsNotNone(dependency, "README must show the shared registry dependency")
            assert dependency is not None
            manifest = repo / "telemetry" / "registry" / "manifest.yaml"
            manifest.write_text(
                manifest.read_text(encoding="utf-8")
                + dependency.group(0).replace(dependency.group(1), "/src/shared-registry")
                + "\n",
                encoding="utf-8",
            )
            imports = re.search(r"^```yaml\n(imports:\n.*?)^```$", readme, re.MULTILINE | re.DOTALL)
            self.assertIsNotNone(imports, "README must show the imports file")
            assert imports is not None
            shared_yaml = repo / "telemetry" / "registry" / "shared.yaml"
            shared_yaml.write_text(imports.group(1), encoding="utf-8")

            gen = _run(["just", "semconv"], cwd=repo, timeout=180)
            self.assertEqual(gen.returncode, 0, f"{gen.stdout}\n{gen.stderr}")
            semconv_dir = repo / "internal" / "telemetry" / "semconv"
            metrics = (semconv_dir / "metrics.go").read_text(encoding="utf-8")
            for go_name, name, unit in (
                (
                    "IoM7kniExporterCollectorLastSuccessTimestamp",
                    "io.m7kni.exporter.collector.last_success.timestamp",
                    "s",
                ),
                ("IoM7kniExporterCollectorDuration", "io.m7kni.exporter.collector.duration", "s"),
                ("IoM7kniExporterCollectorErrors", "io.m7kni.exporter.collector.errors", "{error}"),
                ("OtelSdkExporterOperationDuration", "otel.sdk.exporter.operation.duration", "s"),
                ("JobRuns", "myapp.job.runs", "{run}"),
            ):
                self.assertRegex(metrics, rf'\b{go_name}Name\s+= "{re.escape(name)}"')
                self.assertRegex(metrics, rf'\b{go_name}Unit\s+= "{re.escape(unit)}"')
            self.assertIn(
                'IoM7kniExporterCollectorNameKey = attribute.Key("io.m7kni.exporter.collector.name")',
                (semconv_dir / "attributes.go").read_text(encoding="utf-8"),
            )
            build = _run(["go", "build", "./internal/telemetry/semconv/..."], cwd=repo, timeout=60)
            self.assertEqual(build.returncode, 0, build.stderr)

            # Weaver only warns about an import that matches nothing; the drift check must catch it.
            shared_yaml.write_text(
                imports.group(1).replace("collector.errors", "collector.no_such_name"),
                encoding="utf-8",
            )
            lost = _run(["just", "semconv-check"], cwd=repo, timeout=180)
            self.assertNotEqual(lost.returncode, 0)
            self.assertIn("IoM7kniExporterCollectorErrorsName", lost.stdout + lost.stderr)


if __name__ == "__main__":
    unittest.main()
