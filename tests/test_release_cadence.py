"""The hub's release cadence: which release PRs self-arm-automerge arms, and when.

Feature, fix and breaking-change releases are armed at once; a release of only chore-class
changes waits for the daily scheduled run; a manual dispatch or the release: ready label
always arms. Runs the real step shell from self-arm-automerge.yml against a fake gh that
records what it was asked to do.
"""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

from gh_expr import evaluate

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/self-arm-automerge.yml"
REUSABLE = ROOT / ".github/workflows/arm-automerge.yml"
CONFIG = json.loads((ROOT / "release-please-config.json").read_text())
STEP = "      - name: Arm the release PR when its release is due"

FAKE_GH = r"""#!/bin/bash
set -euo pipefail
echo "$*" >> "$CALLS"
jq_filter="."
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  if [ "${args[i]}" = --jq ]; then jq_filter="${args[i+1]}"; fi
done
case "$1 $2" in
  "pr view")
    [ -z "${FAKE_VIEW_FAIL:-}" ] || { echo "HTTP 502" >&2; exit 1; }
    jq -nr --arg body "$FAKE_BODY" '{body: $body}' | jq -r "$jq_filter" ;;
  "pr list")
    if [[ " $* " == *" --state merged "* ]]; then data="$FAKE_MERGED"; else data="$FAKE_OPEN"; fi
    printf '%s' "$data" | jq -c "$jq_filter" ;;
  "pr merge"|"workflow run") ;;
  *) echo "unexpected gh $*" >&2; exit 3 ;;
esac
"""


def section(kind):
    return next(
        s["section"] for s in CONFIG["packages"]["."]["changelog-sections"] if s["type"] == kind
    )


def notes(*sections):
    body = ":robot: I have created a release *beep* *boop*\n---\n\n\n"
    body += "## [1.36.0](https://github.com/example/compare/v1.35.0...v1.36.0) (2026-11-28)\n\n"
    for name in sections:
        body += f"\n### {name}\n\n* **x:** a change ([#1](https://example.test/1))\n"
    return (
        body
        + "\n---\nThis PR was generated with [Release Please](https://github.com/googleapis/release-please)."
    )


def script(name=STEP, workflow=WORKFLOW):
    lines = workflow.read_text().splitlines()
    start = lines.index(name)
    start = lines.index("        run: |", start) + 1
    block = []
    for line in lines[start:]:
        if line and not line.startswith("          "):
            break
        block.append(line[10:])
    return "\n".join(block) + "\n"


def yaml_if(text: str, marker: str) -> str:
    """Extract the `if:` expression immediately inside a job or step block."""
    after = text.split(marker, 1)[1]
    lines = after.splitlines()
    for idx, line in enumerate(lines):
        m = re.match(r"^( +)if:\s*(.*)$", line)
        if m:
            indent, rest = len(m.group(1)), m.group(2).strip()
            if rest not in (">-", ">", "|", "|-"):
                return rest
            parts = []
            for cont in lines[idx + 1 :]:
                if cont.strip() == "":
                    break
                if len(cont) - len(cont.lstrip()) <= indent:
                    break
                parts.append(cont.strip())
            return " ".join(parts)
    raise AssertionError(f"missing if: after {marker!r}")


OPEN_PR = json.dumps(
    [
        {"number": 42, "headRefName": "release-please--branches--main", "isCrossRepository": False},
        {"number": 43, "headRefName": "renovate/foo", "isCrossRepository": False},
        {"number": 44, "headRefName": "release-please--fork", "isCrossRepository": True},
    ]
)


