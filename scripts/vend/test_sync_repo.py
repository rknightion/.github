"""Tests for sync-repo.sh's pull request lookup and auto-merge, with a fake gh on PATH.

    python3 -m unittest discover -s scripts/vend -p 'test_*.py'

The script is sourced, which defines its functions without running main.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "sync-repo.sh"

# The fake gh logs its argv, applies --jq through real jq as gh does, and prints the fixture.
FAKE_GH = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "${FAKE_GH_LOG}"
if [ "$1" = "${FAKE_GH_FAIL_COMMAND:-}" ]; then
  echo 'request failed' >&2
  exit 1
fi
expr=''
while [ "$#" -gt 0 ]; do
  if [ "$1" = '--jq' ]; then expr="$2"; shift; fi
  shift
done
if [ -n "${expr}" ]; then jq -r "${expr}" "${FAKE_GH_JSON}"; else cat "${FAKE_GH_JSON}"; fi
"""


def pr(number: int, cross: bool, owner: str) -> dict:
    return {"number": number, "isCrossRepository": cross, "headRepositoryOwner": {"login": owner}}


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "needs bash and jq")
class EnrolledOwners(unittest.TestCase):
    def test_the_workflow_has_a_permission_set_for_every_enrolled_owner(self) -> None:
        # The plan job stops the whole sync, not one repository, on an owner it does not name.
        root = SCRIPT.parents[2]
        workflow = (root / ".github/workflows/vend-sync.yml").read_text(encoding="utf-8")
        cases = re.findall(
            r"^ +([A-Za-z0-9-]+(?: \| [A-Za-z0-9-]+)*)\) ;;$", workflow, re.MULTILINE
        )
        self.assertEqual(len(cases), 1)
        manifest = json.loads((root / "vended/manifest.json").read_text(encoding="utf-8"))
        owners = {entry["repo"].split("/")[0] for entry in manifest["repos"]}
        self.assertIn("trustheader", owners)
        self.assertLessEqual(owners, set(cases[0].split(" | ")))


class SyncRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        (base / "bin").mkdir()
        gh = base / "bin" / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.json = base / "prs.json"
        self.log = base / "gh.log"
        self.env = {
            **os.environ,
            "PATH": f"{base / 'bin'}:{os.environ['PATH']}",
            "FAKE_GH_JSON": str(self.json),
            "FAKE_GH_LOG": str(self.log),
        }

    def run_function(self, *words: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-c", 'source "$1"; shift; "$@"', "bash", str(SCRIPT), *words],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def call(self, *words: str) -> str:
        done = self.run_function(*words)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def find(self, prs: list[dict]) -> str:
        self.json.write_text(json.dumps(prs))
        return self.call("find_same_repo_pr", "Owner/demo", "vend/rknightion-github")

    def test_apply_resolves_the_hub_project_not_the_consumer_project(self) -> None:
        root = Path(self.tmp.name)
        target = root / "consumer"
        target.mkdir()
        (target / "pyproject.toml").write_text("not TOML\n")
        source = SCRIPT.parents[2]
        self.env.update(SOURCE_DIR=str(source), VEND_REF="main", VEND_SHA="a" * 40)
        done = subprocess.run(
            ["bash", "-c", 'source "$1"; apply_kit rknightion/cf2otel', "bash", str(SCRIPT)],
            cwd=target,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(".github/privacy/sweep", json.loads(done.stdout)["changed"])
        self.assertEqual((target / "pyproject.toml").read_text(), "not TOML\n")

    def test_fork_pr_with_the_same_branch_name_is_skipped(self) -> None:
        self.assertEqual(self.find([pr(7, True, "outsider"), pr(9, False, "owner")]), "9")

    def test_only_a_fork_pr_means_none(self) -> None:
        self.assertEqual(self.find([pr(7, True, "outsider")]), "")

    def test_same_repo_flag_with_another_owner_is_skipped(self) -> None:
        self.assertEqual(self.find([pr(5, False, "outsider")]), "")

    def test_no_pr(self) -> None:
        self.assertEqual(self.find([]), "")

    def test_auto_merge_is_bound_to_the_pushed_commit(self) -> None:
        self.json.write_text('{"allow_auto_merge": true}')
        sha = "c" * 40
        self.assertIn("has auto-merge on", self.call("enable_auto_merge", "owner/demo", "9", sha))
        commands = self.log.read_text().splitlines()
        self.assertEqual(commands[0], "api repos/owner/demo --jq .allow_auto_merge")
        argv = commands[1].split()
        self.assertEqual(argv[:3], ["pr", "merge", "9"])
        self.assertIn("--auto", argv)
        self.assertEqual(argv[argv.index("--match-head-commit") + 1], sha)

    def test_disabled_auto_merge_leaves_pr_for_manual_merge(self) -> None:
        self.json.write_text('{"allow_auto_merge": false}')
        output = self.call("enable_auto_merge", "owner/demo", "9", "c" * 40)
        self.assertIn("::warning::", output)
        self.assertIn("pull request #9 awaits manual merge", output)
        self.assertNotIn("has auto-merge on", output)
        self.assertEqual(
            self.log.read_text().splitlines(), ["api repos/owner/demo --jq .allow_auto_merge"]
        )

    def test_repository_api_failure_still_fails(self) -> None:
        self.env["FAKE_GH_FAIL_COMMAND"] = "api"
        done = self.run_function("enable_auto_merge", "owner/demo", "9", "c" * 40)
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("pr merge", self.log.read_text())
        self.assertNotIn("awaits manual merge", done.stdout)

    def test_merge_failure_still_fails(self) -> None:
        self.json.write_text('{"allow_auto_merge": true}')
        self.env["FAKE_GH_FAIL_COMMAND"] = "pr"
        done = self.run_function("enable_auto_merge", "owner/demo", "9", "c" * 40)
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("has auto-merge on", done.stdout)
        self.assertNotIn("awaits manual merge", done.stdout)

    def test_staging_force_adds_vended_paths_the_repository_ignores(self) -> None:
        repo = Path(self.tmp.name) / "target"
        repo.mkdir()
        git = [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=export",
            "-c",
            "user.email=export@example.com",
        ]
        subprocess.run([*git, "init", "-q"], check=True, timeout=60)
        (repo / ".gitignore").write_text(".vended.json\n.github/privacy/\n.claude/\n.agents/\n")
        vended = [
            ".vended.json",
            ".github/privacy/sweep",
            ".github/privacy/identifier-patterns.txt",
            ".agents/skills/demo/SKILL.md",
        ]
        for rel in vended:
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("x\n")
        (repo / ".claude" / "skills").mkdir(parents=True)
        (repo / ".claude" / "skills" / "demo").symlink_to("../../.agents/skills/demo")
        done = subprocess.run(
            ["bash", "-c", 'source "$1"; cd "$2"; stage_changes', "bash", str(SCRIPT), str(repo)],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        staged = subprocess.run(
            [*git, "diff", "--cached", "--name-only"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.split()
        self.assertEqual(sorted(staged), sorted([".gitignore", ".claude/skills/demo", *vended]))

    def test_staging_force_adds_only_the_planned_ignored_ruff_base(self) -> None:
        repo = Path(self.tmp.name) / "target"
        repo.mkdir()
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True, timeout=60)
        (repo / ".git/info/exclude").write_text("/.github/python/\n")
        rel = ".github/python/ruff.toml"
        (repo / rel).parent.mkdir(parents=True)
        (repo / rel).write_text("line-length = 100\n")
        (repo / f"{rel}.extra").write_text("Repository-owned file.\n")
        status = subprocess.run(
            [*git, "status", "--porcelain"], capture_output=True, text=True, check=True, timeout=60
        ).stdout
        self.assertEqual(status, "")
        summary = Path(self.tmp.name) / "summary.json"

        for changed, expected in (([], []), ([rel], [rel])):
            with self.subTest(changed=changed):
                summary.write_text(json.dumps({"changed": changed, "removed": []}))
                done = subprocess.run(
                    [
                        "bash",
                        "-c",
                        'source "$1"; cd "$2"; stage_changes "$3"',
                        "bash",
                        str(SCRIPT),
                        str(repo),
                        str(summary),
                    ],
                    env=self.env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=60,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                staged = subprocess.run(
                    [*git, "diff", "--cached", "--name-only"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=60,
                ).stdout.splitlines()
                self.assertEqual(staged, expected)

    def test_staging_adds_a_planned_design_summary_a_repository_ignores(self) -> None:
        """An allow-list .gitignore hid the file, so only the record naming it was committed."""
        repo = Path(self.tmp.name) / "target"
        repo.mkdir()
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True, timeout=60)
        (repo / ".gitignore").write_text("*\n!.gitignore\n!.vended.json\n")
        for name in ("DESIGN.md", ".vended.json", "local.txt"):
            (repo / name).write_text("text\n")
        summary = Path(self.tmp.name) / "summary.json"
        summary.write_text(json.dumps({"changed": ["DESIGN.md", ".vended.json"], "removed": []}))
        subprocess.run(
            [
                "bash",
                "-c",
                'source "$1"; cd "$2"; stage_changes "$3"',
                "bash",
                str(SCRIPT),
                str(repo),
                str(summary),
            ],
            env=self.env,
            check=True,
            timeout=60,
        )
        staged = subprocess.run(
            [*git, "diff", "--cached", "--name-only"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.split()
        self.assertEqual(sorted(staged), [".gitignore", ".vended.json", "DESIGN.md"])

    def test_staging_adds_all_planned_ignored_paths_under_allow_list_gitignore(self) -> None:
        """Every path in summary.changed is staged even when git status is empty and ignored."""
        repo = Path(self.tmp.name) / "target"
        repo.mkdir()
        git = [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=export",
            "-c",
            "user.email=export@example.com",
        ]
        subprocess.run([*git, "init", "-q"], check=True, timeout=60)
        (repo / ".gitignore").write_text("*\n!.gitignore\n")
        subprocess.run([*git, "add", ".gitignore"], check=True, timeout=60)
        subprocess.run([*git, "commit", "-q", "-m", "init"], check=True, timeout=60)

        planned = [
            ".agents/skills/demo/SKILL.md",
            ".github/docs-style.md",
            ".github/telemetry-names.md",
            ".grafana/Dockerfile",
            ".vended.json",
        ]
        for rel in planned:
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("managed\n")
        (repo / ".claude" / "skills").mkdir(parents=True)
        (repo / ".claude" / "skills" / "demo").symlink_to("../../.agents/skills/demo")
        planned.append(".claude/skills/demo")

        # Unrelated ignored files must not be swept in.
        (repo / "local.txt").write_text("unrelated\n")
        (repo / ".claude" / "local.md").write_text("unrelated\n")

        status = subprocess.run(
            [*git, "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
        self.assertEqual(status, "")

        summary = Path(self.tmp.name) / "summary.json"
        summary.write_text(json.dumps({"changed": sorted(planned), "removed": []}))
        done = subprocess.run(
            [
                "bash",
                "-c",
                'source "$1"; cd "$2"; stage_changes "$3"',
                "bash",
                str(SCRIPT),
                str(repo),
                str(summary),
            ],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        staged = subprocess.run(
            [*git, "diff", "--cached", "--name-only"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.split()
        self.assertEqual(sorted(staged), sorted(planned))

    def test_staging_stages_tracked_edits_and_removals_alongside_planned_ignored_paths(
        self,
    ) -> None:
        """Tracked edits/removals and planned ignored files stage without sweeping unrelated files."""
        repo = Path(self.tmp.name) / "target"
        repo.mkdir()
        git = [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=export",
            "-c",
            "user.email=export@example.com",
        ]
        subprocess.run([*git, "init", "-q"], check=True, timeout=60)
        (repo / ".gitignore").write_text(".github/docs-style.md\n.grafana/\n.claude/\n")
        (repo / "README.md").write_text("before\n")
        (repo / "obsolete.txt").write_text("old\n")
        subprocess.run(
            [*git, "add", ".gitignore", "README.md", "obsolete.txt"], check=True, timeout=60
        )
        subprocess.run([*git, "commit", "-q", "-m", "init"], check=True, timeout=60)

        (repo / "README.md").write_text("after\n")
        (repo / "obsolete.txt").unlink()
        for rel in (".github/docs-style.md", ".grafana/Dockerfile"):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("managed\n")
        (repo / ".claude").mkdir()
        (repo / ".claude" / "local.md").write_text("unrelated\n")
        (repo / ".grafana" / "local.tmp").write_text("unrelated\n")

        summary = Path(self.tmp.name) / "summary.json"
        summary.write_text(
            json.dumps(
                {
                    "changed": [".github/docs-style.md", ".grafana/Dockerfile", "README.md"],
                    "removed": ["obsolete.txt"],
                }
            )
        )
        done = subprocess.run(
            [
                "bash",
                "-c",
                'source "$1"; cd "$2"; stage_changes "$3"',
                "bash",
                str(SCRIPT),
                str(repo),
                str(summary),
            ],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        staged = subprocess.run(
            [*git, "diff", "--cached", "--name-status"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.splitlines()
        self.assertEqual(
            sorted(staged),
            [
                "A\t.github/docs-style.md",
                "A\t.grafana/Dockerfile",
                "D\tobsolete.txt",
                "M\tREADME.md",
            ],
        )

    def run_main(self, repository: dict) -> tuple[subprocess.CompletedProcess, list[str]]:
        """Run the script's main for owner/demo; a fake git logs its argv and fails, so nothing is cloned."""
        self.json.write_text(json.dumps(repository))
        git_log = Path(self.tmp.name) / "git.log"
        fake_git = Path(self.tmp.name) / "bin" / "git"
        fake_git.write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "{git_log}"\nexit 1\n')
        fake_git.chmod(fake_git.stat().st_mode | stat.S_IXUSR)
        self.env.update(
            GH_TOKEN="t",
            VEND_REF="main",
            VEND_SHA="a" * 40,
            BOT_NAME="bot",
            BOT_EMAIL="bot@example.com",
            SOURCE_DIR=str(SCRIPT.parents[2]),
        )
        done = subprocess.run(
            ["bash", str(SCRIPT), "owner/demo"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return done, git_log.read_text().splitlines() if git_log.exists() else []

    def test_an_archived_repository_is_skipped_with_a_warning(self) -> None:
        done, git = self.run_main({"archived": True, "default_branch": "main"})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("::warning::owner/demo is archived", done.stdout)
        self.assertEqual(git, [])

    def test_a_live_repository_is_cloned_at_its_default_branch(self) -> None:
        done, git = self.run_main({"archived": False, "default_branch": "trunk"})
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("archived", done.stdout)
        self.assertEqual(len(git), 1, git)
        self.assertIn("clone --quiet --no-tags --depth 1 --branch trunk", git[0])


if __name__ == "__main__":
    unittest.main()
