"""Tests for the changes classifier (scripts/changes/classify.py) and its workflow.

The fixtures under tests/fixtures/changes/ are compare API file lists of real public
pull requests (file name, status, counts and diff only): a grouped Renovate hub bump
that also moves composite action pins, two release-please pull requests and a
vend-sync pull request. The other cases are edits of them, each one a way to classify
wrongly that a test pins.

The end-to-end cases run the script as the workflow does, against a local HTTP server
standing in for the API, so API failures are real failures and not mocks.
"""

from __future__ import annotations

import ast
import copy
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/changes"
SCRIPT = ROOT / "scripts/changes/classify.py"
WORKFLOW = ROOT / ".github/workflows/changes.yml"
sys.path.insert(0, str(SCRIPT.parent))
import classify as c

RENOVATE = "rknightion-renovate[bot]"
ACTION = "rknightion/.github/.github/actions/setup-just"
SWEEP = "rknightion/.github/.github/workflows/privacy-sweep.yml"
OLD = "3dacb3010d3967dfa9d7619c2d61dc7af14d72dc"
NEW = "a6e7f83c8fd233841120fc14c0412124a445c306"
BASE = "b" * 40
HEAD = "c" * 40
MANIFEST = ".release-please-manifest.json"
# Test-owned contents for the two release compare fixtures.
HUB_MANIFEST = ('{\n  ".": "1.34.1"\n}\n', '{\n  ".": "1.35.0"\n}\n')
CHART_MANIFEST = ('{".":"0.20.1"}\n', '{".":"0.20.2"}\n')
VENDED = """
.agents/skills/**
.claude/skills/**
CONTRIBUTING.md
AGENTS.md
.github/pull_request_template.md
.github/privacy/sweep
.github/privacy/identifier-patterns.txt
.grafana/Dockerfile
.vended.json
"""
MOVED = [
    "ac-evidence.yml",
    "actionlint.yml",
    "arm-automerge.yml",
    "auto-rc.yml",
    "binaries.yml",
    "codeql.yml",
    "container-publish.yml",
    "dependency-review.yml",
    "docker-security.yml",
    "ghcr-cleanup.yml",
    "helm-validate.yml",
    "privacy-sweep.yml",
    "scorecard.yml",
    "zizmor.yml",
]


def load(name):
    return json.loads((FIXTURES / name).read_text())


def pins_only():
    """The grouped Renovate bump without the two files that move composite pins."""
    files = [f for f in load("renovate-hub-group.json") if "/.github/actions/" not in f["patch"]]
    assert len(files) == 13, len(files)
    return files


def pin_line(sha, file="privacy-sweep.yml", indent="    ", comment=" # v1.35.0", q=""):
    target = f"rknightion/.github/.github/workflows/{file}@{sha}"
    return f"{indent}uses: {q}{target}{q}{comment}"


def pin_file(old_line, new_line, name=".github/workflows/ci.yml"):
    return {
        "filename": name,
        "status": "modified",
        "additions": 1,
        "deletions": 1,
        "patch": (
            "@@ -1,3 +1,3 @@ jobs:\n     permissions:\n       contents: read\n"
            f"-{old_line}\n+{new_line}"
        ),
    }


def counted(files):
    """Set additions and deletions from each diff, as the API does.

    An edited fixture stays consistent; a test of an inconsistent entry builds it after
    this."""
    out = copy.deepcopy(files)
    for f in out:
        if isinstance(f.get("patch"), str):
            body = [line for line in f["patch"].split("\n") if not line.startswith("@@")]
            f["additions"] = sum(line.startswith("+") for line in body)
            f["deletions"] = sum(line.startswith("-") for line in body)
    return out


def run(
    files,
    author=RENOVATE,
    same_repo=True,
    version_files=(),
    vended=None,
    count=True,
    read_file=None,
    manifest=HUB_MANIFEST,
):
    files = counted(files) if count else files
    read_manifest = reader({(MANIFEST, BASE): manifest[0], (MANIFEST, HEAD): manifest[1]})
    read_extra = read_file or reader({})

    def read(path, commit):
        return (read_manifest if path == MANIFEST else read_extra)(path, commit)

    return c.classify(
        files,
        author=author,
        same_repo=same_repo,
        renovate_authors=[RENOVATE],
        version_files=c.VersionFiles(list(version_files)),
        vended=c.matcher(c.parse_list(vended)) if vended else None,
        read_file=read,
        base=BASE,
        head=HEAD,
    )


def reader(files):
    """read_file over {(path, commit): text}; anything else is an API failure."""

    def read_file(path, commit):
        if (path, commit) not in files:
            raise c.Closed("the API answered HTTP 404")
        return files[path, commit].encode()

    return read_file


class HubPinsOnly(unittest.TestCase):
    def test_pin_only_bump_is_hub_pins_only(self):
        out = run(pins_only())
        self.assertEqual(out["hub_pins_only"], "true", out["reason"])
        self.assertEqual(out["app"], "false")
        self.assertEqual(json.loads(out["hub_workflows"]), MOVED)

    def test_real_grouped_bump_with_composite_action_pins_is_not(self):
        # The real pull request also moves bao-secret and broker-token, composite
        # actions that run inside the caller's own jobs, so its suites must run.
        out = run(load("renovate-hub-group.json"))
        self.assertEqual(out["hub_pins_only"], "false")
        self.assertEqual(out["app"], "true")
        self.assertEqual(out["hub_workflows"], "[]")
        self.assertIn("changes more than hub reusable workflow pins", out["reason"])

    def test_composite_action_pin_alone_is_not(self):
        f = {
            "filename": ".github/workflows/ci.yml",
            "status": "modified",
            "patch": "@@ -5,2 +5,2 @@\n       - name: Set up just\n"
            f"-        uses: {ACTION}@{OLD} # v1.34.1\n"
            f"+        uses: {ACTION}@{NEW} # v1.35.0",
        }
        out = run([f])
        self.assertEqual(out["hub_pins_only"], "false")
        self.assertEqual(out["app"], "true")

    def test_pin_plus_code_is_not(self):
        code = {
            "filename": "main.go",
            "status": "modified",
            "patch": "@@ -1 +1 @@\n-package a\n+package b",
        }
        out = run([*pins_only(), code])
        self.assertEqual(out["hub_pins_only"], "false")
        self.assertEqual(out["app"], "true")

    def test_pin_plus_an_input_change_in_the_same_file_is_not(self):
        f = pin_file(pin_line(OLD), pin_line(NEW))
        f["patch"] += "\n     with:\n-      enforce: true\n+      enforce: false"
        self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_swapping_which_reusable_is_called_is_not(self):
        f = pin_file(pin_line(OLD, file="zizmor.yml"), pin_line(NEW, file="binaries.yml"))
        self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_a_lookalike_repository_is_not(self):
        for target in (
            "rknightion/.github-fork/.github/workflows/zizmor.yml",
            "rknightion/.githubx/.github/workflows/zizmor.yml",
            "evil/.github/.github/workflows/zizmor.yml",
            "rknightion/.github/.github/workflows/sub/zizmor.yml",
        ):
            with self.subTest(target=target):
                f = pin_file(
                    pin_line(OLD, file="zizmor.yml"),
                    f"    uses: {target}@{NEW} # v1.35.0",
                )
                self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_a_short_or_tag_ref_is_not(self):
        for ref in ("v1.35.0", "main", NEW[:12], NEW.upper()):
            with self.subTest(ref=ref):
                f = pin_file(
                    pin_line(OLD),
                    f"    uses: {SWEEP}@{ref}",
                )
                self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_an_added_or_removed_pin_line_is_not(self):
        added = {
            "filename": ".github/workflows/ci.yml",
            "status": "modified",
            "patch": f"@@ -1,2 +1,3 @@\n   zizmor:\n+{pin_line(NEW)}\n     with:",
        }
        removed = {
            "filename": ".github/workflows/ci.yml",
            "status": "modified",
            "patch": f"@@ -1,3 +1,2 @@\n   zizmor:\n-{pin_line(OLD)}\n     with:",
        }
        self.assertEqual(run([added])["hub_pins_only"], "false")
        self.assertEqual(run([removed])["hub_pins_only"], "false")

    def test_a_pin_moved_to_another_indent_is_not(self):
        f = pin_file(pin_line(OLD), pin_line(NEW, indent="      "))
        self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_a_step_level_list_entry_is_not(self):
        f = pin_file(
            "      - uses: rknightion/.github/.github/workflows/zizmor.yml@" + OLD,
            "      - uses: rknightion/.github/.github/workflows/zizmor.yml@" + NEW,
        )
        self.assertEqual(run([f])["hub_pins_only"], "false")

    def test_quoted_and_uncommented_pins_count(self):
        f = pin_file(pin_line(OLD, q='"', comment=""), pin_line(NEW, q='"', comment=" # v1.35.0"))
        out = run([f])
        self.assertEqual(out["hub_pins_only"], "true", out["reason"])
        self.assertEqual(out["hub_workflows"], '["privacy-sweep.yml"]')

    def test_another_author_or_a_fork_is_not(self):
        self.assertEqual(run(pins_only(), author="someone")["hub_pins_only"], "false")
        self.assertEqual(run(pins_only(), author="renovate[bot]")["hub_pins_only"], "false")
        self.assertEqual(run(pins_only(), same_repo=False)["hub_pins_only"], "false")

    def test_a_file_without_a_diff_or_not_modified_is_not(self):
        no_patch = pins_only()
        del no_patch[0]["patch"]
        renamed = pins_only()
        renamed[0]["status"] = "renamed"
        renamed[0]["previous_filename"] = ".github/workflows/old.yml"
        outside = pins_only()
        outside[0]["filename"] = ".github/actions/thing/action.yml"
        for name, case in (
            ("no patch", no_patch),
            ("renamed", renamed),
            ("outside workflows", outside),
        ):
            with self.subTest(name):
                self.assertEqual(run(case)["hub_pins_only"], "false")

    def test_a_cut_short_diff_is_not(self):
        # The API omits or cuts a large diff; its reported line counts then disagree.
        files = counted(pins_only())
        self.assertEqual(run(files, count=False)["hub_pins_only"], "true")
        files[0]["patch"] = files[0]["patch"].split("\n+")[0]
        self.assertEqual(run(files, count=False)["hub_pins_only"], "false")
        files = counted(pins_only())
        files[0]["additions"] += 1  # a second change the diff does not show
        self.assertEqual(run(files, count=False)["hub_pins_only"], "false")
        files = counted(pins_only())
        del files[0]["deletions"]
        self.assertEqual(run(files, count=False)["hub_pins_only"], "false")

    def test_the_real_fixtures_have_consistent_counts(self):
        for name in (
            "renovate-hub-group.json",
            "release-please-chart.json",
            "release-please-hub.json",
        ):
            with self.subTest(name):
                self.assertEqual(load(name), counted(load(name)))

    def test_a_patch_that_is_not_a_diff_is_not(self):
        for patch in (
            "",
            f"-{pin_line(OLD)}\n+{pin_line(NEW)}",
            "@@ garbage @@\n-x\n+y",
        ):
            with self.subTest(patch=patch):
                f = {
                    "filename": ".github/workflows/ci.yml",
                    "status": "modified",
                    "patch": patch,
                }
                self.assertEqual(run([f])["hub_pins_only"], "false")