class Cadence(unittest.TestCase):
    def run_step(self, event, body="", label="", open_prs=OPEN_PR, merged="[]", view_fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gh").write_text(FAKE_GH)
            (root / "gh").chmod(0o755)
            calls = root / "calls"
            calls.touch()
            env = dict(
                os.environ,
                PATH=f"{root}{os.pathsep}{os.environ['PATH']}",
                CALLS=str(calls),
                GH_TOKEN="x",
                REPO="example/hub",
                EVENT_NAME=event,
                PR="42" if event == "pull_request" else "",
                LABEL=label,
                FAKE_BODY=body,
                FAKE_OPEN=open_prs,
                FAKE_MERGED=merged,
            )
            if view_fail:
                env["FAKE_VIEW_FAIL"] = "1"
            # Actions runs a bare run: block as bash -e {0}.
            result = subprocess.run(
                ["bash", "-e", "-c", script()],
                check=False,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            return result, calls.read_text().splitlines()

    def armed(self, calls):
        return [c for c in calls if c.startswith("pr merge")]

    def assertArmed(self, result, calls):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.armed(calls), ["pr merge 42 --repo example/hub --auto --squash"])

    def assertWaiting(self, result, calls):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.armed(calls), [])

    def test_feature_fix_or_breaking_release_arms_at_once(self):
        for sections in (
            (section("feat"),),
            (section("fix"),),
            ("⚠ BREAKING CHANGES", section("chore")),
            (section("chore"), section("fix"), section("ci")),
        ):
            with self.subTest(sections=sections):
                self.assertArmed(*self.run_step("pull_request", notes(*sections)))

    def test_chore_class_release_waits_for_the_daily_run(self):
        for kind in ("chore", "ci", "build", "docs", "refactor", "perf"):
            with self.subTest(kind=kind):
                result, calls = self.run_step("pull_request", notes(section(kind)))
                self.assertWaiting(result, calls)
                self.assertIn("06:00 UTC", result.stdout)

    def test_notes_it_cannot_read_arm_at_once(self):
        # Fail toward the old behaviour: an unreadable or truncated body releases now.
        self.assertArmed(*self.run_step("pull_request", view_fail=True))
        self.assertArmed(*self.run_step("pull_request", ""))
        self.assertArmed(
            *self.run_step("pull_request", "The release notes are too large; see release-notes.md")
        )

    def test_release_ready_label_forces_a_release(self):
        self.assertArmed(
            *self.run_step("pull_request", notes(section("chore")), label="release: ready")
        )
        self.assertWaiting(*self.run_step("pull_request", notes(section("chore")), label="other"))

    def test_daily_and_manual_runs_arm_the_open_release_pr(self):
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                self.assertArmed(*self.run_step(event))

    def test_daily_run_with_nothing_pending_does_nothing(self):
        result, calls = self.run_step(
            "schedule",
            open_prs=json.dumps(
                [{"number": 43, "headRefName": "renovate/foo", "isCrossRepository": False}]
            ),
        )
        self.assertWaiting(result, calls)
        self.assertIn("No release is pending.", result.stdout)

    def test_two_open_release_prs_fail(self):
        two = json.dumps(
            [
                {
                    "number": n,
                    "headRefName": "release-please--branches--main",
                    "isCrossRepository": False,
                }
                for n in (42, 45)
            ]
        )
        result, calls = self.run_step("schedule", open_prs=two)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("::error::2 open release PRs", result.stdout)
        self.assertEqual(self.armed(calls), [])

    def test_untagged_merged_release_dispatches_release_please(self):
        for event in ("schedule", "pull_request"):
            with self.subTest(event=event):
                result, calls = self.run_step(
                    event, notes(section("fix")), merged=json.dumps([{"number": 41}])
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(
                    "workflow run release-please.yml --repo example/hub --ref main", calls
                )
        result, calls = self.run_step("schedule")
        self.assertFalse([c for c in calls if c.startswith("workflow run")])
        merged = [c for c in calls if "--state merged" in c]
        self.assertEqual(len(merged), 1)
        self.assertIn("--label autorelease: pending", merged[0])

    def test_headings_match_the_release_please_sections(self):
        # The decision reads the notes' headings, so they must be the configured section names.
        text = WORKFLOW.read_text()
        headings = re.search(r"grep -qE '\^### \((.+?)\)\[\[:space:\]\]\*\$'", text)
        if headings is None:
            self.fail("missing release notes heading check")
        pattern = headings.group(1).split("|")
        self.assertEqual(
            sorted(pattern), sorted([".*BREAKING CHANGES", section("feat"), section("fix")])
        )
        for kind in ("feat", "fix"):
            entry = next(
                s for s in CONFIG["packages"]["."]["changelog-sections"] if s["type"] == kind
            )
            self.assertFalse(entry.get("hidden", False))

    def test_triggers_and_guards(self):
        text = WORKFLOW.read_text()
        # The daily 06:00 UTC run is dispatched by m7kni/homelab-jobs (hub-schedules), not GitHub cron.
        self.assertNotRegex(text, r"(?m)^  schedule:$")
        self.assertRegex(
            text, r"(?m)^  # Started by homelab-jobs \(hub-schedules on camden\), daily 06:00 UTC"
        )
        self.assertRegex(text, r"(?m)^  workflow_dispatch: \{\}$")
        self.assertRegex(text, r"(?m)^    types: \[opened, synchronize, reopened, labeled\]$")
        self.assertIn("startsWith(github.event.pull_request.head.ref, 'release-please--')", text)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", text)
        self.assertRegex(text, r"(?m)^      actions: write ")

    def test_reusable_arm_automerge_uses_opt_in_app_token(self):
        workflow = (ROOT / ".github/workflows/arm-automerge.yml").read_text()
        mint, found, merge = workflow.partition("      - name: Enable auto-merge\n")
        self.assertTrue(found, "The reusable must still enable auto-merge")
        broker_action = re.compile(
            r"(?m)^ {8}uses: rknightion/\.github/\.github/actions/broker-token@[0-9a-f]{40}"
            r"(?: +#.*)?$"
        )
        broker = next(
            (step for step in re.split(r"(?m)^ {6}- ", mint)[1:] if broker_action.search(step)),
            "",
        )
        self.assertTrue(
            broker, "Release auto-merge has no opt-in installation token to start release-please"
        )
        fields = dict(re.findall(r"(?m)^ {8,10}([a-z-]+): (.+)$", broker))
        scope = re.fullmatch(r"\$\{\{\s*(\S+)\s*\}\}", fields["permission-set"])
        assert scope is not None
        self.assertEqual(scope[1], "inputs.broker-permission-set")
        self.assertEqual(fields["if"].split(), [scope[1], "!=", "''"])

        token = re.search(r"(?m)^ {10}GH_TOKEN: \$\{\{ *([^}\n]+)\}\}$", merge)
        assert token is not None
        when_unset, selection = token[1].split("&&")
        legacy_token, opted_in_token = selection.split("||")
        self.assertEqual(when_unset.split(), [scope[1], "==", "''"])
        self.assertEqual(legacy_token.strip(), "github.token")
        self.assertEqual(opted_in_token.strip(), f"steps.{fields['id']}.outputs.token")
        # A static extra grant would make an old caller fail validation, even if minting is skipped.
        self.assertNotRegex(workflow, r"(?m)^\s*permissions:")


TAG_STEP = "      - name: Wait for the auto-merge, then dispatch release-please"
TAG_GH = r"""#!/bin/bash
set -euo pipefail
echo "$*" >> "$CALLS"
jq_filter="."
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  if [ "${args[i]}" = --jq ]; then jq_filter="${args[i+1]}"; fi
done
case "$1 $2" in
  "pr list") printf '%s' "$FAKE_LIST" | jq -r "$jq_filter" ;;
  "pr view")
    n=$(grep -c '^pr view' "$CALLS")
    jq -c --argjson n "$n" '.[if $n > length then length - 1 else $n - 1 end]' <<< "$FAKE_VIEWS" ;;
  "workflow run") ;;
  *) echo "unexpected gh $*" >&2; exit 3 ;;
esac
"""


class TagAfterAutoMerge(unittest.TestCase):
    SHA = "a" * 40
    LIST = json.dumps(
        [{"number": 41, "headRefOid": "b" * 40}, {"number": 42, "headRefOid": "a" * 40}]
    )
    ARMED: ClassVar[dict] = {
        "state": "OPEN",
        "autoMergeRequest": {"mergeMethod": "SQUASH"},
        "labels": [{"name": "autorelease: pending"}],
    }
    WAITING: ClassVar[dict] = {
        "state": "OPEN",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: pending"}],
    }
    MERGED: ClassVar[dict] = {
        "state": "MERGED",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: pending"}],
    }
    TAGGED: ClassVar[dict] = {
        "state": "MERGED",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: tagged"}],
    }

    def run_step(self, views, listing=LIST):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gh").write_text(TAG_GH)
            (root / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> "$CALLS"\n')
            for tool in ("gh", "sleep"):
                (root / tool).chmod(0o755)
            calls = root / "calls"
            calls.touch()
            env = dict(
                os.environ,
                PATH=f"{root}{os.pathsep}{os.environ['PATH']}",
                CALLS=str(calls),
                GH_TOKEN="x",
                REPO="example/hub",
                BRANCH="release-please--branches--main",
                SHA=self.SHA,
                FAKE_LIST=listing,
                FAKE_VIEWS=json.dumps(views),
            )
            result = subprocess.run(
                ["bash", "-e", "-c", script(TAG_STEP)],
                check=False,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            return result, calls.read_text().splitlines()

    def dispatched(self, calls):
        return "workflow run release-please.yml --repo example/hub --ref main" in calls

    def test_armed_release_is_tagged_once_it_merges(self):
        result, calls = self.run_step([self.ARMED, self.ARMED, self.MERGED])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.dispatched(calls))
        self.assertEqual([c for c in calls if c.startswith("sleep")], ["sleep 30", "sleep 30"])
        self.assertTrue(all(c.startswith("pr view 42 ") for c in calls if c.startswith("pr view")))

    def test_unarmed_chore_release_returns_at_once(self):
        result, calls = self.run_step([self.WAITING])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.dispatched(calls))
        self.assertFalse([c for c in calls if c.startswith("sleep")])

    def test_tagged_closed_or_unknown_release_dispatches_nothing(self):
        for views, listing in (
            ([self.TAGGED], self.LIST),
            ([{"state": "CLOSED", "labels": []}], self.LIST),
            ([self.MERGED], json.dumps([{"number": 41, "headRefOid": "b" * 40}])),
        ):
            with self.subTest(views=views[0]["state"], listing=listing[:30]):
                result, calls = self.run_step(views, listing)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(self.dispatched(calls))

    def test_armed_release_that_never_merges_stops_with_a_warning(self):
        result, calls = self.run_step([self.ARMED])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.dispatched(calls))
        self.assertEqual(len([c for c in calls if c.startswith("sleep")]), 10)
        self.assertIn("::warning::#42 did not merge within five minutes", result.stdout)

    def test_tag_job_follows_ci_on_release_branches_only(self):
        text = WORKFLOW.read_text()
        self.assertRegex(
            text,
            r"(?m)^  workflow_run: .*\n    workflows: \[ci\]\n    types: \[completed\]\n"
            r'    branches: \["release-please--\*\*"\]\n',
        )
        tag = text.split("\n  tag:\n", 1)[1]
        for guard in (
            "github.event.workflow_run.conclusion == 'success'",
            "github.event.workflow_run.event == 'pull_request'",
            "github.event.workflow_run.head_repository.full_name == github.repository",
            "startsWith(github.event.workflow_run.head_branch, 'release-please--')",
        ):
            self.assertIn(guard, tag)
        self.assertNotIn("actions/checkout", text)
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertRegex(ci, r"(?m)^name: ci\n")


