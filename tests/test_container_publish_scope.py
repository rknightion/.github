"""The Trivy scope and pre-merge gates of container-publish.

Stable releases, pull requests and merge-queue builds keep the full scan on both platforms.
Release candidates and edge builds scan linux/amd64 only and gate only on fixable findings,
while their SARIF keeps the unfixed ones. A caller that sets `trivy-scan-all-platforms` gets
that light scan, SARIF upload and gate on every platform. Pull requests, `pull_request_target`
and `merge_group` stay build-and-scan pre-merge gates that never publish digests, cache layers,
manifests or Helm charts. The step and job conditions are read from the workflow and evaluated,
so an edit to an `if:` is what these tests observe.
"""

import re
import unittest
from pathlib import Path

from gh_expr import evaluate

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/container-publish.yml").read_text()


def job(name):
    match = re.search(
        rf"^  {re.escape(name)}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", WORKFLOW, re.MULTILINE | re.DOTALL
    )
    if not match:
        raise AssertionError(f"missing job {name}")
    return match.group(1)


BUILD = job("build")
MERGE = job("merge")
HELM = job("helm")


def step(name):
    match = re.search(
        rf"^      - name: {re.escape(name)}\n(.*?)(?=^      (?:- name:|#)|\Z)",
        BUILD,
        re.MULTILINE | re.DOTALL,
    )
    if not match:
        raise AssertionError(f"missing step {name}")
    return match.group(1)


