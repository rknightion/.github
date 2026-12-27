"""Execute the publisher's branch tag write against a stateful fake registry and real Git history.

Reversed completions can finish an older edge or release build after a newer revision has
already moved the branch tag. These tests execute the actual shell of `Create manifest list
and push` plus the downstream step and Helm conditions from `container-publish.yml`.
"""

import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any

from gh_expr import evaluate

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/container-publish.yml"
DIGEST_AMD64 = "aa" * 32
DIGEST_ARM64 = "bb" * 32

FAKE_DOCKER = """#!/usr/bin/env python3
import hashlib
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
state_path = Path(os.environ["FAKE_REGISTRY"])
calls_path = Path(os.environ["FAKE_CALLS"])
state = json.loads(state_path.read_text()) if state_path.exists() else {}

with calls_path.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(["docker", *args]) + "\\n")

if args[:3] == ["buildx", "imagetools", "inspect"]:
    ref = args[-1]
    err_mode = os.environ.get("FAKE_INSPECT_MODE", "")
    if err_mode == "500":
        print(f"ERROR: unexpected status from GET {ref}: 500 Internal Server Error", file=sys.stderr)
        sys.exit(1)
    if err_mode == "bad-json":
        print("{not valid json")
        sys.exit(0)
    if ref not in state:
        print(f"ERROR: {ref}: not found", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(state[ref]["image"]))
    sys.exit(0)

if args[:3] == ["buildx", "imagetools", "create"]:
    metadata_file = None
    tags = []
    idx = 3
    while idx < len(args):
        if args[idx] == "--metadata-file":
            metadata_file = Path(args[idx + 1])
            idx += 2
        elif args[idx] == "-t":
            tags.append(args[idx + 1])
            idx += 2
        else:
            idx += 1
    revision = os.environ["FAKE_BUILT_REVISION"]
    digest = "sha256:" + hashlib.sha256(revision.encode()).hexdigest()
    image = {
        "linux/amd64": {"config": {"Labels": {"org.opencontainers.image.revision": revision}}},
        "linux/arm64": {"config": {"Labels": {"org.opencontainers.image.revision": revision}}},
    }
    for tag in tags:
        state[tag] = {"revision": revision, "digest": digest, "image": image}
    state_path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    if metadata_file is not None:
        metadata_file.write_text(
            json.dumps({"containerimage.descriptor": {"digest": digest}}), encoding="utf-8"
        )
    sys.exit(0)

print(f"unexpected docker args: {args}", file=sys.stderr)
sys.exit(2)
"""

