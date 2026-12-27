"""Offline tests for the fleet settings aligner.

uv run --locked python -m unittest discover -s fleet -p 'test_*.py'
"""

import base64
import contextlib
import copy
import datetime as dt
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("align", os.path.join(HERE, "align-repo-settings.py"))
if spec is None or spec.loader is None:
    raise ImportError("cannot load the fleet aligner fixture target")
align = importlib.util.module_from_spec(spec)
spec.loader.exec_module(align)
STD = json.loads(Path(HERE, "repo-settings-standard.json").read_text())
SHA = "a" * 40


def repo(full, visibility="public", fork=False, archived=False, default_branch="main"):
    owner, name = full.split("/")
    return {
        "full_name": full,
        "name": name,
        "owner": {"login": owner},
        "visibility": visibility,
        "fork": fork,
        "archived": archived,
        "default_branch": default_branch,
    }


class LabelAPI:
    """A synthetic GitHub repository at the HTTP boundary. Renames retain label IDs and uses."""

    FULL = "example/widget"
    BASE = f"/repos/{FULL}"

    def __init__(self, labels, items=(), fail_merge=None):
        self.labels = {label["name"]: dict(label, id=i) for i, label in enumerate(labels, 1)}
        self.next_id = len(self.labels) + 1
        self.items = {i: (set(names), state, pr) for i, names, state, pr in items}
        self.writes = []
        self.destructive_retries = []
        self.fail_merge = fail_merge
        self.after_inventory = self.after_add = None
        self.listed_copies = 1

    def call(self, method, url, body: Any = None, *, retry=True):
        p = urlsplit(url)
        path = p.path
        if method != "GET":
            self.writes.append((method, path, body))
        if method == "GET" and path == "/user/repos":
            return 200, [repo(self.FULL)] * self.listed_copies, {}
        if method == "GET" and path == self.BASE:
            return 200, dict(repo(self.FULL), has_issues=True), {}
        if method == "GET" and path == f"{self.BASE}/git/trees/HEAD":
            return 200, {"tree": []}, {}
        if method == "GET" and path.startswith(f"{self.BASE}/actions/"):
            return 200, {"max_cache_size_gb": 10, "max_cache_retention_days": 14, "days": 90}, {}
        labels = f"{self.BASE}/labels"
        issues = f"{self.BASE}/issues"
        if path == labels:
            if method == "GET":
                rows = list(self.labels.values())
                if len(rows) > 1 and "page" not in parse_qs(p.query):
                    next_page = f'<{align.API}{labels}?page=2>; rel="next"'
                    return 200, copy.deepcopy(rows[:1]), {"Link": next_page}
                return 200, copy.deepcopy(rows[1:] if "page" in parse_qs(p.query) else rows), {}
            if method == "POST":
                self.labels[body["name"]] = dict(body, id=self.next_id)
                self.next_id += 1
                return 201, dict(self.labels[body["name"]]), {}
        if path.startswith(labels + "/"):
            segment = path[len(labels) + 1 :]
            assert "/" not in segment and " " not in segment, (
                "label name must be one encoded path segment"
            )
            name = unquote(segment)
            if method == "GET":
                actual = next(
                    (l for n, l in self.labels.items() if n.casefold() == name.casefold()), None
                )
                return (
                    (200, dict(actual), {})
                    if actual is not None
                    else (404, {"message": "Not Found"}, {})
                )
            if method == "PATCH":
                new_name = body.get("new_name", name)
                if new_name != name:
                    self.destructive_retries.append(retry)
                    if new_name in self.labels:
                        return 422, {"message": "Label name already exists"}, {}
                existing = self.labels.pop(name)
                self.labels[new_name] = dict(
                    existing, name=new_name, color=body["color"], description=body["description"]
                )
                for names, _, _ in self.items.values():
                    if name in names:
                        names.remove(name)
                        names.add(new_name)
                return 200, dict(self.labels[new_name]), {}
            if method == "DELETE":
                self.destructive_retries.append(retry)
                del self.labels[name]
                for names, _, _ in self.items.values():
                    names.discard(name)
                return 204, None, {}
        if method == "GET" and path == issues:
            query = parse_qs(p.query)
            state = query["state"][0]
            wanted = set(query.get("labels", [""])[0].split(",")) if "labels" in query else set()
            rows = []
            for number, (names, item_state, pr) in self.items.items():
                if state in ("all", item_state) and wanted <= names:
                    item = {
                        "number": number,
                        "labels": [{"name": n} for n in names],
                        "state": item_state,
                    }
                    rows.append(dict(item, pull_request={}) if pr else item)
            if len(rows) > 1 and "page" not in query:
                next_page = f'<{align.API}{issues}?{p.query}&page=2>; rel="next"'
                return 200, rows[:1], {"Link": next_page}
            if not wanted and self.after_inventory:
                callback, self.after_inventory = self.after_inventory, None
                callback(self)
            return 200, rows[1:] if "page" in query else rows, {}
        if method == "POST" and path.startswith(issues + "/") and path.endswith("/labels"):
            number = int(path.split("/")[-2])
            names = self.items[number][0]
            if number != self.fail_merge:
                assert set(body["labels"]) <= self.labels.keys()
                names.update(body["labels"])
            result = [{"name": name} for name in names]
            if self.after_add:
                callback, self.after_add = self.after_add, None
                callback(self)
            return 200, result, {}
        raise AssertionError(f"unexpected API call {method} {url}")


def label(name, color="0e7490", description="Fixture label"):
    return {"name": name, "color": color, "description": description}