class ReleaseOnly(unittest.TestCase):
    CHART: ClassVar[list[str]] = [
        "charts/cf2otel/Chart.yaml:$.version",
        "charts/cf2otel/Chart.yaml:$.appVersion",
        "charts/cf2otel/README.md",
    ]

    def test_release_please_pull_request_with_chart_version_files(self):
        out = run(
            load("release-please-chart.json"),
            author="rknightion-token-broker[bot]",
            version_files=self.CHART,
            manifest=CHART_MANIFEST,
        )
        self.assertEqual(out["release_only"], "true", out["reason"])
        self.assertEqual(out["app"], "false")

    def test_unlisted_version_file_is_not(self):
        out = run(load("release-please-chart.json"), version_files=self.CHART[:2])
        self.assertEqual(out["release_only"], "false")
        self.assertIn("charts/cf2otel/README.md is not a changelog", out["reason"])

    def test_manifest_and_changelog_only(self):
        self.assertEqual(run(load("release-please-hub.json"))["release_only"], "true")

    def test_changelog_only(self):
        files = [f for f in load("release-please-hub.json") if f["filename"] == "CHANGELOG.md"]
        self.assertEqual(run(files)["release_only"], "true")

    def test_dependency_bump_in_a_version_file_is_not(self):
        # package.json is a version file, but this line moves a dependency.
        files = [
            *load("release-please-chart.json"),
            {
                "filename": "package.json",
                "status": "modified",
                "patch": (
                    '@@ -3,3 +3,3 @@\n   "dependencies": {\n'
                    '-    "left-pad": "1.3.0"\n+    "left-pad": "1.4.0"\n   }'
                ),
            },
        ]
        out = run(files, version_files=[*self.CHART, "package.json"], manifest=CHART_MANIFEST)
        self.assertEqual(out["release_only"], "false")
        self.assertIn(
            "package.json is a JSON version file with no version field named",
            out["reason"],
        )

    def test_non_version_change_in_a_version_file_is_not(self):
        for old, new in (
            ("+appVersion: 0.20.2", "+appVersion: 0.20.2\n+icon: x"),
            ("+version: 0.20.2", "+version: 0.20.2 # bumped"),
            ("-version: 0.20.1\n", ""),
        ):
            with self.subTest(new=new):
                files = load("release-please-chart.json")
                chart = next(f for f in files if f["filename"].endswith("Chart.yaml"))
                self.assertIn(old, chart["patch"])
                chart["patch"] = chart["patch"].replace(old, new)
                out = run(files, version_files=self.CHART, manifest=CHART_MANIFEST)
                self.assertEqual(out["release_only"], "false", out["reason"])

    def test_version_files_without_the_manifest_are_not(self):
        files = [
            f
            for f in load("release-please-chart.json")
            if f["filename"] != ".release-please-manifest.json"
        ]
        out = run(files, version_files=self.CHART)
        self.assertEqual(out["release_only"], "false")
        self.assertIn("without the release-please manifest", out["reason"])

    def test_manifest_with_more_than_versions_is_not(self):
        files = load("release-please-hub.json")
        manifest = next(f for f in files if f["filename"] == ".release-please-manifest.json")
        manifest["patch"] = manifest["patch"].replace(
            '+  ".": "1.35.0"', '+  ".": "1.35.0",\n+  "x": "1.0.0"'
        )
        self.assertEqual(run(files)["release_only"], "false")

    def test_release_files_plus_code_is_not(self):
        files = [
            *load("release-please-hub.json"),
            {
                "filename": "main.go",
                "status": "modified",
                "patch": "@@ -1 +1 @@\n-a\n+b",
            },
        ]
        out = run(files)
        self.assertEqual(out["release_only"], "false")
        self.assertEqual(out["app"], "true")

    def test_a_changelog_below_the_root_is_not_the_changelog(self):
        files = [
            {
                "filename": "src/CHANGELOG.md",
                "status": "modified",
                "patch": "@@ -1 +1 @@\n-a\n+b",
            }
        ]
        self.assertEqual(run(files)["release_only"], "false")