FAKE_GH = """#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

args = sys.argv[1:]
calls_path = Path(os.environ["FAKE_CALLS"])
with calls_path.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(["gh", *args]) + "\\n")

if not args or args[0] != "api":
    print(f"unexpected gh args: {args}", file=sys.stderr)
    sys.exit(2)

endpoint = args[1]
jq_expr = None
if "--jq" in args:
    jq_expr = args[args.index("--jq") + 1]

repo = os.environ["FAKE_GIT_REPO"]

def git(*cmd: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", repo, *cmd],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

path_only = endpoint.split("?", 1)[0]
prefix = "repos/owner/repo/"
if not path_only.startswith(prefix):
    print(f"unexpected endpoint: {endpoint}", file=sys.stderr)
    sys.exit(2)

sub = path_only[len(prefix):]

if sub.startswith("compare/"):
    if os.environ.get("FAKE_COMPARE_MODE") == "500":
        print("gh: Internal Server Error (HTTP 500)", file=sys.stderr)
        sys.exit(1)
    spec = sub[len("compare/"):]
    base_raw, head_raw = spec.split("...", 1)
    base = urllib.parse.unquote(base_raw)
    head = urllib.parse.unquote(head_raw)
    for ref in (base, head):
        if git("rev-parse", "--verify", f"{ref}^{{commit}}").returncode != 0:
            print(json.dumps({"message": "Not Found", "status": "404"}), file=sys.stderr)
            print("gh: Not Found (HTTP 404)", file=sys.stderr)
            sys.exit(1)
    counts = git("rev-list", "--left-right", "--count", f"{base}...{head}")
    if counts.returncode != 0:
        print(counts.stderr, file=sys.stderr)
        sys.exit(1)
    behind_s, ahead_s = counts.stdout.strip().split()
    behind, ahead = int(behind_s), int(ahead_s)
    if ahead == 0 and behind == 0:
        status = "identical"
    elif behind == 0:
        status = "ahead"
    elif ahead == 0:
        status = "behind"
    else:
        status = "diverged"
    payload = {"status": status, "ahead_by": ahead, "behind_by": behind}
    if jq_expr == ".status":
        print(status)
    else:
        print(json.dumps(payload))
    sys.exit(0)

if sub.startswith("commits/"):
    sha = urllib.parse.unquote(sub[len("commits/"):])
    if os.environ.get("FAKE_COMMIT_MODE") == "500" and sha == os.environ.get("FAKE_FAIL_SHA"):
        print("gh: Internal Server Error (HTTP 500)", file=sys.stderr)
        sys.exit(1)
    check = git("cat-file", "-e", f"{sha}^{{commit}}")
    if check.returncode != 0:
        print(json.dumps({"message": f"No commit found for SHA: {sha}", "status": "422"}), file=sys.stderr)
        print(f"gh: No commit found for SHA: {sha} (HTTP 422)", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"sha": sha}))
    sys.exit(0)

print(f"unhandled endpoint: {endpoint}", file=sys.stderr)
sys.exit(2)
"""


def job_block(workflow_text: str, name: str) -> str:
    match = re.search(
        rf"^  {re.escape(name)}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)",
        workflow_text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"missing job {name!r}")
    return match.group(1)


def step_block(job_text: str, name: str) -> str:
    match = re.search(
        rf"^      - name: {re.escape(name)}\n(.*?)(?=^      - name:|\Z)",
        job_text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"missing step {name!r}")
    return match.group(1)


def step_script(job_text: str, name: str) -> str:
    body = step_block(job_text, name)
    if "        run: |\n" not in body:
        raise AssertionError(f"missing run block in step {name!r}")
    block = body.split("        run: |\n", 1)[1]
    lines: list[str] = []
    for line in block.splitlines():
        if line and not line.startswith("          "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)) + "\n"