class LabelReconciliation(unittest.TestCase):
    @staticmethod
    def standard(labels):
        return {
            "owners": {"example": {"kind": "user"}},
            "skip": {"forks": True, "archived": True, "repos": []},
            "scratch_repos": [],
            "profiles": {
                "oss": {
                    "general": {"has_issues": True},
                    "actions": {
                        "permissions": {},
                        "workflow": {},
                        "cache": {"max_cache_size_gb": 10, "max_cache_retention_days": 14},
                        "artifact_retention_days": 90,
                    },
                }
            },
            "rulesets": {"main_name": "main", "history_name": "history"},
            "actions_allowlist": {},
            "labels": labels,
        }

    def run_aligner(self, api, labels, *, dry_run=False, migrate=False):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp, "standard.json")
            config.write_text(json.dumps(self.standard(labels)), encoding="utf-8")
            args = ["aligner", "--standard", str(config), "--state-dir", tmp, "--no-cache-sweep"]
            if migrate:
                args += ["--migrate-labels", "--repo", api.FULL]
            out = io.StringIO()
            with (
                patch.object(sys, "argv", args + (["--dry-run"] if dry_run else [])),
                patch.dict(os.environ, {"GITHUB_TOKEN": "synthetic"}, clear=True),
                patch.object(align.GitHub, "call", side_effect=api.call),
                contextlib.redirect_stdout(out),
            ):
                code = align.main()
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def run_label_migration(self, api, labels):
        """Exercise the race guard independently of the CLI opt-in."""
        al = align.Aligner(
            align.GitHub("synthetic", dry_run=False), self.standard(labels), sweep=False
        )
        al.migrate_labels = True
        with patch.object(align.GitHub, "call", side_effect=api.call):
            al.guarded(api.FULL, "labels", al.align_labels, repo(api.FULL))
        return al

    def test_full_reconcile_and_dry_run_agree_without_dry_run_writes(self):
        want = [
            label("area:docs"),
            label("area:api"),
            label("ready", "0e8a16", "Ready to pick up"),
            label("p1"),
            label("follow-up"),
        ]
        cfg = {
            "managed": want,
            "renames": {"old/docs": "area:docs", "old api": "area:api", "P1": "p1"},
            "keep": ["autorelease: *", "dependencies"],
            "repo_local": {LabelAPI.FULL: ["local"], "example/other": ["other-only"]},
        }
        original = LabelAPI(
            [
                label("old/docs"),
                label("old api"),
                label("area:api"),
                label("P1"),
                label("ready", "ededed", None),
                label("autorelease: pending"),
                label("dependencies"),
                label("local"),
                label("other-only"),
                label("unused"),
            ],
            [
                (1, {"old/docs", "local"}, "closed", False),
                (2, {"old api", "P1"}, "closed", False),
                (3, {"old api", "dependencies"}, "open", True),
                (4, {"old api", "area:api"}, "open", False),
            ],
        )
        dry, live = copy.deepcopy(original), copy.deepcopy(original)
        code, preview = self.run_aligner(dry, cfg, dry_run=True, migrate=True)
        self.assertEqual(code, 0, preview)
        self.assertEqual(dry.writes, [])
        self.assertEqual((dry.labels, dry.items), (original.labels, original.items))

        code, applied = self.run_aligner(live, cfg, migrate=True)
        self.assertEqual(code, 0, applied)
        self.assertEqual(preview["changes"], applied["changes"])
        self.assertTrue(preview["dry_run"])
        self.assertEqual(len(preview["changes"]), len(live.writes))
        self.assertEqual(live.destructive_retries, [False] * 5)
        for name in (
            "old/docs",
            "old api",
            "area:api",
            "p1",
            "ready",
            "follow-up",
            "other-only",
            "unused",
        ):
            self.assertTrue(any(name in c["detail"] for c in preview["changes"]), name)
        self.assertEqual(
            set(live.labels),
            {x["name"] for x in want} | {"dependencies", "autorelease: pending", "local"},
        )
        for desired in want:
            self.assertEqual({k: live.labels[desired["name"]][k] for k in desired}, desired)
        for name in ("dependencies", "autorelease: pending", "local", "area:api"):
            self.assertEqual(live.labels[name], original.labels[name])
        self.assertEqual(live.labels["area:docs"]["id"], original.labels["old/docs"]["id"])
        self.assertEqual(live.labels["p1"]["id"], original.labels["P1"]["id"])
        self.assertEqual(
            {i: names for i, (names, _, _) in live.items.items()},
            {
                1: {"area:docs", "local"},
                2: {"area:api", "p1"},
                3: {"area:api", "dependencies"},
                4: {"area:api"},
            },
        )
        live.writes.clear()
        code, next_run = self.run_aligner(live, cfg, migrate=True)
        self.assertEqual((code, next_run["changes"], live.writes), (0, [], []))

    def test_unmapped_open_and_closed_items_and_conflicts_hold_the_source(self):
        cfg = {
            "managed": [
                label(n)
                for n in ("blocked-upstream", "ready", "area:api", "area:testing", "area:dx")
            ],
            "renames": {"old vendor": "blocked-upstream", "old cli": "area:dx"},
            "keep": [],
            "repo_local": {},
        }
        api = LabelAPI(
            [
                label(n)
                for n in (
                    "old vendor",
                    "old cli",
                    "ready",
                    "area:api",
                    "area:testing",
                    "unmapped issue",
                    "unmapped pr",
                    "retired",
                )
            ],
            [
                (1, {"old vendor", "ready", "unmapped issue"}, "open", False),
                (2, {"old cli", "area:api", "area:testing"}, "open", False),
                (3, {"unmapped pr"}, "open", True),
                (4, {"retired"}, "closed", False),
            ],
        )
        code, report = self.run_aligner(api, cfg, migrate=True)
        self.assertEqual(code, 0, report)
        for name in ("old vendor", "old cli", "unmapped issue", "unmapped pr", "retired"):
            self.assertIn(name, api.labels)
            self.assertTrue(any(name in f["detail"] for f in report["findings"]))
        self.assertEqual(api.items[1][0], {"old vendor", "ready", "unmapped issue"})
        self.assertEqual(api.items[2][0], {"old cli", "area:api", "area:testing"})
        self.assertEqual(api.items[4][0], {"retired"})

    def test_existing_priority_wins_and_unconfirmed_label_add_prevents_deletion(self):
        cfg = {
            "managed": [label("p1"), label("p2")],
            "renames": {"priority:high": "p1"},
            "keep": [],
            "repo_local": {},
        }
        api = LabelAPI(
            [label("priority:high"), label("p2")],
            [
                (1, {"priority:high", "p2"}, "open", False),
                (2, {"priority:high"}, "open", False),
            ],
            fail_merge=2,
        )
        code, report = self.run_aligner(api, cfg, migrate=True)
        self.assertEqual(code, 2, report)
        self.assertEqual(report["errors"][0]["area"], "labels")
        self.assertIn("priority:high", api.labels)
        api.fail_merge = None
        code, report = self.run_aligner(api, cfg, migrate=True)
        self.assertEqual(code, 0, report)
        self.assertNotIn("priority:high", api.labels)
        self.assertEqual(api.items[1][0], {"p2"})
        self.assertEqual(api.items[2][0], {"p1"})

    def test_unmapped_closed_issue_and_pr_are_held_without_any_aliases(self):
        cfg = {"managed": [label("ready")], "renames": {}, "keep": [], "repo_local": {}}
        api = LabelAPI(
            [label(n) for n in ("ready", "past issue", "past pr")],
            [
                (1, {"past issue"}, "closed", False),
                (2, {"past pr"}, "closed", True),
            ],
        )
        code, report = self.run_aligner(api, cfg)
        self.assertEqual(code, 0, report)
        self.assertEqual(api.writes, [])
        self.assertEqual({f["kind"] for f in report["findings"]}, {"label-deletion-held"})
        for name, number in (("past issue", 1), ("past pr", 2)):
            self.assertEqual(api.items[number][0], {name})
            self.assertTrue(
                any(name in f["detail"] and f"#{number}" in f["detail"] for f in report["findings"])
            )

    def test_migration_requires_exactly_one_repo_and_an_explicit_standard(self):
        for options in (
            [],
            ["--standard", "reviewed.json"],
            ["--repo", LabelAPI.FULL],
            ["--standard", "reviewed.json", "--repo", "example"],
            ["--standard", "reviewed.json", "--repo", LabelAPI.FULL, "--repo", "example/other"],
            ["--standard", "reviewed.json", "--repo", LabelAPI.FULL, "--owner", "example"],
        ):
            with (
                self.subTest(options=options),
                patch.object(sys, "argv", ["aligner", "--migrate-labels", *options]),
            ):
                stderr = io.StringIO()
                with (
                    contextlib.redirect_stderr(stderr),
                    self.assertRaises(SystemExit) as error,
                    patch.object(
                        align, "token_for", side_effect=AssertionError("unexpected token access")
                    ),
                ):
                    align.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn(
                    "requires one --repo (owner/name) and an explicit --standard", stderr.getvalue()
                )

    def test_migration_refuses_missing_or_duplicate_repository_coverage(self):
        cfg = {"managed": [label("ready")], "renames": {}, "keep": [], "repo_local": {}}
        for copies in (0, 2):
            with self.subTest(copies=copies):
                api = LabelAPI([label("unused")])
                api.listed_copies = copies
                code, report = self.run_aligner(api, cfg, migrate=True)
                self.assertEqual(code, 2, report)
                self.assertEqual(api.writes, [])
                self.assertIn("needs one eligible repository", report["errors"][0]["error"])

    def test_unscoped_pass_prunes_only_unreferenced_nonstandard_labels(self):
        cfg = {
            "managed": [label(n) for n in ("area:api", "p1", "p2", "ready")],
            "renames": dict.fromkeys(
                ("component", "old api", "bot: waiting", "repo-only"), "area:api"
            ),
            "keep": ["BOT: *"],
            "repo_local": {"Example/Widget": ["REPO-ONLY"], "example/other": ["unused"]},
        }
        original = LabelAPI(
            [
                label(n)
                for n in (
                    "area:api",
                    "component",
                    "old api",
                    "P1",
                    "P2",
                    "unused",
                    "bot: waiting",
                    "repo-only",
                    "open issue",
                    "closed issue",
                    "open PR",
                    "closed PR",
                )
            ]
            + [dict(label("ready"), archived_at="2025-01-01T00:00:00Z")],
            [
                (1, {"open issue", "P1"}, "open", False),
                (2, {"closed issue", "ready"}, "closed", False),
                (3, {"open PR"}, "open", True),
                (4, {"closed PR", "component"}, "closed", True),
            ],
        )
        dry, live = copy.deepcopy(original), copy.deepcopy(original)
        code, preview = self.run_aligner(dry, cfg, dry_run=True)
        self.assertEqual(code, 0, preview)
        self.assertEqual(dry.writes, [])
        self.assertEqual((dry.labels, dry.items), (original.labels, original.items))

        with patch.object(live, "call", wraps=live.call) as requests:
            code, applied = self.run_aligner(live, cfg)
        self.assertEqual(code, 0, applied)
        self.assertEqual(preview["changes"], applied["changes"])
        self.assertEqual(preview["findings"], applied["findings"])
        self.assertEqual(
            {c["detail"] for c in applied["changes"]}, {"deleted 'old api'", "deleted 'unused'"}
        )
        self.assertEqual([m for m, _, _ in live.writes], ["DELETE", "DELETE"])
        self.assertEqual(live.destructive_retries, [False, False])
        calls = [request.args[:2] for request in requests.call_args_list]
        for i, (method, path) in enumerate(calls):
            if method == "DELETE":
                self.assertEqual(calls[i - 1], ("GET", path))
                ref_method, ref_url = calls[i - 2]
                self.assertEqual(
                    (ref_method, urlsplit(ref_url).path), ("GET", f"{live.BASE}/issues")
                )
                query = parse_qs(urlsplit(ref_url).query)
                self.assertEqual(query["state"], ["all"])
                self.assertEqual(query["labels"], [unquote(path.rsplit("/", 1)[1])])
        self.assertEqual(
            live.labels,
            {n: data for n, data in original.labels.items() if n not in {"old api", "unused"}},
        )
        self.assertEqual(live.items, original.items)
        details = [f["detail"] for f in applied["findings"]]
        for name, number in (
            ("open issue", 1),
            ("closed issue", 2),
            ("open PR", 3),
            ("closed PR", 4),
            ("component", 4),
        ):
            self.assertTrue(any(repr(name) in d and f"#{number}" in d for d in details), details)
        for name in ("P1", "P2"):
            self.assertTrue(
                any(repr(name) in d and "scoped approval" in d for d in details), details
            )
        self.assertTrue(any("'ready'" in d and "archived" in d for d in details), details)

    def test_unscoped_prune_revalidates_references_and_definition_including_dry_run(self):
        cfg = {
            "managed": [label("ready")],
            "renames": {"old api": "ready"},
            "keep": [],
            "repo_local": {},
        }
        for dry_run in (False, True):
            for name, drift in (
                ("old, odd", "new ref"),
                ("old api", "new ref"),
                ("stray", "replaced ID"),
                ("stray", "metadata changed"),
                ("stray", "archived"),
                ("stray", "missing"),
            ):
                with self.subTest(dry_run=dry_run, name=name, drift=drift):
                    api = LabelAPI([label("ready"), label(name)], [(4, set(), "closed", True)])

                    def change(api, drift=drift, name=name):
                        if drift == "new ref":
                            api.items[4][0].add(name)
                        elif drift == "replaced ID":
                            api.labels[name]["id"] = 99
                        elif drift == "metadata changed":
                            api.labels[name]["description"] = "New purpose"
                        elif drift == "archived":
                            api.labels[name]["archived_at"] = "2025-01-01T00:00:00Z"
                        else:
                            del api.labels[name]

                    api.after_inventory = change
                    code, report = self.run_aligner(api, cfg, dry_run=dry_run)
                    self.assertEqual(code, 2, report)
                    self.assertEqual(api.writes, [])
                    self.assertEqual(report["changes"], [])
                    self.assertEqual(report["errors"][0]["area"], "labels")
                    expected = (
                        "references changed" if drift == "new ref" else "label definition changed"
                    )
                    self.assertIn(expected, report["errors"][0]["error"])
                    if drift == "new ref":
                        self.assertIn(name, api.items[4][0])
                    if drift != "missing":
                        self.assertIn(name, api.labels)

    def test_unscoped_prune_holds_on_uncertain_issue_reads(self):
        cfg = {"managed": [label("ready")], "renames": {}, "keep": [], "repo_local": {}}
        for read, result in (
            ("initial", (200, {}, {})),
            ("fresh", (403, {"message": "Fixture read failure"}, {})),
            ("fresh", (200, {}, {})),
            (
                "fresh",
                (200, [{"number": 4, "state": "closed", "labels": None, "pull_request": {}}], {}),
            ),
            ("fresh", (200, [], {"Link": '<broken; rel="next"'})),
        ):
            with self.subTest(read=read, result=result):
                api = LabelAPI([label("ready"), label("stray")])
                original_call = api.call

                def call(
                    method,
                    url,
                    body=None,
                    *,
                    retry=True,
                    api=api,
                    read=read,
                    result=result,
                    original_call=original_call,
                ):
                    p = urlsplit(url)
                    if (
                        method == "GET"
                        and p.path == f"{api.BASE}/issues"
                        and ("labels" in parse_qs(p.query)) == (read == "fresh")
                    ):
                        return result
                    return original_call(method, url, body, retry=retry)

                with patch.object(api, "call", side_effect=call):
                    code, report = self.run_aligner(api, cfg)
                self.assertEqual(code, 2, report)
                self.assertEqual(api.writes, [])
                self.assertEqual(report["changes"], [])
                self.assertEqual(report["errors"][0]["area"], "labels")
                self.assertIn("stray", api.labels)

    def test_prune_rechecks_every_ref_including_closed_prs_and_comma_labels(self):
        cfg = {"managed": [label("ready")], "renames": {}, "keep": [], "repo_local": {}}
        api = LabelAPI([label("ready"), label("old, odd")], [(4, set(), "closed", True)])
        api.after_inventory = lambda api: api.items[4][0].add("old, odd")
        al = self.run_label_migration(api, cfg)
        self.assertEqual(api.items[4][0], {"old, odd"})
        self.assertEqual(api.writes, [])
        self.assertIn("references changed", al.errors[0]["error"])

    def test_rename_rechecks_refs_and_target_absence(self):
        cfg = {
            "managed": [label("ready")],
            "renames": {"old": "ready"},
            "keep": [],
            "repo_local": {},
        }
        for drift in ("reopened", "new target"):
            with self.subTest(drift=drift):
                api = LabelAPI([label("old")], [(1, {"old"}, "closed", False)])

                def change(api, drift=drift):
                    if drift == "reopened":
                        api.items[1] = ({"old"}, "open", False)
                    else:
                        api.labels["ready"] = dict(label("ready"), id=99)

                api.after_inventory = change
                al = self.run_label_migration(api, cfg)
                self.assertEqual(api.writes, [])
                self.assertEqual(api.items[1][0], {"old"})
                self.assertTrue(al.errors, drift)

    def test_merge_rechecks_refs_and_both_ids_after_confirmed_add(self):
        cfg = {
            "managed": [label("area:api")],
            "renames": {"old": "area:api"},
            "keep": [],
            "repo_local": {},
        }
        for drift in (
            "new source use",
            "lost target use",
            "replaced source",
            "replaced target",
            "archived target",
        ):
            with self.subTest(drift=drift):
                api = LabelAPI(
                    [label("old"), label("area:api")],
                    [
                        (1, {"old"}, "open", False),
                        (2, set(), "closed", True),
                    ],
                )

                def change(api, drift=drift):
                    if drift == "new source use":
                        api.items[2][0].add("old")
                    elif drift == "lost target use":
                        api.items[1][0].remove("area:api")
                    elif drift == "replaced source":
                        api.labels["old"]["id"] = 99
                    elif drift == "replaced target":
                        api.labels["area:api"]["id"] = 99
                    else:
                        api.labels["area:api"]["archived_at"] = "2025-01-01T00:00:00Z"

                api.after_add = change
                al = self.run_label_migration(api, cfg)
                self.assertEqual([w[0] for w in api.writes], ["POST"])
                self.assertIn("old", api.items[1][0])
                self.assertTrue(al.errors, drift)

    def test_destructive_request_is_not_retried_after_a_timeout(self):
        gh = align.GitHub("synthetic", dry_run=False)
        with (
            patch.object(
                align.urllib.request, "urlopen", side_effect=TimeoutError("fixture")
            ) as request,
            patch.object(align.time, "sleep") as delay,
            self.assertRaises(align.ApiError),
        ):
            gh.write("DELETE", f"{LabelAPI.BASE}/labels/old", retry=False)
        request.assert_called_once()
        delay.assert_not_called()

    def test_archived_managed_label_and_archived_rename_are_reported(self):
        archived = "2025-01-01T00:00:00Z"
        cfg = {
            "managed": [label("ready"), label("p1")],
            "renames": {"old status": "ready"},
            "keep": [],
            "repo_local": {},
        }
        api = LabelAPI(
            [
                dict(label("ready"), archived_at=archived),
                dict(label("P1"), archived_at=archived),
                label("old status"),
            ],
            [(1, {"old status", "P1"}, "closed", False)],
        )
        al = self.run_label_migration(api, cfg)
        self.assertEqual(api.writes, [])
        self.assertEqual(api.items[1][0], {"old status", "P1"})
        self.assertEqual(al.errors, [])
        findings = [f["detail"] for f in al.findings if f["kind"] == "label-archived"]
        for name in ("ready", "P1", "old status"):
            self.assertTrue(any(repr(name) in detail for detail in findings), findings)

    def test_unsafe_standard_is_refused_before_accessing_repositories(self):
        api = LabelAPI([label("untouched")])
        for cfg in (
            {"managed": [], "renames": {}, "keep": [], "repo_local": {}},
            {"managed": [label("ready")], "renames": {"old": "typo"}, "keep": [], "repo_local": {}},
            {"managed": [label("ready")], "renames": {}, "keep": ["read*"], "repo_local": {}},
        ):
            with self.subTest(cfg=cfg), contextlib.redirect_stderr(io.StringIO()):
                with patch.object(api, "call", side_effect=AssertionError("unexpected API access")):
                    code, _ = self.run_aligner(api, cfg)
                self.assertEqual(code, 2)
                self.assertEqual(api.writes, [])


class Classify(unittest.TestCase):
    def test_profiles(self):
        plans = {"m7kni": "team", "BroTEK-Solutions": "free", "trustheader": "free"}
        self.assertEqual(align.classify(repo("rknightion/cf2otel"), STD, plans), "oss")
        self.assertEqual(align.classify(repo("BroTEK-Solutions/ha-addons"), STD, plans), "oss")
        self.assertEqual(align.classify(repo("trustheader/trustheader"), STD, plans), "oss")
        self.assertEqual(align.classify(repo("m7kni/portina", "private"), STD, plans), "private")
        self.assertEqual(
            align.classify(repo("rknightion/write-as-rob", "private"), STD, plans),
            "personal-private",
        )
        self.assertEqual(
            align.classify(repo("BroTEK-Solutions/coderabbit", "private"), STD, plans),
            "personal-private",
        )  # Free org: no private rulesets
        scratch = "example/scratch"
        std = dict(STD, owners={"example": {"kind": "org"}}, scratch_repos=[scratch])
        self.assertEqual(
            align.classify(repo(scratch, "private"), std, {"example": "team"}), "scratch"
        )

    def test_skips_forks_and_archived(self):
        self.assertIsNone(align.classify(repo("rknightion/gcx", fork=True), STD, {}))
        self.assertIsNone(
            align.classify(repo("m7kni/control-plane-ts", "private", archived=True), STD, {})
        )


class Allowlist(unittest.TestCase):
    allow = STD["actions_allowlist"]

    def test_repository_pins_are_exact_and_do_not_mutate_the_fleet(self):
        before = copy.deepcopy(STD)
        name = "example/widget"
        pin = f"example/action@{SHA}"
        standard = dict(STD, repository_action_pins={name: [pin]})
        allowed = align.repository_allowlist(standard, name)
        self.assertTrue(align.action_allowed(pin, allowed))
        self.assertTrue(align.action_allowed(f"actions/checkout@{SHA}", allowed))
        self.assertFalse(align.action_allowed("example/action@main", allowed))
        self.assertFalse(
            align.action_allowed(pin, align.repository_allowlist(standard, "other/widget"))
        )
        self.assertEqual(STD, before)
        for invalid in [
            "example/action@*",
            "example/action@v1",  # hygiene-allow: test-pin Reject mutable version tags.
            f"*/action@{SHA}",
        ]:
            with self.assertRaises(ValueError):
                align.repository_allowlist(
                    dict(STD, repository_action_pins={name: [invalid]}), name
                )

    def test_allowed(self):
        for uses in (
            f"actions/checkout@{SHA}",
            f"github/codeql-action/upload-sarif@{SHA}",
            "./.github/actions/x",
            f"rknightion/.github/.github/workflows/zizmor.yml@{SHA}",
            f"rknightion/.github/.github/actions/broker-token@{SHA}",
            f"docker/build-push-action@{SHA}",
            f"home-assistant/actions/hassfest@{SHA}",
        ):
            self.assertTrue(align.action_allowed(uses, self.allow), uses)

    def test_not_allowed(self):
        self.assertNotIn("gitleaks/gitleaks-action@*", self.allow["patterns_allowed"])
        for uses in (
            f"tj-actions/changed-files@{SHA}",  # deliberately blocked
            f"gitleaks/gitleaks-action@{SHA}",  # retired; migrated to secret-scan.yml
            f"home-assistant/actions/other@{SHA}",  # only the listed subpaths
            f"rknightion/gcx/something@{SHA}",  # own owner, but not the .github hub
            "docker://alpine:3",
        ):
            self.assertFalse(align.action_allowed(uses, self.allow), uses)

    def test_uses_parser_ignores_expressions_and_comments(self):
        text = (
            f"steps:\n  - uses: actions/checkout@{SHA} # v6\n  - uses: ${{{{ matrix.a }}}}\n    uses: 'x/y@1'\n"
            "queries:\n  - uses: security-extended\n"
        )
        self.assertEqual(align.uses_in(text), {f"actions/checkout@{SHA}", "x/y@1"})


class NestedActions(unittest.TestCase):
    """A composite action's own `uses:` are gated by the caller's allowlist too."""

    WF = f"rknightion/.github/.github/workflows/ci.yml@{SHA}"
    FILES: ClassVar[dict[str, str]] = {
        f"aquasecurity/trivy-action@{SHA}": f"runs:\n  steps:\n    - uses: aquasecurity/setup-trivy@{SHA}\n    - uses: ./caller-local\n",
        f"aquasecurity/setup-trivy@{SHA}": "runs:\n  using: composite\n",
        WF: "jobs:\n  a:\n    uses: ./.github/workflows/child.yml\n  b:\n    steps:\n      - uses: ./workspace-action\n",
        f"rknightion/.github/.github/workflows/child.yml@{SHA}": f"jobs:\n  a:\n    steps:\n      - uses: deep/one@{SHA}\n",
        f"deep/one@{SHA}": f"runs:\n  steps:\n    - uses: deeper/two@{SHA}\n    - uses: $/sub\n",
        f"deep/one/sub@{SHA}": "runs:\n  using: node24\n",
        f"deeper/two@{SHA}": "runs:\n  using: node24\n",
    }

    def nested_of(self, u):
        return align.uses_in(self.FILES[u]) if u in self.FILES else None

    def test_expands_composites_and_reusables_recursively(self):
        got, unreadable = align.expand_nested(
            {f"aquasecurity/trivy-action@{SHA}", self.WF, "./x"}, self.nested_of
        )
        self.assertEqual(
            got,
            {
                f"aquasecurity/setup-trivy@{SHA}",
                f"rknightion/.github/.github/workflows/child.yml@{SHA}",
                f"deep/one@{SHA}",
                f"deeper/two@{SHA}",
                f"deep/one/sub@{SHA}",
            },
        )
        self.assertEqual(unreadable, set())

    def test_self_repository_syntax_is_own_repo(self):
        self.assertTrue(align.action_allowed("$/.github/actions/setup", STD["actions_allowlist"]))
        self.assertEqual(align.unpinned({"$/.github/actions/setup"}), [])
        self.assertEqual(
            align.expand_nested({"$/.github/actions/setup"}, self.nested_of), (set(), set())
        )

    def test_unreadable_is_reported_not_assumed_empty(self):
        self.assertEqual(
            align.expand_nested({f"private/thing@{SHA}"}, self.nested_of),
            (set(), {f"private/thing@{SHA}"}),
        )