def field(text, key, indent=8):
    match = re.search(rf"^{' ' * indent}{re.escape(key)}: (.+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


SCOPE_MATCH = re.search(r"^      IMAGE_SCAN_SCOPE: (.+)$", BUILD, re.MULTILINE)
if SCOPE_MATCH is None:
    raise AssertionError("missing IMAGE_SCAN_SCOPE")
SCOPE = SCOPE_MATCH.group(1)
BUILD_OCI = step("Build OCI layout")
INSTALL = step("Install verified Trivy release")
SCAN = step("Run Trivy vulnerability scanner")
UPLOAD = step("Upload Trivy SARIF")
LIGHT = step("Gate a release candidate or edge build on fixable findings")
ENFORCE = step("Enforce Trivy security gate")
PREMERGE_EVENTS = ("pull_request", "pull_request_target", "merge_group")
PUBLISH_EVENTS = ("push", "release", "workflow_dispatch", "workflow_run")
PLATFORMS = ("linux/amd64", "linux/arm64")


def scope(event, tag):
    return evaluate(SCOPE, {"github.event_name": event, "inputs.release-tag": tag})


class Scope(unittest.TestCase):
    def test_which_builds_are_light(self):
        cases = (
            ("push", "v1.2.3", "full"),  # stable release from release-please
            ("workflow_dispatch", "v1.2.3", "full"),
            ("push", "v2.0.0-beta.1", "full"),  # a deliberate prerelease is not an RC
            ("pull_request", "", "full"),  # pre-merge gates are never weakened
            ("pull_request_target", "", "full"),
            ("merge_group", "", "full"),
            ("workflow_run", "v1.2.3-rc.4", "light"),  # auto-rc
            ("push", "v1.2.3-rc.239", "light"),
            ("push", "", "light"),  # edge build on main
            ("workflow_dispatch", "", "light"),
        )
        for event, tag, expected in cases:
            with self.subTest(event=event, tag=tag):
                self.assertEqual(scope(event, tag), expected)

    def context(
        self,
        scope_value,
        platform,
        trivy=True,
        scan_outcome=None,
        light_outcome=None,
        all_platforms=False,
    ):
        return {
            "inputs.trivy": trivy,
            "inputs.trivy-scan-all-platforms": all_platforms,
            "env.IMAGE_SCAN_SCOPE": scope_value,
            "matrix.platform": platform,
            "steps.trivy.outcome": scan_outcome,
            "steps.trivy-light.outcome": light_outcome,
            "inputs.trivy-ignore-unfixed": False,
        }

    def runs(self, text, ctx):
        condition = field(text, "if")
        return True if condition is None else bool(evaluate(condition, ctx))

    def test_full_scope_scans_both_platforms_and_fails_on_findings(self):
        for platform in PLATFORMS:
            with self.subTest(platform=platform):
                ctx = self.context("full", platform)
                self.assertTrue(self.runs(INSTALL, ctx))
                self.assertTrue(self.runs(SCAN, ctx))
                self.assertEqual(evaluate(field(SCAN, "exit-code", 10), ctx), "1")
                self.assertFalse(
                    self.runs(LIGHT, self.context("full", platform, scan_outcome="success"))
                )
                self.assertTrue(
                    self.runs(ENFORCE, self.context("full", platform, scan_outcome="failure"))
                )
                self.assertFalse(
                    self.runs(
                        ENFORCE,
                        self.context(
                            "full", platform, scan_outcome="success", light_outcome="skipped"
                        ),
                    )
                )

    def test_light_scope_scans_amd64_only(self):
        amd, arm = self.context("light", "linux/amd64"), self.context("light", "linux/arm64")
        self.assertTrue(self.runs(INSTALL, amd))
        self.assertTrue(self.runs(SCAN, amd))
        self.assertFalse(self.runs(INSTALL, arm))
        self.assertFalse(self.runs(SCAN, arm))
        # The skipped scan leaves the gate steps skipped too, so arm64 publishes ungated by Trivy.
        self.assertFalse(
            self.runs(LIGHT, self.context("light", "linux/arm64", scan_outcome="skipped"))
        )
        self.assertFalse(
            self.runs(
                ENFORCE,
                self.context(
                    "light", "linux/arm64", scan_outcome="skipped", light_outcome="skipped"
                ),
            )
        )

    def test_all_platforms_input_is_an_opt_in_boolean(self):
        match = re.search(
            r"^      trivy-scan-all-platforms:\n((?:^        .*\n)+)", WORKFLOW, re.MULTILINE
        )
        if match is None:
            self.fail("missing trivy-scan-all-platforms input")
        self.assertEqual(field(match.group(1), "type"), "boolean")
        self.assertEqual(field(match.group(1), "default"), "false")

    def test_opt_in_light_scope_scans_uploads_and_gates_every_platform(self):
        for platform in PLATFORMS:
            with self.subTest(platform=platform):
                ctx = self.context("light", platform, all_platforms=True)
                self.assertTrue(self.runs(INSTALL, ctx))
                self.assertTrue(self.runs(SCAN, ctx))
                # Still the light scope: the SARIF scan does not fail on findings.
                self.assertEqual(evaluate(field(SCAN, "exit-code", 10), ctx), "0")
                self.assertTrue(
                    self.runs(
                        LIGHT,
                        self.context("light", platform, scan_outcome="success", all_platforms=True),
                    )
                )
                self.assertTrue(
                    self.runs(
                        ENFORCE,
                        self.context(
                            "light",
                            platform,
                            scan_outcome="success",
                            light_outcome="failure",
                            all_platforms=True,
                        ),
                    )
                )
                self.assertTrue(
                    self.runs(
                        ENFORCE,
                        self.context(
                            "light",
                            platform,
                            scan_outcome="failure",
                            light_outcome="skipped",
                            all_platforms=True,
                        ),
                    )
                )

    def test_sarif_upload_follows_the_scan_on_each_platform(self):
        # The upload runs wherever the scan wrote this platform's SARIF, under a per-platform
        # category, so it reaches arm64 whenever the scan does.
        condition = field(UPLOAD, "if")
        self.assertEqual(
            condition,
            "inputs.trivy && inputs.trivy-upload-sarif && "
            "hashFiles(format('trivy-{0}.sarif', env.PLATFORM_PAIR)) != ''",
        )
        self.assertEqual(field(SCAN, "output", 10), "trivy-${{ env.PLATFORM_PAIR }}.sarif")
        self.assertEqual(field(UPLOAD, "sarif_file", 10), field(SCAN, "output", 10))
        self.assertIn("${{ env.PLATFORM_PAIR }}", field(UPLOAD, "category", 10))

    def test_opt_in_leaves_the_full_scope_unchanged(self):
        for platform in PLATFORMS:
            with self.subTest(platform=platform):
                ctx = self.context("full", platform, all_platforms=True)
                self.assertTrue(self.runs(INSTALL, ctx))
                self.assertTrue(self.runs(SCAN, ctx))
                self.assertEqual(evaluate(field(SCAN, "exit-code", 10), ctx), "1")
                self.assertFalse(
                    self.runs(
                        LIGHT,
                        self.context("full", platform, scan_outcome="success", all_platforms=True),
                    )
                )

    def test_light_scope_writes_full_sarif_then_gates_on_fixable_findings(self):
        amd = self.context("light", "linux/amd64", scan_outcome="success")
        # The SARIF scan does not fail on findings, and keeps the caller's own unfixed setting.
        self.assertEqual(evaluate(field(SCAN, "exit-code", 10), amd), "0")
        self.assertEqual(field(SCAN, "ignore-unfixed", 10), "${{ inputs.trivy-ignore-unfixed }}")
        self.assertTrue(self.runs(LIGHT, amd))
        for key, value in (
            ("exit-code", '"1"'),
            ("ignore-unfixed", "true"),
            ("severity", "CRITICAL,HIGH"),
            ("skip-setup-trivy", "true"),
            ("cache", "false"),
            ("input", field(SCAN, "input", 10)),
            ("trivyignores", field(SCAN, "trivyignores", 10)),
        ):
            with self.subTest(key=key):
                self.assertEqual(field(LIGHT, key, 10), value)
        self.assertEqual(field(LIGHT, "uses"), field(SCAN, "uses"))
        self.assertEqual(field(LIGHT, "continue-on-error"), "true")
        # Either a failing light gate or a scanner error in the SARIF scan fails the build.
        self.assertTrue(
            self.runs(
                ENFORCE,
                self.context(
                    "light", "linux/amd64", scan_outcome="success", light_outcome="failure"
                ),
            )
        )
        self.assertTrue(
            self.runs(
                ENFORCE,
                self.context(
                    "light", "linux/amd64", scan_outcome="failure", light_outcome="skipped"
                ),
            )
        )
        self.assertFalse(
            self.runs(
                ENFORCE,
                self.context(
                    "light", "linux/amd64", scan_outcome="success", light_outcome="success"
                ),
            )
        )
        # A scanner error skips the light gate rather than running it on a missing DB.
        self.assertFalse(
            self.runs(LIGHT, self.context("light", "linux/amd64", scan_outcome="failure"))
        )

    def test_trivy_off_runs_nothing(self):
        for scope_value in ("full", "light"):
            for platform in PLATFORMS:
                for all_platforms in (False, True):
                    ctx = self.context(
                        scope_value,
                        platform,
                        trivy=False,
                        scan_outcome="skipped",
                        light_outcome="skipped",
                        all_platforms=all_platforms,
                    )
                    for text in (INSTALL, SCAN, LIGHT, ENFORCE):
                        self.assertFalse(self.runs(text, ctx))

    def test_gate_order_and_publish_after_it(self):
        names = re.findall(r"(?m)^      - name: (.+)$", BUILD)
        order = [
            "Install verified Trivy release",
            "Run Trivy vulnerability scanner",
            "Upload Trivy SARIF",
            "Gate a release candidate or edge build on fixable findings",
            "Enforce Trivy security gate",
            "Publish scanned digest",
        ]
        self.assertEqual([n for n in names if n in order], order)

    def test_scope_variable_is_not_read_by_trivy(self):
        # Trivy maps every TRIVY_* variable to a flag; the job-level scope must not be one.
        job_env = re.search(r"^    env:\n((?:^      .*\n)+)", BUILD, re.MULTILINE)
        if job_env is None:
            self.fail("missing build environment")
        self.assertNotRegex(job_env.group(1), r"(?m)^      TRIVY_")


class PreMergePublishGates(unittest.TestCase):
    PUBLISH_STEPS = (
        "Install ORAS",
        "Publish scanned digest",
        "Export digest",
        "Upload digest",
    )

    def test_premerge_events_skip_all_build_publish_steps(self):
        names = re.findall(r"(?m)^      - name: (.+)$", BUILD)
        after_gate = names[names.index("Enforce Trivy security gate") + 1 :]
        # Every post-gate step other than tracing-token cleanup must be in the gated publish set.
        self.assertEqual(
            [name for name in after_gate if name != "Revoke the tracing token"],
            list(self.PUBLISH_STEPS),
        )
        for name in self.PUBLISH_STEPS:
            condition = field(step(name), "if")
            self.assertIsNotNone(condition, f"step {name!r} must have an if condition")
            assert condition is not None
            for event in PREMERGE_EVENTS:
                with self.subTest(step=name, event=event):
                    self.assertFalse(
                        bool(evaluate(condition, {"github.event_name": event, "success()": True})),
                        f"step {name!r} must not run on {event}",
                    )
            for event in PUBLISH_EVENTS:
                with self.subTest(step=name, event=event):
                    self.assertTrue(
                        bool(evaluate(condition, {"github.event_name": event, "success()": True})),
                        f"step {name!r} must run on {event}",
                    )
        for name in ("Install ORAS", "Publish scanned digest"):
            condition = field(step(name), "if")
            assert condition is not None
            self.assertFalse(
                bool(evaluate(condition, {"github.event_name": "push", "success()": False})),
                f"step {name!r} must not run after an earlier failure",
            )

    def test_premerge_events_skip_registry_cache_write(self):
        cache_to = field(BUILD_OCI, "cache-to", indent=10)
        self.assertIsNotNone(cache_to, "Build OCI layout must configure cache-to")
        assert cache_to is not None
        base_ctx = {
            "env.REGISTRY": "ghcr.io",
            "env.IMAGE_NAME": "owner/repo",
            "env.PLATFORM_PAIR": "linux-amd64",
        }
        for event in PREMERGE_EVENTS:
            with self.subTest(event=event):
                self.assertEqual(evaluate(cache_to, {**base_ctx, "github.event_name": event}), "")
        for event in PUBLISH_EVENTS:
            with self.subTest(event=event):
                result = evaluate(cache_to, {**base_ctx, "github.event_name": event})
                self.assertIn("type=registry,ref=ghcr.io/owner/repo:buildcache-linux-amd64", result)

    def test_premerge_events_skip_all_downstream_publish_jobs(self):
        jobs_section = WORKFLOW.split("\njobs:\n", 1)[1]
        job_names = re.findall(r"(?m)^  (\w[\w-]*):\s*$", jobs_section)
        self.assertEqual(job_names, ["build", "merge", "helm"])

        merge_if = field(MERGE, "if", indent=4)
        self.assertIsNotNone(merge_if, "merge job must have an if condition")
        assert merge_if is not None
        for event in PREMERGE_EVENTS:
            with self.subTest(job="merge", event=event):
                self.assertFalse(
                    bool(evaluate(merge_if, {"github.event_name": event})),
                    f"merge job must not run on {event}",
                )
        for event in PUBLISH_EVENTS:
            with self.subTest(job="merge", event=event):
                self.assertTrue(
                    bool(evaluate(merge_if, {"github.event_name": event})),
                    f"merge job must run on {event}",
                )

        helm_if = field(HELM, "if", indent=4)
        self.assertIsNotNone(helm_if, "helm job must have an if condition")
        assert helm_if is not None
        helm_scenarios = (
            ("edge", "", "true"),
            ("release", "v1.2.3", "false"),
            ("release-and-branch", "v1.2.3", "true"),
        )
        for label, release_tag, branch_updated in helm_scenarios:
            base_ctx = {
                "inputs.helm-chart-path": "charts/app",
                "inputs.release-tag": release_tag,
                "needs.merge.outputs.branch-tag-updated": branch_updated,
            }
            for event in PREMERGE_EVENTS:
                with self.subTest(job="helm", scenario=label, event=event):
                    self.assertFalse(
                        bool(evaluate(helm_if, {**base_ctx, "github.event_name": event})),
                        f"helm job must not run on {event} ({label})",
                    )
            for event in PUBLISH_EVENTS:
                with self.subTest(job="helm", scenario=label, event=event):
                    self.assertTrue(
                        bool(evaluate(helm_if, {**base_ctx, "github.event_name": event})),
                        f"helm job must run on {event} ({label})",
                    )
        self.assertFalse(
            bool(
                evaluate(
                    helm_if,
                    {
                        "github.event_name": "push",
                        "inputs.helm-chart-path": "",
                        "inputs.release-tag": "v1.2.3",
                        "needs.merge.outputs.branch-tag-updated": "true",
                    },
                )
            )
        )

    def test_premerge_events_keep_full_build_scan_sarif_and_gate(self):
        for event in PREMERGE_EVENTS:
            for release_tag in ("", "v1.2.3-rc.1"):
                with self.subTest(event=event, release_tag=release_tag):
                    self.assertEqual(scope(event, release_tag), "full")
            for platform in PLATFORMS:
                with self.subTest(event=event, platform=platform):
                    ctx = {
                        "inputs.trivy": True,
                        "inputs.trivy-scan-all-platforms": False,
                        "env.IMAGE_SCAN_SCOPE": scope(event, ""),
                        "matrix.platform": platform,
                        "steps.trivy.outcome": "failure",
                        "steps.trivy-light.outcome": "skipped",
                    }
                    install_if = field(INSTALL, "if")
                    scan_if = field(SCAN, "if")
                    enforce_if = field(ENFORCE, "if")
                    assert install_if is not None and scan_if is not None and enforce_if is not None
                    self.assertTrue(bool(evaluate(install_if, ctx)))
                    self.assertTrue(bool(evaluate(scan_if, ctx)))
                    self.assertEqual(evaluate(field(SCAN, "exit-code", 10), ctx), "1")
                    self.assertTrue(bool(evaluate(enforce_if, ctx)))
        upload_if = field(UPLOAD, "if")
        assert upload_if is not None
        self.assertNotIn("github.event_name", upload_if)


if __name__ == "__main__":
    unittest.main()