def field_value(text: str, key: str, indent: int = 8) -> str | None:
    match = re.search(rf"^{' ' * indent}{re.escape(key)}: (.+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def parse_outputs(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    return result


class BranchTagFreshnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.merge = job_block(cls.workflow, "merge")
        cls.helm = job_block(cls.workflow, "helm")
        cls.publish_script = step_script(cls.merge, "Create manifest list and push")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        for name, body in (("docker", FAKE_DOCKER), ("gh", FAKE_GH)):
            path = self.bin_dir / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)

        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")

        self.digests_dir = self.root / "digests"
        self.digests_dir.mkdir()
        (self.digests_dir / DIGEST_AMD64).touch()
        (self.digests_dir / DIGEST_ARM64).touch()

        self.registry_file = self.root / "registry.json"
        self.calls_file = self.root / "calls.jsonl"
        self.calls_file.touch()

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args],
            text=True,
            timeout=10,
        ).strip()

    def commit(self, filename: str, content: str, message: str) -> str:
        target = self.repo / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.git("add", "--", filename)
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def registry(self) -> dict[str, Any]:
        if not self.registry_file.exists():
            return {}
        return json.loads(self.registry_file.read_text(encoding="utf-8"))

    def calls(self) -> list[list[str]]:
        return [
            json.loads(line)
            for line in self.calls_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def reset_calls(self) -> None:
        self.calls_file.write_text("", encoding="utf-8")

    def seed_tag(self, ref: str, image: dict[str, Any], revision: str = "") -> None:
        state = self.registry()
        state[ref] = {"revision": revision, "digest": "sha256:" + "0" * 64, "image": image}
        self.registry_file.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")

    def run_publish(
        self,
        *,
        revision: str,
        tags: list[str],
        github_ref: str = "refs/heads/main",
        publish_branch_tags: bool = True,
        arm64_revision: str | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
        runner_temp = self.root / f"temp-{len(self.calls())}"
        runner_temp.mkdir(exist_ok=True)
        output_file = runner_temp / "github-output"
        env = {
            "PATH": f"{self.bin_dir}:{os.environ['PATH']}",
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_OUTPUT": str(output_file),
            "GITHUB_REF": github_ref,
            "GITHUB_REPOSITORY": "owner/repo",
            "GH_REPO": "owner/repo",
            "GH_TOKEN": "fake-token",
            "REGISTRY": "ghcr.io",
            "IMAGE_NAME": "owner/repo",
            "PUBLISH_BRANCH_TAGS": "true" if publish_branch_tags else "false",
            "AMD64_REVISION": revision,
            "ARM64_REVISION": revision if arm64_revision is None else arm64_revision,
            "DOCKER_METADATA_OUTPUT_JSON": json.dumps({"tags": tags}),
            "FAKE_REGISTRY": str(self.registry_file),
            "FAKE_CALLS": str(self.calls_file),
            "FAKE_GIT_REPO": str(self.repo),
            "FAKE_BUILT_REVISION": revision,
            **(extra_env or {}),
        }
        result = subprocess.run(
            ["bash", "-e", "-c", self.publish_script],
            cwd=self.digests_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        return result, parse_outputs(output_file)

    def test_reversed_completions_cannot_move_branch_tag_backwards(self) -> None:
        self.commit("app.py", "v1\n", "initial")
        older = self.commit("app.py", "v2\n", "older")
        newer = self.commit("app.py", "v3\n", "newer")

        first, first_out = self.run_publish(
            revision=newer,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{newer[:12]}"],
        )
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], newer)

        second, second_out = self.run_publish(
            revision=older,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{older[:12]}"],
        )
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(
            self.registry()["ghcr.io/owner/repo:main"]["revision"],
            newer,
            "an older completion must not overwrite a newer published branch tag",
        )
        self.assertEqual(
            self.registry()[f"ghcr.io/owner/repo:main-{older[:12]}"]["revision"], older
        )
        self.assertEqual(first_out.get("branch-tag-updated"), "true")
        self.assertEqual(first_out.get("published"), "true")
        self.assertEqual(second_out.get("branch-tag-updated"), "false")
        self.assertEqual(second_out.get("published"), "true")
        self.assertIn("::warning::", second.stdout)

    def test_ordinary_forward_publication_and_first_publish_succeed(self) -> None:
        initial = self.commit("app.py", "v1\n", "initial")
        second_rev = self.commit("app.py", "v2\n", "second")
        third_rev = self.commit("app.py", "v3\n", "third")

        for rev in (initial, second_rev, third_rev):
            with self.subTest(revision=rev[:12]):
                res, out = self.run_publish(
                    revision=rev,
                    tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{rev[:12]}"],
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], rev)
                self.assertEqual(
                    self.registry()[f"ghcr.io/owner/repo:main-{rev[:12]}"]["revision"], rev
                )
                self.assertEqual(out.get("branch-tag-updated"), "true")
                self.assertEqual(out.get("published"), "true")

    def test_input_equivalent_drift_still_updates_branch_tag(self) -> None:
        initial = self.commit("app.py", "v1\n", "initial")
        tested = self.commit("app.py", "v2\n", "image change")
        # main advances to a docs-only commit that never publishes an image.
        docs_tip = self.commit("README.md", "docs update\n", "docs only")
        self.assertEqual(self.git("rev-parse", "refs/heads/main"), docs_tip)

        # The registry still holds the earlier published image (`initial`).
        res_init, _ = self.run_publish(
            revision=initial,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{initial[:12]}"],
        )
        self.assertEqual(res_init.returncode, 0, res_init.stdout + res_init.stderr)

        res, out = self.run_publish(
            revision=tested,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{tested[:12]}"],
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], tested)
        self.assertEqual(out.get("branch-tag-updated"), "true")
        self.assertEqual(out.get("published"), "true")

    def test_normal_retries_and_release_version_tags_are_preserved(self) -> None:
        older = self.commit("app.py", "v1\n", "release commit")
        newer = self.commit("app.py", "v2\n", "later main commit")

        # Publish newer to :main.
        res_new, _ = self.run_publish(
            revision=newer,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{newer[:12]}"],
        )
        self.assertEqual(res_new.returncode, 0, res_new.stdout + res_new.stderr)

        # Same-commit retry on newer succeeds and rewrites :main without invoking compare.
        self.reset_calls()
        retry_same, retry_out = self.run_publish(
            revision=newer,
            tags=[
                "ghcr.io/owner/repo:main",
                f"ghcr.io/owner/repo:main-{newer[:12]}",
                "ghcr.io/owner/repo:1.2.4",
                "ghcr.io/owner/repo:1.2",
                "ghcr.io/owner/repo:1",
                "ghcr.io/owner/repo:latest",
            ],
        )
        self.assertEqual(retry_same.returncode, 0, retry_same.stdout + retry_same.stderr)
        self.assertEqual(retry_out.get("branch-tag-updated"), "true")
        self.assertEqual(retry_out.get("published"), "true")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], newer)
        self.assertEqual(self.registry()["ghcr.io/owner/repo:1.2.4"]["revision"], newer)
        self.assertFalse(any(call[0] == "gh" for call in self.calls()))

        # Retrying an older release (v1.2.3 on `older`) keeps all version tags and SHA tag,
        # without moving :main backwards from `newer`.
        release_tags = [
            "ghcr.io/owner/repo:main",
            f"ghcr.io/owner/repo:main-{older[:12]}",
            "ghcr.io/owner/repo:1.2.3",
            "ghcr.io/owner/repo:1.2",
            "ghcr.io/owner/repo:1",
            "ghcr.io/owner/repo:latest",
        ]
        retry_old, retry_old_out = self.run_publish(revision=older, tags=release_tags)
        self.assertEqual(retry_old.returncode, 0, retry_old.stdout + retry_old.stderr)
        self.assertEqual(retry_old_out.get("branch-tag-updated"), "false")
        self.assertEqual(retry_old_out.get("published"), "true")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], newer)
        for tag in release_tags[1:]:
            self.assertEqual(self.registry()[tag]["revision"], older, tag)

    def test_independent_version_only_publish_skips_freshness_queries(self) -> None:
        rev = self.commit("app.py", "v1\n", "release")
        version_tags = [
            "ghcr.io/owner/repo:1.2.3",
            "ghcr.io/owner/repo:1.2",
            "ghcr.io/owner/repo:1",
            "ghcr.io/owner/repo:latest",
        ]
        for github_ref, publish_branch in (
            ("refs/heads/main", False),
            ("refs/tags/v1.2.3", True),
        ):
            with self.subTest(github_ref=github_ref, publish_branch=publish_branch):
                self.reset_calls()
                res, out = self.run_publish(
                    revision=rev,
                    tags=version_tags,
                    github_ref=github_ref,
                    publish_branch_tags=publish_branch,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(out.get("published"), "true")
                self.assertEqual(out.get("branch-tag-updated"), "false")
                self.assertFalse(
                    any(
                        call[:4] == ["docker", "buildx", "imagetools", "inspect"]
                        for call in self.calls()
                    )
                )
                self.assertFalse(any(call[0] == "gh" for call in self.calls()))
                for tag in version_tags:
                    self.assertEqual(self.registry()[tag]["revision"], rev)

    def test_non_default_branch_stale_build_skips_push_and_downstream_steps(self) -> None:
        self.git("checkout", "-qb", "release/1.x")
        older = self.commit("app.py", "v1\n", "older")
        newer = self.commit("app.py", "v2\n", "newer")

        first, first_out = self.run_publish(
            revision=newer,
            tags=["ghcr.io/owner/repo:release-1.x"],
            github_ref="refs/heads/release/1.x",
        )
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)

        self.reset_calls()
        second, second_out = self.run_publish(
            revision=older,
            tags=["ghcr.io/owner/repo:release-1.x"],
            github_ref="refs/heads/release/1.x",
        )
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(self.registry()["ghcr.io/owner/repo:release-1.x"]["revision"], newer)
        self.assertFalse(
            any(call[:4] == ["docker", "buildx", "imagetools", "create"] for call in self.calls()),
            "stale non-default branch with no remaining tags must not call imagetools create",
        )
        self.assertEqual(first_out.get("branch-tag-updated"), "true")
        self.assertEqual(first_out.get("published"), "true")
        self.assertEqual(second_out.get("branch-tag-updated"), "false")
        self.assertEqual(second_out.get("published"), "false")

        # Verify every step in merge after the push skips when published=false.
        post_publish = self.merge.split("      - name: Create manifest list and push\n", 1)[1]
        downstream_steps = re.findall(r"(?m)^      - name: (.+)$", post_publish)
        self.assertGreaterEqual(len(downstream_steps), 5)
        for name in downstream_steps:
            cond = field_value(step_block(self.merge, name), "if")
            self.assertIsNotNone(cond, f"step {name!r} must guard on published output")
            assert cond is not None
            ctx = {
                "inputs.sign": True,
                "inputs.provenance": True,
                "inputs.sbom": True,
                "inputs.release-tag": "v1.2.3",
                "steps.publish.outputs.published": "false",
            }
            self.assertFalse(bool(evaluate(cond, ctx)), f"step {name!r} should skip")
            ctx["steps.publish.outputs.published"] = "true"
            self.assertTrue(bool(evaluate(cond, ctx)), f"step {name!r} should run")

        # Verify Helm snapshot skips on stale edge builds while release charts still publish.
        helm_if = field_value(self.helm, "if", indent=4)
        self.assertIsNotNone(helm_if)
        assert helm_if is not None
        for release_tag, updated, expected in (
            ("", "true", True),
            ("", "false", False),
            ("v1.2.3", "false", True),
            ("v1.2.3", "true", True),
        ):
            with self.subTest(release_tag=release_tag, branch_tag_updated=updated):
                ctx = {
                    "github.event_name": "workflow_run",
                    "inputs.helm-chart-path": "charts/demo",
                    "inputs.release-tag": release_tag,
                    "needs.merge.outputs.branch-tag-updated": updated,
                }
                self.assertEqual(bool(evaluate(helm_if, ctx)), expected)

    def test_single_platform_and_legacy_unlabeled_published_images(self) -> None:
        older = self.commit("app.py", "v1\n", "older")
        newer = self.commit("app.py", "v2\n", "newer")

        # Single-platform image config shape (top-level `config` key).
        self.seed_tag(
            "ghcr.io/owner/repo:main",
            {
                "architecture": "amd64",
                "config": {"Labels": {"org.opencontainers.image.revision": newer}},
            },
            revision=newer,
        )
        res, out = self.run_publish(
            revision=older,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{older[:12]}"],
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], newer)
        self.assertEqual(out.get("branch-tag-updated"), "false")

        # Legacy image with no revision label can be upgraded.
        self.seed_tag(
            "ghcr.io/owner/repo:main",
            {"linux/amd64": {"config": {"Labels": {}}}, "linux/arm64": {"config": {"Labels": {}}}},
        )
        res_legacy, out_legacy = self.run_publish(
            revision=newer,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{newer[:12]}"],
        )
        self.assertEqual(res_legacy.returncode, 0, res_legacy.stdout + res_legacy.stderr)
        self.assertEqual(out_legacy.get("branch-tag-updated"), "true")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], newer)

    def test_diverged_history_and_orphaned_published_revision(self) -> None:
        base = self.commit("app.py", "v1\n", "base")
        self.git("checkout", "-qb", "side")
        side_commit = self.commit("app.py", "side\n", "side branch")
        self.git("checkout", "-q", "main")
        main_commit = self.commit("app.py", "main\n", "main branch")
        self.assertNotEqual(base, main_commit)

        # Case 1: published is on side (no longer on main after force-push), target is on main.
        self.seed_tag(
            "ghcr.io/owner/repo:main",
            {
                "linux/amd64": {
                    "config": {"Labels": {"org.opencontainers.image.revision": side_commit}}
                }
            },
            revision=side_commit,
        )
        res_replace, out_replace = self.run_publish(
            revision=main_commit,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{main_commit[:12]}"],
        )
        self.assertEqual(res_replace.returncode, 0, res_replace.stdout + res_replace.stderr)
        self.assertEqual(out_replace.get("branch-tag-updated"), "true")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], main_commit)

        # Case 2: published is on main, target is on diverged side branch -> do not overwrite :main.
        res_skip, out_skip = self.run_publish(
            revision=side_commit,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{side_commit[:12]}"],
        )
        self.assertEqual(res_skip.returncode, 0, res_skip.stdout + res_skip.stderr)
        self.assertEqual(out_skip.get("branch-tag-updated"), "false")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], main_commit)

        # Case 3: published revision no longer exists in the repository (GC'd commit).
        orphan = "f" * 40
        self.seed_tag(
            "ghcr.io/owner/repo:main",
            {"linux/amd64": {"config": {"Labels": {"org.opencontainers.image.revision": orphan}}}},
            revision=orphan,
        )
        res_orphan, out_orphan = self.run_publish(
            revision=main_commit,
            tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{main_commit[:12]}"],
        )
        self.assertEqual(res_orphan.returncode, 0, res_orphan.stdout + res_orphan.stderr)
        self.assertEqual(out_orphan.get("branch-tag-updated"), "true")
        self.assertEqual(self.registry()["ghcr.io/owner/repo:main"]["revision"], main_commit)

    def test_fails_closed_on_registry_api_or_revision_errors(self) -> None:
        older = self.commit("app.py", "v1\n", "older")
        newer = self.commit("app.py", "v2\n", "newer")
        orphan = "e" * 40

        cases = (
            ("registry 500", newer, newer, {}, {"FAKE_INSPECT_MODE": "500"}),
            ("malformed inspect json", newer, newer, {}, {"FAKE_INSPECT_MODE": "bad-json"}),
            ("compare API 500", older, older, {"seed": newer}, {"FAKE_COMPARE_MODE": "500"}),
            (
                "commit lookup 500 on missing compare",
                newer,
                newer,
                {"seed": orphan},
                {"FAKE_COMMIT_MODE": "500", "FAKE_FAIL_SHA": orphan},
            ),
            ("mismatched platform revisions", older, newer, {}, {}),
        )
        for label, amd64, arm64, setup, extra_env in cases:
            with self.subTest(case=label):
                self.registry_file.unlink(missing_ok=True)
                if "seed" in setup:
                    seed_rev = setup["seed"]
                    self.seed_tag(
                        "ghcr.io/owner/repo:main",
                        {
                            "linux/amd64": {
                                "config": {
                                    "Labels": {"org.opencontainers.image.revision": seed_rev}
                                }
                            }
                        },
                        revision=seed_rev,
                    )
                self.reset_calls()
                res, out = self.run_publish(
                    revision=amd64,
                    arm64_revision=arm64,
                    tags=["ghcr.io/owner/repo:main", f"ghcr.io/owner/repo:main-{amd64[:12]}"],
                    extra_env=extra_env,
                )
                self.assertNotEqual(res.returncode, 0, f"{label} must fail closed")
                self.assertEqual(out, {})
                self.assertFalse(
                    any(
                        call[:4] == ["docker", "buildx", "imagetools", "create"]
                        for call in self.calls()
                    ),
                    f"{label} must not call imagetools create",
                )


if __name__ == "__main__":
    unittest.main()