class Pinning(unittest.TestCase):
    def test_unpinned(self):
        uses = {
            f"actions/checkout@{SHA}",
            "actions/checkout@v6",
            "./local",
            "docker://alpine:3",
            "docker://alpine@sha256:" + "b" * 64,
            "o/r/.github/workflows/x.yml@main",
        }
        self.assertEqual(align.unpinned(uses), ["actions/checkout@v6", "docker://alpine:3"])


class Rulesets(unittest.TestCase):
    def existing_portina_iac(self):
        return {
            "id": 1,
            "name": "main delivery gate",
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
            "bypass_actors": [
                {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "always"},
                {"actor_type": "Integration", "actor_id": 3512185, "bypass_mode": "always"},
            ],
            "rules": [
                {"type": "deletion"},
                {"type": "non_fast_forward"},
                {"type": "required_linear_history"},
                {
                    "type": "pull_request",
                    "parameters": {
                        "allowed_merge_methods": ["squash"],
                        "required_approving_review_count": 0,
                    },
                },
                {
                    "type": "required_status_checks",
                    "parameters": {
                        "strict_required_status_checks_policy": True,
                        "required_status_checks": [{"context": "iac-success"}],
                    },
                },
            ],
        }

    def test_floor_preserves_extras_and_adds_standard(self):
        want = align.reconcile_main_ruleset(self.existing_portina_iac(), True, STD)
        types = [r["type"] for r in want["rules"]]
        self.assertIn("required_linear_history", types)
        self.assertEqual(want["name"], "main delivery gate")
        self.assertTrue(any(a["actor_type"] == "Integration" for a in want["bypass_actors"]))
        rsc = next(r for r in want["rules"] if r["type"] == "required_status_checks")["parameters"]
        self.assertTrue(rsc["strict_required_status_checks_policy"])
        self.assertEqual(
            {c["context"] for c in rsc["required_status_checks"]}, {"iac-success", "ci-success"}
        )
        pr = next(r for r in want["rules"] if r["type"] == "pull_request")["parameters"]
        self.assertEqual(pr["allowed_merge_methods"], ["merge", "squash", "rebase"])

    def test_unattributed_copilot_changes_need_no_extra_approval(self):
        existing = self.existing_portina_iac()
        pr_rule = next(r for r in existing["rules"] if r["type"] == "pull_request")
        pr_rule["parameters"]["require_extra_approval_for_unattributed_changes"] = True
        for start in (existing, None):
            want = align.reconcile_main_ruleset(start, True, STD)
            pr = next(r for r in want["rules"] if r["type"] == "pull_request")["parameters"]
            self.assertIs(pr["require_extra_approval_for_unattributed_changes"], False)

    def test_reconcile_is_idempotent(self):
        once = align.reconcile_main_ruleset(self.existing_portina_iac(), True, STD)
        twice = align.reconcile_main_ruleset(once, True, STD)
        self.assertEqual(align.normalise_ruleset(once), align.normalise_ruleset(twice))

    def test_base_ruleset_has_no_pr_or_check(self):
        want = align.reconcile_main_ruleset(None, False, STD)
        self.assertEqual(sorted(r["type"] for r in want["rules"]), ["deletion", "non_fast_forward"])
        self.assertFalse(align.ruleset_is_gated(want, "ci-success"))

    def test_new_gated_ruleset(self):
        want = align.reconcile_main_ruleset(None, True, STD)
        self.assertTrue(align.ruleset_is_gated(want, "ci-success"))
        self.assertEqual(want["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])
        self.assertEqual(want["bypass_actors"][0]["actor_id"], 5)

    def test_normalise_ignores_order_but_sees_integration_binding(self):
        a = align.reconcile_main_ruleset(None, True, STD)
        b = json.loads(json.dumps(a))
        b["rules"].reverse()
        self.assertEqual(align.normalise_ruleset(a), align.normalise_ruleset(b))
        for r in b["rules"]:
            for c in (r.get("parameters") or {}).get("required_status_checks", []):
                c.pop("integration_id")
        self.assertNotEqual(align.normalise_ruleset(a), align.normalise_ruleset(b))

    def test_unbound_ci_success_gets_bound(self):
        rs = align.reconcile_main_ruleset(None, True, STD)
        for r in rs["rules"]:
            for c in (r.get("parameters") or {}).get("required_status_checks", []):
                c.pop("integration_id")
        again = align.reconcile_main_ruleset(rs, True, STD)
        rsc = next(r for r in again["rules"] if r["type"] == "required_status_checks")["parameters"]
        self.assertEqual(
            rsc["required_status_checks"], [{"context": "ci-success", "integration_id": 15368}]
        )

    def test_existing_other_checks_count_as_gate(self):
        rs = self.existing_portina_iac()
        self.assertEqual(align.required_contexts(rs), ["iac-success"])
        self.assertFalse(align.ruleset_is_gated(rs, "ci-success"))
        want = align.reconcile_main_ruleset(rs, False, STD)  # ci-success never reported: not added
        self.assertEqual(align.required_contexts(want), ["iac-success"])

    def test_default_branch_detection(self):
        self.assertTrue(align.is_default_branch_ruleset(self.existing_portina_iac(), "main"))
        self.assertFalse(
            align.is_default_branch_ruleset(
                {"target": "tag", "conditions": {"ref_name": {"include": ["refs/heads/main"]}}},
                "main",
            )
        )


class FakeGH:
    def __init__(self, rulesets=None, loopmd=None, loopmd_status=None):
        self.writes = []
        self.rulesets = rulesets or []
        self.loopmd, self.loopmd_status = loopmd, loopmd_status

    def write(self, method, path, body=None, ok=None):
        self.writes.append((method, path, body))

    def paginate(self, path, key=None):
        return [{"id": r["id"]} for r in self.rulesets]

    def get(self, path, ok=(200,)):
        rid = int(path.rsplit("/", 1)[1])
        return 200, json.loads(json.dumps(next(r for r in self.rulesets if r["id"] == rid)))

    def call(self, method, path, body=None, raw_url=None):
        if path.endswith("/contents/LOOP.md"):
            if self.loopmd_status:
                return self.loopmd_status, {"message": "boom"}, {}
            if self.loopmd is None:
                return 404, {"message": "Not Found"}, {}
            return (
                200,
                {"encoding": "base64", "content": base64.b64encode(self.loopmd.encode()).decode()},
                {},
            )
        return 404, None, {}  # no release-please-config.json

    def graphql(self, query, variables, write=False):  # no check run has reported anywhere
        return {"repository": {"defaultBranchRef": None, "pullRequests": {"nodes": []}}}


LOOPMD = "# Loop: x\ntier: guarded\ngate: just check\ntracker: github\nlanding: pr\n\n## Queue\n"
ADMIN = {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "always"}
APP = {"actor_type": "Integration", "actor_id": 3512185, "bypass_mode": "always"}


def base_main(rid=10, bypass=(ADMIN,)):
    return {
        "id": rid,
        "name": "main",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [dict(a) for a in bypass],
        "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
    }


def tracker_gate(rid=20, bypass=()):
    return {
        "id": rid,
        "name": "pr only",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [dict(a) for a in bypass],
        "rules": [
            {
                "type": "pull_request",
                "parameters": {
                    "allowed_merge_methods": ["merge", "squash", "rebase"],
                    "required_approving_review_count": 0,
                    "require_extra_approval_for_unattributed_changes": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [{"context": "ci-success", "integration_id": 15368}],
                },
            },
        ],
    }


class WithoutTrackerPrBypass(unittest.TestCase):
    """Pins the writer and history-rule handling that predates rulesets.tracker_bypass_actors, so
    these tests run without it; TrackerPrBypass covers it on the same layouts."""

    def setUp(self):
        saved = STD["rulesets"].pop("tracker_bypass_actors", None)
        if saved is not None:
            self.addCleanup(STD["rulesets"].__setitem__, "tracker_bypass_actors", saved)


META = "pr-metadata-success"
META_BOUND = {"context": META, "integration_id": 15368}


def aligned_gate(rid=20, extra=()):
    """A default-branch gate already at the standard's floor, so any write comes from the metadata check."""
    g = align.reconcile_main_ruleset(tracker_gate(rid), True, STD)
    g["id"] = rid
    rsc = next(r for r in g["rules"] if r["type"] == "required_status_checks")
    rsc["parameters"]["required_status_checks"] += [dict(c) for c in extra]
    return g


def required(body):
    return [
        c
        for r in body["rules"]
        if r["type"] == "required_status_checks"
        for c in r["parameters"]["required_status_checks"]
    ]


class ChecksGH(FakeGH):
    """Answers the two check queries: ci on a default-branch commit or PR head (on), and meta, the
    metadata check from the Actions app, on a pull request head."""

    def __init__(self, rulesets=None, ci=0, meta=0, on="branch"):
        super().__init__(rulesets)
        self.ci, self.meta, self.on, self.queries = ci, meta, on, []

    def graphql(self, query, variables, write=False):
        self.queries.append((query, dict(variables)))
        if "$m" in query:
            commit = {"checkSuites": {"nodes": [{"checkRuns": {"totalCount": self.meta}}]}}
            return {
                "repository": {
                    "pullRequests": {"nodes": [{"commits": {"nodes": [{"commit": commit}]}}]}
                }
            }
        commit = {"checkSuites": {"nodes": [{"ci": {"totalCount": self.ci}}]}}
        history = [commit] if self.on == "branch" else []
        prs = [{"commits": {"nodes": [{"commit": commit}]}}] if self.on == "pr" else []
        return {
            "repository": {
                "defaultBranchRef": {"target": {"history": {"nodes": history}}},
                "pullRequests": {"nodes": prs},
            }
        }


class MetadataCheck(unittest.TestCase):
    """pr-metadata-success joins ci-success as a floor once it has reported from the Actions app."""

    def run_rulesets(self, gh, meta=None, ci=None):
        al = align.Aligner(gh, STD, sweep=False)
        if ci is not None:
            al.ci_success_reported = lambda full: ci
        if meta is not None:
            al.metadata_reported = meta if callable(meta) else (lambda full: meta)
        gate = al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        return al, gate

    def puts(self, gh):
        return [w for w in gh.writes if w[0] in ("PUT", "POST")]

    def test_shipped_standard_names_the_metadata_check(self):
        self.assertEqual(STD["required_check"].get("metadata"), {"context": META})
        self.assertNotIn("expansion", STD["required_check"])

    def test_added_when_gated_and_reported(self):
        gh = FakeGH(rulesets=[aligned_gate()])
        al, gate = self.run_rulesets(gh, meta=True)
        self.assertEqual(gate, "ci")
        [(method, path, body)] = self.puts(gh)
        self.assertEqual((method, path), ("PUT", "/repos/rknightion/x/rulesets/20"))
        self.assertIn(META_BOUND, required(body))
        self.assertIn({"context": "ci-success", "integration_id": 15368}, required(body))
        [change] = al.changes
        self.assertIn("added required check pr-metadata-success", change["detail"])
        self.assertEqual(al.findings, [])

    def test_not_added_when_not_reported(self):
        gh = FakeGH(rulesets=[aligned_gate()])
        al, gate = self.run_rulesets(gh, meta=False)
        self.assertEqual(gate, "ci")
        self.assertEqual(self.puts(gh), [])
        self.assertEqual((al.changes, al.findings), ([], []))

    def test_not_added_when_the_ruleset_is_base(self):
        gh = ChecksGH(rulesets=[base_main()], ci=0, meta=1)  # reported, but ci-success never has
        al, gate = self.run_rulesets(gh)
        self.assertEqual(gate, "none")
        self.assertEqual(len(gh.queries), 1)
        for _, _, body in self.puts(gh):
            self.assertNotIn(META, [c.get("context") for c in required(body)])
        self.assertFalse(any(META in f["detail"] for f in al.findings))
        base = align.reconcile_main_ruleset(base_main(), False, STD, metadata=True)
        self.assertNotIn("required_status_checks", rule_types(base))

    def test_not_added_to_a_gate_on_other_checks_only(self):
        other = aligned_gate()
        rsc = next(r for r in other["rules"] if r["type"] == "required_status_checks")
        rsc["parameters"]["required_status_checks"] = [
            {"context": "validate-success", "integration_id": 15368}
        ]
        gh = ChecksGH(rulesets=[other], ci=0, meta=1)
        _al, gate = self.run_rulesets(gh)
        self.assertEqual(gate, "other")
        self.assertEqual(self.puts(gh), [])

    def test_existing_entry_is_kept_and_rebound_to_actions(self):
        for stale in ({"context": META, "integration_id": 1}, {"context": META}):
            with self.subTest(stale=stale):
                gh = FakeGH(rulesets=[aligned_gate(extra=[stale])])
                al, _ = self.run_rulesets(
                    gh, meta=lambda full: self.fail("already required; no query needed")
                )
                [(_, _, body)] = self.puts(gh)
                self.assertEqual([c for c in required(body) if c["context"] == META], [META_BOUND])
                self.assertNotIn("added required check", al.changes[0]["detail"])

    def test_never_removed_by_a_later_run(self):
        gh = FakeGH(rulesets=[aligned_gate(extra=[META_BOUND])])
        _al, _ = self.run_rulesets(
            gh, meta=lambda full: self.fail("already required; no query needed")
        )
        self.assertEqual(self.puts(gh), [])
        want = align.reconcile_main_ruleset(aligned_gate(extra=[META_BOUND]), True, STD)
        self.assertIn(META_BOUND, required(want))
        # an unrelated change on a later run still carries it
        drifted = aligned_gate(extra=[META_BOUND])
        drifted["rules"] = [r for r in drifted["rules"] if r["type"] != "deletion"]
        gh = FakeGH(rulesets=[drifted])
        self.run_rulesets(gh, meta=False)
        [(_, _, body)] = self.puts(gh)
        self.assertIn(META_BOUND, required(body))

    def test_metadata_query_reads_actions_suites_on_pull_request_heads(self):
        for on in ("branch", "pr"):
            with self.subTest(on=on):
                gh = ChecksGH(rulesets=[base_main()], ci=1, meta=1, on=on)
                al, gate = self.run_rulesets(gh)
                self.assertEqual(gate, "ci")
                self.assertEqual(len(gh.queries), 2)  # ci-success, then the metadata check
                query, variables = gh.queries[1]
                self.assertEqual((variables["m"], variables["a"]), (META, 15368))
                flat = "".join(query.split())
                self.assertIn("checkSuites(first:50,filterBy:{appId:$a})", flat)
                self.assertIn("checkRuns(first:1,filterBy:{checkName:$m})", flat)
                self.assertNotIn(
                    "defaultBranchRef", flat
                )  # the metadata workflow runs on pull requests only
                [(_, _, body)] = self.puts(gh)
                self.assertIn(META_BOUND, required(body))
                self.assertIn("added required check pr-metadata-success", al.changes[0]["detail"])

    def test_metadata_found_when_the_combined_query_hits_github_limits(self):
        # Busy public repos exceed GraphQL resource limits on the full lookback, and the fallback
        # reads ten check suites a commit. Their pull request heads carry more than ten suites from
        # other apps, so the metadata check sat past the cut and was never seen (24 Nov 2026).
        class Busy(FakeGH):
            def __init__(self, rulesets):
                super().__init__(rulesets)
                self.queries = []

            def graphql(self, query, variables, write=False):
                self.queries.append((query, dict(variables)))
                if variables.get("s") == 20:
                    raise align.ApiError(
                        "POST", "/graphql#limits", 200, {"message": "Resource limits exceeded"}
                    )
                if "appId:$a" in "".join(query.split()) and "checkSuites(first:50" in "".join(
                    query.split()
                ):
                    commit = {"checkSuites": {"nodes": [{"checkRuns": {"totalCount": 1}}]}}
                    return {
                        "repository": {
                            "pullRequests": {
                                "nodes": [{"commits": {"nodes": [{"commit": commit}]}}]
                            }
                        }
                    }
                others = [
                    {"ci": {"totalCount": 0}, "meta": {"totalCount": 0}}
                    for _ in range(variables.get("s", 10))
                ]
                commit = {"checkSuites": {"nodes": others}}
                return {
                    "repository": {
                        "defaultBranchRef": None,
                        "pullRequests": {"nodes": [{"commits": {"nodes": [{"commit": commit}]}}]},
                    }
                }

        gh = Busy(rulesets=[aligned_gate()])
        al = align.Aligner(gh, STD, sweep=False)
        al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        self.assertIn(META_BOUND, required(self.puts(gh)[0][2]))
        self.assertEqual(al.errors, [])

    def test_gated_ruleset_costs_one_query_only_when_the_check_is_missing(self):
        gh = ChecksGH(rulesets=[aligned_gate()], ci=1, meta=1)
        al = align.Aligner(gh, STD, sweep=False)
        al.ci_success_reported = lambda full: self.fail(
            "gate found in rulesets; no ci-success query needed"
        )
        al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        self.assertEqual(len(gh.queries), 1)
        self.assertIn(META_BOUND, required(self.puts(gh)[0][2]))
        gh = ChecksGH(rulesets=[aligned_gate(extra=[META_BOUND])], ci=1, meta=1)
        al = align.Aligner(gh, STD, sweep=False)
        al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        self.assertEqual(gh.queries, [])

    def test_a_failed_query_holds_only_the_metadata_check(self):
        class Down(FakeGH):
            def graphql(self, query, variables, write=False):
                raise align.ApiError("POST", "/graphql", 502, {"message": "bad gateway"})

        drifted = aligned_gate()
        drifted["rules"] = [r for r in drifted["rules"] if r["type"] != "deletion"]
        gh = Down(rulesets=[drifted])
        al = align.Aligner(gh, STD, sweep=False)
        gate = al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        self.assertEqual(gate, "ci")
        [(_, _, body)] = self.puts(gh)
        self.assertIn("deletion", rule_types(body))  # the rest of the floor still applied
        self.assertNotIn(META, [c["context"] for c in required(body)])
        self.assertEqual(
            [(e["scope"], e["area"]) for e in al.errors], [("rknightion/x", "rulesets")]
        )

    def test_new_ruleset_says_it_added_the_check(self):
        gh = ChecksGH(rulesets=[], ci=1, meta=1)
        al, _gate = self.run_rulesets(gh)
        [(method, _, body)] = self.puts(gh)
        self.assertEqual(method, "POST")
        self.assertIn(META_BOUND, required(body))
        self.assertIn("added required check pr-metadata-success", al.changes[0]["detail"])

    def test_standard_validation_rejects_a_bad_metadata_key(self):
        bad = [
            ("metadata", "pr-metadata-success"),
            ("metadata", {}),
            ("metadata", {"context": META, "workflow": ".github/workflows/pr-metadata.yml"}),
            ("metadata", {"context": "PR metadata"}),
            ("metadata", {"context": "ci-success"}),
            ("metadata", {"context": ""}),
            (
                "expansion",
                {"context": META, "workflow": ".github/workflows/pr-metadata.yml", "repos": []},
            ),
        ]
        for key, value in bad:
            with self.subTest(key=key, value=value):
                std = json.loads(json.dumps(STD))
                std["required_check"].pop("expansion", None)
                std["required_check"][key] = value
                with self.assertRaises(ValueError):
                    align.validate_standard(std)
        std = json.loads(json.dumps(STD))
        std["required_check"].pop("expansion", None)
        std["required_check"]["metadata"] = {"context": META}
        std["required_check"]["integration_id"] = 1
        with self.assertRaises(ValueError):
            align.validate_standard(std)

    def test_the_manual_expansion_mode_is_gone(self):
        import subprocess
        import sys

        out = subprocess.run(
            [
                sys.executable,
                os.path.join(HERE, "align-repo-settings.py"),
                "--expand-required-check-only",
                "--dry-run",
                "--repo",
                "rknightion/x",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
            env={"PATH": os.environ.get("PATH", "")},
        )
        self.assertEqual(out.returncode, 2)
        self.assertIn("unrecognized arguments: --expand-required-check-only", out.stderr)


class LoopMd(unittest.TestCase):
    def test_reads_the_opening_keys_only(self):
        self.assertEqual(align.loopmd_tracker(LOOPMD), "github")
        self.assertEqual(align.loopmd_tracker("# Loop: x\ngate: just check\n"), "github")
        self.assertEqual(align.loopmd_tracker(None), "github")
        self.assertEqual(align.loopmd_tracker("# Loop: x\n## Notes\ntracker: other\n"), "github")
        self.assertEqual(align.loopmd_tracker("# Loop: x\n```\ntracker: other\n```\n"), "github")
        # the first occurrence of a key wins
        self.assertEqual(
            align.loopmd_tracker("# Loop: x\ntracker: other\ntracker: github\n"), "other"
        )
        # a fence closes only on the marker that opened it (loop-lint numbered())
        self.assertEqual(align.loopmd_tracker("# L\n```\n~~~\ntracker: other\n```\n"), "github")
        self.assertEqual(align.loopmd_tracker("# L\n~~~\n```\n~~~\ntracker: other\n"), "other")


class TrackerRulesets(WithoutTrackerPrBypass):
    def test_reconcile_removes_standard_bypass_keeps_others(self):
        rs = base_main(bypass=(ADMIN, APP))
        want = align.reconcile_main_ruleset(rs, True, STD, tracker=True)
        self.assertEqual(want["bypass_actors"], [APP])
        again = align.reconcile_main_ruleset(want, True, STD, tracker=True)
        self.assertEqual(align.normalise_ruleset(want), align.normalise_ruleset(again))

    def test_new_tracker_ruleset_has_no_bypass(self):
        self.assertEqual(
            align.reconcile_main_ruleset(None, True, STD, tracker=True)["bypass_actors"], []
        )
        self.assertEqual(align.reconcile_main_ruleset(None, True, STD)["bypass_actors"], [ADMIN])

    def test_pick_prefers_active_gated_ruleset(self):
        b, g = base_main(), tracker_gate()
        self.assertIs(align.pick_main_ruleset([b, g], "ci-success", "main"), g)
        g["enforcement"] = "evaluate"
        self.assertIs(align.pick_main_ruleset([b, g], "ci-success", "main"), b)
        self.assertIsNone(align.pick_main_ruleset([], "ci-success", "main"))

    def run_rulesets(self, gh, full="rknightion/x"):
        al = align.Aligner(gh, STD, sweep=False)
        al.ci_success_reported = lambda full: self.fail("gate found in rulesets; no GraphQL needed")
        gate = al.align_rulesets(repo(full), STD["profiles"]["oss"])
        return al, gate

    def test_tracker_repo_loses_admin_bypass_everywhere(self):
        gh = FakeGH([base_main(), tracker_gate()], loopmd=LOOPMD)
        al, gate = self.run_rulesets(gh)
        self.assertEqual(gate, "ci")
        puts = {p.rsplit("/", 1)[1]: b for m, p, b in gh.writes if m == "PUT"}
        self.assertEqual(puts["10"]["bypass_actors"], [])  # the aligner's old base ruleset
        self.assertEqual(puts["20"]["bypass_actors"], [])  # the gate: admin bypass not added
        rsc = [r for r in puts["20"]["rules"] if r["type"] == "required_status_checks"]
        self.assertEqual(len(rsc), 1)
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])

    def test_tracker_repo_reports_other_bypass(self):
        gh = FakeGH([tracker_gate(bypass=(ADMIN, APP))], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [APP])
        self.assertEqual([f["kind"] for f in al.findings], ["tracker-bypass"])

    def test_repo_without_loopmd_never_adds_bypass_to_a_second_gate(self):
        # Migration step 3 made a no-bypass PR ruleset before LOOP.md flips: it must stay no-bypass.
        gh = FakeGH([base_main(), tracker_gate()])  # no LOOP.md
        _al, gate = self.run_rulesets(gh)
        self.assertEqual(gate, "ci")  # the second ruleset's gate is seen, so auto-merge stays on
        for _m, p, b in gh.writes:
            self.assertNotEqual(
                p, "/repos/rknightion/x/rulesets/10"
            )  # the base ruleset is left alone
            self.assertEqual(b["bypass_actors"], [], p)

    def test_unowned_gate_without_admin_bypass_does_not_gain_a_pr_rule(self):
        full = "example/widget"
        for other_name, other_enforcement in (("integrity", "active"), ("main", "disabled")):
            with self.subTest(other_name=other_name):
                other = dict(base_main(), name=other_name, enforcement=other_enforcement)
                target = tracker_gate()
                target["rules"] = [r for r in target["rules"] if r["type"] != "pull_request"]
                gh = FakeGH([other, target])  # no LOOP.md
                al, gate = self.run_rulesets(gh, full)
                self.assertEqual(gate, "ci")
                [(method, path, body)] = gh.writes
                self.assertEqual((method, path), ("PUT", f"/repos/{full}/rulesets/20"))
                self.assertNotIn("pull_request", rule_types(body))
                self.assertEqual(body["bypass_actors"], [])
                (finding,) = al.findings
                self.assertEqual((finding["scope"], finding["kind"]), (full, "ruleset-pr-held"))
                self.assertIn(target["name"], finding["detail"])

    def test_single_ruleset_keeps_todays_floor(self):  # AC5: a repo's only ruleset gets the bypass
        rs = tracker_gate()
        rs["name"] = "main delivery gate"
        gh = FakeGH([rs])
        self.run_rulesets(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [ADMIN])

    def test_reconcile_only_default_branch_rulesets(self):
        full = "example/widget"
        rulesets_path = f"/repos/{full}/rulesets"
        for include, exclude, expected_write, expected_gate in (
            (["refs/heads/trunk"], [], ("PUT", f"{rulesets_path}/20"), "ci"),
            (["~DEFAULT_BRANCH"], ["refs/heads/tr*"], ("POST", rulesets_path), "none"),
        ):
            with self.subTest(include=include, exclude=exclude):
                target = tracker_gate()
                target["conditions"]["ref_name"] = {"include": include, "exclude": exclude}
                gh = FakeGH([target])
                al = align.Aligner(gh, STD, sweep=False)
                gate = al.align_rulesets(repo(full, default_branch="trunk"), STD["profiles"]["oss"])
                [(method, path, body)] = gh.writes
                self.assertEqual((method, path), expected_write)
                self.assertEqual(gate, expected_gate)
                if method == "PUT":
                    self.assertEqual(body["conditions"], target["conditions"])

    def test_loopmd_without_a_tracker_key_is_a_tracker_repo(self):
        gh = FakeGH([tracker_gate()], loopmd="# Loop: x\nlanding: pr\n")
        al, _ = self.run_rulesets(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [])
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])

    def test_loopmd_naming_another_tracker_keeps_the_bypass(self):
        gh = FakeGH([tracker_gate()], loopmd="# Loop: x\ntracker: other\n")
        self.run_rulesets(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [ADMIN])

    def test_two_gates_still_get_the_full_floor(self):
        a, b = tracker_gate(20), tracker_gate(30)
        a["name"] = "main"
        a["rules"] = [r for r in a["rules"] if r["type"] != "pull_request"]
        for r in a["rules"] + b["rules"]:
            for c in (r.get("parameters") or {}).get("required_status_checks", []):
                c.pop("integration_id")
        gh = FakeGH([a, b])
        _, gate = self.run_rulesets(gh)
        self.assertEqual(gate, "ci")
        put = next(body for m, p, body in gh.writes if p.endswith("/20"))
        self.assertIn("pull_request", [r["type"] for r in put["rules"]])
        rsc = next(r for r in put["rules"] if r["type"] == "required_status_checks")["parameters"]
        self.assertEqual(
            rsc["required_status_checks"], [{"context": "ci-success", "integration_id": 15368}]
        )

    def test_pick_never_prefers_a_disabled_named_ruleset(self):
        protect, main = base_main(1), base_main(2)
        protect["name"], main["enforcement"] = "protect", "disabled"
        self.assertIs(align.pick_main_ruleset([protect, main], "ci-success", "main"), protect)
        main["enforcement"] = "active"
        self.assertIs(align.pick_main_ruleset([protect, main], "ci-success", "main"), main)

    def test_pick_with_nothing_active_keeps_the_first(self):  # unchanged from before the pick order
        first, main = base_main(1), tracker_gate(2)
        first["name"] = "protect"
        first["enforcement"] = main["enforcement"] = "disabled"
        main["name"] = "main"
        self.assertIs(align.pick_main_ruleset([first, main], "ci-success", "main"), first)

    def test_pick_prefers_the_gated_main_among_gates(self):
        other, main = tracker_gate(1), tracker_gate(2)
        main["name"] = "main"
        self.assertIs(align.pick_main_ruleset([other, main], "ci-success", "main"), main)

    def test_unexpected_loopmd_body_stops_before_any_write(self):
        gh = FakeGH([tracker_gate()], loopmd="x")
        gh.call = lambda method, path, body=None, raw_url=None: (
            200,
            {"encoding": "none", "content": ""},
            {},
        )
        with self.assertRaises(align.ApiError):
            align.Aligner(gh, STD, sweep=False).align_rulesets(
                repo("rknightion/x"), STD["profiles"]["oss"]
            )
        self.assertEqual(gh.writes, [])

    def test_unreadable_loopmd_stops_before_any_write(self):
        gh = FakeGH([tracker_gate()], loopmd_status=500)
        al = align.Aligner(gh, STD, sweep=False)
        with self.assertRaises(align.ApiError):
            al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        self.assertEqual(gh.writes, [])