class ReleaseVersionFieldsOnly(unittest.TestCase):
    """Only designated version fields may move, even to exactly the new version."""

    def hub_release_plus(self, name, patch):
        return [
            *load("release-please-hub.json"),
            {"filename": name, "status": "modified", "patch": patch},
        ]

    def test_dependency_bump_to_exactly_the_release_version_is_not(self):
        # The manifest moves 1.34.1 to 1.35.0; the dependency happens to as well.
        files = self.hub_release_plus(
            "package.json",
            (
                '@@ -3,3 +3,3 @@\n   "dependencies": {\n'
                '-    "left-pad": "1.34.1"\n+    "left-pad": "1.35.0"\n   }'
            ),
        )
        out = run(files, version_files=["package.json"])
        self.assertEqual(out["release_only"], "false", out["reason"])
        self.assertEqual(out["app"], "true")
        self.assertIn("package.json", out["reason"])

    def test_nested_yaml_version_moved_to_the_release_version_is_not(self):
        files = self.hub_release_plus(
            "Chart.yaml",
            (
                "@@ -1,8 +1,8 @@\n name: app\n-version: 1.34.1\n+version: 1.35.0\n"
                " dependencies:\n   - name: lib\n"
                "-    version: 1.34.1\n+    version: 1.35.0\n"
                "     repository: oci://example"
            ),
        )
        for spec in (["Chart.yaml"], ["Chart.yaml:$.version"]):
            with self.subTest(spec=spec):
                out = run(files, version_files=spec)
                self.assertEqual(out["release_only"], "false", out["reason"])
                self.assertIn("Chart.yaml", out["reason"])

    def test_only_the_designated_field_counts(self):
        chart = "@@ -1,8 +1,8 @@\n name: app\n-version: 1.34.1\n+version: 1.35.0\n description: x"
        self.assertEqual(
            run(
                self.hub_release_plus("Chart.yaml", chart),
                version_files=["Chart.yaml:$.version"],
            )["release_only"],
            "true",
        )
        for spec in (
            ["Chart.yaml"],
            ["Chart.yaml:$.appVersion"],
            ["Chart.yaml:$.a.version"],
        ):
            with self.subTest(spec=spec):
                out = run(self.hub_release_plus("Chart.yaml", chart), version_files=spec)
                self.assertEqual(out["release_only"], "false", out["reason"])
        quoted = chart.replace("+version: 1.35.0", '+version: "1.35.0" # x-release')
        quoted = quoted.replace("-version: 1.34.1", '-version: "1.34.1" # x-release')
        self.assertEqual(
            run(
                self.hub_release_plus("Chart.yaml", quoted),
                version_files=["Chart.yaml:$.version"],
            )["release_only"],
            "true",
        )

    def test_release_please_markers(self):
        inline = (
            "@@ -1,3 +1,3 @@\n package app\n"
            '-const V = "1.34.1" // x-release-please-version\n'
            '+const V = "1.35.0" // x-release-please-version\n '
        )
        block = (
            "@@ -1,3 +1,3 @@\n <!-- x-release-please-start-version -->\n"
            "-Install 1.34.1.\n+Install 1.35.0.\n <!-- x-release-please-end -->"
        )
        after_end = (
            "@@ -1,4 +1,4 @@\n <!-- x-release-please-start-version -->\n"
            " <!-- x-release-please-end -->\n"
            "-Install 1.34.1.\n+Install 1.35.0.\n "
        )
        # A start marker in one hunk says nothing about a line in the next hunk.
        next_hunk = (
            "@@ -1,2 +1,2 @@\n <!-- x-release-please-start-version -->\n Notes\n"
            "@@ -40,1 +40,1 @@\n-Install 1.34.1.\n+Install 1.35.0."
        )
        no_start = (
            "@@ -9,2 +9,2 @@\n-Install 1.34.1.\n+Install 1.35.0.\n <!-- x-release-please-end -->"
        )
        tagged = inline.replace('"1.', '"v1.')
        embedded = inline.replace('"1.', '"rev1.')
        for name, patch, want in (
            ("version.go", inline, "true"),
            ("version.go", tagged, "true"),
            ("version.go", embedded, "false"),
            ("README.md", block, "true"),
            ("README.md", after_end, "false"),
            ("README.md", no_start, "false"),
            ("README.md", next_hunk, "false"),
        ):
            with self.subTest(patch=patch):
                out = run(self.hub_release_plus(name, patch), version_files=[name])
                self.assertEqual(out["release_only"], want, out["reason"])
        out = run(
            self.hub_release_plus("version.go", inline),
            version_files=["version.go:$.v"],
        )
        self.assertEqual(
            out["release_only"],
            "false",
            "a field selector does not allow markers in a non-YAML file",
        )

    PACKAGE = '{\n  "name": "app",\n  "version": "%s",\n  "dependencies": {"left-pad": "%s"}\n}\n'

    def package(self, old, new):
        files = self.hub_release_plus("package.json", "@@ -1,3 +1,3 @@\n-x\n+y")
        return files, reader(
            {
                ("package.json", BASE): self.PACKAGE % old,
                ("package.json", HEAD): self.PACKAGE % new,
            }
        )

    def test_json_version_field(self):
        files, read = self.package(("1.34.1", "1.0.0"), ("1.35.0", "1.0.0"))
        out = run(files, version_files=["package.json:$.version"], read_file=read)
        self.assertEqual(out["release_only"], "true", out["reason"])

    def test_json_dependency_moved_to_the_release_version_is_not(self):
        files, read = self.package(("1.34.1", "1.34.1"), ("1.35.0", "1.35.0"))
        out = run(files, version_files=["package.json:$.version"], read_file=read)
        self.assertEqual(out["release_only"], "false", out["reason"])
        self.assertIn("package.json changes more than its version fields", out["reason"])
        self.assertEqual(out["app"], "true")

    def test_json_field_must_move_to_a_manifest_version(self):
        files, read = self.package(("1.34.1", "1.0.0"), ("1.36.0", "1.0.0"))
        out = run(files, version_files=["package.json:$.version"], read_file=read)
        self.assertEqual(out["release_only"], "false", out["reason"])

    def test_json_that_cannot_be_read_or_is_ambiguous_is_not(self):
        files, _ = self.package(("1.34.1", "1.0.0"), ("1.35.0", "1.0.0"))
        dup = '{"version": "1.35.0", "version": "1.34.1"}'
        cases = {
            "no reader": None,
            "API failure": reader({}),
            "not JSON": reader({("package.json", BASE): "{", ("package.json", HEAD): "{}"}),
            "duplicate key": reader(
                {
                    ("package.json", BASE): '{"version": "1.34.1"}',
                    ("package.json", HEAD): dup,
                }
            ),
            "field missing": reader({("package.json", BASE): "{}", ("package.json", HEAD): "{}"}),
        }
        for name, read in cases.items():
            with self.subTest(name):
                out = run(files, version_files=["package.json:$.version"], read_file=read)
                self.assertEqual(out["release_only"], "false", out["reason"])
        out = run(files, version_files=["package.json"], read_file=reader({}))
        self.assertIn("no version field named", out["reason"])

    def test_json_paths(self):
        self.assertEqual(c.parse_json_path('$.packages[""].version'), ("packages", "", "version"))
        self.assertEqual(c.parse_json_path("$['a.b'].c"), ("a.b", "c"))
        for bad in ("version", "$", "$.a[0]", "$..a", "$.a b"):
            with self.subTest(bad=bad), self.assertRaises(c.Closed):
                c.parse_json_path(bad)


class VendedOnly(unittest.TestCase):
    def test_vend_sync_pull_request(self):
        out = run(load("vend-sync.json"), author="rknightion-token-broker[bot]", vended=VENDED)
        self.assertEqual(out["vended_only"], "true", out["reason"])
        self.assertEqual(out["app"], "false")

    def test_without_the_input_it_is_never_vended_only(self):
        self.assertEqual(run(load("vend-sync.json"))["vended_only"], "false")

    def test_an_unlisted_file_is_not(self):
        out = run(load("vend-sync.json"), vended=".vended.json")
        self.assertEqual(out["vended_only"], "false")
        files = [*load("vend-sync.json"), {"filename": "src/app.py", "status": "added"}]
        self.assertEqual(run(files, vended=VENDED)["vended_only"], "false")

    def test_a_rename_from_outside_the_vended_paths_is_not(self):
        files = [
            {
                "filename": ".agents/skills/x/SKILL.md",
                "status": "renamed",
                "previous_filename": "src/app.py",
            }
        ]
        self.assertEqual(run(files, vended=VENDED)["vended_only"], "false")

    def test_globs(self):
        m = c.matcher([".agents/skills/**", "docs/*.md", "**/CHANGELOG.md"])
        self.assertTrue(m(".agents/skills/a/b/SKILL.md"))
        self.assertTrue(m("docs/a.md"))
        self.assertFalse(m("docs/a/b.md"))
        self.assertTrue(m("CHANGELOG.md"))
        self.assertTrue(m("pkg/CHANGELOG.md"))
        self.assertFalse(m(".agents/skillsX/a"))
        self.assertFalse(m("x/.agents/skills/a"))
        for bad in ("", "/abs", "a\\b"):
            with self.subTest(bad=bad), self.assertRaises(c.Closed):
                c.glob_to_regex(bad)

    def test_list_input(self):
        self.assertEqual(c.parse_list(" a, b \n# note\n\nc\n"), ["a", "b", "c"])


class DocsOnly(unittest.TestCase):
    def test_root_and_docs_markdown_only_is_docs_only(self):
        cases = [
            [{"filename": "README.md", "status": "modified"}],
            [{"filename": "LOOP.md", "status": "added"}],
            [{"filename": "CONTRIBUTING.md", "status": "modified"}],
            [
                {"filename": "docs/guide.md", "status": "added"},
                {"filename": "docs/api/v1.md", "status": "modified"},
                {
                    "filename": "docs/new-name.md",
                    "status": "renamed",
                    "previous_filename": "docs/old-name.md",
                },
                {"filename": "docs/obsolete.md", "status": "removed"},
            ],
        ]
        for files in cases:
            with self.subTest(files=files):
                out = run(files)
                self.assertEqual(out["docs_only"], "true", out["reason"])
                self.assertEqual(out["app"], "false")

    def test_code_workflow_schema_and_config_never_classify_as_docs_only(self):
        non_docs = (
            "main.go",
            "src/app.py",
            "index.ts",
            "package.json",
            "pyproject.toml",
            "go.mod",
            "schema.sql",
            "Dockerfile",
            "justfile",
            ".github/workflows/ci.yml",
            ".github/actions/setup/action.yml",
            ".github/zizmor.yml",
            ".github/CONTRIBUTING.md",
            ".github/pull_request_template.md",
            "docs/ac-evidence/pull_request_template.md",
            "docs/Pull_Request_Template.md",
            "pull_request_template.md",
            "docs/ac-evidence/README.md",
            "docs/changes/README.md",
            "docs/fixture/action.yml",
            "docs/schema.json",
            "docs/config.yaml",
            "docs/script.sh",
            "docs/app.py",
            "docs/.hidden.md",
            "src/README.md",
            "pkg/foo/README.md",
            "charts/cf2otel/README.md",
            "scripts/README.md",
            "vended/README.md",
            ".agents/skills/x/SKILL.md",
            ".hidden.md",
            "docs/../README.md",
            "/README.md",
        )
        for path in non_docs:
            with self.subTest(path=path):
                out = run([{"filename": path, "status": "modified"}])
                self.assertEqual(out["docs_only"], "false", out["reason"])
                self.assertEqual(out["app"], "true")

    def test_mixed_docs_and_code_is_not_docs_only(self):
        files = [
            {"filename": "docs/guide.md", "status": "modified"},
            {"filename": "src/main.py", "status": "modified"},
        ]
        out = run(files)
        self.assertEqual(out["docs_only"], "false")
        self.assertEqual(out["app"], "true")

    def test_rename_from_code_or_workflow_into_docs_is_not_docs_only(self):
        for prev, dest in (
            (".github/workflows/ci.yml", "docs/old.md"),
            ("src/main.py", "README.md"),
        ):
            with self.subTest(prev=prev, dest=dest):
                files = [{"filename": dest, "status": "renamed", "previous_filename": prev}]
                out = run(files)
                self.assertEqual(out["docs_only"], "false")
                self.assertEqual(out["app"], "true")


