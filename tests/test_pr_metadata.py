import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts/pr-metadata/metadata.py"
SPEC = importlib.util.spec_from_file_location("pr_metadata", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise ImportError("cannot load the PR metadata fixture target")
metadata = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metadata)


class PullRequestDiffTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.tree = Path(self.temporary.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.write("README.md", "Base")
        self.write(".github/workflows/ci.yml", "name: CI")
        self.base = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.tree), *args], text=True).strip()

    def write(self, path, content):
        file = self.tree / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)

    def commit(self):
        self.git("add", "-A")
        return self.commit_index()

    def commit_index(self):
        self.git("commit", "-m", "test fixture")
        return self.git("rev-parse", "HEAD")

    def classify(
        self,
        base,
        head,
        *,
        policy=".github/zizmor.yml",
        actionlint_scope=False,
        dependency_review_scope=False,
    ):
        return metadata.classify(
            self.tree,
            base,
            head,
            zizmor_policy=policy,
            actionlint_scope=actionlint_scope,
            dependency_review_scope=dependency_review_scope,
        )

    def test_only_markdown_and_base_advance(self):
        self.git("switch", "-c", "pr")
        self.write("docs/guide.md", "Guide")
        head = self.commit()
        self.git("switch", "main")
        self.write(".github/workflows/ci.yml", "name: Changed in base")
        base = self.commit()
        self.git("switch", "pr")
        self.assertEqual(
            self.classify(base, head),
            {"skip-zizmor": "true", "skip-actionlint": "false", "skip-dependency-review": "false"},
        )

    def test_deleted_workflow_cannot_become_docs_only_by_move(self):
        self.git("mv", ".github/workflows/ci.yml", "README-workflow.md")
        head = self.commit()
        self.assertEqual(
            self.classify(self.base, head),
            {"skip-zizmor": "false", "skip-actionlint": "false", "skip-dependency-review": "false"},
        )

    def test_workflow_config_action_and_script_paths_select_lint(self):
        for path in (
            ".github/actionlint.yaml",
            ".github/zizmor.yml",
            "docs/fixture/action.yml",
            "scripts/check.sh",
        ):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "Fixture")
                head = self.commit()
                self.assertEqual(self.classify(self.base, head)["skip-zizmor"], "false")

    def test_custom_markdown_policy_and_renames_select_lint(self):
        for original, renamed in (
            ("policy.md", "docs/renamed.md"),
            ("docs/policy.md", "renamed.md"),
        ):
            with self.subTest(original=original, renamed=renamed):
                self.git("reset", "--hard", self.base)
                self.write(original, "rules: {}\n")
                base = self.commit()
                self.write(original, "rules: []\n")
                head = self.commit()
                self.assertEqual(self.classify(base, head, policy=original)["skip-zizmor"], "false")

                self.git("reset", "--hard", base)
                (self.tree / renamed).parent.mkdir(parents=True, exist_ok=True)
                self.git("mv", original, renamed)
                head = self.commit()
                for policy in (original, renamed):
                    with self.subTest(policy=policy):
                        self.assertEqual(
                            metadata.classify(self.tree, base, head, zizmor_policy=policy)[
                                "skip-zizmor"
                            ],
                            "false",
                        )

    def test_default_policy_keeps_docs_only_skip(self):
        self.write("docs/guide.md", "Guide")
        head = self.commit()
        self.assertEqual(self.classify(self.base, head)["skip-zizmor"], "true")
        self.assertEqual(
            self.classify(self.base, head, policy="docs/policy.md")["skip-zizmor"], "false"
        )

    def test_symlinked_zizmor_inputs_can_depend_on_markdown(self):
        for alias in (
            ".github/zizmor.yml",
            ".github/workflows/linked.yml",
            "tools/composite/action.yaml",
        ):
            with self.subTest(alias=alias):
                self.git("reset", "--hard", self.base)
                self.write("docs/input.md", "rules: {}\n")
                link = self.tree / alias
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(os.path.relpath(self.tree / "docs/input.md", start=link.parent))
                base = self.commit()
                self.write("docs/input.md", "rules: []\n")
                head = self.commit()
                result = self.classify(base, head)
                self.assertEqual(
                    result,
                    {
                        "skip-zizmor": "false",
                        "skip-actionlint": "false",
                        "skip-dependency-review": "false",
                    },
                )

    def test_unreadable_zizmor_path_keeps_lint_proof(self):
        (self.tree / "docs").mkdir()
        with open(os.fsencode(self.tree / "docs") + b"/entry-\xff.md", "wb") as file:
            file.write(b"Guide\n")
        head = self.commit()
        self.assertEqual(
            self.classify(self.base, head),
            {"skip-zizmor": "false", "skip-actionlint": "false", "skip-dependency-review": "false"},
        )

    def test_ignored_gitlink_changes_cannot_disappear_from_proof(self):
        for submodule, add_markdown in (
            ("vendor/project", True),
            ("docs/submodule.md", True),
            ("vendor/other", False),
        ):
            with self.subTest(submodule=submodule, add_markdown=add_markdown):
                self.git("reset", "--hard", self.base)
                self.write(
                    ".gitmodules",
                    f'[submodule "project"]\n\tpath = {submodule}\n\turl = ../project\n\tignore = all\n',
                )
                self.git("add", ".gitmodules")
                self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},{submodule}")
                base = self.commit_index()
                self.git("config", "diff.ignoreSubmodules", "all")
                self.git("update-index", "--cacheinfo", f"160000,{base},{submodule}")
                if add_markdown:
                    self.write("README.md", "Doc change")
                    self.git("add", "README.md")
                head = self.commit_index()
                self.assertIn(
                    ("M", submodule, False), metadata.changed_files(self.tree, base, head)
                )
                self.assertEqual(
                    self.classify(base, head),
                    {
                        "skip-zizmor": "false",
                        "skip-actionlint": "false",
                        "skip-dependency-review": "false",
                    },
                )

    def test_unknown_or_empty_diff_runs_lint(self):
        cases = [
            ("f" * 40, self.base),
            (self.base, "f" * 40),
            ("--help", self.base),
            (self.base, "--help"),
            (self.base, self.base),
        ]
        for base, head in cases:
            with self.subTest(base=base, head=head):
                self.assertEqual(
                    self.classify(base, head),
                    {
                        "skip-zizmor": "false",
                        "skip-actionlint": "false",
                        "skip-dependency-review": "false",
                    },
                )

    def test_shallow_history_runs_lint_even_with_only_documentation_at_head(self):
        self.write("docs/guide.md", "Guide")
        head = self.commit()
        shallow = self.tree / "shallow"
        self.git("clone", "--depth=1", self.tree.as_uri(), str(shallow))
        self.assertEqual(
            metadata.classify(
                shallow,
                self.base,
                head,
                zizmor_policy=".github/zizmor.yml",
                actionlint_scope=True,
                dependency_review_scope=True,
            ),
            {"skip-zizmor": "false", "skip-actionlint": "false", "skip-dependency-review": "false"},
        )

    def test_actionlint_scope_skips_non_workflow_diffs_only_when_enabled(self):
        for path in ("docs/guide.md", "src/app.py", "README.md"):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "Content\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(self.base, head, actionlint_scope=False)["skip-actionlint"],
                    "false",
                )
                self.assertEqual(
                    self.classify(self.base, head, actionlint_scope=True)["skip-actionlint"],
                    "true",
                )

    def test_actionlint_scope_runs_on_workflow_action_config_and_renames(self):
        for path in (
            ".github/workflows/deploy.yml",
            ".github/actions/custom/action.yml",
            ".github/arbitre.yml",
            ".github/arbitre.yaml",
            ".github/actionlint.yml",
            ".github/actionlint.yaml",
            "tools/action.yml",
            "sub/action.yaml",
        ):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "name: Test\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(self.base, head, actionlint_scope=True)["skip-actionlint"],
                    "false",
                )

        self.git("reset", "--hard", self.base)
        self.git("mv", ".github/workflows/ci.yml", "README-workflow.md")
        head = self.commit()
        self.assertEqual(
            self.classify(self.base, head, actionlint_scope=True)["skip-actionlint"],
            "false",
        )

    def test_actionlint_scope_fails_closed_on_symlinks_and_gitlinks(self):
        for alias in (
            ".github/arbitre.yml",
            ".github/arbitre.yaml",
            ".github/actionlint.yml",
            ".github/actions/linked/action.yml",
        ):
            with self.subTest(alias=alias):
                self.git("reset", "--hard", self.base)
                self.write("docs/input.md", "name: x\n")
                link = self.tree / alias
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(os.path.relpath(self.tree / "docs/input.md", start=link.parent))
                base = self.commit()
                self.write("docs/input.md", "name: y\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(base, head, actionlint_scope=True)["skip-actionlint"],
                    "false",
                )

        self.git("reset", "--hard", self.base)
        self.write(".gitmodules", '[submodule "p"]\n\tpath = vendor/p\n\turl = ../p\n')
        self.git("add", ".gitmodules")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},vendor/p")
        base = self.commit_index()
        self.git("update-index", "--cacheinfo", f"160000,{base},vendor/p")
        self.write("README.md", "Doc\n")
        self.git("add", "README.md")
        head = self.commit_index()
        self.assertEqual(
            self.classify(base, head, actionlint_scope=True)["skip-actionlint"],
            "false",
        )

    def test_dependency_review_scope_skips_unrelated_and_runs_on_manifests(self):
        for path in ("docs/guide.md", "src/app.py", "README.md"):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "Content\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(self.base, head, dependency_review_scope=False)[
                        "skip-dependency-review"
                    ],
                    "false",
                )
                self.assertEqual(
                    self.classify(self.base, head, dependency_review_scope=True)[
                        "skip-dependency-review"
                    ],
                    "true",
                )

        for path in (
            "go.mod",
            "go.sum",
            "package.json",
            "web/pnpm-lock.yaml",
            "pyproject.toml",
            "uv.lock",
            "Dockerfile",
            "deploy/docker-compose.yml",
            "infra/main.tf",
            ".github/workflows/ci.yml",
            ".github/dependabot.yml",
        ):
            with self.subTest(manifest=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "content\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(self.base, head, dependency_review_scope=True)[
                        "skip-dependency-review"
                    ],
                    "false",
                )

        self.git("reset", "--hard", self.base)
        self.write("docs/deps.txt", "mod\n")
        (self.tree / "go.mod").symlink_to("docs/deps.txt")
        base = self.commit()
        self.write("docs/deps.txt", "mod2\n")
        head = self.commit()
        self.assertEqual(
            self.classify(base, head, dependency_review_scope=True)["skip-dependency-review"],
            "false",
        )

    def test_dependency_review_scope_fails_closed_on_workflow_dir_symlinks(self):
        for alias in (".github/workflows", ".github/actions"):
            with self.subTest(alias=alias):
                self.git("reset", "--hard", self.base)
                self.write("docs/linked/ci.yml", "name: Linked\n")
                target = self.tree / alias
                if target.exists():
                    self.git("rm", "-rf", alias)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(os.path.relpath(self.tree / "docs/linked", start=target.parent))
                base = self.commit()
                self.write("docs/linked/ci.yml", "name: Changed\n")
                head = self.commit()
                self.assertEqual(
                    self.classify(base, head, dependency_review_scope=True)[
                        "skip-dependency-review"
                    ],
                    "false",
                )


class ZizmorPolicyTests(unittest.TestCase):
    def test_default_and_explicit_policies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(
                metadata.zizmor_config(root, ".github/zizmor.yml"),
                "judge/scripts/pr-metadata/zizmor-default.yml",
            )
            policy = root / "custom.yml"
            policy.write_text("rules: {}\n")
            self.assertEqual(metadata.zizmor_config(root, "custom.yml"), str(policy))
            (root / "linked.yml").symlink_to(policy)
            for path in (
                "linked.yml",
                "missing.yml",
                "../outside.yml",
                "/outside.yml",
                "white\nspace.yml",
            ):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    metadata.zizmor_config(root, path)