LISTED = "m7kni/gc-gitsync-m7kni"
BROKER = {"actor_type": "Integration", "actor_id": 4520356, "bypass_mode": "always"}
GITSYNC = {"actor_type": "Integration", "actor_id": 3512185, "bypass_mode": "always"}
OTHER_APP = {"actor_type": "Integration", "actor_id": 999, "bypass_mode": "always"}
RENOVATE = {"actor_type": "Integration", "actor_id": 3107245, "bypass_mode": "always"}
AWSINFRA = "m7kni/rkps-awsinfra"
HISTORY_RULES = {"deletion", "non_fast_forward"}


def actor_keys(actors):
    return sorted((a["actor_type"], a["actor_id"], a["bypass_mode"]) for a in actors)


def rule_types(rs):
    return {r["type"] for r in rs.get("rules") or []}


def history_ruleset(rid=40, bypass=(), enforcement="active"):
    return {
        "id": rid,
        "name": STD["rulesets"]["history_name"],
        "target": "branch",
        "enforcement": enforcement,
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [dict(a) for a in bypass],
        "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
    }


class TrackerBypassFixture:
    """Shared offline ruleset fixtures, without test cases of their own."""

    def run_rulesets(self, gh, full, default_branch="main", *, std=None):
        std = STD if std is None else std
        al = align.Aligner(gh, std, sweep=False)
        al.ci_success_reported = lambda full: False  # gc-gitsync-m7kni has no CI: a base ruleset
        gate = al.align_rulesets(
            repo(full, "private", default_branch=default_branch), std["profiles"]["private"]
        )
        return al, gate

    def puts_by_id(self, gh):
        return {p.rsplit("/", 1)[1]: b for m, p, b in gh.writes if m == "PUT"}

    def kinds(self, al):
        return [f["kind"] for f in al.findings if f["kind"] != "needs-aggregator"]