# hygiene-allow: copied-wording selects the workflow step whose script this test runs
REUSABLE_IMMEDIATE_STEP = "      - name: Dispatch release-please if merged immediately"
# hygiene-allow: copied-wording selects the workflow step whose script this test runs
REUSABLE_TAG_STEP = "      - name: Wait for the auto-merge, then dispatch release-please"

REUSABLE_GH = r"""#!/bin/bash
set -euo pipefail
echo "$*" >> "$CALLS"
case "$1 $2" in
  "pr list") printf '%s' "$FAKE_LIST" ;;
  "pr view")
    n=$(grep -c '^pr view' "$CALLS")
    jq -c --argjson n "$n" '.[if $n > length then length - 1 else $n - 1 end]' <<< "$FAKE_VIEWS" ;;
  "workflow run") ;;
  *) echo "unexpected gh $*" >&2; exit 3 ;;
esac
"""


class ReusableArmAutomergeContract(unittest.TestCase):
    def setUp(self) -> None:
        self.text = REUSABLE.read_text()
        self.arm_if = yaml_if(self.text, "\n  arm:")
        self.tag_if = yaml_if(self.text, "\n  tag:")
        self.dispatch_if = yaml_if(self.text, f"\n{REUSABLE_IMMEDIATE_STEP}")

    def base_ctx(self, **overrides):
        ctx = {
            "github.event_name": "pull_request",
            "github.repository": "example/app",
            "github.event.pull_request.head.ref": "release-please--branches--main",
            "github.event.pull_request.head.repo.full_name": "example/app",
            "github.event.label.name": "release: ready",
            "github.event.workflow_run.conclusion": "success",
            "github.event.workflow_run.event": "pull_request",
            "github.event.workflow_run.head_repository.full_name": "example/app",
            "github.event.workflow_run.head_branch": "release-please--branches--main",
            "inputs.release-pr-branch-prefix": "release-please--",
            "inputs.require-label": True,
            "inputs.label": "release: ready",
            "inputs.dispatch-release-please": False,
            "inputs.broker-permission-set": "",
        }
        ctx.update(overrides)
        return ctx

    def test_backwards_compatible_defaults_and_no_static_permissions(self):
        # Static permissions would cause startup_failure on unmigrated callers without actions: write.
        self.assertNotRegex(self.text, r"(?m)^\s*permissions:")
        self.assertNotIn("actions/checkout", self.text)
        self.assertRegex(
            self.text,
            r"(?s)dispatch-release-please:.*?type: boolean\s+default: false",
        )
        self.assertRegex(
            self.text,
            r'(?s)release-please-workflow:.*?type: string\s+default: "release-please\.yml"',
        )
        self.assertRegex(
            self.text,
            r'(?s)release-please-ref:.*?type: string\s+default: ""',
        )

    def test_unmigrated_caller_arms_only_and_skips_dispatch_and_tag(self):
        ctx = self.base_ctx()
        self.assertTrue(evaluate(self.arm_if, ctx))
        self.assertFalse(evaluate(self.dispatch_if, ctx))
        self.assertFalse(evaluate(self.tag_if, ctx))

    def test_migrated_caller_dispatches_on_pull_request_and_tags_on_workflow_run(self):
        pr_ctx = self.base_ctx(**{"inputs.dispatch-release-please": True})
        self.assertTrue(evaluate(self.arm_if, pr_ctx))
        self.assertTrue(evaluate(self.dispatch_if, pr_ctx))
        self.assertFalse(evaluate(self.tag_if, pr_ctx))

        broker_ctx = self.base_ctx(
            **{
                "inputs.dispatch-release-please": True,
                "inputs.broker-permission-set": "release-please-app",
            }
        )
        self.assertFalse(evaluate(self.dispatch_if, broker_ctx))

        wr_ctx = self.base_ctx(
            **{
                "github.event_name": "workflow_run",
                "inputs.dispatch-release-please": True,
            }
        )
        self.assertFalse(evaluate(self.arm_if, wr_ctx))
        self.assertTrue(evaluate(self.tag_if, wr_ctx))

    def test_tag_job_guards_reject_untrusted_or_unsuccessful_workflow_runs(self):
        passing = {
            "github.event_name": "workflow_run",
            "inputs.dispatch-release-please": True,
        }
        for label, bad in (
            ("opt-in disabled", {"inputs.dispatch-release-please": False}),
            ("failed CI", {"github.event.workflow_run.conclusion": "failure"}),
            ("push event", {"github.event.workflow_run.event": "push"}),
            ("fork repo", {"github.event.workflow_run.head_repository.full_name": "fork/app"}),
            ("non-release branch", {"github.event.workflow_run.head_branch": "feat/something"}),
        ):
            with self.subTest(case=label):
                self.assertFalse(evaluate(self.tag_if, self.base_ctx(**(passing | bad))))

    def test_arm_job_guards_reject_forks_wrong_branches_and_wrong_labels(self):
        for label, bad in (
            ("fork PR", {"github.event.pull_request.head.repo.full_name": "fork/app"}),
            ("non-release branch", {"github.event.pull_request.head.ref": "feat/something"}),
            ("wrong label", {"github.event.label.name": "other"}),
        ):
            with self.subTest(case=label):
                self.assertFalse(evaluate(self.arm_if, self.base_ctx(**bad)))
        self.assertTrue(
            evaluate(
                self.arm_if,
                self.base_ctx(
                    **{"inputs.require-label": False, "github.event.label.name": "other"}
                ),
            )
        )