class FakeCompareAPI:
    """A local stand-in for GET /repos/{repo}/compare/{base}...{head}."""

    def __init__(self, status=200, body=None, raw=None, contents=None):
        self.requests = []
        outer = self
        if isinstance(body, dict) and "files" in body:
            body = dict(body, merge_base_commit={"sha": BASE})

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, self.headers.get("Authorization")))
                if contents is not None and "/contents/" in self.path:
                    key = self.path.split("/contents/", 1)[1]
                    if key not in contents:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(contents[key].encode())
                    return
                data = raw if raw is not None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def outputs(text):
    out = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in out:
            raise AssertionError(f"output {key} written twice")
        out[key] = value
    return out


class FailClosed(unittest.TestCase):
    def test_unexpected_exception_cannot_skip_application_checks(self):
        with mock.patch.object(c, "outputs_for", side_effect=RuntimeError("fixture detail")):
            self.assertEqual(
                c.run({}),
                {
                    "app": "true",
                    "hub_pins_only": "false",
                    "release_only": "false",
                    "vended_only": "false",
                    "docs_only": "false",
                    "hub_workflows": "[]",
                    "tested_tree": "false",
                    "reason": "fail closed, everything runs: unexpected RuntimeError",
                },
            )


def run_script(
    case: unittest.TestCase,
    files=None,
    event="pull_request",
    changed=None,
    api=None,
    author=RENOVATE,
    base=BASE,
    head=HEAD,
    env_extra=None,
    payload=None,
    summary_out=None,
):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        if payload is None:
            payload = {
                "pull_request": {
                    "number": 7,
                    "changed_files": len(files or []) if changed is None else changed,
                    "user": {"login": author},
                    "base": {
                        "sha": base,
                        "repo": {"full_name": "rknightion/example"},
                    },
                    "head": {
                        "sha": head,
                        "repo": {"full_name": "rknightion/example"},
                    },
                }
            }
        (root / "event.json").write_text(json.dumps(payload))
        env = {
            "PATH": os.environ["PATH"],
            "GITHUB_EVENT_NAME": event,
            "GITHUB_EVENT_PATH": str(root / "event.json"),
            "GITHUB_REPOSITORY": "rknightion/example",
            "GITHUB_API_URL": api or "http://127.0.0.1:9",
            "GH_TOKEN": "fixture-token",
            "GITHUB_OUTPUT": str(root / "out"),
            "GITHUB_STEP_SUMMARY": str(root / "summary"),
            "INPUT_RENOVATE_AUTHORS": RENOVATE,
            "INPUT_VERSION_FILES": "",
            "INPUT_VENDED_PATHS": "",
        }
        env.update(env_extra or {})
        done = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
        case.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        if summary_out is not None:
            summary_out.append((root / "summary").read_text(encoding="utf-8"))
        return outputs((root / "out").read_text()), done.stdout


class EndToEnd(unittest.TestCase):
    def script(self, files=None, **kw):
        return run_script(self, files, **kw)

    def serve(self, manifest=None, **kw):
        if manifest is not None:
            kw["contents"] = {
                f"{MANIFEST}?ref={BASE}": manifest[0],
                f"{MANIFEST}?ref={HEAD}": manifest[1],
                **kw.get("contents", {}),
            }
        api = FakeCompareAPI(**kw)
        self.addCleanup(api.close)
        return api

    def assertClosed(self, out):
        self.assertEqual(out["app"], "true", out)
        self.assertEqual(
            (out["hub_pins_only"], out["release_only"], out["vended_only"], out["docs_only"]),
            ("false",) * 4,
        )
        self.assertEqual(out["hub_workflows"], "[]")
        self.assertTrue(out["reason"].startswith("fail closed"), out["reason"])

    def test_pin_only_pull_request_skips_the_app(self):
        files = pins_only()
        api = self.serve(body={"files": files})
        out, _ = self.script(files, api=api.url)
        self.assertEqual(out["hub_pins_only"], "true", out["reason"])
        self.assertEqual(out["app"], "false")
        self.assertEqual(json.loads(out["hub_workflows"]), MOVED)
        self.assertEqual(
            api.requests,
            [
                (
                    f"/repos/rknightion/example/compare/{BASE}...{HEAD}",
                    "Bearer fixture-token",
                )
            ],
        )

    def test_api_failure_fails_closed(self):
        for status in (403, 404, 500, 502):
            with self.subTest(status=status):
                api = self.serve(status=status, body={"message": "no"})
                out, stdout = self.script(pins_only(), api=api.url)
                self.assertClosed(out)
                self.assertIn(f"HTTP {status}", out["reason"])
                self.assertIn("::warning", stdout)

    def test_unreachable_api_fails_closed(self):
        out, _ = self.script(pins_only(), api="http://127.0.0.1:9")
        self.assertClosed(out)

    def test_unusable_api_answer_fails_closed(self):
        for name, kw, changed in (
            ("not json", {"raw": b"<html>"}, None),
            ("no files", {"body": {"status": "ahead"}}, None),
            ("files not a list", {"body": {"files": {"a": 1}}}, None),
            ("file without a name", {"body": {"files": [{"status": "modified"}]}}, 1),
            ("a file listed twice", {"body": {"files": pins_only()[:1] * 2}}, 2),
        ):
            with self.subTest(name):
                api = self.serve(**kw)
                out, _ = self.script(pins_only(), api=api.url, changed=changed)
                self.assertClosed(out)

    def test_other_events_fail_closed_without_calling_the_api(self):
        api = self.serve(body={"files": pins_only()})
        for event in (
            "push",
            "pull_request_target",
            "workflow_dispatch",
            "merge_group",
            "schedule",
            "",
        ):
            with self.subTest(event=event):
                out, _ = self.script(pins_only(), event=event, api=api.url)
                self.assertClosed(out)
        self.assertEqual(api.requests, [])

    def test_too_many_files_fails_closed_without_calling_the_api(self):
        api = self.serve(body={"files": pins_only()})
        for changed in (300, 3000, 3001):
            with self.subTest(changed=changed):
                out, _ = self.script(pins_only(), changed=changed, api=api.url)
                self.assertClosed(out)
        self.assertEqual(api.requests, [])

    def test_a_listing_shorter_than_the_pull_request_fails_closed(self):
        files = pins_only()
        api = self.serve(body={"files": files})
        out, _ = self.script(files, changed=len(files) + 1, api=api.url)
        self.assertClosed(out)
        self.assertIn("lists", out["reason"])

    def test_a_malformed_payload_fails_closed(self):
        api = self.serve(body={"files": pins_only()})
        for name, kw in (
            ("short sha", {"head": "abc"}),
            ("no payload", {"payload": {}}),
            ("count not a number", {"changed": "17"}),
            ("count a bool", {"changed": True}),
            (
                "base repo differs",
                {
                    "payload": {
                        "pull_request": {
                            "changed_files": 1,
                            "user": {"login": RENOVATE},
                            "base": {"sha": BASE, "repo": {"full_name": "other/repo"}},
                            "head": {"sha": HEAD, "repo": {"full_name": "other/repo"}},
                        }
                    }
                },
            ),
        ):
            with self.subTest(name):
                out, _ = self.script(pins_only(), api=api.url, **kw)
                self.assertClosed(out)
        self.assertEqual(api.requests, [])

    def test_no_token_fails_closed(self):
        api = self.serve(body={"files": pins_only()})
        out, _ = self.script(pins_only(), api=api.url, env_extra={"GH_TOKEN": ""})
        self.assertClosed(out)
        self.assertEqual(api.requests, [])

    def test_a_file_name_cannot_write_another_output(self):
        files = [{"filename": "x\nhub_pins_only=true\napp=false", "status": "added"}]
        api = self.serve(body={"files": files})
        out, _ = self.script(files, api=api.url)
        self.assertEqual(out["app"], "true")
        self.assertEqual(out["hub_pins_only"], "false")
        self.assertEqual(out["docs_only"], "false")

    def test_release_manifest_snapshot_contract(self):
        path = ".release-please-manifest.json"
        before = '{"packages/app": "1.0.0", "profiles/2.0.0": "2.0.0"}'
        after = before.replace("1.0.0", "1.0.1")
        cases = (
            ("value update", before, after, True, "true"),
            (
                "duplicate entry",
                before.replace("profiles/2.0.0", "packages/app"),
                after.replace("profiles/2.0.0", "packages/app"),
                True,
                "false",
            ),
            (
                "different entry",
                before,
                after.replace("profiles/2.0.0", "profiles/2.0.1"),
                True,
                "false",
            ),
            ("missing snapshot", before, after, False, "false"),
        )
        for name, old, new, readable, want in cases:
            with self.subTest(name=name):
                patch = f"@@ -1 +1 @@\n-{old}\n+{new}"
                files = counted([{"filename": path, "status": "modified", "patch": patch}])
                contents = {f"{path}?ref={BASE}": old}
                if readable:
                    contents[f"{path}?ref={HEAD}"] = new
                api = self.serve(body={"files": files}, contents=contents)
                out, _ = self.script(files, api=api.url)
                self.assertEqual(out["release_only"], want, out["reason"])
                self.assertEqual(out["app"], "false" if want == "true" else "true")

    def test_json_version_file_is_read_at_the_merge_base_and_head(self):
        files = [
            *load("release-please-hub.json"),
            {
                "filename": "package.json",
                "status": "modified",
                "additions": 1,
                "deletions": 1,
                "patch": "@@ -1 +1 @@\n-x\n+y",
            },
        ]
        body = '{"version": "%s", "dependencies": {"left-pad": "%s"}}'
        for dep, want in (("1.0.0", "true"), ("1.35.0", "false")):
            with self.subTest(dep=dep):
                api = self.serve(
                    body={"files": files},
                    manifest=HUB_MANIFEST,
                    contents={
                        f"package.json?ref={BASE}": body % ("1.34.1", "1.0.0"),
                        f"package.json?ref={HEAD}": body % ("1.35.0", dep),
                    },
                )
                out, _ = self.script(
                    files,
                    api=api.url,
                    author="rknightion-token-broker[bot]",
                    env_extra={"INPUT_VERSION_FILES": "package.json:$.version"},
                )
                self.assertEqual(out["release_only"], want, out["reason"])
                self.assertEqual(
                    [p for p, _ in api.requests][1:],
                    [
                        f"/repos/rknightion/example/contents/{MANIFEST}?ref={BASE}",
                        f"/repos/rknightion/example/contents/{MANIFEST}?ref={HEAD}",
                        f"/repos/rknightion/example/contents/package.json?ref={BASE}",
                        f"/repos/rknightion/example/contents/package.json?ref={HEAD}",
                    ],
                )

    def test_extended_release_inputs_whole_file(self):
        files = counted(
            [
                *load("release-please-hub.json"),
                {
                    "filename": "version.txt",
                    "status": "modified",
                    "patch": "@@ -1 +1 @@\n-1.34.1\n+1.35.0",
                },
            ]
        )
        for suffix, want in (("", "true"), ("extra\n", "false")):
            with self.subTest(suffix=suffix):
                api = self.serve(
                    body={"files": files},
                    manifest=HUB_MANIFEST,
                    contents={
                        f"version.txt?ref={BASE}": f"1.34.1\n{suffix}",
                        f"version.txt?ref={HEAD}": f"1.35.0\n{suffix}",
                    },
                )
                out, _ = self.script(
                    files, api=api.url, env_extra={"INPUT_VERSION_FILES": "version.txt:whole"}
                )
                self.assertEqual(out["release_only"], want, out["reason"])
                self.assertEqual(out["app"], "false" if want == "true" else "true")

    def test_extended_release_inputs_toml_version_fields(self):
        lock = (
            'version = 1\n\n[[package]]\nname = "example"\nversion = "%s"\n'
            'source = { editable = "." }\n\n[[package]]\nname = "dependency"\nversion = "%s"\n'
            'source = { registry = "https://example.invalid/simple" }\n'
        )
        project = '[project]\nname = "example"\nversion = "%s"\n\n[tool.sample]\nversion = "%s"\n'
        for path, spec, body in (
            ("pyproject.toml", "pyproject.toml:toml:project.version", project),
            ("uv.lock", "uv.lock:toml:package.example.version", lock),
        ):
            for other, want in (("1.34.1", "true"), ("1.35.0", "false")):
                with self.subTest(path=path, other=other):
                    hunk = '@@ -3 +3 @@\n-version = "1.34.1"\n+version = "1.35.0"'
                    if want == "false":
                        hunk += '\n@@ -7 +7 @@\n-version = "1.34.1"\n+version = "1.35.0"'
                    files = counted(
                        [
                            *load("release-please-hub.json"),
                            {"filename": path, "status": "modified", "patch": hunk},
                        ]
                    )
                    api = self.serve(
                        body={"files": files},
                        manifest=HUB_MANIFEST,
                        contents={
                            f"{path}?ref={BASE}": body % ("1.34.1", "1.34.1"),
                            f"{path}?ref={HEAD}": body % ("1.35.0", other),
                        },
                    )
                    out, _ = self.script(
                        files, api=api.url, env_extra={"INPUT_VERSION_FILES": spec}
                    )
                    self.assertEqual(out["release_only"], want, out["reason"])
                    self.assertEqual(out["app"], "false" if want == "true" else "true")

    def test_extended_release_inputs_changelog_paths(self):
        for changes, extra, want in (
            ({"status": "modified"}, [], "true"),
            ({"status": "added"}, [], "true"),
            ({"status": "removed"}, [], "false"),
            ({"status": "renamed", "previous_filename": "pkg/NEWS.md"}, [], "false"),
            (
                {"status": "modified"},
                [{"filename": "other/CHANGELOG.md", "status": "added"}],
                "false",
            ),
        ):
            with self.subTest(changes=changes, extra=extra):
                files = [{"filename": "pkg/CHANGELOG.md", **changes}, *extra]
                api = self.serve(body={"files": files})
                out, _ = self.script(
                    files,
                    api=api.url,
                    env_extra={"INPUT_CHANGELOG_PATHS": "# Release notes\npkg/CHANGELOG.md"},
                )
                self.assertEqual(out["release_only"], want, out["reason"])
                self.assertEqual(out["app"], "false" if want == "true" else "true")

    def test_release_and_vended_inputs_reach_the_classifier(self):
        files = load("release-please-chart.json")
        api = self.serve(body={"files": files}, manifest=CHART_MANIFEST)
        out, _ = self.script(
            files,
            api=api.url,
            author="rknightion-token-broker[bot]",
            env_extra={"INPUT_VERSION_FILES": "\n".join(ReleaseOnly.CHART)},
        )
        self.assertEqual(out["release_only"], "true", out["reason"])
        files = load("vend-sync.json")
        api = self.serve(body={"files": files})
        out, _ = self.script(files, api=api.url, env_extra={"INPUT_VENDED_PATHS": VENDED})
        self.assertEqual(out["vended_only"], "true", out["reason"])


