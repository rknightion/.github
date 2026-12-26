"""Tests for vend.py. Run: python3 -m unittest discover -s scripts/vend -p 'test_*.py'"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vend

SHA = "a" * 40
SHA2 = "b" * 40

TEMPLATE = (
    "# Contributing\n\nIntro.\n\n## This repository\n\n"
    "<!-- vended:repo-facts:begin -->\nPLACEHOLDER\n<!-- vended:repo-facts:end -->\n\n"
    "## Tail\n\nTail text.\n"
)
DOCS_STYLE = "# Documentation style guide\n\nRules.\n"
BLOCK = "## Contributor rules (vended)\n\nRule one.\n"
PR_BLOCK = (
    "## Issue\n\n<!-- Closes #<number> -->\n\n## Acceptance evidence\n\n<!-- Evidence: <command and result> -->\n\n"
    "| Issue | AC | AC text | Evidence class | Proof |\n| --- | --- | --- | --- | --- |\n| #N | AC1 | text | code | proof |\n"
)
PR_BEGIN = "<!-- BEGIN vended: rknightion/.github -->"
PR_END = "<!-- END vended: rknightion/.github -->"
PR_FULL = f"## What changed\n\nWords.\n\n{PR_BEGIN}\n{PR_BLOCK}{PR_END}\n"


def skill_md(name: str, opt_in: bool = False) -> str:
    meta = "metadata:\n  vended: opt-in\n" if opt_in else ""
    return (
        f"---\nname: {name}\ndescription: >-\n  Use it when testing.\nlicense: MIT\n{meta}---\n\n"
        f"# {name}\n\nSource: https://example.com/{name}\n\nChanges from the source: none.\n"
    )


class VendCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.src = base / "src"
        self.tgt = base / "tgt"
        self.tgt.mkdir()
        v = self.src / "vended"
        for name, opt in (("alpha-skill", False), ("beta-skill", False), ("opt-skill", True)):
            d = v / "skills" / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(skill_md(name, opt))
            (d / "LICENSE").write_text("MIT License\n")
        refs = v / "skills" / "alpha-skill" / "references"
        refs.mkdir()
        (refs / "tool.sh").write_text("#!/bin/sh\necho hi\n")
        os.chmod(refs / "tool.sh", 0o755)
        (v / "CONTRIBUTING.md").write_text(TEMPLATE)
        (v / "AGENTS-block.md").write_text(BLOCK)
        (v / "pull-request-block.md").write_text(PR_BLOCK)
        (self.src / "docs" / "ac-evidence").mkdir(parents=True)
        (self.src / "docs" / "ac-evidence" / "pull_request_template.md").write_text(PR_FULL)
        (v / "docs-style.md").write_text(DOCS_STYLE)
        (v / "privacy").mkdir()
        (v / "privacy" / "sweep").write_text("#!/usr/bin/env python3\nprint('sweep')\n")
        os.chmod(v / "privacy" / "sweep", 0o755)
        self.set_manifest([{"repo": "owner/demo"}])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def set_manifest(self, repos: list[dict]) -> None:
        (self.src / "vended" / "manifest.json").write_text(
            json.dumps({"schema": 1, "repos": repos})
        )

    def run_vend(self, *extra: str, repo: str = "owner/demo", sha: str = SHA, ref: str = "v1.0.0"):
        argv = [
            "--source",
            str(self.src),
            "apply",
            "--target",
            str(self.tgt),
            "--repo",
            repo,
            "--sha",
            sha,
            "--ref",
            ref,
            *extra,
        ]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = vend.main(argv)
        summary = json.loads(out.getvalue()) if out.getvalue().strip() else None
        return rc, summary, err.getvalue()

    def snapshot(self) -> dict[str, tuple]:
        snap = {}
        for dirpath, dirnames, filenames in os.walk(self.tgt):
            for name in dirnames + filenames:
                p = Path(dirpath) / name
                rel = p.relative_to(self.tgt).as_posix()
                if p.is_symlink():
                    snap[rel] = ("link", os.readlink(p))
                elif p.is_file():
                    snap[rel] = ("file", p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        return snap


class TestApply(VendCase):
    def test_fresh_apply_lands_everything(self) -> None:
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        t = self.tgt
        self.assertEqual(
            (t / ".agents/skills/alpha-skill/SKILL.md").read_bytes(),
            (self.src / "vended/skills/alpha-skill/SKILL.md").read_bytes(),
        )
        self.assertTrue(os.access(t / ".agents/skills/alpha-skill/references/tool.sh", os.X_OK))
        self.assertEqual(
            os.readlink(t / ".claude/skills/alpha-skill"), "../../.agents/skills/alpha-skill"
        )
        self.assertTrue((t / ".claude/skills/alpha-skill/SKILL.md").is_file())
        self.assertFalse(
            (t / ".agents/skills/opt-skill").exists(), "opt-in skill must not be default"
        )
        self.assertFalse((t / ".claude/skills/opt-skill").exists())
        self.assertEqual((t / "CONTRIBUTING.md").read_text(), TEMPLATE)
        self.assertEqual(
            (t / "AGENTS.md").read_text(),
            "# demo\n\n<!-- BEGIN vended: rknightion/.github -->\n"
            + BLOCK
            + "<!-- END vended: rknightion/.github -->\n",
        )
        self.assertTrue(os.access(t / ".github/privacy/sweep", os.X_OK))
        rec_raw = (t / ".vended.json").read_text()
        rec = json.loads(rec_raw)
        self.assertEqual(rec["schema"], 1)
        self.assertEqual(rec["source"], "rknightion/.github")
        self.assertEqual((rec["ref"], rec["sha"]), ("v1.0.0", SHA))
        self.assertIn(".agents/skills/alpha-skill/references/tool.sh", rec["files"])
        self.assertTrue(rec_raw.endswith("\n"))
        self.assertEqual(rec_raw, json.dumps(rec, indent=2, sort_keys=True) + "\n")
        self.assertIn(".vended.json", summary["changed"])

    def test_second_apply_changes_nothing(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)
        before = self.snapshot()
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual(summary["changed"], [])
        self.assertEqual(summary["removed"], [])
        self.assertEqual(self.snapshot(), before)

    def test_new_release_without_content_change_keeps_record(self) -> None:
        self.run_vend()
        before = self.snapshot()
        rc, summary, _ = self.run_vend(sha=SHA2, ref="v1.0.1")
        self.assertEqual((rc, summary["changed"]), (0, []))
        self.assertEqual(self.snapshot(), before)

    def test_content_change_updates_record_ref(self) -> None:
        self.run_vend()
        (self.src / "vended/skills/beta-skill/SKILL.md").write_text(
            skill_md("beta-skill") + "More.\n"
        )
        rc, summary, _ = self.run_vend(sha=SHA2, ref="v1.1.0")
        self.assertEqual(rc, 0)
        self.assertEqual(summary["changed"], [".agents/skills/beta-skill/SKILL.md", ".vended.json"])
        self.assertEqual(json.loads((self.tgt / ".vended.json").read_text())["ref"], "v1.1.0")

    def test_dry_run_writes_nothing(self) -> None:
        rc, summary, _ = self.run_vend("--dry-run")
        self.assertEqual(rc, 0)
        self.assertTrue(summary["dry_run"])
        self.assertIn("CONTRIBUTING.md", summary["changed"])
        self.assertEqual(self.snapshot(), {})

    def test_explicit_skill_list_includes_opt_in(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "skills": ["opt-skill"]}])
        self.assertEqual(self.run_vend()[0], 0)
        self.assertTrue((self.tgt / ".agents/skills/opt-skill/SKILL.md").is_file())
        self.assertFalse((self.tgt / ".agents/skills/alpha-skill").exists())

    def test_unknown_skill_is_usage_error(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "skills": ["nope"]}])
        self.assertEqual(self.run_vend()[0], 2)

    def test_unenrolled_repo_is_usage_error(self) -> None:
        self.assertEqual(self.run_vend(repo="owner/other")[0], 2)

    def test_bad_repo_is_usage_error(self) -> None:
        self.assertEqual(self.run_vend(repo="../evil")[0], 2)

    def test_flags_off(self) -> None:
        self.set_manifest(
            [
                {
                    "repo": "owner/demo",
                    "contributing": False,
                    "agents_block": False,
                    "privacy_sweep": False,
                }
            ]
        )
        self.assertEqual(self.run_vend()[0], 0)
        for p in ("CONTRIBUTING.md", "AGENTS.md", ".github/privacy/sweep"):
            self.assertFalse((self.tgt / p).exists(), p)

    def test_deleting_a_managed_file_or_the_block_is_not_an_opt_out(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)
        (self.tgt / ".github/privacy/sweep").unlink()
        (self.tgt / "CONTRIBUTING.md").unlink()
        (self.tgt / "AGENTS.md").write_text("# demo\n\nOwn text.\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertIn(".github/privacy/sweep", summary["changed"])
        self.assertEqual((self.tgt / "CONTRIBUTING.md").read_text(), TEMPLATE)
        self.assertIn(
            "<!-- BEGIN vended: rknightion/.github -->", (self.tgt / "AGENTS.md").read_text()
        )

    def test_missing_privacy_source_is_skipped_with_note(self) -> None:
        (self.src / "vended/privacy/sweep").unlink()
        rc, _, err = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertIn("does not exist in the source yet", err)
        self.assertFalse((self.tgt / ".github/privacy/sweep").exists())

    def test_never_writes_repo_privacy_files(self) -> None:
        (self.src / "vended/privacy/patterns.txt").write_text("x\n")
        priv = self.tgt / ".github/privacy"
        priv.mkdir(parents=True)
        (priv / "allow.txt").write_text("mine\n")
        self.run_vend()
        self.assertFalse((priv / "patterns.txt").exists())
        self.assertEqual((priv / "allow.txt").read_text(), "mine\n")

    def test_list(self) -> None:
        self.set_manifest([{"repo": "owner/demo"}, {"repo": "m7kni/x"}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = vend.main(["--source", str(self.src), "list"])
        self.assertEqual((rc, out.getvalue()), (0, "owner/demo\nm7kni/x\n"))


class TestLocalEdits(VendCase):
    def test_local_edit_refused_then_forced(self) -> None:
        self.run_vend()
        f = self.tgt / ".agents/skills/beta-skill/SKILL.md"
        f.write_text("local fix\n")
        (self.src / "vended/skills/beta-skill/SKILL.md").write_text(
            skill_md("beta-skill") + "New.\n"
        )
        before = self.snapshot()
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], ".agents/skills/beta-skill/SKILL.md")
        self.assertIn("edited since the last sync", err)
        self.assertEqual(self.snapshot(), before, "a refused run must write nothing")
        rc, _, _ = self.run_vend("--force")
        self.assertEqual(rc, 0)
        self.assertTrue(f.read_text().endswith("New.\n"))

    def test_local_edit_kept_when_upstream_unchanged_is_still_refused(self) -> None:
        self.run_vend()
        (self.tgt / ".agents/skills/beta-skill/LICENSE").write_text("changed\n")
        self.assertEqual(self.run_vend()[0], 1)

    def test_local_edit_equal_to_new_upstream_is_accepted(self) -> None:
        self.run_vend()
        new = skill_md("beta-skill") + "Same fix.\n"
        (self.tgt / ".agents/skills/beta-skill/SKILL.md").write_text(new)
        (self.src / "vended/skills/beta-skill/SKILL.md").write_text(new)
        self.assertEqual(self.run_vend()[0], 0)

    def test_unrecorded_existing_file_refused(self) -> None:
        d = self.tgt / ".agents/skills/alpha-skill"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("theirs\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertIn("was not vended", summary["refused"][0]["reason"])

    def test_dropped_skill_removed_when_clean(self) -> None:
        self.run_vend()
        self.set_manifest([{"repo": "owner/demo", "skills": ["beta-skill"]}])
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertFalse((self.tgt / ".agents/skills/alpha-skill").exists())
        self.assertFalse(os.path.lexists(self.tgt / ".claude/skills/alpha-skill"))
        self.assertIn(".claude/skills/alpha-skill", summary["removed"])
        self.assertTrue((self.tgt / ".agents/skills/beta-skill/SKILL.md").exists())
        rec = json.loads((self.tgt / ".vended.json").read_text())
        self.assertFalse(any("alpha-skill" in k for k in rec["files"]))

    def test_dropped_skill_with_edit_refused(self) -> None:
        self.run_vend()
        (self.tgt / ".agents/skills/alpha-skill/SKILL.md").write_text("edited\n")
        self.set_manifest([{"repo": "owner/demo", "skills": ["beta-skill"]}])
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertIn("no longer vended but edited", summary["refused"][0]["reason"])
        self.assertTrue((self.tgt / ".agents/skills/alpha-skill/SKILL.md").exists())

    def test_corrupt_record_is_usage_error_unless_forced(self) -> None:
        self.run_vend()
        (self.tgt / ".vended.json").write_text("{nope")
        self.assertEqual(self.run_vend()[0], 2)
        self.assertEqual(self.run_vend("--force")[0], 0)

    def test_non_object_record_is_usage_error_unless_forced(self) -> None:
        self.run_vend()
        for body in ("[]", "null", "3", '"text"'):
            (self.tgt / ".vended.json").write_text(body)
            self.assertEqual(self.run_vend()[0], 2, body)
            self.assertEqual(self.run_vend("--force")[0], 0, body)
            self.assertIsInstance(json.loads((self.tgt / ".vended.json").read_text()), dict)

    def test_record_with_escaping_path_is_rejected(self) -> None:
        self.run_vend()
        rec = json.loads((self.tgt / ".vended.json").read_text())
        rec["files"]["../outside"] = "0" * 64
        (self.tgt / ".vended.json").write_text(json.dumps(rec))
        self.assertEqual(self.run_vend()[0], 2)

    def test_forged_record_cannot_delete_outside_the_vended_set(self) -> None:
        self.run_vend()
        victims = {
            "README.md": b"readme\n",
            ".github/workflows/ci.yml": b"on: push\n",
            ".git/config": b"[core]\n",
        }
        for rel, data in victims.items():
            p = self.tgt / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        rec = json.loads((self.tgt / ".vended.json").read_text())
        for rel, data in victims.items():
            rec["files"][rel] = vend.sha256(data)  # hashes match, so only the key check stands
        (self.tgt / ".vended.json").write_text(json.dumps(rec))
        rc, _, err = self.run_vend()
        self.assertEqual(rc, 2)
        self.assertIn("not a path the engine vends", err)
        rc, summary, _ = self.run_vend("--force")
        self.assertEqual(rc, 0)
        for rel, data in victims.items():
            self.assertEqual((self.tgt / rel).read_bytes(), data, rel)
            self.assertNotIn(rel, summary["removed"])
        self.assertFalse(
            any(k in victims for k in json.loads((self.tgt / ".vended.json").read_text())["files"])
        )

    def test_recordable_paths(self) -> None:
        for good in (
            ".agents/skills/alpha-skill/SKILL.md",
            ".agents/skills/x/references/a.sh",
            ".github/privacy/sweep",
            ".github/privacy/identifier-patterns.txt",
            ".github/docs-style.md",
            ".github/telemetry-names.md",
            "CONTRIBUTING.md",
            "AGENTS.md",
            ".github/pull_request_template.md",
            ".github/PULL_REQUEST_TEMPLATE.md",
            "pull_request_template.md",
            "docs/Pull_Request_Template.md",
        ):
            self.assertTrue(vend.recordable(good), good)
        for bad in (
            "README.md",
            ".github/workflows/ci.yml",
            ".git/config",
            ".github/privacy/patterns.txt",
            ".github/privacy/allow.txt",
            ".github/privacy/exempt.txt",
            ".github/docs-style.txt",
            "docs-style.md",
            ".agents/skills/x",
            ".agents/skills/Bad_Name/SKILL.md",
            ".agents/other/x",
            ".claude/skills/x",
            ".github/other/pull_request_template.md",
            ".github/pull_request_template.txt",
            "src/pull_request_template.md",
        ):
            self.assertFalse(vend.recordable(bad), bad)


class TestDesignMd(VendCase):
    """vended/DESIGN.md lands byte for byte at the root, only where the entry opts in."""

    def setUp(self) -> None:
        super().setUp()
        self.source = self.src / "vended/DESIGN.md"
        self.source.write_text("# Orbit\n")
        self.dest = self.tgt / "DESIGN.md"

    def opt_in(self, value: object = True) -> None:
        self.set_manifest([{"repo": "owner/demo", "design_md": value}])

    def test_off_by_default_and_leaves_a_repository_document_alone(self) -> None:
        self.dest.write_text("mine\n")
        self.assertEqual(self.run_vend()[0], 0)
        self.assertEqual(self.dest.read_text(), "mine\n")

    def test_opt_in_lands_updates_and_is_idempotent(self) -> None:
        self.opt_in()
        self.assertEqual(self.run_vend()[0], 0)
        self.assertEqual(self.dest.read_text(), "# Orbit\n")
        self.assertEqual(self.run_vend()[1]["changed"], [])
        self.source.write_text("# Orbit 2\n")
        self.assertIn("DESIGN.md", self.run_vend()[1]["changed"])
        self.assertEqual(self.dest.read_text(), "# Orbit 2\n")

    def test_an_identical_existing_copy_is_adopted(self) -> None:
        self.opt_in()
        self.dest.write_text("# Orbit\n")
        self.assertEqual(self.run_vend()[0], 0)
        self.assertIn("DESIGN.md", json.loads((self.tgt / ".vended.json").read_text())["files"])

    def test_the_known_hand_copied_version_is_replaced(self) -> None:
        self.opt_in()
        self.dest.write_text("# Orbit 0\n")
        legacy = hashlib.sha256(b"# Orbit 0\n").hexdigest()
        with mock.patch.dict(vend.ADOPTABLE, {"DESIGN.md": legacy}):
            self.assertEqual(self.run_vend()[0], 0)
        self.assertEqual(self.dest.read_text(), "# Orbit\n")

    def test_a_different_existing_document_is_refused(self) -> None:
        self.opt_in()
        self.dest.write_text("mine\n")
        self.assertEqual(self.run_vend()[0], 1)
        self.assertEqual(self.dest.read_text(), "mine\n")

    def test_opting_out_removes_an_untouched_copy(self) -> None:
        self.opt_in()
        self.run_vend()
        self.opt_in(False)
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse(self.dest.exists())

    def test_missing_source_and_bad_flag_are_usage_errors(self) -> None:
        self.opt_in("yes")
        self.assertEqual(self.run_vend()[0], 2)
        self.opt_in()
        self.source.unlink()
        self.assertEqual(self.run_vend()[0], 2)


class TestDocsStyle(VendCase):
    """vended/docs-style.md lands byte for byte at .github/docs-style.md, on unless opted out."""

    def test_lands_recorded_and_is_idempotent(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)
        dest = self.tgt / ".github/docs-style.md"
        self.assertEqual(dest.read_bytes(), DOCS_STYLE.encode())
        rec = json.loads((self.tgt / ".vended.json").read_text())
        self.assertEqual(
            rec["files"][".github/docs-style.md"], hashlib.sha256(DOCS_STYLE.encode()).hexdigest()
        )
        rc, summary, _ = self.run_vend()
        self.assertEqual((rc, summary["changed"]), (0, []))

    def test_source_change_updates_it(self) -> None:
        self.run_vend()
        (self.src / "vended/docs-style.md").write_text(DOCS_STYLE + "More.\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertIn(".github/docs-style.md", summary["changed"])
        self.assertEqual((self.tgt / ".github/docs-style.md").read_text(), DOCS_STYLE + "More.\n")

    def test_local_edit_refused_then_forced(self) -> None:
        self.run_vend()
        dest = self.tgt / ".github/docs-style.md"
        dest.write_text("mine\n")
        self.assertEqual(self.run_vend()[0], 1)
        self.assertEqual(dest.read_text(), "mine\n")
        self.assertEqual(self.run_vend("--force")[0], 0)
        self.assertEqual(dest.read_text(), DOCS_STYLE)

    def test_opt_out_leaves_the_file_and_drops_the_record(self) -> None:
        self.run_vend()
        self.set_manifest([{"repo": "owner/demo", "docs_style": False}])
        rc, _, err = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual((self.tgt / ".github/docs-style.md").read_text(), DOCS_STYLE)
        self.assertNotIn(
            ".github/docs-style.md", json.loads((self.tgt / ".vended.json").read_text())["files"]
        )
        self.assertIn("docs-style", err)

    def test_opt_out_from_the_start_writes_nothing(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "docs_style": False}])
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse((self.tgt / ".github/docs-style.md").exists())

    def test_flag_must_be_bool(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "docs_style": "no"}])
        self.assertEqual(self.run_vend()[0], 2)

    def test_missing_source_is_usage_error(self) -> None:
        (self.src / "vended/docs-style.md").unlink()
        self.assertEqual(self.run_vend()[0], 2)


class TestGrafanaSandbox(VendCase):
    """vended/grafana/Dockerfile lands at .grafana/Dockerfile, only where the manifest opts in."""

    DOCKERFILE = "ARG GRAFANA_BASE_IMAGE\nFROM ${GRAFANA_BASE_IMAGE}\n"
    LEGACY_FIXTURE = Path(__file__).with_name("fixtures") / "grafana-legacy.Dockerfile"

    def setUp(self) -> None:
        super().setUp()
        (self.src / "vended" / "grafana").mkdir()
        (self.src / "vended" / "grafana" / "Dockerfile").write_text(self.DOCKERFILE)

    def put_legacy_copy(self, rel: str = ".grafana/Dockerfile") -> Path:
        path = self.tgt / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.LEGACY_FIXTURE.read_bytes())
        return path

    def test_not_vended_by_default(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse((self.tgt / ".grafana").exists())

    def test_opt_in_vends_and_records_it(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual((self.tgt / ".grafana/Dockerfile").read_text(), self.DOCKERFILE)
        self.assertIn(".grafana/Dockerfile", summary["changed"])
        self.assertIn(
            ".grafana/Dockerfile", json.loads((self.tgt / ".vended.json").read_text())["files"]
        )

    def test_first_grafana_sync_adopts_original_hub_copy(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)  # Other vended files are already recorded.
        dockerfile = self.put_legacy_copy()
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertEqual(summary["changed"], [".grafana/Dockerfile", ".vended.json"])
        self.assertEqual(summary["removed"], [])
        self.assertEqual(dockerfile.read_bytes(), self.DOCKERFILE.encode())
        record = json.loads((self.tgt / ".vended.json").read_text())
        self.assertEqual(
            record["files"][".grafana/Dockerfile"], vend.sha256(self.DOCKERFILE.encode())
        )
        rc, summary, _ = self.run_vend()
        self.assertEqual((rc, summary["changed"], summary["removed"]), (0, [], []))

    def test_unknown_unrecorded_dockerfile_is_refused(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        dockerfile = self.put_legacy_copy()
        dockerfile.write_bytes(dockerfile.read_bytes() + b"\n")
        before = self.snapshot()
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], ".grafana/Dockerfile")
        self.assertIn("was not vended", err)
        self.assertEqual(self.snapshot(), before)

    def test_recorded_dockerfile_replaced_with_legacy_copy_is_refused(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        self.assertEqual(self.run_vend()[0], 0)
        self.put_legacy_copy()
        before = self.snapshot()
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], ".grafana/Dockerfile")
        self.assertIn("edited since the last sync", err)
        self.assertEqual(self.snapshot(), before)

    def test_legacy_copy_without_opt_in_is_left_alone(self) -> None:
        dockerfile = self.put_legacy_copy()
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertNotIn(".grafana/Dockerfile", summary["changed"] + summary["removed"])
        self.assertEqual(dockerfile.read_bytes(), self.LEGACY_FIXTURE.read_bytes())
        record = json.loads((self.tgt / ".vended.json").read_text())
        self.assertNotIn(".grafana/Dockerfile", record["files"])

    def test_legacy_bytes_at_another_vended_path_are_refused(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        self.put_legacy_copy(".github/privacy/sweep")
        before = self.snapshot()
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], ".github/privacy/sweep")
        self.assertIn("was not vended", err)
        self.assertEqual(self.snapshot(), before)

    def test_source_change_updates_it(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        self.run_vend()
        (self.src / "vended/grafana/Dockerfile").write_text(self.DOCKERFILE + "RUN true\n")
        rc, summary, _ = self.run_vend(sha=SHA2, ref="v1.1.0")
        self.assertEqual(rc, 0)
        self.assertEqual(summary["changed"], [".grafana/Dockerfile", ".vended.json"])

    def test_opting_out_removes_an_untouched_copy_and_its_directory(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        self.run_vend()
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": False}])
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertIn(".grafana/Dockerfile", summary["removed"])
        self.assertFalse((self.tgt / ".grafana").exists())

    def test_opting_out_keeps_repo_files_beside_it(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": True}])
        self.run_vend()
        (self.tgt / ".grafana/.dockerignore").write_text("*\n")
        self.set_manifest([{"repo": "owner/demo"}])
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse((self.tgt / ".grafana/Dockerfile").exists())
        self.assertEqual((self.tgt / ".grafana/.dockerignore").read_text(), "*\n")

    def test_flag_must_be_bool(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_sandbox": "yes"}])
        self.assertEqual(self.run_vend()[0], 2)

    def test_recordable(self) -> None:
        self.assertTrue(vend.recordable(".grafana/Dockerfile"))
        for bad in (".grafana/setup.sh", ".grafana/.dockerignore", ".grafana"):
            self.assertFalse(vend.recordable(bad), bad)


class TestGrafanaPrune(VendCase):
    PRUNE = "scripts/grafana-prune-rules.py"
    TEST = "scripts/test_grafana_prune_rules.py"

    def setUp(self) -> None:
        super().setUp()
        payload = self.src / "vended/grafana/prune"
        payload.mkdir(parents=True)
        (payload / Path(self.PRUNE).name).write_bytes(b"# Shared prune helper\n")
        (payload / Path(self.TEST).name).write_bytes(b"# Shared offline test\n")
        (self.tgt / "scripts").mkdir()
        (self.tgt / self.PRUNE).write_bytes(b"# Original prune helper\n")
        (self.tgt / "scripts/local.py").write_bytes(b"# Consumer-owned file\n")

    def test_grafana_prune_opt_in_takes_over_only_the_pair(self) -> None:
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertNotIn(self.PRUNE, summary["changed"])
        self.assertFalse((self.tgt / self.TEST).exists())

        self.set_manifest([{"repo": "owner/demo", "grafana_prune": True}])
        legacy = hashlib.sha256(b"# Original prune helper\n").hexdigest()
        with mock.patch.dict(vend.ADOPTABLE, {self.PRUNE: legacy}):
            rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        record = json.loads((self.tgt / ".vended.json").read_text())["files"]
        for path, data in (
            (self.PRUNE, b"# Shared prune helper\n"),
            (self.TEST, b"# Shared offline test\n"),
        ):
            self.assertIn(path, summary["changed"])
            self.assertEqual((self.tgt / path).read_bytes(), data)
            self.assertEqual(record[path], hashlib.sha256(data).hexdigest())
        self.assertEqual((self.tgt / "scripts/local.py").read_bytes(), b"# Consumer-owned file\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual((rc, summary["changed"]), (0, []))

    def test_grafana_prune_refuses_a_different_unrecorded_copy(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "grafana_prune": True}])
        before = self.snapshot()
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], self.PRUNE)
        self.assertEqual(self.snapshot(), before)


class TestPythonStandard(VendCase):
    def setUp(self) -> None:
        super().setUp()
        templates = Path(__file__).resolve().parents[2] / "vended" / "python"
        self.python_templates = self.src / "vended" / "python"
        self.python_templates.mkdir()
        for name in ("ruff.toml", "AGENTS-fragment.md"):
            (self.python_templates / name).write_bytes((templates / name).read_bytes())

    def test_python_standard_opt_in(self) -> None:
        rel = ".github/python/ruff.toml"
        config = self.tgt / rel
        record = self.tgt / ".vended.json"
        agents = self.tgt / "AGENTS.md"
        agents.write_text("# Demo\n\nRepository-owned introduction.\n")

        rc, _, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertFalse(config.exists())
        self.assertNotIn(rel, json.loads(record.read_text())["files"])
        baseline = agents.read_text()
        fragment = (self.python_templates / "AGENTS-fragment.md").read_text()
        self.assertNotIn(fragment, baseline)

        self.set_manifest([{"repo": "owner/demo", "python_standard": True}])
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn(rel, summary["changed"])
        self.assertEqual(config.read_bytes(), (self.python_templates / "ruff.toml").read_bytes())
        self.assertIn(rel, json.loads(record.read_text())["files"])
        self.assertEqual(
            agents.read_text(), baseline.replace(vend.AGENTS_END, f"\n{fragment}{vend.AGENTS_END}")
        )

        self.set_manifest([{"repo": "owner/demo", "python_standard": False}])
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn(rel, summary["removed"])
        self.assertFalse(config.exists())
        self.assertNotIn(rel, json.loads(record.read_text())["files"])
        self.assertEqual(agents.read_text(), baseline)

    def test_python_opt_in_respects_agents_block_opt_out(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "python_standard": True, "agents_block": False}])
        agents = self.tgt / "AGENTS.md"
        agents.write_text("# Repository-owned instructions\n")
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn(".github/python/ruff.toml", summary["changed"])
        self.assertNotIn("AGENTS.md", summary["changed"])
        self.assertEqual(agents.read_text(), "# Repository-owned instructions\n")


class TestTelemetryNames(VendCase):
    """The names page and one AGENTS.md line land only where the entry sets telemetry_names."""

    PAGE = ".github/telemetry-names.md"

    def setUp(self) -> None:
        super().setUp()
        templates = Path(__file__).resolve().parents[2] / "vended" / "telemetry"
        self.telemetry = self.src / "vended" / "telemetry"
        self.telemetry.mkdir()
        for name in ("names.md", "AGENTS-fragment.md"):
            (self.telemetry / name).write_bytes((templates / name).read_bytes())
        self.agents = self.tgt / "AGENTS.md"
        self.agents.write_text("# Demo\n\nRepository-owned introduction.\n")

    def test_opt_in_lands_page_and_pointer_then_opt_out_removes_both(self) -> None:
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse((self.tgt / self.PAGE).exists())
        baseline = self.agents.read_text()
        self.assertNotIn(self.PAGE, baseline)

        self.set_manifest([{"repo": "owner/demo", "telemetry_names": True}])
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn(self.PAGE, summary["changed"])
        self.assertEqual(
            (self.tgt / self.PAGE).read_bytes(), (self.telemetry / "names.md").read_bytes()
        )
        pointers = [line for line in self.agents.read_text().splitlines() if self.PAGE in line]
        self.assertEqual(len(pointers), 1)
        self.assertEqual(self.run_vend()[1]["changed"], [])

        self.set_manifest([{"repo": "owner/demo"}])
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn(self.PAGE, summary["removed"])
        self.assertEqual(self.agents.read_text(), baseline)

    def test_missing_source_is_usage_error(self) -> None:
        self.set_manifest([{"repo": "owner/demo", "telemetry_names": True}])
        for name in ("names.md", "AGENTS-fragment.md"):
            with self.subTest(name=name):
                saved = (self.telemetry / name).read_bytes()
                (self.telemetry / name).unlink()
                self.assertEqual(self.run_vend()[0], 2)
                (self.telemetry / name).write_bytes(saved)

    def test_page_gives_the_names_in_the_shared_registry(self) -> None:
        root = Path(__file__).resolve().parents[2]
        registry = (root / "telemetry/registry/exporter.yaml").read_text()
        defined = set(re.findall(r"(?:metric_name|- id): (io\.m7kni\.exporter\.\S+)", registry))
        page = (self.telemetry / "names.md").read_text()
        self.assertEqual(set(re.findall(r"`(io\.m7kni\.exporter\.\S+)`", page)), defined)
        self.assertEqual(len(defined), 4)


class TestSymlinks(VendCase):
    def test_real_dir_clash_refused(self) -> None:
        own = self.tgt / ".claude/skills/alpha-skill"
        own.mkdir(parents=True)
        (own / "SKILL.md").write_text("repo-owned\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], ".claude/skills/alpha-skill")
        self.assertEqual((own / "SKILL.md").read_text(), "repo-owned\n")
        self.assertFalse((self.tgt / ".agents").exists(), "nothing is written on refusal")

    def test_foreign_symlink_refused(self) -> None:
        d = self.tgt / ".claude/skills"
        d.mkdir(parents=True)
        os.symlink("../../elsewhere", d / "alpha-skill")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertIn("is a symlink to", summary["refused"][0]["reason"])

    def test_symlinked_parent_refused(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        os.symlink(outside, self.tgt / ".agents")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertTrue(any("is a symlink" in r["reason"] for r in summary["refused"]))
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_file_refused(self) -> None:
        outside = Path(self.tmp.name) / "outside.md"
        outside.write_text("keep\n")
        os.symlink(outside, self.tgt / "AGENTS.md")
        rc, _, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(outside.read_text(), "keep\n")

    def test_symlink_in_source_skill_is_error(self) -> None:
        os.symlink("/etc/passwd", self.src / "vended/skills/alpha-skill/leak")
        self.assertEqual(self.run_vend()[0], 2)
        self.assertFalse((self.tgt / ".vended.json").exists())

    def test_check_rel(self) -> None:
        for bad in ("../x", "/abs", "a/../../b", "a\\b", ""):
            with self.assertRaises(vend.UnsafePath, msg=bad):
                vend.check_rel(bad)
        vend.check_rel(".agents/skills/x/SKILL.md")


class TestContributing(VendCase):
    def test_malformed_template_is_a_usage_error(self) -> None:
        (self.src / "vended/CONTRIBUTING.md").write_text(
            TEMPLATE.replace("<!-- vended:repo-facts:end -->", "")
        )
        self.assertEqual(self.run_vend()[0], 2)

    def test_repo_facts_kept_and_rest_replaced(self) -> None:
        mine = TEMPLATE.replace("PLACEHOLDER", "Needs Go 1.25.\nSlow tier: just e2e.")
        (self.tgt / "CONTRIBUTING.md").write_text(mine)
        self.run_vend()  # adopts: markers present
        (self.src / "vended/CONTRIBUTING.md").write_text(
            TEMPLATE.replace("Tail text.", "New tail.")
        )
        rc, _, _ = self.run_vend()
        self.assertEqual(rc, 0)
        got = (self.tgt / "CONTRIBUTING.md").read_text()
        self.assertIn("Needs Go 1.25.\nSlow tier: just e2e.", got)
        self.assertIn("New tail.", got)
        self.assertNotIn("PLACEHOLDER", got)

    def test_unmarked_existing_refused_then_forced(self) -> None:
        (self.tgt / "CONTRIBUTING.md").write_text("# Ours\n\nOur rules.\n")
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], "CONTRIBUTING.md")
        self.assertEqual(self.run_vend("--force")[0], 0)
        self.assertEqual((self.tgt / "CONTRIBUTING.md").read_text(), TEMPLATE)

    def test_unrecorded_marked_file_differing_outside_region_refused_then_forced(self) -> None:
        theirs = TEMPLATE.replace("Intro.", "Our own intro.").replace("PLACEHOLDER", "Our facts.")
        (self.tgt / "CONTRIBUTING.md").write_text(theirs)
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], "CONTRIBUTING.md")
        self.assertIn(
            "differs from the template outside the repo-facts region",
            summary["refused"][0]["reason"],
        )
        self.assertEqual((self.tgt / "CONTRIBUTING.md").read_text(), theirs)
        self.assertEqual(self.run_vend("--force")[0], 0)
        got = (self.tgt / "CONTRIBUTING.md").read_text()
        self.assertIn("Our facts.", got)
        self.assertNotIn("Our own intro.", got)

    def test_preseeded_exact_template_adopted_without_force(self) -> None:
        seeded = TEMPLATE.replace("PLACEHOLDER", "Seeded facts.")
        (self.tgt / "CONTRIBUTING.md").write_text(seeded)
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual((self.tgt / "CONTRIBUTING.md").read_text(), seeded)
        self.assertNotIn("CONTRIBUTING.md", summary["changed"])

    def test_edit_outside_region_refused(self) -> None:
        self.run_vend()
        p = self.tgt / "CONTRIBUTING.md"
        p.write_text(p.read_text().replace("Intro.", "Local intro."))
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertIn("outside the repo-facts region", summary["refused"][0]["reason"])

    def test_edit_inside_region_is_not_a_local_edit(self) -> None:
        self.run_vend()
        p = self.tgt / "CONTRIBUTING.md"
        p.write_text(p.read_text().replace("PLACEHOLDER", "Ours."))
        before = self.snapshot()
        rc, summary, _ = self.run_vend()
        self.assertEqual((rc, summary["changed"]), (0, []))
        self.assertEqual(self.snapshot(), before)

    def test_duplicate_markers_refused(self) -> None:
        (self.tgt / "CONTRIBUTING.md").write_text(TEMPLATE + TEMPLATE)
        self.assertEqual(self.run_vend()[0], 1)

    def test_crlf_preserved(self) -> None:
        mine = TEMPLATE.replace("PLACEHOLDER", "Ours.").replace("\n", "\r\n")
        (self.tgt / "CONTRIBUTING.md").write_bytes(mine.encode())
        self.run_vend()
        (self.src / "vended/CONTRIBUTING.md").write_text(
            TEMPLATE.replace("Tail text.", "New tail.")
        )
        self.assertEqual(self.run_vend()[0], 0)
        got = (self.tgt / "CONTRIBUTING.md").read_bytes()
        self.assertIn(b"New tail.\r\n", got)
        self.assertIn(b"Ours.\r\n", got)
        self.assertNotIn(b"\n", got.replace(b"\r\n", b""))


class TestAgents(VendCase):
    BEGIN = "<!-- BEGIN vended: rknightion/.github -->"
    END = "<!-- END vended: rknightion/.github -->"

    def block(self, body: str = BLOCK) -> str:
        return f"{self.BEGIN}\n{body}{self.END}"

    def test_insert_after_first_paragraph(self) -> None:
        orig = "# Demo\n\nFirst para line one.\nline two.\n\n## Facts\n\nKeep me.\n"
        (self.tgt / "AGENTS.md").write_text(orig)
        self.run_vend()
        got = (self.tgt / "AGENTS.md").read_text()
        self.assertEqual(
            got,
            "# Demo\n\nFirst para line one.\nline two.\n\n"
            + self.block()
            + "\n\n## Facts\n\nKeep me.\n",
        )

    def test_insert_after_h1_when_heading_follows(self) -> None:
        (self.tgt / "AGENTS.md").write_text("# Demo\n## Next\nx\n")
        self.run_vend()
        self.assertEqual(
            (self.tgt / "AGENTS.md").read_text(), "# Demo\n\n" + self.block() + "\n\n## Next\nx\n"
        )

    def test_insert_at_top_without_h1(self) -> None:
        (self.tgt / "AGENTS.md").write_text("Some notes.\n```\n# not a heading\n```\n")
        self.run_vend()
        self.assertEqual(
            (self.tgt / "AGENTS.md").read_text(),
            self.block() + "\n\nSome notes.\n```\n# not a heading\n```\n",
        )

    def test_h1_inside_fence_is_ignored(self) -> None:
        (self.tgt / "AGENTS.md").write_text("```\n# fake\n```\n\n# Real\n\nPara.\n")
        self.run_vend()
        self.assertEqual(
            (self.tgt / "AGENTS.md").read_text(),
            "```\n# fake\n```\n\n# Real\n\nPara.\n\n" + self.block() + "\n",
        )

    def test_markers_replaced_and_rest_preserved_byte_for_byte(self) -> None:
        pre = "# Demo\n\nIntro.\n\n"
        post = "\n\n## Facts  \n\ttabbed\n\nno newline at end"
        (self.tgt / "AGENTS.md").write_text(pre + self.block("old body\n") + post)
        rc, _, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual((self.tgt / "AGENTS.md").read_text(), pre + self.block() + post)
        before = self.snapshot()
        self.run_vend()
        self.assertEqual(self.snapshot(), before)

    def test_block_edit_refused(self) -> None:
        self.run_vend()
        p = self.tgt / "AGENTS.md"
        p.write_text(p.read_text().replace("Rule one.", "Rule one, edited."))
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 1)
        self.assertEqual(summary["refused"][0]["path"], "AGENTS.md")
        self.assertEqual(self.run_vend("--force")[0], 0)
        self.assertIn("Rule one.\n", p.read_text())

    def test_edit_outside_block_is_kept(self) -> None:
        self.run_vend()
        p = self.tgt / "AGENTS.md"
        p.write_text(p.read_text() + "\n## Repo facts\n\nOurs.\n")
        (self.src / "vended/AGENTS-block.md").write_text(BLOCK + "Rule two.\n")
        self.assertEqual(self.run_vend()[0], 0)
        got = p.read_text()
        self.assertIn("Rule two.", got)
        self.assertTrue(got.endswith("\n## Repo facts\n\nOurs.\n"))

    def test_first_sync_also_reports_repeated_loop_instructions(self) -> None:
        rule = "Maintainers claim an issue before starting work."
        (self.src / "vended/AGENTS-block.md").write_text(BLOCK + f"\n- {rule}\n")
        (self.tgt / "LOOP.md").write_text(f"# Run\n\n- {rule}\n")
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        self.assertIn("LOOP.md:3: repeats", "\n".join(summary["notes"]))

    def test_local_overlap_and_conflicting_proof_are_notes_only(self) -> None:
        rule = "Maintainers claim an issue before starting work."
        (self.src / "vended/AGENTS-block.md").write_text(BLOCK + f"\n- {rule}\n")
        agents = self.tgt / "AGENTS.md"
        agents.write_text("# Demo\n\nLocal instructions.\n\nSee any new check fail first.\n")
        loop = self.tgt / "LOOP.md"
        loop.write_text(f"# Run\n\n- {rule}\n")
        rc, summary, err = self.run_vend()
        self.assertEqual(rc, 0, err)
        notes = "\n".join(summary["notes"])
        self.assertIn("LOOP.md:3: repeats", notes)
        self.assertIn("blanket failure-first", notes)
        self.assertNotIn(rule, notes)
        self.assertEqual(loop.read_text(), f"# Run\n\n- {rule}\n")
        self.assertTrue(agents.read_text().endswith("See any new check fail first.\n"))
        self.assertEqual(self.run_vend()[1]["changed"], [])

    def test_one_marker_refused(self) -> None:
        (self.tgt / "AGENTS.md").write_text(f"# Demo\n\n{self.BEGIN}\nx\n")
        self.assertEqual(self.run_vend()[0], 1)

    def test_crlf_preserved(self) -> None:
        orig = "# Demo\r\n\r\nPara.\r\n\r\n## Facts\r\n"
        (self.tgt / "AGENTS.md").write_bytes(orig.encode())
        self.run_vend()
        got = (self.tgt / "AGENTS.md").read_bytes()
        self.assertNotIn(b"\n", got.replace(b"\r\n", b""))
        self.assertTrue(
            got.startswith(b"# Demo\r\n\r\nPara.\r\n\r\n" + self.BEGIN.encode() + b"\r\n")
        )
        self.assertTrue(got.endswith(b"\r\n\r\n## Facts\r\n"))
        before = self.snapshot()
        self.assertEqual(self.run_vend()[1]["changed"], [])
        self.assertEqual(self.snapshot(), before)


class TestFrontmatter(unittest.TestCase):
    def parse(self, text: str) -> dict:
        lines, _ = vend.split_frontmatter(text)
        assert lines is not None
        return vend.parse_frontmatter(lines)

    def test_nested_opt_in(self) -> None:
        self.assertTrue(
            vend.is_opt_in(self.parse("---\nname: x\nmetadata:\n  vended: opt-in\n---\n"))
        )

    def test_flow_opt_in_and_quotes(self) -> None:
        self.assertTrue(vend.is_opt_in(self.parse("---\nmetadata: {vended: 'opt-in'}\n---\n")))
        self.assertTrue(vend.is_opt_in(self.parse('---\nmetadata:\n  vended: "opt-in"\n---\n')))

    def test_not_opt_in(self) -> None:
        self.assertFalse(vend.is_opt_in(self.parse("---\nname: x\nvended: opt-in\n---\n")))
        self.assertFalse(vend.is_opt_in(self.parse("---\nmetadata:\n  vended: default\n---\n")))
        self.assertFalse(vend.is_opt_in(None))

    def test_block_and_continued_description(self) -> None:
        m = self.parse("---\ndescription: >-\n  one\n  two\nname: n\n---\n")
        self.assertEqual((m["description"], m["name"]), ("one two", "n"))
        m = self.parse("---\ndescription: one\n  two\n---\n")
        self.assertEqual(m["description"], "one two")

    def test_list_value(self) -> None:
        m = self.parse("---\nallowed-tools:\n  - Bash\n  - Read\n---\n")
        self.assertEqual(m["allowed-tools"], ["Bash", "Read"])


class TestWorkflowPolicy(VendCase):
    """vended/workflow-policy/ lands at .github/workflow-policy/, only where the manifest opts in."""

    FILES = (".github/workflow-policy/collect.rb", ".github/workflow-policy/self-test")

    def setUp(self):
        super().setUp()
        (self.src / "vended" / "workflow-policy").mkdir()
        for rel in self.FILES:
            name = Path(rel).name
            (self.src / "vended" / "workflow-policy" / name).write_text(f"# {name}\n")

    def test_opt_in_only_and_repository_files_stay(self):
        self.assertEqual(self.run_vend()[0], 0)
        self.assertFalse((self.tgt / ".github" / "workflow-policy").exists())

        own = self.tgt / ".github" / "workflow-policy" / "policy.json"
        own.parent.mkdir(parents=True)
        own.write_text("{}\n")
        self.set_manifest([{"repo": "owner/demo", "workflow_policy": True}])
        rc, summary, _ = self.run_vend()
        self.assertEqual(rc, 0)
        self.assertEqual(summary["changed"], [*self.FILES, ".vended.json"])

        self.set_manifest([{"repo": "owner/demo"}])
        self.assertEqual(self.run_vend()[0], 0)
        self.assertEqual([path.name for path in own.parent.iterdir()], ["policy.json"])

    def test_flag_must_be_bool(self):
        self.set_manifest([{"repo": "owner/demo", "workflow_policy": "yes"}])
        self.assertEqual(self.run_vend()[0], 2)


if __name__ == "__main__":
    unittest.main()