class ReusableArmImmediateDispatch(unittest.TestCase):
    MERGED_PENDING: ClassVar[dict] = {
        "state": "MERGED",
        "mergeStateStatus": "UNKNOWN",
        "labels": [{"name": "autorelease: pending"}],
    }
    MERGED_TAGGED: ClassVar[dict] = {
        "state": "MERGED",
        "mergeStateStatus": "UNKNOWN",
        "labels": [{"name": "autorelease: tagged"}],
    }

    def run_step(self, views, workflow="release-please.yml", ref="main"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gh").write_text(REUSABLE_GH)
            (root / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> "$CALLS"\n')
            for tool in ("gh", "sleep"):
                (root / tool).chmod(0o755)
            calls = root / "calls"
            calls.touch()
            env = dict(
                os.environ,
                PATH=f"{root}{os.pathsep}{os.environ['PATH']}",
                CALLS=str(calls),
                GH_TOKEN="x",
                REPO="example/app",
                PR="42",
                WORKFLOW=workflow,
                REF=ref,
                FAKE_LIST="[]",
                FAKE_VIEWS=json.dumps(views),
            )
            result = subprocess.run(
                ["bash", "-e", "-c", script(REUSABLE_IMMEDIATE_STEP, REUSABLE)],
                check=False,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            return result, calls.read_text().splitlines()

    def test_immediate_merge_dispatches_release_please_without_sleeping(self):
        result, calls = self.run_step([self.MERGED_PENDING])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("workflow run release-please.yml --repo example/app --ref main", calls)
        self.assertEqual([c for c in calls if c.startswith("sleep")], [])

    def test_already_tagged_merge_dispatches_nothing(self):
        result, calls = self.run_step([self.MERGED_TAGGED])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([c for c in calls if c.startswith("workflow run")])

    def test_open_pr_waiting_on_ci_exits_at_once_for_workflow_run(self):
        for status in ("BLOCKED", "UNSTABLE", "BEHIND", "DIRTY"):
            with self.subTest(mergeStateStatus=status):
                view = {
                    "state": "OPEN",
                    "mergeStateStatus": status,
                    "labels": [{"name": "autorelease: pending"}],
                }
                result, calls = self.run_step([view])
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual([c for c in calls if c.startswith("sleep")], [])
                self.assertFalse([c for c in calls if c.startswith("workflow run")])

    def test_clean_pr_finishing_async_merge_is_caught_and_dispatched(self):
        clean = {
            "state": "OPEN",
            "mergeStateStatus": "CLEAN",
            "labels": [{"name": "autorelease: pending"}],
        }
        result, calls = self.run_step(
            [clean, self.MERGED_PENDING], workflow="release.yaml", ref="trunk"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([c for c in calls if c.startswith("sleep")], ["sleep 5"])
        self.assertIn("workflow run release.yaml --repo example/app --ref trunk", calls)

    def test_clean_pr_still_open_after_brief_poll_exits_cleanly(self):
        clean = {
            "state": "OPEN",
            "mergeStateStatus": "CLEAN",
            "labels": [{"name": "autorelease: pending"}],
        }
        result, calls = self.run_step([clean])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([c for c in calls if c.startswith("sleep")], ["sleep 5"] * 5)
        self.assertFalse([c for c in calls if c.startswith("workflow run")])

    def test_invalid_workflow_or_ref_fails_before_calling_gh(self):
        for workflow, ref in (
            ("", "main"),
            ("--help.yml", "main"),
            ("../release-please.yml", "main"),
            ("release-please.sh", "main"),
            ("release please.yml", "main"),
            ("release-please.yml", ""),
            ("release-please.yml", "--ref"),
            ("release-please.yml", "main branch"),
        ):
            with self.subTest(workflow=workflow, ref=ref):
                result, calls = self.run_step([self.MERGED_PENDING], workflow=workflow, ref=ref)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])


class ReusableTagAfterAutoMerge(unittest.TestCase):
    SHA = "a" * 40
    LIST = json.dumps(
        [
            {"number": 41, "headRefOid": "b" * 40, "isCrossRepository": False},
            {"number": 42, "headRefOid": "a" * 40, "isCrossRepository": False},
            {"number": 43, "headRefOid": "a" * 40, "isCrossRepository": True},
        ]
    )
    ARMED: ClassVar[dict] = {
        "state": "OPEN",
        "autoMergeRequest": {"mergeMethod": "SQUASH"},
        "labels": [{"name": "autorelease: pending"}],
    }
    WAITING: ClassVar[dict] = {
        "state": "OPEN",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: pending"}],
    }
    MERGED: ClassVar[dict] = {
        "state": "MERGED",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: pending"}],
    }
    TAGGED: ClassVar[dict] = {
        "state": "MERGED",
        "autoMergeRequest": None,
        "labels": [{"name": "autorelease: tagged"}],
    }

    def run_step(
        self,
        views,
        listing=LIST,
        workflow="release-please.yml",
        ref="main",
        branch="release-please--branches--main",
    ):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gh").write_text(REUSABLE_GH)
            (root / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> "$CALLS"\n')
            for tool in ("gh", "sleep"):
                (root / tool).chmod(0o755)
            calls = root / "calls"
            calls.touch()
            env = dict(
                os.environ,
                PATH=f"{root}{os.pathsep}{os.environ['PATH']}",
                CALLS=str(calls),
                GH_TOKEN="x",
                REPO="example/app",
                BRANCH=branch,
                SHA=self.SHA,
                WORKFLOW=workflow,
                REF=ref,
                FAKE_LIST=listing,
                FAKE_VIEWS=json.dumps(views),
            )
            result = subprocess.run(
                ["bash", "-e", "-c", script(REUSABLE_TAG_STEP, REUSABLE)],
                check=False,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            return result, calls.read_text().splitlines()

    def test_armed_release_dispatches_once_it_merges(self):
        result, calls = self.run_step([self.ARMED, self.ARMED, self.MERGED])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("workflow run release-please.yml --repo example/app --ref main", calls)
        self.assertEqual([c for c in calls if c.startswith("sleep")], ["sleep 30", "sleep 30"])
        self.assertTrue(all(c.startswith("pr view 42 ") for c in calls if c.startswith("pr view")))

    def test_armed_release_merging_on_final_check_still_dispatches(self):
        result, calls = self.run_step([self.ARMED] * 10 + [self.MERGED])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("workflow run release-please.yml --repo example/app --ref main", calls)
        self.assertEqual(len([c for c in calls if c.startswith("sleep")]), 10)

    def test_unarmed_pr_returns_at_once(self):
        result, calls = self.run_step([self.WAITING])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([c for c in calls if c.startswith("workflow run")])
        self.assertEqual([c for c in calls if c.startswith("sleep")], [])

    def test_tagged_closed_fork_or_mismatched_sha_dispatches_nothing(self):
        fork_only = json.dumps([{"number": 43, "headRefOid": self.SHA, "isCrossRepository": True}])
        wrong_sha = json.dumps([{"number": 41, "headRefOid": "b" * 40, "isCrossRepository": False}])
        for label, views, listing in (
            ("already tagged", [self.TAGGED], self.LIST),
            ("closed PR", [{"state": "CLOSED", "labels": []}], self.LIST),
            ("fork PR only", [self.MERGED], fork_only),
            ("SHA mismatch", [self.MERGED], wrong_sha),
        ):
            with self.subTest(case=label):
                result, calls = self.run_step(views, listing)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse([c for c in calls if c.startswith("workflow run")])

    def test_armed_release_that_never_merges_warns_after_five_minutes(self):
        result, calls = self.run_step([self.ARMED])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([c for c in calls if c.startswith("workflow run")])
        self.assertEqual(len([c for c in calls if c.startswith("sleep")]), 10)
        self.assertIn("::warning::#42 did not merge within five minutes", result.stdout)

    def test_custom_workflow_and_ref_and_invalid_inputs(self):
        result, calls = self.run_step([self.MERGED], workflow="release.yaml", ref="trunk")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("workflow run release.yaml --repo example/app --ref trunk", calls)

        for workflow, ref, branch in (
            ("../release-please.yml", "main", "release-please--branches--main"),
            ("release-please.yml", "--bad", "release-please--branches--main"),
            ("release-please.yml", "main", "--bad"),
        ):
            with self.subTest(workflow=workflow, ref=ref, branch=branch):
                result, calls = self.run_step(
                    [self.MERGED], workflow=workflow, ref=ref, branch=branch
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