def documented_gate(step):
    """The run script of a step of docs/changes/README.md, as written."""
    text = (ROOT / "docs/changes/README.md").read_text()
    lines = text.split(f"- name: {step}\n")[1].splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "run: |") + 1
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = []
    for line in lines[start:]:
        if line.startswith("```") or (line.strip() and len(line) - len(line.lstrip()) < indent):
            break
        body.append(line[indent:])
    return "\n".join(body)


class DocumentedCiSuccess(unittest.TestCase):
    """The ci-success step in docs/changes/README.md, which callers copy, as written."""

    def verdict(self, changes, app, *suites):
        env = dict(os.environ, CHANGES=changes, APP=app, SUITES=" ".join(suites))
        return subprocess.run(
            [
                "bash",
                "-e",
                "-c",
                documented_gate("Fail if an application suite was skipped without a verdict"),
            ],
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        ).returncode

    def test_skipped_suites_pass_only_on_a_verdict_of_false(self):
        self.assertEqual(self.verdict("success", "false", "skipped", "skipped"), 0)
        self.assertEqual(self.verdict("success", "false", "skipped", "success"), 0)
        self.assertEqual(self.verdict("success", "true", "success", "success"), 0)

    def test_a_skipped_suite_without_a_verdict_fails(self):
        for case in (
            ("success", "true", "skipped", "success"),
            ("success", "true", "success", "skipped"),
            ("failure", "", "skipped", "skipped"),
            ("skipped", "", "skipped", "skipped"),
            ("cancelled", "false", "skipped", "skipped"),
            ("success", "", "skipped", "skipped"),
            ("success", "yes", "skipped", "skipped"),
        ):
            with self.subTest(case=case):
                self.assertEqual(self.verdict(*case), 1)


class Workflow(unittest.TestCase):
    text = WORKFLOW.read_text()
    names: ClassVar[list[str]] = [
        "app",
        "hub_pins_only",
        "release_only",
        "vended_only",
        "docs_only",
        "hub_workflows",
        "tested_tree",
        "reason",
    ]

    def test_interface_outputs_match_the_script(self):
        top = self.text.split("\npermissions: {}")[0].split("\n    outputs:\n")[1]
        keys = re.findall(r"^      ([a-z_]+):$", top, re.MULTILINE)
        self.assertEqual(keys, self.names)
        for n in self.names:
            self.assertIn("value: ${{ jobs.classify.outputs." + n + " }}", top)
        job = re.findall(
            r"^      ([a-z_]+): \$\{\{ steps\.classify\.outputs\.([a-z_]+) \}\}$",
            self.text,
            re.MULTILINE,
        )
        self.assertEqual(job, [(n, n) for n in self.names])
        self.assertEqual(sorted(c.run({"GITHUB_EVENT_NAME": "push"})), sorted(self.names))

    def test_classifier_is_pinned_and_no_pull_request_code_is_checked_out(self):
        checkouts = re.findall(
            r"uses: actions/checkout@[0-9a-f]{40}.*\n"
            r"        with:\n((?:          .*\n)+)",
            self.text,
        )
        self.assertEqual(len(checkouts), 1, checkouts)
        self.assertIn("repository: rknightion/.github\n", checkouts[0])
        self.assertIn("ref: ${{ job.workflow_sha }}\n", checkouts[0])
        self.assertIn("path: changes-classifier\n", checkouts[0])
        self.assertIn("run: python3 -I changes-classifier/scripts/changes/classify.py", self.text)

    def test_least_privilege(self):
        # The job declares no permissions, so it holds exactly the caller job's grant: a called
        # job asking for more than its caller gave fails to start, so asking for checks: read
        # here would break every caller that grants only contents: read. Least privilege is
        # then the grant each caller pattern documents: read scopes only, and the opt-in scopes
        # only where tested-check is set.
        self.assertNotRegex(self.text, r"(?m)^\s*permissions:")
        docs = (ROOT / "docs/changes/README.md").read_text()
        grants = re.findall(
            r"^    permissions:\n((?:      .*\n)+)    uses: rknightion/\.github/\.github/"
            r"workflows/changes\.yml@<sha> # vX\.Y\.Z\n((?:    with:\n)?(?:      .*\n)*)",
            docs,
            re.MULTILINE,
        )
        self.assertEqual(len(grants), 2, grants)
        for grant, with_block in grants:
            scopes = dict(re.findall(r"^      ([a-z-]+): (\S+)$", grant, re.MULTILINE))
            want = {"contents": "read"}
            if "tested-check:" in with_block:
                want.update({"pull-requests": "read", "checks": "read"})
            self.assertEqual(scopes, want)
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn(
            "  changes:\n    permissions:\n      contents: read\n"
            "    uses: ./.github/workflows/changes.yml\n",
            ci,
        )

    def test_job_is_not_skipped_by_an_event_condition(self):
        # Callers read needs.changes.result; a skipped job leaves every output empty.
        self.assertNotRegex(self.text, r"(?m)^    if:")