class TrackerBypassAllow(TrackerBypassFixture, WithoutTrackerPrBypass):
    """Per-repo machine writers that keep pushing straight to main on a tracker repo.

    A bypass covers a whole ruleset, so the writers may only sit on rulesets without deletion or
    non_fast_forward; those two rules move to a companion ruleset that nobody bypasses."""

    def test_history_covered_only_for_exactly_the_default_branch(self):
        def rs(include, exclude=()):
            return {
                "target": "branch",
                "conditions": {"ref_name": {"include": list(include), "exclude": list(exclude)}},
            }

        self.assertTrue(align.history_covered(rs(["~DEFAULT_BRANCH"]), "main"))
        self.assertTrue(align.history_covered(rs(["refs/heads/main"]), "main"))
        self.assertFalse(
            align.history_covered(rs(["refs/heads/main"]), "trunk")
        )  # not the default branch
        self.assertFalse(
            align.history_covered(rs(["~DEFAULT_BRANCH", "refs/heads/release/*"]), "main")
        )
        self.assertFalse(align.history_covered(rs(["~ALL"]), "main"))
        self.assertFalse(align.history_covered(rs([]), "main"))
        self.assertFalse(
            align.history_covered(rs(["~DEFAULT_BRANCH", ["odd"]]), "main")
        )  # never raises
        self.assertFalse(
            align.history_covered(
                {"target": "tag", "conditions": rs(["~DEFAULT_BRANCH"])["conditions"]}, "main"
            )
        )

    def split_main(self):
        """A gated `main` on exactly the default branch, already split: the standard's target."""
        main = tracker_gate(10, bypass=(BROKER, GITSYNC))
        main["name"] = "main"
        return main

    def test_wider_gate_with_history_rules_is_reported_not_split(self):
        gate = tracker_gate()
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gate["rules"].append({"type": "non_fast_forward"})
        gh = FakeGH([self.split_main(), gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        self.assertEqual(self.puts_by_id(gh), {})  # history rules stay, writers not added
        self.assertEqual(self.kinds(al), ["tracker-bypass-allow-conflict"])
        self.assertIn("pr only", al.findings[-1]["detail"])

    def test_wider_main_is_reported_not_split(self):  # the standard's target always keeps its floor
        gate = tracker_gate()
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        put = self.puts_by_id(gh)["20"]
        self.assertLessEqual(HISTORY_RULES, rule_types(put))
        self.assertEqual(put["bypass_actors"], [])
        self.assertEqual(self.kinds(al), ["tracker-bypass-allow-conflict"])
        self.assert_writers_never_exempt_from_history(gh)

    def test_wider_ruleset_with_only_history_rules_is_left_alone(self):
        wide = base_main(30, bypass=())
        wide["name"] = "protect all"
        wide["conditions"]["ref_name"]["include"] = ["~DEFAULT_BRANCH", "refs/heads/release/*"]
        main = self.split_main()  # gated main, already split
        gh = FakeGH([main, wide, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        self.assertEqual([w for w in gh.writes if w[0] in ("PUT", "POST")], [])
        self.assertEqual(self.kinds(al), [])

    def test_wider_gate_without_history_rules_gets_the_writers(self):
        gate = tracker_gate()
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([self.split_main(), gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        put = self.puts_by_id(gh)["20"]
        self.assertEqual(actor_keys(put["bypass_actors"]), actor_keys([BROKER, GITSYNC]))
        self.assertEqual(put["conditions"], gate["conditions"])
        self.assertEqual(self.kinds(al), [])

    def test_main_on_a_non_default_named_branch_keeps_its_history_rules(self):
        main = tracker_gate(10)
        main["name"] = "main"
        main["conditions"]["ref_name"]["include"] = ["refs/heads/main"]
        main["rules"] += [{"type": "deletion"}, {"type": "non_fast_forward"}]
        gh = FakeGH([main, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED, default_branch="trunk")
        self.assertNotIn("10", self.puts_by_id(gh))  # a rule for a different branch
        self.assertEqual(self.kinds(al), [])
        self.assert_writers_never_exempt_from_history(gh)

    def test_foreign_history_named_ruleset_is_reported_and_untouched(self):
        for foreign in (
            {"target": "tag"},
            {"include": ["~DEFAULT_BRANCH", "refs/heads/release/*"]},
            {"exclude": ["refs/heads/main"]},
        ):
            hist = history_ruleset(bypass=(ADMIN,))
            if "target" in foreign:
                hist["target"] = foreign["target"]
            elif "include" in foreign:
                hist["conditions"]["ref_name"]["include"] = foreign["include"]
            else:
                hist["conditions"]["ref_name"]["exclude"] = foreign["exclude"]
            gate = tracker_gate()
            gate["name"] = "main"
            gate["rules"].append({"type": "deletion"})
            gh = FakeGH([gate, hist], loopmd=LOOPMD)
            al, _ = self.run_rulesets(gh, LISTED)
            hput = self.puts_by_id(gh).get("40")
            if "target" in foreign or "exclude" in foreign:
                self.assertIsNone(hput, foreign)  # not a default-branch ruleset: never touched
            else:  # still a default-branch ruleset: the ordinary tracker treatment, never adopted
                self.assertEqual(hput["bypass_actors"], [], foreign)
                self.assertEqual(hput["conditions"], hist["conditions"], foreign)
                self.assertEqual(rule_types(hput), HISTORY_RULES, foreign)
            self.assertFalse(
                [w for w in gh.writes if w[0] == "POST"], foreign
            )  # no second companion
            put = self.puts_by_id(gh)["20"]
            self.assertLessEqual(HISTORY_RULES, rule_types(put), foreign)  # nothing moved off
            self.assertFalse(
                any(align.same_actor(a, BROKER) for a in put["bypass_actors"]), foreign
            )
            self.assertIn("tracker-history-ruleset", self.kinds(al), foreign)
            self.assertIn("tracker-bypass-allow-conflict", self.kinds(al), foreign)
            self.assert_writers_never_exempt_from_history(gh)

    def assert_writers_never_exempt_from_history(self, gh):
        for m, p, b in gh.writes:
            if b is None or m not in ("PUT", "POST"):
                continue
            if rule_types(b) & HISTORY_RULES:
                self.assertFalse(
                    [
                        a
                        for a in b["bypass_actors"]
                        if align.is_standard_bypass(a, STD)
                        or any(align.same_actor(a, w) for w in (BROKER, GITSYNC))
                    ],
                    p,
                )

    def test_foreign_history_named_ruleset_still_reports_unlisted_actors(self):
        hist = history_ruleset(bypass=(ADMIN, OTHER_APP))
        hist["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([self.split_main(), hist], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        self.assertEqual(self.puts_by_id(gh)["40"]["bypass_actors"], [OTHER_APP])
        self.assertIn("tracker-history-ruleset", self.kinds(al))
        (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass"]
        self.assertIn("Integration:999", f["detail"])

    def test_conflict_reports_allowed_writers_already_bypassing_it(self):
        gate = tracker_gate(bypass=(GITSYNC,))
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gate["rules"].append({"type": "deletion"})
        gh = FakeGH([self.split_main(), gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass-allow-conflict"]
        self.assertIn("Integration:3512185", f["detail"])
        self.assertNotIn("Integration:4520356", f["detail"])

    def test_conflict_on_the_main_target_reports_writers_already_there(self):
        gate = tracker_gate(bypass=(BROKER,))
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass-allow-conflict"]
        self.assertIn("Integration:4520356", f["detail"])

    def writes_by_name(self, gh):
        return {b["name"]: (m, p, b) for m, p, b in gh.writes if m in ("PUT", "POST")}

    def test_standard_lists_the_machine_writers(self):
        allow = STD["rulesets"]["tracker_bypass_allow"]
        self.assertEqual(actor_keys(allow[LISTED]), actor_keys([BROKER, GITSYNC]))
        self.assertEqual(actor_keys(allow[AWSINFRA]), actor_keys([ADMIN, RENOVATE, BROKER]))
        direct = STD["rulesets"]["tracker_bypass_allow_admin"]
        self.assertNotIn(LISTED, direct)
        self.assertIn(AWSINFRA, direct)
        self.assertEqual(direct, sorted(set(direct)))
        self.assertIn("m7kni/rob-knight-com-site", direct)  # the direct-to-main list
        for full in direct:  # each direct-to-main repo keeps its owner's admin push
            self.assertIn(actor_keys([ADMIN])[0], actor_keys(allow[full]), full)
        self.assertNotEqual(STD["rulesets"]["history_name"], STD["rulesets"]["main_name"])
        for full, actors in allow.items():
            self.assertIn(full.split("/")[0], STD["owners"], full)
            for a in actors:
                if full not in STD["rulesets"]["tracker_bypass_allow_admin"]:
                    self.assertFalse(
                        align.is_standard_bypass(a, STD), full
                    )  # admin only where flagged
                self.assertEqual(set(a), {"actor_type", "actor_id", "bypass_mode"}, full)

    def test_reconcile_adds_allowed_moves_history_rules_and_removes_admin(self):
        rs = base_main(bypass=(ADMIN,))
        want = align.reconcile_main_ruleset(rs, True, STD, tracker=True, allow=[BROKER, GITSYNC])
        self.assertEqual(actor_keys(want["bypass_actors"]), actor_keys([BROKER, GITSYNC]))
        self.assertFalse(rule_types(want) & HISTORY_RULES)
        again = align.reconcile_main_ruleset(want, True, STD, tracker=True, allow=[BROKER, GITSYNC])
        self.assertEqual(align.normalise_ruleset(want), align.normalise_ruleset(again))

    def test_reconcile_without_allow_keeps_the_history_floor(self):
        want = align.reconcile_main_ruleset(base_main(bypass=(ADMIN,)), True, STD, tracker=True)
        self.assertEqual(want["bypass_actors"], [])
        self.assertLessEqual(HISTORY_RULES, rule_types(want))

    def test_reconcile_corrects_an_allowed_actors_mode(self):
        rs = base_main(bypass=(dict(GITSYNC, bypass_mode="pull_request"),))
        want = align.reconcile_main_ruleset(rs, True, STD, tracker=True, allow=[GITSYNC])
        self.assertEqual(want["bypass_actors"], [GITSYNC])

    def test_pure_history_main_needs_no_companion(self):  # gc-gitsync-m7kni today: no CI, base main
        gh = FakeGH([base_main(bypass=(ADMIN,))], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        (w,) = [(m, p, b) for m, p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual(w[0], "PUT")
        self.assertEqual(w[2]["bypass_actors"], [])  # binds everyone, writers included
        self.assertLessEqual(HISTORY_RULES, rule_types(w[2]))  # and keeps the history rules
        self.assertEqual(self.kinds(al), [])

    def test_skip_ruleset_drops_allowed_writers_exempt_from_its_history(self):
        gh = FakeGH([base_main(bypass=(ADMIN, GITSYNC))], loopmd=LOOPMD)
        self.run_rulesets(gh, LISTED)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [])
        self.assert_writers_never_exempt_from_history(gh)

    def test_listed_tracker_repo_gets_a_no_bypass_history_ruleset_first(self):
        main = tracker_gate(10, bypass=(ADMIN,))
        main["name"] = "main"
        main["rules"] += [{"type": "deletion"}, {"type": "non_fast_forward"}]
        gh = FakeGH([main], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        writes = [(m, p, b) for m, p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual(
            [(m, b["name"]) for m, _p, b in writes],
            [("POST", STD["rulesets"]["history_name"]), ("PUT", "main")],
        )  # protect, then open
        _, _, hist = writes[0]
        self.assertEqual(hist["bypass_actors"], [])
        self.assertEqual(rule_types(hist), HISTORY_RULES)
        self.assertEqual(hist["enforcement"], "active")
        self.assertEqual(hist["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])
        _, _, main = writes[1]
        self.assertEqual(actor_keys(main["bypass_actors"]), actor_keys([BROKER, GITSYNC]))
        self.assertFalse(rule_types(main) & HISTORY_RULES)
        self.assert_writers_never_exempt_from_history(gh)
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])

    def test_listed_tracker_repo_is_idempotent(self):
        main = self.split_main()  # gated main, already split
        gh = FakeGH([main, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        self.assertEqual([w for w in gh.writes if w[0] in ("PUT", "POST")], [])
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])

    def test_history_ruleset_is_restored_to_no_bypass(self):
        main = self.split_main()  # gated main, already split
        hist = history_ruleset(bypass=(ADMIN, GITSYNC), enforcement="disabled")
        hist["rules"] = [{"type": "deletion"}]
        gh = FakeGH([main, hist], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        (put,) = [(p, b) for m, p, b in gh.writes if m == "PUT"]
        self.assertTrue(put[0].endswith("/40"))
        self.assertEqual(put[1]["bypass_actors"], [])
        self.assertEqual(put[1]["enforcement"], "active")
        self.assertEqual(rule_types(put[1]), HISTORY_RULES)
        self.assertEqual(self.kinds(al), [])

    def test_history_named_ruleset_with_other_rules_is_never_adopted(self):
        main = tracker_gate(10, bypass=(GITSYNC, BROKER))
        main["name"] = "main"
        main["rules"] += [{"type": "deletion"}, {"type": "non_fast_forward"}]
        hist = history_ruleset(bypass=(GITSYNC,))
        hist["rules"].append(
            {"type": "pull_request", "parameters": {"required_approving_review_count": 1}}
        )
        gh = FakeGH([main, hist], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        self.assertFalse([w for w in gh.writes if w[0] == "POST"])  # no second companion
        self.assertNotIn("40", self.puts_by_id(gh))  # its rules and bypass untouched
        main_put = self.puts_by_id(gh).get("10")
        self.assertTrue(
            main_put is None or rule_types(main_put) >= HISTORY_RULES
        )  # nothing split onto it
        (f,) = [f for f in al.findings if f["kind"] == "tracker-history-ruleset"]
        self.assertIn("pull_request", f["detail"])
        self.assertIn("tracker-bypass-allow-conflict", self.kinds(al))

    def test_conflict_on_the_main_target_keeps_live_entries_verbatim(self):
        live = dict(GITSYNC, bypass_mode="pull_request")
        gate = tracker_gate(bypass=(live,))
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([gate, history_ruleset()], loopmd=LOOPMD)
        self.run_rulesets(gh, LISTED)
        put = self.puts_by_id(gh)["20"]
        self.assertEqual(put["bypass_actors"], [live])  # not widened to "always", nothing added

    def test_conflict_on_another_ruleset_keeps_live_entries_verbatim(self):
        live = dict(GITSYNC, bypass_mode="pull_request")
        gate = tracker_gate(bypass=(live,))
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gate["rules"].append({"type": "deletion"})
        gh = FakeGH([self.split_main(), gate, history_ruleset()], loopmd=LOOPMD)
        self.run_rulesets(gh, LISTED)
        self.assertNotIn("20", self.puts_by_id(gh))

    def test_ref_patterns_follow_github_path_semantics(self):
        def rs(include, exclude=()):
            return {
                "target": "branch",
                "conditions": {"ref_name": {"include": list(include), "exclude": list(exclude)}},
            }

        hit = align.applies_to_default_branch
        self.assertTrue(hit(rs(["refs/heads/*"]), "main"))
        self.assertTrue(hit(rs(["refs/heads/ma?n"]), "main"))
        self.assertFalse(
            hit(rs(["refs/**"]), "main")
        )  # ** crosses '/' only as a whole '**/' segment
        self.assertTrue(hit(rs(["refs/**/main"]), "main"))
        self.assertTrue(hit(rs(["~ALL"]), "main"))
        self.assertFalse(hit(rs(["refs/*"]), "main"))  # * never crosses '/'
        self.assertFalse(hit(rs(["refs/heads/*"]), "release/1"))
        self.assertFalse(hit(rs(["refs/heads/**"]), "release/1"))
        self.assertTrue(hit(rs(["refs/heads/**/*"]), "release/1"))
        self.assertFalse(
            hit(rs(["refs/heads/[z-a]", 5, None]), "main")
        )  # malformed: no match, no raise
        self.assertFalse(hit(rs(["refs/heads/*"], ["refs/heads/main"]), "main"))
        self.assertFalse(hit(rs(["refs/heads/*"], ["~DEFAULT_BRANCH"]), "main"))
        self.assertFalse(
            hit(rs(["refs/heads/*"], ["refs/heads/main*\\"]), "main")
        )  # GitHub excludes main too
        self.assertFalse(hit({"target": "tag", "conditions": rs(["~ALL"])["conditions"]}, "main"))

    def test_ref_pattern_match_is_ruby_fnmatch_pathname(self):
        # Ruby File.fnmatch(pattern, ref, File::FNM_PATHNAME), as GitHub evaluates ruleset ref patterns.
        ref = "refs/heads/main"
        cases = {
            "refs/**": False,
            "**": False,
            "refs/heads/**/main": True,
            "refs/**/main": True,
            "**/main": True,
            "refs/**/*": True,
            "refs/heads/m***": True,
            "refs/heads/ma?n": True,
            "refs/*": False,
            "refs/heads/*": True,
            "refs/heads/m*": True,
            "*": False,
            "refs/heads/[z-a]": False,
            "refs/heads/[]ain": False,
            "refs/heads/[!]ain": True,
            "refs/heads/[]": False,
            "refs/heads/m[[]in": False,
            "refs/heads/m[a-c]in": True,
            "refs/heads/m[/]in": False,
            "refs/heads/ma\\in": True,
            "refs/heads/m[\\]]in": False,
            "refs/heads/[a-z]*": True,
            "refs/heads/[": False,
            "refs/heads/m[a": False,
            "refs/heads/[!a-z]ain": False,
            "refs/heads/[^n]ain": True,
            "": False,
        }
        for pat, want in cases.items():
            self.assertIs(align.ref_pattern_match(ref, pat), want, pat)
        self.assertIs(align.ref_pattern_match("refs/heads/release/1", "refs/heads/**"), False)
        self.assertIs(align.ref_pattern_match("refs/heads/release/1", "refs/heads/**/1"), True)
        # A trailing backslash escapes nothing and Ruby 3.3/3.4 ignore it (checked against
        # File.fnmatch in ruby:3.3-slim and ruby:3.4-slim): these all match, as GitHub would.
        for pat in ("refs/heads/main*\\", "refs/heads/main\\", "refs/heads/*\\", "refs/heads/m*\\"):
            self.assertIs(align.ref_pattern_match(ref, pat), True, pat)
        self.assertIs(
            align.ref_pattern_match(ref, "refs/heads/main\\*"), False
        )  # escaped star is literal
        # After '**/' a further '/' is a literal empty segment, not skipped (Ruby 3.3).
        self.assertIs(align.ref_pattern_match(ref, "refs/heads/**//main"), False)
        self.assertIs(align.ref_pattern_match(ref, "**//main"), False)
        self.assertIs(align.ref_pattern_match(ref, "refs/heads/**/**/main"), True)
        self.assertIs(
            align.ref_pattern_match("refs/heads/.hidden", "refs/heads/*"), False
        )  # leading period
        self.assertIs(align.ref_pattern_match("refs/heads/.hidden", "refs/heads/.*"), True)
        for bad in (5, None, ["x"]):
            self.assertIs(align.ref_pattern_match(ref, bad), False)

    def test_unexpected_matcher_error_is_a_non_match(self):
        with patch.object(align, "_fnm_segment", side_effect=RuntimeError("fixture")):
            self.assertFalse(align.ref_pattern_match("refs/heads/main", "refs/heads/main"))

    def test_malformed_patterns_never_abort_the_rulesets_pass(self):
        weird = tracker_gate(50)
        weird["name"] = "weird"
        weird["conditions"]["ref_name"]["include"] = [
            "refs/heads/[z-a]",
            "refs/heads/[]ain",
            "[]",
            "[[]",
            7,
        ]
        weird["rules"].append({"parameters": None})  # a rule without a type
        gh = FakeGH([self.split_main(), weird, history_ruleset()], loopmd=LOOPMD)
        _al, _ = self.run_rulesets(gh, LISTED)
        self.assertNotIn("50", self.puts_by_id(gh))

    def test_blocking_ruleset_beyond_the_default_branch_set_is_reported(self):
        for include in (["~ALL"], ["refs/heads/*"]):
            wide = tracker_gate(50)
            wide["name"] = "everything"
            wide["conditions"]["ref_name"]["include"] = include
            gh = FakeGH([self.split_main(), wide, history_ruleset()], loopmd=LOOPMD)
            al, _ = self.run_rulesets(gh, LISTED)
            self.assertNotIn("50", self.puts_by_id(gh), include)
            (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass-allow-unreached"]
            self.assertIn("everything", f["detail"])
            gh = FakeGH(
                [self.split_main(), wide], loopmd=LOOPMD
            )  # an unlisted repo: unchanged, silent
            al, _ = self.run_rulesets(gh, "m7kni/other")
            self.assertFalse(
                [f for f in al.findings if f["kind"] == "tracker-bypass-allow-unreached"]
            )

    def test_listed_tracker_repo_still_reports_an_unlisted_actor(self):
        gh = FakeGH([base_main(bypass=(ADMIN, OTHER_APP))], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(actor_keys(put["bypass_actors"]), actor_keys([OTHER_APP]))  # left in place
        (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass"]
        self.assertIn("Integration:999", f["detail"])
        self.assertNotIn("4520356", f["detail"])
        self.assertNotIn("3512185", f["detail"])

    def test_listed_writers_reach_every_ruleset_that_could_block_a_push(self):
        # A push must clear every active ruleset, so a bypass on one alone would not let it through;
        # history rules leave every bypassable ruleset, so the writers are never exempt from them.
        gate = tracker_gate()
        gate["rules"].append({"type": "non_fast_forward"})
        main = tracker_gate(10)
        main["name"] = "main"
        gh = FakeGH([main, gate], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        puts = {p.rsplit("/", 1)[1]: b for m, p, b in gh.writes if m == "PUT"}
        for rid in ("10", "20"):
            self.assertEqual(
                actor_keys(puts[rid]["bypass_actors"]), actor_keys([BROKER, GITSYNC]), rid
            )
            self.assertFalse(rule_types(puts[rid]) & HISTORY_RULES, rid)
            self.assertIn("pull_request", rule_types(puts[rid]))
        self.assertIn(STD["rulesets"]["history_name"], self.writes_by_name(gh))
        self.assert_writers_never_exempt_from_history(gh)
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])

    def test_allow_list_never_reaches_another_tracker_repo(self):
        gh = FakeGH([base_main(bypass=(ADMIN, GITSYNC))], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, "m7kni/other")
        (put,) = [b for m, _p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual(put["bypass_actors"], [GITSYNC])  # left in place, not added to
        self.assertLessEqual(HISTORY_RULES, rule_types(put))  # no split, no companion
        self.assertEqual(
            [f["kind"] for f in al.findings if f["kind"] == "tracker-bypass"], ["tracker-bypass"]
        )

    def test_listed_repo_before_cutover_keeps_todays_floor(self):  # no LOOP.md tracker: github yet
        gh = FakeGH([base_main(bypass=())])
        _al, _ = self.run_rulesets(gh, LISTED)
        (put,) = [b for m, _p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual(
            put["bypass_actors"], [ADMIN]
        )  # the migration window: admin bypass comes back
        self.assertLessEqual(HISTORY_RULES, rule_types(put))


FACTORY = "example/writer-cutover"
ENGINE = {"actor_type": "Integration", "actor_id": 1234, "bypass_mode": "always"}


def factory_standard():
    """Keep the historical writer layout independent of live per-repo exceptions."""
    std = copy.deepcopy(STD)
    std["owners"]["example"] = {"kind": "org"}
    std["rulesets"]["tracker_bypass_allow"] = {FACTORY: [dict(ENGINE)]}
    std["rulesets"]["tracker_bypass_allow_admin"] = []
    return std


def factory_main(bypass=(ADMIN, ENGINE)):
    """A pre-cutover gate with history rules, required checks, and admin and engine bypass."""
    rs = tracker_gate(10, bypass=bypass)
    rs["name"] = "main"
    rs["rules"] += [{"type": "deletion"}, {"type": "non_fast_forward"}]
    return rs


def factory_integrity(bypass=(ADMIN,)):
    rs = history_ruleset(40, bypass=bypass)
    rs["name"] = "main-integrity"
    return rs


class FactoryAndAwsinfra(TrackerBypassFixture, WithoutTrackerPrBypass):
    """A synthetic writer cutover and the retained infrastructure writer rulesets."""

    def test_factory_adopts_its_integrity_ruleset_as_the_companion(self):
        gh = FakeGH([factory_main(), factory_integrity()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, FACTORY, std=factory_standard())
        writes = [(m, p.rsplit("/", 1)[1], b) for m, p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual([(m, rid) for m, rid, _b in writes], [("PUT", "40"), ("PUT", "10")])
        integrity, main = writes[0][2], writes[1][2]
        self.assertEqual(integrity["name"], "main-integrity")  # adopted, not renamed or duplicated
        self.assertEqual(integrity["bypass_actors"], [])  # binds the admin and the engine
        self.assertEqual(rule_types(integrity), HISTORY_RULES)
        self.assertEqual(main["bypass_actors"], [ENGINE])  # engine bypasses PR + checks only
        self.assertEqual(rule_types(main), {"pull_request", "required_status_checks"})
        self.assertEqual(self.kinds(al), [])

    def test_factory_after_cutover_is_idempotent(self):
        main = factory_main(bypass=(ENGINE,))
        main["rules"] = [r for r in main["rules"] if r["type"] not in HISTORY_RULES]
        gh = FakeGH([main, factory_integrity(bypass=())], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, FACTORY, std=factory_standard())
        self.assertEqual([w for w in gh.writes if w[0] in ("PUT", "POST")], [])
        self.assertEqual(self.kinds(al), [])

    def test_factory_before_cutover_is_untouched(self):
        gh = FakeGH(
            [factory_main(), factory_integrity()],
            loopmd="# Loop: writer cutover\ntier: routine\ntracker: other\n",
        )
        self.run_rulesets(gh, FACTORY, std=factory_standard())
        self.assertEqual([w for w in gh.writes if w[0] in ("PUT", "POST")], [])

    def test_awsinfra_main_binds_everyone_and_reports_nothing(self):
        gh = FakeGH([base_main(24047088, bypass=(ADMIN,))], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, AWSINFRA)
        (w,) = [(m, b) for m, p, b in gh.writes if m in ("PUT", "POST")]
        self.assertEqual(w[0], "PUT")
        self.assertEqual(w[1]["bypass_actors"], [])  # history rules bind the owner too
        self.assertLessEqual(HISTORY_RULES, rule_types(w[1]))
        self.assertEqual(self.kinds(al), [])

    def test_awsinfra_admin_and_writers_reach_a_pr_ruleset(self):
        gh = FakeGH([base_main(24047088, bypass=(ADMIN,)), tracker_gate()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, AWSINFRA)
        puts = self.puts_by_id(gh)
        self.assertEqual(
            actor_keys(puts["20"]["bypass_actors"]), actor_keys([ADMIN, RENOVATE, BROKER])
        )
        self.assertFalse(rule_types(puts["20"]) & HISTORY_RULES)
        self.assertEqual(puts["24047088"]["bypass_actors"], [])
        self.assertFalse([w for w in gh.writes if w[0] == "POST"])  # nothing to split, no companion
        self.assertEqual(self.kinds(al), [])

    def test_awsinfra_conflicts_keep_the_admin_on_both_paths(self):
        wide_main = tracker_gate(10, bypass=(ADMIN,))
        wide_main["name"] = "main"
        wide_main["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([wide_main], loopmd=LOOPMD)
        self.run_rulesets(gh, AWSINFRA)
        self.assertEqual(self.puts_by_id(gh)["10"]["bypass_actors"], [ADMIN])
        split = tracker_gate(10, bypass=(ADMIN, RENOVATE, BROKER))
        split["name"] = "main"
        wide = tracker_gate(20, bypass=(ADMIN,))
        wide["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        wide["rules"].append({"type": "deletion"})
        gh = FakeGH([split, wide], loopmd=LOOPMD)
        self.run_rulesets(gh, AWSINFRA)
        self.assertNotIn("20", self.puts_by_id(gh))  # the live admin entry stays, as on main

    def test_flagged_admin_on_a_conflicting_other_ruleset_is_kept_exactly(self):
        # A non-target ruleset wider than the default branch, carrying history and push-blocking rules:
        # the flagged admin entry stays exactly as found (mode included), is named in the conflict
        # finding, and is not reported as an unlisted bypass.
        split = tracker_gate(10, bypass=(ADMIN, RENOVATE, BROKER))
        split["name"] = "main"
        live_admin = dict(ADMIN, bypass_mode="pull_request")
        wide = tracker_gate(20, bypass=(live_admin, OTHER_APP))
        wide["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        wide["rules"] += [{"type": "deletion"}, {"type": "non_fast_forward"}]
        gh = FakeGH([split, wide], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, AWSINFRA)
        self.assertNotIn("20", self.puts_by_id(gh))
        (c,) = [f for f in al.findings if f["kind"] == "tracker-bypass-allow-conflict"]
        self.assertIn("RepositoryRole:5", c["detail"])
        (b,) = [f for f in al.findings if f["kind"] == "tracker-bypass"]
        self.assertIn("Integration:999", b["detail"])
        self.assertNotIn("RepositoryRole:5", b["detail"])

    def test_change_text_never_claims_a_kept_admin_was_removed(self):
        main = tracker_gate(10, bypass=(ADMIN,))
        main["name"] = "main"
        main["rules"] += [{"type": "deletion"}]
        other = tracker_gate(20, bypass=(ADMIN,))
        other["rules"] += [{"type": "non_fast_forward"}]
        gh = FakeGH([main, other], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, AWSINFRA)
        for c in al.changes:
            if "'main'" in c["detail"] or "'pr only'" in c["detail"]:
                self.assertNotIn("no admin bypass", c["detail"])
                self.assertNotIn("removed admin bypass", c["detail"])
        for b in self.puts_by_id(gh).values():
            self.assertIn(ADMIN, b["bypass_actors"])

    def test_admin_allowed_only_on_the_flagged_repo(self):
        gh = FakeGH([base_main(bypass=(ADMIN,)), tracker_gate()], loopmd=LOOPMD)
        self.run_rulesets(gh, LISTED)
        puts = self.puts_by_id(gh)
        self.assertFalse(
            any(align.is_standard_bypass(a, STD) for b in puts.values() for a in b["bypass_actors"])
        )


PR_ADMIN = dict(ADMIN, bypass_mode="pull_request")


def review_gate(rid=30, bypass=()):
    rs = tracker_gate(rid, bypass)
    rs["name"] = "review"
    rs["rules"] = [r for r in rs["rules"] if r["type"] == "pull_request"]
    return rs


class TrackerPrBypass(TrackerBypassFixture, unittest.TestCase):
    """A tracker repo's admin role can merge a pull request past a failing check but never push to
    the default branch (bypass_mode pull_request), so deletion and force-push rules still bind it."""

    def run_plain(self, gh):
        al = align.Aligner(gh, STD, sweep=False)
        al.ci_success_reported = lambda full: self.fail("gate found in rulesets; no GraphQL needed")
        al.align_rulesets(repo("rknightion/x"), STD["profiles"]["oss"])
        return al

    def writes(self, gh):
        return [w for w in gh.writes if w[0] in ("PUT", "POST")]

    def test_shipped_standard_names_the_admin_on_pull_requests_only(self):
        self.assertEqual(STD["rulesets"]["tracker_bypass_actors"], [PR_ADMIN])
        self.assertEqual(align.tracker_pr_actors(STD, "rknightion/x"), [PR_ADMIN])

    def test_gate_gets_it_and_the_history_only_ruleset_does_not(self):
        gh = FakeGH([base_main(), tracker_gate()], loopmd=LOOPMD)
        al = self.run_plain(gh)
        puts = self.puts_by_id(gh)
        self.assertEqual(puts["10"]["bypass_actors"], [])  # nothing on it a merge needs to bypass
        self.assertEqual(puts["20"]["bypass_actors"], [PR_ADMIN])
        self.assertLessEqual(
            HISTORY_RULES, rule_types(puts["20"])
        )  # no split: pull_request mode never pushes
        self.assertFalse([w for w in gh.writes if w[0] == "POST"])
        self.assertFalse([f for f in al.findings if f["kind"] == "tracker-bypass"])
        self.assertTrue(
            any("admin bypass on pull requests only" in c["detail"] for c in al.changes)
        )

    def test_always_admin_is_narrowed_then_left_alone(self):
        gh = FakeGH([tracker_gate(bypass=(ADMIN,))], loopmd=LOOPMD)
        self.run_plain(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(put["bypass_actors"], [PR_ADMIN])
        again = FakeGH([dict(put, id=20)], loopmd=LOOPMD)
        self.run_plain(again)
        self.assertEqual(self.writes(again), [])

    def test_another_merge_blocking_ruleset_gets_it_too(self):
        gh = FakeGH([tracker_gate(), review_gate(bypass=(ADMIN,))], loopmd=LOOPMD)
        al = self.run_plain(gh)
        self.assertEqual(self.puts_by_id(gh)["30"]["bypass_actors"], [PR_ADMIN])
        self.assertIn(
            "set admin bypass to pull requests only on 'review' (tracker repo)",
            [c["detail"] for c in al.changes],
        )
        self.assertFalse([c for c in al.changes if "removed admin bypass" in c["detail"]])

    def test_an_unlisted_actor_is_still_reported_and_the_admin_is_not(self):
        gh = FakeGH([tracker_gate(bypass=(ADMIN, APP))], loopmd=LOOPMD)
        al = self.run_plain(gh)
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(actor_keys(put["bypass_actors"]), actor_keys([APP, PR_ADMIN]))
        (f,) = [f for f in al.findings if f["kind"] == "tracker-bypass"]
        self.assertIn("Integration:3512185", f["detail"])
        self.assertNotIn("RepositoryRole:5", f["detail"])

    def test_new_ruleset_has_it_only_when_gated(self):
        pr = align.tracker_pr_actors(STD, "rknightion/x")
        self.assertEqual(
            align.reconcile_main_ruleset(None, True, STD, tracker=True, pr=pr)["bypass_actors"],
            [PR_ADMIN],
        )
        self.assertEqual(
            align.reconcile_main_ruleset(None, False, STD, tracker=True, pr=pr)["bypass_actors"], []
        )

    def test_repo_without_loopmd_keeps_the_always_admin(self):
        gh = FakeGH([tracker_gate(bypass=(ADMIN,))])  # no LOOP.md
        self.run_plain(gh)
        for _m, p, b in self.writes(gh):
            self.assertEqual(b["bypass_actors"], [ADMIN], p)

    def test_listed_repo_without_loopmd_lands_by_pull_request(self):
        for full in STD["rulesets"]["pull_request_repos"]:
            with self.subTest(full=full):
                gh = FakeGH([tracker_gate(bypass=(ADMIN,))])  # no LOOP.md
                self.run_rulesets(gh, full)
                (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
                self.assertEqual(put["bypass_actors"], [PR_ADMIN])

    def test_listed_repo_gets_both_required_checks_on_its_first_public_run(self):
        gh = FakeGH()  # just published: no ruleset, no LOOP.md, both checks have reported
        al = align.Aligner(gh, STD, sweep=False)
        al.ci_success_reported = lambda full: True
        al.metadata_reported = lambda full: True
        gate = al.align_rulesets(repo("trustheader/trustheader"), STD["profiles"]["oss"])
        self.assertEqual(gate, "ci")
        (post,) = [b for m, _p, b in gh.writes if m == "POST"]
        self.assertEqual({c["context"] for c in required(post)}, {"ci-success", META})
        self.assertEqual(post["bypass_actors"], [PR_ADMIN])

    def test_shipped_standard_lists_the_trustheader_repos_without_a_direct_push(self):
        listed = STD["rulesets"]["pull_request_repos"]
        self.assertEqual(
            listed, ["trustheader/docs", "trustheader/trustheader", "trustheader/website"]
        )
        self.assertFalse(set(listed) & set(STD["rulesets"]["tracker_bypass_allow"]))
        self.assertFalse(set(listed) & set(STD["ungated_repos"]))

    def test_flagged_admin_keeps_always(self):
        self.assertEqual(align.tracker_pr_actors(STD, AWSINFRA), [])
        gh = FakeGH([base_main(24047088, bypass=(ADMIN,)), tracker_gate()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, AWSINFRA)
        puts = self.puts_by_id(gh)
        self.assertEqual(
            actor_keys(puts["20"]["bypass_actors"]), actor_keys([ADMIN, RENOVATE, BROKER])
        )
        self.assertEqual(puts["24047088"]["bypass_actors"], [])
        self.assertEqual(self.kinds(al), [])

    def test_factory_engine_and_admin_on_main_history_binds_both(self):
        gh = FakeGH([factory_main(), factory_integrity()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, FACTORY, std=factory_standard())
        puts = self.puts_by_id(gh)
        self.assertEqual(puts["40"]["bypass_actors"], [])
        self.assertEqual(actor_keys(puts["10"]["bypass_actors"]), actor_keys([ENGINE, PR_ADMIN]))
        self.assertEqual(self.kinds(al), [])

    def test_factory_after_cutover_only_gains_it_and_says_so_exactly(self):
        main = factory_main(bypass=(ENGINE,))
        main["rules"] = [r for r in main["rules"] if r["type"] not in HISTORY_RULES]
        gh = FakeGH([main, factory_integrity(bypass=())], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, FACTORY, std=factory_standard())
        (put,) = [b for m, _p, b in gh.writes if m == "PUT"]
        self.assertEqual(actor_keys(put["bypass_actors"]), actor_keys([ENGINE, PR_ADMIN]))
        self.assertEqual(rule_types(put), {"pull_request", "required_status_checks"})
        self.assertEqual(self.kinds(al), [])
        (c,) = al.changes
        self.assertIn("admin bypass on pull requests only", c["detail"])
        self.assertNotIn("history rules moved off", c["detail"])  # they were already off

    def test_conflict_ruleset_gets_it_but_not_the_writers(self):
        gate = tracker_gate(bypass=(ADMIN,))
        gate["conditions"]["ref_name"]["include"].append("refs/heads/release/*")
        gh = FakeGH([gate, history_ruleset()], loopmd=LOOPMD)
        al, _ = self.run_rulesets(gh, LISTED)
        put = self.puts_by_id(gh)["20"]
        self.assertLessEqual(HISTORY_RULES, rule_types(put))
        self.assertEqual(put["bypass_actors"], [PR_ADMIN])
        self.assertEqual(self.kinds(al), ["tracker-bypass-allow-conflict"])


class StandardValidation(unittest.TestCase):
    def std_with(self, actors, full=LISTED):
        std = json.loads(json.dumps(STD))
        std["rulesets"]["tracker_bypass_allow"] = {full: actors}
        std["rulesets"]["tracker_bypass_allow_admin"] = []
        return std

    def test_shipped_standard_is_valid(self):
        align.validate_standard(STD)

    def test_rejects_bad_allow_entries(self):
        bad = [
            [{"actor_type": "Integration", "actor_id": 4520356}],  # no bypass_mode
            [dict(BROKER, bypass_mode="sometimes")],
            [dict(BROKER, actor_id="4520356")],
            [dict(BROKER, actor_id=True)],
            [dict(BROKER, actor_type="Bot")],
            [dict(BROKER, extra=1)],
            [dict(ADMIN)],  # the admin bypass
            dict(BROKER),  # not a list
        ]
        for actors in bad:
            with self.assertRaises(ValueError, msg=actors):
                align.validate_standard(self.std_with(actors))
        with self.assertRaises(ValueError):
            align.validate_standard(self.std_with([BROKER], full="gc-gitsync-m7kni"))
        for whole in ([], "", 0, False, [[BROKER]]):  # the whole list must be an object
            std = json.loads(json.dumps(STD))
            std["rulesets"]["tracker_bypass_allow"] = whole
            with self.assertRaises(ValueError, msg=repr(whole)):
                align.validate_standard(std)
        std = json.loads(json.dumps(STD))
        std["rulesets"]["tracker_bypass_allow"] = None  # absent or null: no allow-list
        std["rulesets"]["tracker_bypass_allow_admin"] = None
        align.validate_standard(std)

    def test_rejects_bad_tracker_pr_actors(self):
        for whole in (
            dict(PR_ADMIN),
            "x",
            [ADMIN],
            [dict(PR_ADMIN, actor_id="5")],
            [dict(PR_ADMIN, actor_type="Bot")],
            [dict(PR_ADMIN, extra=1)],
        ):
            std = json.loads(json.dumps(STD))
            std["rulesets"]["tracker_bypass_actors"] = whole
            with self.assertRaises(ValueError, msg=repr(whole)):
                align.validate_standard(std)
        std = json.loads(json.dumps(STD))
        std["rulesets"]["tracker_bypass_actors"] = None
        align.validate_standard(std)

    def test_rejects_a_bad_pull_request_repos_list(self):
        for bad in (
            "trustheader/docs",
            ["docs"],
            ["elsewhere/docs"],
            [1],
            ["trustheader/docs", "trustheader/docs"],
        ):
            with self.subTest(bad=bad):
                std = json.loads(json.dumps(STD))
                std["rulesets"]["pull_request_repos"] = bad
                with self.assertRaisesRegex(ValueError, "pull_request_repos"):
                    align.validate_standard(std)
        std = json.loads(json.dumps(STD))
        del std["rulesets"]["pull_request_repos"]  # optional
        align.validate_standard(std)

    def test_history_name_is_always_required(self):
        std = self.std_with([BROKER])
        std["rulesets"]["tracker_bypass_allow"] = None
        del std["rulesets"]["history_name"]
        with self.assertRaises(ValueError):
            align.validate_standard(std)

    def test_non_list_actors_under_a_flagged_repo_is_a_value_error(self):
        for actors in (5, "x", {"a": 1}):
            std = self.std_with(actors)
            std["rulesets"]["tracker_bypass_allow_admin"] = [LISTED]
            with self.assertRaises(ValueError, msg=repr(actors)):
                align.validate_standard(std)

    def test_admin_needs_the_per_repo_flag(self):
        std = self.std_with([ADMIN, BROKER])
        std["rulesets"]["tracker_bypass_allow_admin"] = []
        with self.assertRaises(ValueError):
            align.validate_standard(std)
        std["rulesets"]["tracker_bypass_allow_admin"] = [LISTED]
        align.validate_standard(std)
        for flag in ("m7kni/not-listed", 5, LISTED):
            std = self.std_with([BROKER])  # flagged but no admin entry, or a bad flag value
            std["rulesets"]["tracker_bypass_allow_admin"] = [flag] if flag != 5 else 5
            with self.assertRaises(ValueError, msg=repr(flag)):
                align.validate_standard(std)
        std = self.std_with([BROKER])
        del std["rulesets"]["history_name"]
        with self.assertRaises(ValueError):
            align.validate_standard(std)

    def test_aligner_refuses_an_invalid_standard(self):
        with self.assertRaises(ValueError):
            align.Aligner(
                FakeGH(), self.std_with([{"actor_type": "Integration", "actor_id": 1}]), sweep=False
            )


class ReleaseGH(FakeGH):
    """Answers 200 for the named repo-root files, 404 for every other one."""

    def __init__(self, files=()):
        super().__init__()
        self.files, self.reads = set(files), []

    def call(self, method, path, body=None, raw_url=None):
        self.reads.append(path)
        if any(path.endswith("/contents/" + f) for f in self.files):
            return 200, {"name": "x"}, {}
        return super().call(method, path, body, raw_url)


class ReleaseTags(unittest.TestCase):
    TAG_BODY_RULES: ClassVar[list[dict[str, str]]] = [{"type": "deletion"}, {"type": "update"}]

    def run_repo(self, full, files=(), std=None):
        gh = ReleaseGH(files)
        al = align.Aligner(gh, std or STD, sweep=False)
        al.align_release_tags(repo(full), [])
        return gh.writes, al.changes

    def test_root_config_gets_the_ruleset(self):
        writes, changes = self.run_repo("rknightion/plain", ["release-please-config.json"])
        self.assertEqual(
            [(m, p) for m, p, _ in writes], [("POST", "/repos/rknightion/plain/rulesets")]
        )
        self.assertEqual(writes[0][2]["rules"], self.TAG_BODY_RULES)
        self.assertEqual(
            writes[0][2]["conditions"]["ref_name"]["include"],
            ["refs/tags/v*", "refs/tags/*-v*"],
        )
        self.assertEqual(writes[0][2]["bypass_actors"], [])
        self.assertEqual(len(changes), 1)

    def test_dotfile_config_gets_the_ruleset(self):
        writes, _ = self.run_repo("rknightion/dotfile", [".release-please-config.json"])
        self.assertEqual(
            [(m, p) for m, p, _ in writes], [("POST", "/repos/rknightion/dotfile/rulesets")]
        )

    def test_listed_repo_gets_the_ruleset_without_a_config(self):
        std = json.loads(json.dumps(STD))
        std["rulesets"]["release_tags"]["repos"] = ["rknightion/listed"]
        writes, _ = self.run_repo("rknightion/listed", std=std)
        self.assertEqual(
            [(m, p) for m, p, _ in writes], [("POST", "/repos/rknightion/listed/rulesets")]
        )

    def test_unlisted_repo_without_a_config_is_left_alone(self):
        std = json.loads(json.dumps(STD))
        std["rulesets"]["release_tags"]["repos"] = ["rknightion/listed"]
        self.assertEqual(self.run_repo("rknightion/other", std=std)[0], [])

    def test_a_present_ruleset_is_not_rewritten(self):
        gh = ReleaseGH([".release-please-config.json"])
        have = {
            "id": 7,
            "name": "release-tags",
            "target": "tag",
            "enforcement": "active",
            "conditions": {
                "ref_name": {"include": ["refs/tags/v*", "refs/tags/*-v*"], "exclude": []}
            },
            "bypass_actors": [],
            "rules": list(self.TAG_BODY_RULES),
        }
        align.Aligner(gh, STD, sweep=False).align_release_tags(repo("rknightion/dotfile"), [have])
        self.assertEqual(gh.writes, [])

    def test_existing_ruleset_missing_component_pattern_is_updated_as_floor(self):
        gh = ReleaseGH(["release-please-config.json"])
        have = {
            "id": 24,
            "name": "release-tags",
            "target": "tag",
            "enforcement": "active",
            "conditions": {
                "ref_name": {
                    "include": ["refs/tags/v*", "refs/tags/custom-*"],
                    "exclude": ["refs/tags/tmp-*"],
                }
            },
            "bypass_actors": [],
            "rules": [*self.TAG_BODY_RULES, {"type": "non_fast_forward"}],
        }
        align.Aligner(gh, STD, sweep=False).align_release_tags(
            repo("BroTEK-Solutions/ha-addons"), [have]
        )
        self.assertEqual(
            [(m, p) for m, p, _ in gh.writes],
            [("PUT", "/repos/BroTEK-Solutions/ha-addons/rulesets/24")],
        )
        body = gh.writes[0][2]
        self.assertEqual(
            body["conditions"]["ref_name"]["include"],
            ["refs/tags/v*", "refs/tags/custom-*", "refs/tags/*-v*"],
        )
        self.assertEqual(body["conditions"]["ref_name"]["exclude"], ["refs/tags/tmp-*"])
        self.assertEqual(body["rules"], [*self.TAG_BODY_RULES, {"type": "non_fast_forward"}])
        self.assertEqual(body["bypass_actors"], [])

    def test_shipped_standard_protects_manual_release_tags(self):
        repos = ["rknightion/mq-exporter-dist", "rknightion/opnsense-plugin-alloy"]
        self.assertEqual(STD["rulesets"]["release_tags"]["repos"], repos)
        for full in repos:
            with self.subTest(full=full):
                writes, _ = self.run_repo(full)
                self.assertEqual(
                    [(m, p) for m, p, _ in writes], [("POST", f"/repos/{full}/rulesets")]
                )
                self.assertEqual(writes[0][2]["rules"], self.TAG_BODY_RULES)
                self.assertIn("refs/tags/v*", writes[0][2]["conditions"]["ref_name"]["include"])

    def test_validation_of_the_repos_key(self):
        def check(value, ok):
            std = json.loads(json.dumps(STD))
            std["rulesets"]["release_tags"]["repos"] = value
            if ok:
                align.validate_standard(std)
            else:
                with self.assertRaises(ValueError, msg=repr(value)):
                    align.validate_standard(std)

        check([], True)
        check(None, True)
        check(["rknightion/a", "m7kni/b"], True)
        for bad in (
            "rknightion/a",
            {"rknightion/a": 1},
            [5],
            ["no-slash"],
            ["a/b/c"],
            ["other-owner/x"],
            ["rknightion/a", "rknightion/a"],
        ):
            check(bad, False)
        std = json.loads(json.dumps(STD))
        del std["rulesets"]["release_tags"]["repos"]  # the key is optional
        align.validate_standard(std)


class AutoMerge(unittest.TestCase):
    def run_gate(self, current, gate):
        gh = FakeGH()
        al = align.Aligner(gh, STD, sweep=False)
        al.align_auto_merge({"full_name": "o/r", "allow_auto_merge": current}, gate)
        return gh.writes

    def test_on_only_behind_ci_success(self):
        self.assertEqual(
            self.run_gate(False, "ci"), [("PATCH", "/repos/o/r", {"allow_auto_merge": True})]
        )
        self.assertEqual(
            self.run_gate(True, "none"), [("PATCH", "/repos/o/r", {"allow_auto_merge": False})]
        )

    def test_other_checks_leave_it_alone(self):  # e.g. an IaC repo gated by its own checks
        self.assertEqual(self.run_gate(False, "other"), [])
        self.assertEqual(self.run_gate(True, "other"), [])


class ArtifactRetention(unittest.TestCase):
    def test_org_cap_clamps_repo_target(self):  # a repo PUT above its org's cap is a 409
        self.assertEqual(
            align.artifact_retention_days(STD, "m7kni", 90),
            STD["orgs"]["m7kni"]["artifact_retention_days"],
        )
        self.assertEqual(align.artifact_retention_days(STD, "rknightion", 90), 90)
        self.assertEqual(align.artifact_retention_days(STD, "BroTEK-Solutions", 90), 90)

    def test_org_pass_sets_the_cap(self):
        gh = FakeGH()
        gh.call = lambda method, path, body=None, raw_url=None: (
            200,
            {"days": 400, "maximum_allowed_days": 400},
            None,
        )
        align.Aligner(gh, STD, sweep=False).align_org_caps("m7kni", {"artifact_retention_days": 7})
        self.assertEqual(
            gh.writes,
            [("PUT", "/orgs/m7kni/actions/permissions/artifact-and-log-retention", {"days": 7})],
        )

    def test_org_workflow_permissions_are_set_before_the_repos(self):
        # A repo cannot allow what its org forbids: the repo PUT is a 409 until the org allows it.
        gh = FakeGH()
        gh.call = lambda method, path, body=None, raw_url=None: (
            200,
            {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False},
            None,
        )
        align.Aligner(gh, STD, sweep=False).align_org_caps("m7kni", {"actions": True})
        self.assertEqual(
            gh.writes,
            [
                (
                    "PUT",
                    "/orgs/m7kni/actions/permissions/workflow",
                    STD["profiles"]["private"]["actions"]["workflow"],
                )
            ],
        )


class OrgGovernedGH:
    """A live-shaped org whose allowed_actions is selected: the repo GET of selected-actions
    answers 200 with the org's own list and the repo PUT answers 409, as GitHub does."""

    def __init__(self, org_allowed="selected", repo_uses=()):
        self.token, self.dry_run, self.calls = "x", False, 0
        self.writes = []
        self.org_allowed, self.repo_uses = org_allowed, list(repo_uses)
        allow = STD["actions_allowlist"]
        self.org_list = dict(
            allow, patterns_allowed=sorted(allow["patterns_allowed"] + ["retired/action@*"])
        )

    def call(self, method, path, body=None, raw_url=None, *, retry=True):
        self.calls += 1
        if path == "/orgs/example-org":
            return 200, {"plan": {"name": "team"}}, {}
        if path == "/repos/example-org/widget":
            return 200, repo("example-org/widget", "private"), {}
        if path in (
            "/orgs/example-org/actions/permissions",
            "/repos/example-org/widget/actions/permissions",
        ):
            gov = {"allowed_actions": self.org_allowed, "sha_pinning_required": True}
            return (
                200,
                dict(gov, enabled_repositories="all")
                if path.startswith("/orgs")
                else dict(gov, enabled=True),
                {},
            )
        if path.endswith("/actions/permissions/selected-actions"):
            return 200, copy.deepcopy(self.org_list), {}
        if path.endswith("/git/trees/HEAD?recursive=1"):
            return (
                200,
                {"tree": [{"path": ".github/workflows/ci.yml", "type": "blob", "sha": "b" * 40}]},
                {},
            )
        if path.endswith("/git/blobs/" + "b" * 40):
            text = "jobs:\n  x:\n    steps:\n" + "".join(
                f"      - uses: {u}\n" for u in self.repo_uses
            )
            return 200, {"content": base64.b64encode(text.encode()).decode()}, {}
        return 200, {}, {}

    def get(self, path, ok=(200,)):
        status, body, _ = self.call("GET", path)
        return status, body

    def paginate(self, path, key=None, *, require_list=False):
        return (
            [repo("example-org/widget", "private")]
            if path.startswith("/orgs/example-org/repos")
            else []
        )

    def graphql(self, query, variables, write=False):
        return {"repository": {"defaultBranchRef": None, "pullRequests": {"nodes": []}}}

    def write(self, method, path, body=None, ok=(200, 201, 204), *, retry=True):
        self.writes.append((method, path, body))
        if (
            path == "/repos/example-org/widget/actions/permissions/selected-actions"
            and self.org_allowed == "selected"
        ):
            raise align.ApiError(method, path, 409, {"message": "Conflict"})


class OrgGovernedAllowlist(unittest.TestCase):
    """The scheduled run held both orgs every night: each org repo tried to PUT its own copy of the
    allowlist, GitHub answered 409, and that actions error held the org pass that owns the list."""

    REPO_SEL = "/repos/example-org/widget/actions/permissions/selected-actions"
    ORG_SEL = "/orgs/example-org/actions/permissions/selected-actions"

    def run_main(self, gh):
        std = copy.deepcopy(STD)
        std["owners"]["example-org"] = {"kind": "org"}
        std["orgs"] = {"example-org": {"actions": True}}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "standard.json")
            with open(path, "w") as fh:
                json.dump(std, fh)
            argv = [
                "align",
                "--standard",
                path,
                "--owner",
                "example-org",
                "--no-cache-sweep",
                "--workers",
                "1",
                "--state-dir",
                d,
            ]
            out = io.StringIO()
            only_actions = lambda al, r, p: al.guarded(
                r["full_name"], "actions", al.align_actions, r, std["profiles"][p]
            )
            with (
                patch.object(sys, "argv", argv),
                patch.object(align, "GitHub", lambda token, dry_run: gh),
                patch.object(align, "token_for", lambda owner: "x"),
                patch.object(align.Aligner, "align_repo", only_actions),
                contextlib.redirect_stdout(out),
            ):
                code = align.main()
        return code, json.loads(out.getvalue())

    def test_org_governed_list_is_updated_by_the_org_pass(self):
        gh = OrgGovernedGH()
        code, report = self.run_main(gh)
        self.assertEqual(report["errors"], [])
        self.assertNotIn("org-actions-held", [f["kind"] for f in report["findings"]])
        self.assertNotIn(self.REPO_SEL, [p for _, p, _ in gh.writes])
        self.assertIn(("PUT", self.ORG_SEL, STD["actions_allowlist"]), gh.writes)
        self.assertEqual(code, 0)

    def test_an_uncovered_repo_still_holds_the_org(self):
        gh = OrgGovernedGH(repo_uses=["retired/action@" + SHA])
        _code, report = self.run_main(gh)
        self.assertEqual(
            [f["scope"] for f in report["findings"] if f["kind"] == "org-actions-held"],
            ["example-org"],
        )
        self.assertNotIn(self.ORG_SEL, [p for _, p, _ in gh.writes])

    def test_a_repo_409_outside_org_governance_still_holds_the_org(self):
        gh = OrgGovernedGH(org_allowed="all")
        gh.write = lambda method, path, body=None, ok=None, *, retry=True: (_ for _ in ()).throw(
            align.ApiError(method, path, 409, {"message": "Conflict"})
        )
        code, report = self.run_main(gh)
        self.assertIn(
            ("example-org/widget", "actions"), [(e["scope"], e["area"]) for e in report["errors"]]
        )
        self.assertEqual(
            [f["scope"] for f in report["findings"] if f["kind"] == "org-actions-held"],
            ["example-org"],
        )
        self.assertEqual(code, 2)


class CacheSweep(unittest.TestCase):
    now = dt.datetime(2026, 9, 27, 12, tzinfo=dt.UTC)

    def cache(self, ref, hours_ago=1):
        return {
            "id": ref,
            "ref": ref,
            "size_in_bytes": 1,
            "last_accessed_at": (self.now - dt.timedelta(hours=hours_ago))
            .isoformat()
            .replace("+00:00", "Z"),
        }

    def test_selects_only_unrestorable(self):
        caches = [
            self.cache("refs/heads/main", 500),
            self.cache("refs/pull/7/merge"),
            self.cache("refs/pull/8/merge"),
            self.cache("refs/tags/v1.0.0", 30),
            self.cache("refs/heads/refs/tags/v1.6.0-rc.54", 30),
            self.cache("refs/tags/v1.1.0", 2),
        ]
        got = {
            c["ref"]
            for c, _ in align.caches_to_delete(caches, {7: "closed", 8: "open"}, self.now, 24)
        }
        self.assertEqual(
            got, {"refs/pull/7/merge", "refs/tags/v1.0.0", "refs/heads/refs/tags/v1.6.0-rc.54"}
        )


class SecurityGH:
    """The calls align_security makes, for one repository whose security settings GitHub ignores."""

    def __init__(self, after):
        self.writes, self.after, self.dry_run = [], after, False

    def write(self, method, path, body=None, ok=None, *, retry=True):
        self.writes.append((method, path, copy.deepcopy(body)))  # the caller edits its dict after

    def get(self, path, ok=(200,)):
        if path.endswith("/automated-security-fixes"):
            return 200, {"enabled": False}
        return 200, {"security_and_analysis": self.after}

    def call(self, method, path, body=None, raw_url=None):
        return 204, None, {}  # vulnerability alerts already on


class IgnoredSecuritySetting(unittest.TestCase):
    FULL = "rknightion/example"
    PROFILE: ClassVar[dict] = STD["profiles"]["oss"]
    CURRENT: ClassVar[dict] = {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
        "secret_scanning_non_provider_patterns": {"status": "disabled"},
    }

    def run_security(self, known):
        gh = SecurityGH(self.CURRENT)
        al = align.Aligner(gh, STD, sweep=False, known_findings=known)
        al.align_security(
            {"full_name": self.FULL, "security_and_analysis": self.CURRENT}, self.PROFILE
        )
        return gh, al

    def test_first_ignored_write_is_reported(self):
        gh, al = self.run_security(set())
        self.assertEqual(
            [w for w in gh.writes if w[0] == "PATCH"],
            [
                (
                    "PATCH",
                    f"/repos/{self.FULL}",
                    {
                        "security_and_analysis": {
                            "secret_scanning_non_provider_patterns": {"status": "enabled"}
                        }
                    },
                )
            ],
        )
        self.assertFalse([c for c in al.changes if "non_provider" in c["detail"]])
        self.assertEqual(len(al.findings), 1)
        self.assertEqual(al.findings[0]["kind"], "security-unavailable")

    def test_setting_ignored_last_run_is_not_sent_again(self):
        _, first = self.run_security(set())
        known = {align.finding_key(f) for f in first.findings}
        gh, al = self.run_security(known)
        self.assertEqual([w for w in gh.writes if w[0] == "PATCH"], [])
        self.assertEqual(al.findings, first.findings)
        self.assertEqual(al.errors, [])


class TransientServerError(unittest.TestCase):
    def test_500_is_retried_like_502(self):
        import email.message
        import urllib.error

        class Reply:
            status = 200
            headers: ClassVar[dict] = {}

            def __init__(self, data: bytes):
                self.data = data

            def read(self) -> bytes:
                return self.data

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        fault = urllib.error.HTTPError(
            "https://api.github.com/repos/x/y",
            500,
            "fixture",
            email.message.Message(),
            io.BytesIO(b""),
        )
        gh = align.GitHub("synthetic", dry_run=False)
        with (
            patch.object(
                align.urllib.request, "urlopen", side_effect=[fault, Reply(b'{"ok": true}')]
            ) as request,
            patch.object(align.time, "sleep"),
        ):
            self.assertEqual(gh.write("PATCH", "/repos/x/y", {"a": 1}), {"ok": True})
        self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