# -------------------------------------------------------------------------------------
# tested_tree

REPO = "rknightion/example"
BEFORE = "a" * 40
AFTER = "d" * 40
TREE = "e" * 40
NUMBER = 7


def push_event(**changes):
    event = {
        "ref": "refs/heads/main",
        "before": BEFORE,
        "after": AFTER,
        "created": False,
        "deleted": False,
        "forced": False,
        "repository": {"full_name": REPO, "default_branch": "main"},
    }
    event.update(changes)
    return event


def check_run(id_, conclusion="success", status="completed", name="ci-success", app=None):
    return {
        "id": id_,
        "name": name,
        "head_sha": HEAD,
        "status": status,
        "conclusion": conclusion if status == "completed" else None,
        "app": {"slug": app or "github-actions"},
    }


def world():
    """The API of a squash merge whose pull request passed ci-success and test on its head."""
    pr = {
        "number": NUMBER,
        "merged_at": "2026-12-01T00:00:00Z",
        "merge_commit_sha": AFTER,
        "base": {"ref": "main", "repo": {"full_name": REPO}},
        "head": {"sha": HEAD, "repo": {"full_name": REPO}},
    }
    checks = "/repos/{r}/commits/{h}/check-runs?check_name={n}&filter=all&per_page=100"
    return {
        f"/repos/{REPO}/rules/branches/main": [{"type": "deletion"}, {"type": "non_fast_forward"}],
        f"/repos/{REPO}/commits/{AFTER}/pulls?per_page=100": [pr],
        f"/repos/{REPO}/issues/{NUMBER}/events?per_page=100&page=1": [
            {"event": "merged"},
            {"event": "closed"},
        ],
        f"/repos/{REPO}/compare/{BEFORE}...{HEAD}?per_page=1": {
            "status": "ahead",
            "behind_by": 0,
            "merge_base_commit": {"sha": BEFORE},
        },
        f"/repos/{REPO}/git/commits/{AFTER}": {"tree": {"sha": TREE}},
        f"/repos/{REPO}/git/commits/{HEAD}": {"tree": {"sha": TREE}},
        checks.format(r=REPO, h=HEAD, n="ci-success"): {
            "total_count": 1,
            "check_runs": [check_run(5)],
        },
        checks.format(r=REPO, h=HEAD, n="test"): {
            "total_count": 1,
            "check_runs": [check_run(4, name="test")],
        },
    }


PULLS = f"/repos/{REPO}/commits/{AFTER}/pulls?per_page=100"
EVENTS = f"/repos/{REPO}/issues/{NUMBER}/events?per_page=100&page=1"


def events_page(page):
    return f"/repos/{REPO}/issues/{NUMBER}/events?per_page=100&page={page}"


COMPARE = f"/repos/{REPO}/compare/{BEFORE}...{HEAD}?per_page=1"
CI_SUCCESS = (
    f"/repos/{REPO}/commits/{HEAD}/check-runs?check_name=ci-success&filter=all&per_page=100"
)
NAMES = ["ci-success", "test"]


class TestedTree(unittest.TestCase):
    """c.tested_tree against an in-memory API: the pass, and each refusal."""

    def judge(self, api=None, event=None, names=NAMES, env_extra=None):
        api = world() if api is None else api
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "event.json"
            path.write_text(json.dumps(push_event() if event is None else event))
            env = {
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_EVENT_PATH": str(path),
                "GITHUB_REPOSITORY": REPO,
                "GITHUB_SHA": AFTER,
            }
            env.update(env_extra or {})
            requests = []

            def get(p):
                requests.append(p)
                if p not in api:
                    raise c.NotTested(f"{p}: the API answered HTTP 404")
                return copy.deepcopy(api[p])

            try:
                return c.tested_tree(env, list(names), get), requests
            except c.NotTested as exc:
                return f"refused: {exc}", requests

    def refused(self, contains, **kw):
        why, _ = self.judge(**kw)
        self.assertTrue(why.startswith("refused: "), why)
        self.assertIn(contains, why)

    def edit(self, path, change):
        api = world()
        change(api[path])
        return api

    def test_a_squash_merge_of_a_tested_head_is_tested(self):
        why, requests = self.judge()
        self.assertEqual(
            why, f"pull request #{NUMBER} passed ci-success, test on this tree (cccccccccccc)"
        )
        self.assertEqual(sorted(requests), sorted(world()))

    def test_an_identical_previous_head_and_a_failed_run_retried_to_success_pass(self):
        # A merge or rebase merge of a head already up to date with the base; and a re-run.
        api = self.edit(COMPARE, lambda b: b.update(status="identical"))
        api[CI_SUCCESS]["check_runs"] = [check_run(3, "failure"), check_run(9)]
        api[CI_SUCCESS]["total_count"] = 2
        why, _ = self.judge(api=api)
        self.assertFalse(why.startswith("refused"), why)

    def test_only_a_push_to_the_default_branch(self):
        self.refused(
            "event pull_request is not a push", env_extra={"GITHUB_EVENT_NAME": "pull_request"}
        )
        self.refused("not to the default branch", event=push_event(ref="refs/heads/release"))
        self.refused("not to the default branch", event=push_event(ref="refs/tags/v1.0.0"))
        self.refused(
            "not to the default branch",
            event=push_event(repository={"full_name": REPO, "default_branch": "trunk"}),
        )
        self.refused("is not the pushed repository", env_extra={"GITHUB_REPOSITORY": "other/repo"})
        self.refused("not the commit this run is for", env_extra={"GITHUB_SHA": "f" * 40})

    def test_a_created_deleted_forced_or_unreadable_push(self):
        for flag in ("created", "deleted", "forced"):
            with self.subTest(flag=flag):
                self.refused(f"the push is {flag}", event=push_event(**{flag: True}))
        event = push_event()
        del event["forced"]
        self.refused("the push is forced or does not say", event=event)
        self.refused("no previous head", event=push_event(before="0" * 40))
        self.refused("no previous head", event=push_event(after="abc"))
        self.refused("payload is unreadable", event=[])

    def test_a_default_branch_that_allows_force_pushes(self):
        # A rewound base could have been tested with a commit the merged tree lacks.
        api = world()
        api[f"/repos/{REPO}/rules/branches/main"] = [{"type": "deletion"}]
        self.refused("does not refuse force pushes", api=api)
        api[f"/repos/{REPO}/rules/branches/main"] = {"message": "x"}
        self.refused("does not refuse force pushes", api=api)

    def test_not_exactly_one_pull_request_merged_as_the_pushed_commit(self):
        api = world()
        for pulls, why in (
            ([], "0 pull requests"),
            ([api[PULLS][0], api[PULLS][0]], "2 pull requests"),
            ({"message": "x"}, "no pull requests"),
        ):
            with self.subTest(why=why):
                self.refused(why, api=dict(world(), **{PULLS: pulls}))
        for change, why in (
            (lambda p: p.update(merged_at=None), "is not merged"),
            (lambda p: p.update(merge_commit_sha=HEAD), "not merged as the pushed commit"),
            (lambda p: p["base"].update(ref="release"), "not into the default branch"),
            (lambda p: p["base"]["repo"].update(full_name="other/repo"), "not into the default"),
            (lambda p: p["head"]["repo"].update(full_name="someone/example"), "head in a fork"),
            (lambda p: p["head"].update(repo=None), "head in a fork"),
            (lambda p: p["head"].update(sha="abc"), "is malformed"),
        ):
            with self.subTest(why=why):
                self.refused(why, api=self.edit(PULLS, lambda pulls, f=change: f(pulls[0])))

    def test_a_retargeted_pull_request(self):
        # Tested against another base branch, whose merge ref need not have had the head's tree.
        for event in sorted(c.BASE_CHANGE_EVENTS):
            with self.subTest(event=event):
                self.refused(
                    "changed its base branch",
                    api=self.edit(EVENTS, lambda e, ev=event: e.append({"event": ev})),
                )

    def test_events_are_read_to_the_last_page_and_no_further_than_the_limit(self):
        api = world()
        api[EVENTS] = [{"event": "commented"}] * 100
        api[events_page(2)] = [{"event": "base_ref_changed"}]
        self.refused("changed its base branch", api=api)
        api = world()
        for page in range(1, c.EVENT_PAGE_LIMIT + 1):
            api[events_page(page)] = [{"event": "commented"}] * 100
        self.refused("more events than are read", api=api)

    def test_a_base_that_moved_on_after_the_head_was_tested(self):
        # A revert (or any commit) landed on the base after the pull request was tested.
        for change in (
            lambda b: b.update(status="diverged", behind_by=1),
            lambda b: b.update(status="behind", behind_by=1),
            lambda b: b.update(merge_base_commit={"sha": "f" * 40}),
            lambda b: b.update(behind_by=None),
        ):
            with self.subTest(change=change):
                self.refused("not an ancestor", api=self.edit(COMPARE, change))

    def test_a_pushed_tree_other_than_the_head_tree(self):
        api = self.edit(
            f"/repos/{REPO}/git/commits/{AFTER}", lambda b: b.update(tree={"sha": "f" * 40})
        )
        self.refused("is not pull request #7's head tree", api=api)
        api = self.edit(f"/repos/{REPO}/git/commits/{HEAD}", lambda b: b.update(tree=None))
        self.refused("head tree", api=api)

    def test_a_check_that_did_not_pass_on_the_head(self):
        for runs, why in (
            ([], "no GitHub Actions check run named 'ci-success'"),
            ([check_run(5, app="some-other-app")], "no GitHub Actions check run"),
            ([check_run(5, name="ci-success-lookalike")], "no GitHub Actions check run"),
            ([check_run(5) | {"head_sha": "f" * 40}], "no GitHub Actions check run"),
            # A re-run that failed after the run that passed.
            ([check_run(5), check_run(6, "failure")], "is failure"),
            ([check_run(5), check_run(6, status="in_progress")], "is in_progress"),
            ([check_run(5), check_run(6, status="queued")], "is queued"),
            # ci-success passed through a fast path, and the suite was skipped.
            ([check_run(5, "skipped")], "is skipped"),
            ([check_run(5, "neutral")], "is neutral"),
            ([check_run(5, "cancelled")], "is cancelled"),
        ):
            with self.subTest(why=why, runs=runs):
                api = world()
                api[CI_SUCCESS] = {"total_count": len(runs), "check_runs": runs}
                self.refused(why, api=api)

    def test_every_named_check_must_pass(self):
        api = world()
        test = CI_SUCCESS.replace("ci-success", "test")
        api[test]["check_runs"] = [check_run(4, "skipped", name="test")]
        self.refused("named 'test' on the head is skipped", api=api)
        api = world()
        api[CI_SUCCESS.replace("ci-success", "build")] = {"total_count": 0, "check_runs": []}
        self.refused(
            "no GitHub Actions check run named 'build'", api=api, names=["ci-success", "build"]
        )

    def test_more_check_runs_than_are_read(self):
        api = world()
        api[CI_SUCCESS]["total_count"] = c.CHECK_RUN_LIMIT + 1
        self.refused("cannot all be read", api=api)
        api[CI_SUCCESS] = {"message": "x"}
        self.refused("cannot all be read", api=api)

    def test_check_names_are_quoted_in_the_query(self):
        name = "build / test (3.15) & more"
        api = world()
        key = f"/repos/{REPO}/commits/{HEAD}/check-runs?check_name=build%20%2F%20test%20%283.15%29%20%26%20more&filter=all&per_page=100"
        api[key] = {"total_count": 1, "check_runs": [check_run(5, name=name)]}
        why, _ = self.judge(api=api, names=[name])
        self.assertFalse(why.startswith("refused"), why)

    def test_an_api_failure_refuses(self):
        for path in world():
            with self.subTest(path=path):
                api = world()
                del api[path]
                why, _ = self.judge(api=api)
                self.assertTrue(why.startswith("refused: "), why)
                self.assertIn("HTTP 404", why)


class FakeRoutes:
    """A local stand-in for the API that answers each path from a table."""

    def __init__(self, routes, status=None):
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, self.headers.get("Authorization")))
                code = (status or {}).get(self.path, 200 if self.path in routes else 404)
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(routes.get(self.path, {"message": "no"})).encode())

            def log_message(self, format, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class TestedTreeEndToEnd(unittest.TestCase):
    """The script as the workflow runs it, on a push, against a local API."""

    def push(self, routes=None, status=None, checks="ci-success\ntest", event=None, env_extra=None):
        api = FakeRoutes(world() if routes is None else routes, status)
        self.addCleanup(api.close)
        env = {"INPUT_TESTED_CHECK": checks, "GITHUB_SHA": AFTER, "GITHUB_REPOSITORY": REPO}
        env.update(env_extra or {})
        out, _ = run_script(
            self,
            event="push",
            api=api.url,
            payload=push_event() if event is None else event,
            env_extra=env,
        )
        return out, api.requests

    def test_a_tested_push_says_so_and_still_gives_app_true(self):
        out, requests = self.push()
        self.assertEqual(out["tested_tree"], "true", out["reason"])
        self.assertEqual(out["app"], "true")
        self.assertEqual(
            (out["hub_pins_only"], out["release_only"], out["vended_only"], out["docs_only"]),
            ("false",) * 4,
        )
        self.assertIn("; tested_tree true: pull request #7 passed ci-success, test", out["reason"])
        self.assertEqual(sorted(p for p, _ in requests), sorted(world()))
        self.assertEqual({a for _, a in requests}, {"Bearer fixture-token"})

    def test_off_makes_no_api_call_and_leaves_the_reason_alone(self):
        for checks in ("", "\n# a comment\n"):
            with self.subTest(checks=checks):
                out, requests = self.push(checks=checks)
                self.assertEqual(out["tested_tree"], "false")
                self.assertEqual(out["app"], "true")
                self.assertNotIn("tested_tree", out["reason"])
                self.assertEqual(requests, [])

    def test_a_missing_permission_is_a_false_not_an_error(self):
        for path in (PULLS, CI_SUCCESS, EVENTS):
            with self.subTest(path=path):
                out, _ = self.push(status={path: 403})
                self.assertEqual(out["tested_tree"], "false")
                self.assertIn("HTTP 403", out["reason"])
                self.assertEqual(out["app"], "true")

    def test_no_token_or_an_unreachable_api_is_a_false(self):
        out, requests = self.push(env_extra={"GH_TOKEN": ""})
        self.assertEqual(out["tested_tree"], "false")
        self.assertIn("no token", out["reason"])
        self.assertEqual(requests, [])
        out, _ = self.push(env_extra={"GITHUB_API_URL": "http://127.0.0.1:9"})
        self.assertEqual(out["tested_tree"], "false")

    def test_a_pull_request_event_is_never_tested_tree(self):
        files = pins_only()
        api = FakeCompareAPI(body={"files": files})
        self.addCleanup(api.close)
        out, _ = run_script(
            self, files, api=api.url, env_extra={"INPUT_TESTED_CHECK": "ci-success"}
        )
        self.assertEqual(out["hub_pins_only"], "true", out["reason"])
        self.assertEqual(out["tested_tree"], "false")
        self.assertIn("tested_tree false: event pull_request is not a push", out["reason"])

    def test_an_unexpected_error_is_a_false(self):
        with mock.patch.object(c, "tested_tree", side_effect=RuntimeError("fixture detail")):
            self.assertEqual(
                c.tested_tree_output({"INPUT_TESTED_CHECK": "ci-success", "GH_TOKEN": "x"}),
                ("false", "tested_tree false: unexpected RuntimeError"),
            )


TEST_MERGE = "9" * 40
MERGE_TREE = "8" * 40
OTHER_TREE = "7" * 40
SUITE_ID = 4242
CLASSIFY_ID = 9001


def check_run_in_suite(
    id_,
    conclusion="success",
    status="completed",
    name="ci-success",
    app=None,
    suite_id=SUITE_ID,
    annotations_count=0,
):
    run = check_run(id_, conclusion=conclusion, status=status, name=name, app=app)
    run["check_suite"] = {"id": suite_id}
    run["output"] = {"annotations_count": annotations_count}
    return run


def behind_main_world(
    *,
    classify_name="tested / classify",
    classify_conclusion="success",
    annotation_message=f"pr={NUMBER} head={HEAD} merge={TEST_MERGE}",
    merge_tree=MERGE_TREE,
    after_tree=MERGE_TREE,
    merge_parents=None,
    ci_suite=SUITE_ID,
    test_suite=SUITE_ID,
):
    """API of a PR behind main whose CI ran on a test merge commit matching the pushed tree."""
    api = world()
    api[COMPARE] = {
        "status": "diverged",
        "behind_by": 2,
        "merge_base_commit": {"sha": "1" * 40},
    }
    api[f"/repos/{REPO}/git/commits/{AFTER}"] = {"tree": {"sha": after_tree}}
    api[f"/repos/{REPO}/git/commits/{HEAD}"] = {"tree": {"sha": TREE}}
    api[CI_SUCCESS] = {
        "total_count": 1,
        "check_runs": [check_run_in_suite(5, name="ci-success", suite_id=ci_suite)],
    }
    api[CI_SUCCESS.replace("ci-success", "test")] = {
        "total_count": 1,
        "check_runs": [check_run_in_suite(4, name="test", suite_id=test_suite)],
    }
    classify_run = check_run_in_suite(
        CLASSIFY_ID,
        conclusion=classify_conclusion,
        name=classify_name,
        suite_id=SUITE_ID,
        annotations_count=1 if annotation_message is not None else 0,
    )
    api[f"/repos/{REPO}/check-suites/{SUITE_ID}/check-runs?filter=all&per_page=100"] = {
        "total_count": 3,
        "check_runs": [
            classify_run,
            check_run_in_suite(4, name="test", suite_id=SUITE_ID),
            check_run_in_suite(5, name="ci-success", suite_id=SUITE_ID),
        ],
    }
    annotations = []
    if annotation_message is not None:
        annotations.append(
            {
                "annotation_level": "notice",
                "title": "changes tested merge",
                "message": annotation_message,
            }
        )
    api[f"/repos/{REPO}/check-runs/{CLASSIFY_ID}/annotations?per_page=50"] = annotations
    parents = [{"sha": BEFORE}, {"sha": HEAD}] if merge_parents is None else merge_parents
    api[f"/repos/{REPO}/git/commits/{TEST_MERGE}"] = {
        "sha": TEST_MERGE,
        "tree": {"sha": merge_tree},
        "parents": parents,
    }
    return api


class TestedMergeEndToEnd(unittest.TestCase):
    """Test-merge acceptance and job-summary miss reasons through the real script entry point."""

    def run_push(self, routes, checks="ci-success\ntest", event=None, env_extra=None):
        api = FakeRoutes(routes)
        self.addCleanup(api.close)
        env = {"INPUT_TESTED_CHECK": checks, "GITHUB_SHA": AFTER, "GITHUB_REPOSITORY": REPO}
        env.update(env_extra or {})
        summaries = []
        out, stdout = run_script(
            self,
            event="push",
            api=api.url,
            payload=push_event() if event is None else event,
            env_extra=env,
            summary_out=summaries,
        )
        return out, stdout, summaries[0]

    def test_tested_merge_records_merge_on_pr_and_accepts_matching_push(self):
        # Step 1: on pull_request with tested-check set, classify records the test merge commit.
        pr_files = pins_only()
        compare_api = FakeCompareAPI(body={"files": pr_files})
        self.addCleanup(compare_api.close)
        _, pr_stdout = run_script(
            self,
            pr_files,
            api=compare_api.url,
            env_extra={
                "INPUT_TESTED_CHECK": "ci-success\ntest",
                "GITHUB_REF": f"refs/pull/{NUMBER}/merge",
                "GITHUB_SHA": TEST_MERGE,
            },
        )
        expected_notice = (
            f"::notice title=changes tested merge::pr={NUMBER} head={HEAD} merge={TEST_MERGE}"
        )
        self.assertIn(expected_notice, pr_stdout)

        # Step 2: on push, a PR behind main whose passed test merge matches after's tree passes.
        routes = behind_main_world(
            classify_name="tested / classify",
            annotation_message=expected_notice.split("::", 2)[2],
        )
        out, _, summary = self.run_push(routes)
        self.assertEqual(out["tested_tree"], "true", out["reason"])
        self.assertEqual(out["app"], "true")
        self.assertIn("via test merge", out["reason"])
        self.assertIn("- tested_tree: true\n", summary)
        self.assertIn("- tested_tree_reason: pull request #7 passed ci-success, test", summary)

    def test_tested_merge_differs_by_one_file_runs_in_full(self):
        # Another commit changed one file after CI ran: after's tree differs from the test merge tree.
        routes = behind_main_world(merge_tree=MERGE_TREE, after_tree=OTHER_TREE)
        out, _, summary = self.run_push(routes)
        self.assertEqual(out["tested_tree"], "false", out["reason"])
        self.assertEqual(out["app"], "true")
        self.assertIn("tested merge tree", out["reason"])
        self.assertIn("- tested_tree: false\n", summary)
        self.assertIn("- tested_tree_reason:", summary)
        self.assertIn(OTHER_TREE[:12], summary)
        self.assertIn(MERGE_TREE[:12], summary)

    def test_tested_merge_failed_cancelled_or_missing_check_refuses(self):
        test_key = CI_SUCCESS.replace("ci-success", "test")
        cases = (
            (
                "failed check after earlier pass",
                lambda r: r[test_key].update(
                    total_count=2,
                    check_runs=[
                        check_run_in_suite(4, "success", name="test"),
                        check_run_in_suite(6, "failure", name="test"),
                    ],
                ),
                "is failure",
            ),
            (
                "cancelled check",
                lambda r: r[test_key].update(
                    total_count=1,
                    check_runs=[check_run_in_suite(4, "cancelled", name="test")],
                ),
                "is cancelled",
            ),
            (
                "missing check",
                lambda r: r[test_key].update(total_count=0, check_runs=[]),
                "no GitHub Actions check run named 'test'",
            ),
            (
                "checks in different suites",
                lambda r: r[test_key].update(
                    check_runs=[check_run_in_suite(4, "success", name="test", suite_id=9999)]
                ),
                "not in one check suite",
            ),
            (
                "classify check run failed",
                lambda r: r[
                    f"/repos/{REPO}/check-suites/{SUITE_ID}/check-runs?filter=all&per_page=100"
                ]["check_runs"][0].update(conclusion="failure"),
                "is failure",
            ),
            (
                "annotation bound to another PR",
                lambda r: r[f"/repos/{REPO}/check-runs/{CLASSIFY_ID}/annotations?per_page=50"][
                    0
                ].update(message=f"pr=99 head={HEAD} merge={TEST_MERGE}"),
                "does not match pull request #7",
            ),
            (
                "merge commit does not merge PR head",
                lambda r: r[f"/repos/{REPO}/git/commits/{TEST_MERGE}"].update(
                    parents=[{"sha": BEFORE}, {"sha": "f" * 40}]
                ),
                "is not a merge of pull request #7's head",
            ),
        )
        for label, mutate, expected_reason in cases:
            with self.subTest(label=label):
                routes = behind_main_world()
                mutate(routes)
                out, _, summary = self.run_push(routes)
                self.assertEqual(out["tested_tree"], "false", out["reason"])
                self.assertIn(expected_reason, out["reason"])
                self.assertIn("- tested_tree: false\n", summary)
                self.assertIn("- tested_tree_reason:", summary)
                self.assertIn(expected_reason, summary)

    def test_tested_merge_every_miss_records_reason_in_job_summary(self):
        cases = (
            (
                "behind main without recorded test merge",
                behind_main_world(annotation_message=None),
                "ci-success\ntest",
                "no tested merge commit was recorded",
            ),
            (
                "direct push with no pull request",
                dict(world(), **{PULLS: []}),
                "ci-success\ntest",
                "0 pull requests are associated with the pushed commit",
            ),
            (
                "tested-check disabled",
                world(),
                "",
                "tested-check input is empty",
            ),
        )
        for label, routes, checks, expected in cases:
            with self.subTest(label=label):
                out, _, summary = self.run_push(routes, checks=checks)
                self.assertEqual(out["tested_tree"], "false")
                self.assertIn("- tested_tree: false\n", summary)
                self.assertIn("- tested_tree_reason:", summary)
                self.assertIn(expected, summary)


class DocumentedTestedCiSuccess(unittest.TestCase):
    """The opt-in ci-success step in docs/changes/README.md, as written."""

    def verdict(self, event, changes, app, tested, *suites):
        env = dict(
            os.environ,
            EVENT=event,
            CHANGES=changes,
            APP=app,
            TESTED=tested,
            SUITES=" ".join(suites),
        )
        return subprocess.run(
            [
                "bash",
                "-e",
                "-c",
                documented_gate(
                    "Fail if an application suite was skipped without a tested verdict"
                ),
            ],
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        ).returncode

    def test_skipped_suites_pass_only_on_a_verdict_of_false(self):
        for case in (
            ("push", "success", "true", "true", "skipped", "skipped"),
            ("push", "success", "true", "false", "success", "success"),
            ("push", "success", "true", "true", "success", "skipped"),
            ("pull_request", "success", "false", "false", "skipped", "skipped"),
            ("pull_request", "success", "true", "false", "success", "success"),
        ):
            with self.subTest(case=case):
                self.assertEqual(self.verdict(*case), 0)

    def test_a_skipped_suite_without_a_verdict_fails(self):
        for case in (
            ("push", "success", "true", "false", "skipped", "success"),
            # tested_tree excuses a skip only on a push.
            ("pull_request", "success", "true", "true", "skipped", "skipped"),
            ("workflow_dispatch", "success", "true", "true", "skipped", "skipped"),
            ("push", "success", "true", "", "skipped", "skipped"),
            ("push", "success", "true", "yes", "skipped", "skipped"),
            ("push", "failure", "", "", "skipped", "skipped"),
            ("push", "cancelled", "true", "true", "skipped", "skipped"),
            ("push", "skipped", "", "", "skipped", "skipped"),
            ("push", "success", "", "true", "skipped", "skipped"),
        ):
            with self.subTest(case=case):
                self.assertEqual(self.verdict(*case), 1)


class PythonFloor(unittest.TestCase):
    """changes.yml runs the runner's own python3 and promises 3.8 or newer."""

    def test_the_classifier_parses_as_python_3_8(self):
        # Newer syntax here stops the classifier at start-up on an older runner, before it can fail closed.
        ast.parse(SCRIPT.read_text(encoding="utf-8"), feature_version=(3, 8))


if __name__ == "__main__":
    unittest.main()
