import ast
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/pr-metadata/repo_hygiene.py"
WORKFLOW = ROOT / ".github/workflows/pr-metadata.yml"


def load_module():
    spec = importlib.util.spec_from_file_location("pr_repo_hygiene", SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RunnerPythonTests(unittest.TestCase):
    def test_checker_scripts_parse_on_an_older_runner_python(self):
        # The reusable workflow runs these with the runner's own python3.
        for script in sorted(SCRIPT.parent.glob("*.py")):
            with self.subTest(script=script.name):
                ast.parse(script.read_text(encoding="utf-8"), feature_version=(3, 10))


class RepoHygieneTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.tree = Path(self.temporary.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", "Base line\nExisting em \u2014 dash\nExisting en \u2013 dash\n")
        self.write("justfile", "default:\n\t@just --list\n")
        self.base = self.commit("base")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        target = self.tree if cwd is None else cwd
        return subprocess.check_output(
            ["git", "-C", str(target), *args],
            text=True,
        ).strip()

    def write(self, path: str, content: str) -> None:
        file = self.tree / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def commit(self, message: str = "fixture") -> str:
        self.git("add", "-A")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_cli(
        self,
        base: str,
        head: str,
        *,
        tree: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        target = self.tree if tree is None else tree
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), str(target), base, head],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            stdin=subprocess.DEVNULL,
        )

    def test_clean_diff_passes(self):
        self.write("src/app.py", "def ok() -> bool:\n    return True\n")
        self.write("scripts/helper.py", "print('ok')\n")
        self.write("docs/guide.md", "Use spaced hyphens - never em or en dashes.\n")
        head = self.commit("clean")
        self.assertEqual(self.module.check_hygiene(self.tree, self.base, head), [])
        result = self.run_cli(self.base, head)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_newly_added_root_makefile_fails(self):
        self.write("Makefile", "all:\n\t@true\n")
        head = self.commit("add makefile")
        violations = self.module.check_hygiene(self.tree, self.base, head)
        self.assertEqual(len(violations), 1)
        self.assertIn("Makefile", violations[0])
        result = self.run_cli(self.base, head)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("::error title=Repository hygiene::", result.stdout)
        self.assertIn("Makefile", result.stdout)

    def test_existing_makefile_modification_deletion_and_nested_makefile_allowed(self):
        self.write("Makefile", "all:\n\t@true\n")
        base = self.commit("existing makefile")

        self.write("Makefile", "all:\n\t@echo ok\n")
        head_mod = self.commit("modify makefile")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head_mod), [])

        self.git("rm", "Makefile")
        head_del = self.commit("delete makefile")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head_del), [])

        self.write("sub/Makefile", "all:\n\t@true\n")
        head_nested = self.commit("nested makefile")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head_nested), [])

    def test_dashes_in_copied_skills_and_the_generated_changelog_pass(self):
        for path in (
            "vended/skills/demo/SKILL.md",
            ".agents/skills/demo/references/notes.md",
            "CHANGELOG.md",
        ):
            self.write(path, "An upstream line \u2014 kept as written\n")
        self.write("docs/skills/demo.md", "Our own line \u2014 still flagged\n")
        head = self.commit("copied text")
        violations = self.module.check_hygiene(self.tree, self.base, head)
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("docs/skills/demo.md", violations[0])

    def test_newly_added_scripts_sh_fails(self):
        for path in ("scripts/run.sh", "scripts/sub/deploy.sh"):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                self.write(path, "#!/usr/bin/env bash\necho ok\n")
                head = self.commit(f"add {path}")
                violations = self.module.check_hygiene(self.tree, self.base, head)
                self.assertEqual(len(violations), 1, violations)
                self.assertIn(path, violations[0])

    def test_existing_scripts_sh_modification_deletion_and_other_paths_allowed(self):
        self.write("scripts/existing.sh", "#!/usr/bin/env bash\necho v1\n")
        base = self.commit("existing script")

        self.write("scripts/existing.sh", "#!/usr/bin/env bash\necho v2\n")
        self.write("scripts/tool.py", "print('ok')\n")
        self.write("tools/scripts/helper.sh", "#!/usr/bin/env bash\necho ok\n")
        head_mod = self.commit("modify script")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head_mod), [])

        self.git("rm", "scripts/existing.sh")
        head_del = self.commit("delete script")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head_del), [])

    def test_codex_added_modified_and_typechanged_fail_while_deletion_passes(self):
        self.write("codex/notes.txt", "scratch\n")
        head_add = self.commit("add codex")
        violations = self.module.check_hygiene(self.tree, self.base, head_add)
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("codex/notes.txt", violations[0])

        self.write("codex/notes.txt", "updated scratch\n")
        head_mod = self.commit("modify codex")
        violations = self.module.check_hygiene(self.tree, head_add, head_mod)
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("codex/notes.txt", violations[0])

        (self.tree / "codex/notes.txt").unlink()
        (self.tree / "codex/notes.txt").symlink_to("../README.md")
        head_type = self.commit("typechange codex")
        violations = self.module.check_hygiene(self.tree, head_mod, head_type)
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("codex/notes.txt", violations[0])

        self.git("rm", "codex/notes.txt")
        head_del = self.commit("delete codex")
        self.assertEqual(self.module.check_hygiene(self.tree, head_type, head_del), [])

        self.write("docs/codex/guide.md", "Plain guide.\n")
        self.write("codex.md", "Plain file.\n")
        head_other = self.commit("unrelated codex name")
        self.assertEqual(self.module.check_hygiene(self.tree, head_del, head_other), [])

    def test_em_and_en_dashes_in_added_markdown_lines_fail_with_line_numbers(self):
        lines = [f"Line {i}" for i in range(1, 22)]
        self.write("docs/notes.md", "\n".join(lines) + "\n")
        base = self.commit("base notes")

        lines[1] = "Line 2 clean update"
        lines[14] = "Line 15 has an em \u2014 dash"
        lines[19] = "Line 20 has an en \u2013 dash"
        self.write("docs/notes.md", "\n".join(lines) + "\n")
        self.write("docs/UPPER.MD", "First line\nSecond \u2013 line\n")
        self.write("docs/Release Notes.md", "++ heading with \u2014 em dash\n")
        head = self.commit("add dashes")

        violations = self.module.check_hygiene(self.tree, base, head)
        self.assertEqual(len(violations), 4, violations)
        joined = "\n".join(violations)
        self.assertIn("docs/notes.md:15:", joined)
        self.assertIn("docs/notes.md:20:", joined)
        self.assertIn("docs/UPPER.MD:2:", joined)
        self.assertIn("docs/Release Notes.md:1:", joined)

    def test_existing_deleted_non_md_and_base_only_dashes_do_not_fail(self):
        self.git("switch", "-c", "pr")
        # Modify README.md without touching the existing em/en dash lines, and delete the en dash line.
        self.write("README.md", "Base line\nExisting em \u2014 dash\nAdded clean line\n")
        self.write("src/code.py", "# comment with \u2014 and \u2013\n")
        self.write("notes.txt", "Text with \u2014 and \u2013\n")
        head = self.commit("pr clean")

        self.git("switch", "main")
        self.write("docs/base-only.md", "Main added \u2014 dash after branch point\n")
        base = self.commit("base advance")

        self.git("switch", "pr")
        self.assertEqual(self.module.check_hygiene(self.tree, base, head), [])

    def test_typechange_symlink_to_markdown_file_checks_dashes(self):
        link = self.tree / "docs/linked.md"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to("../README.md")
        base = self.commit("add symlink")

        link.unlink()
        link.write_text("Clean line\nBad \u2014 dash\n", encoding="utf-8")
        head = self.commit("replace symlink with file")

        violations = self.module.check_hygiene(self.tree, base, head)
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("docs/linked.md:2:", violations[0])

    def test_gitattributes_no_diff_and_nul_bytes_cannot_bypass_markdown_dash_check(self):
        self.write(".gitattributes", "*.md -diff\n")
        self.write("docs/attributed.md", "Clean line\nAdded em \u2014 dash\n")
        (self.tree / "docs/with-nul.md").write_bytes(
            b"Header\x00byte\nAdded en \xe2\x80\x93 dash\n"
        )
        head = self.commit("gitattributes and nul bypass attempt")

        violations = self.module.check_hygiene(self.tree, self.base, head)
        self.assertEqual(len(violations), 2, violations)
        joined = "\n".join(violations)
        self.assertIn("docs/attributed.md:2:", joined)
        self.assertIn("docs/with-nul.md:2:", joined)

    def test_git_safety_errors_fail_closed(self):
        self.write("docs/ok.md", "Clean\n")
        head = self.commit("ok")

        for bad_base, bad_head in (
            ("--help", head),
            (self.base, "--help"),
            ("abc123", head),
            (self.base, "f" * 40),
        ):
            with self.subTest(base=bad_base, head=bad_head):
                with self.assertRaises(ValueError):
                    self.module.check_hygiene(self.tree, bad_base, bad_head)
                result = self.run_cli(bad_base, bad_head)
                self.assertEqual(result.returncode, 1)
                self.assertIn("::error title=Repository hygiene::", result.stdout)

        # HEAD mismatch
        result = self.run_cli(self.base, self.base)
        self.assertEqual(result.returncode, 1)
        self.assertIn("different commit", result.stdout)

        # Shallow checkout
        with tempfile.TemporaryDirectory() as shallow_dir:
            shallow = Path(shallow_dir) / "shallow"
            self.git("clone", "--depth=1", self.tree.as_uri(), str(shallow))
            result = self.run_cli(self.base, head, tree=shallow)
            self.assertEqual(result.returncode, 1)
            self.assertIn("shallow", result.stdout)

        # Unrelated history (0 merge bases)
        self.git("checkout", "--orphan", "unrelated")
        self.git("rm", "-rf", ".")
        self.write("README.md", "Orphan\n")
        orphan = self.commit("orphan")
        result = self.run_cli(self.base, orphan)
        self.assertEqual(result.returncode, 1)
        self.assertIn("merge-base", result.stdout)

        # Criss-cross merge (2 merge bases)
        self.git("checkout", "-B", "branch-a", self.base)
        self.write("a.txt", "a\n")
        commit_a = self.commit("a")
        self.git("checkout", "-B", "branch-b", self.base)
        self.write("b.txt", "b\n")
        commit_b = self.commit("b")
        self.git("checkout", "branch-a")
        self.git("merge", "--no-edit", commit_b)
        cross_base = self.git("rev-parse", "HEAD")
        self.git("checkout", "branch-b")
        self.git("merge", "--no-edit", commit_a)
        cross_head = self.git("rev-parse", "HEAD")
        result = self.run_cli(cross_base, cross_head)
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly one merge base", result.stdout)

    def violations_for(self, files, base=None):
        for path, content in files.items():
            self.write(path, content)
        head = self.commit("change")
        return self.module.check_hygiene(self.tree, base or self.base, head)

    def assert_violation_lines(self, violations, expected):
        self.assertEqual(sorted(v.split(": ", 1)[0] for v in violations), sorted(expected))

    def test_unspecced_magicmock_fails_and_specced_or_named_exception_passes(self):
        bad = (
            "from unittest import mock\n"
            "from unittest.mock import MagicMock, MagicMock as Fake\n"
            "a = MagicMock()\n"
            "b = mock.MagicMock(return_value=1)\n"
            "c = Fake(spec=None)\n"
            "d = MagicMock(\n"
            "    name='d',\n"
            ")\n"
            "e = MagicMock()  # hygiene-allow: unspecced-mock\n"
        )
        self.assert_violation_lines(
            self.violations_for({"tests/test_bad.py": bad}),
            [f"tests/test_bad.py:{n}" for n in (3, 4, 5, 6, 9)],
        )

        self.git("reset", "--hard", self.base)
        good = (
            "from unittest.mock import MagicMock, create_autospec\n"
            "a = MagicMock(spec=Path)\n"
            "b = MagicMock(spec_set=Path)\n"
            "c = MagicMock(Path)\n"
            "d = create_autospec(Path)\n"
            "e = MagicMock()  # hygiene-allow: unspecced-mock no real type exists\n"
            "# hygiene-allow: unspecced-mock no real type exists\n"
            "f = MagicMock()\n"
            "g = 'MagicMock()'\n"
        )
        self.assertEqual(self.violations_for({"tests/test_good.py": good}), [])

    def test_existing_magicmock_is_left_alone(self):
        self.write("app.py", "from unittest.mock import MagicMock\na = MagicMock()\n")
        base = self.commit("existing mock")
        changed = "from unittest.mock import MagicMock\na = MagicMock()\nb = 1\n"
        self.assertEqual(self.violations_for({"app.py": changed}, base), [])

    def test_unparseable_python_fails_only_when_it_adds_a_mock(self):
        self.assertEqual(self.violations_for({"a.py": "# MagicMock\ndef (:\n"}), [])
        violations = self.violations_for({"b.py": "x = MagicMock()\ndef (:\n"})
        self.assert_violation_lines(violations, ["b.py:1"])

    def test_named_exception_is_honoured_when_python_cannot_be_parsed(self):
        source = (
            "a = MagicMock()  # hygiene-allow: unspecced-mock no real type exists\n"
            "# hygiene-allow: unspecced-mock no real type exists\n"
            "b = MagicMock()\n"
            "c = MagicMock()\n"
            "def (:\n"
        )
        self.assert_violation_lines(self.violations_for({"a.py": source}), ["a.py:4"])

    def test_action_version_pin_in_new_test_line_fails(self):
        sha = "0123456789abcdef" * 2 + "01234567"
        bad = (
            'A = "actions/checkout@v4"\n'  # hygiene-allow: test-pin example of the fault
            f'B = "example/repo/.github/workflows/ci.yml@{sha}"\n'
        )
        self.assert_violation_lines(
            self.violations_for({"tests/test_pins.py": bad}),
            ["tests/test_pins.py:1", "tests/test_pins.py:2"],
        )
        self.git("reset", "--hard", self.base)
        self.assert_violation_lines(
            self.violations_for({"src/pins.test.ts": bad}),
            ["src/pins.test.ts:1", "src/pins.test.ts:2"],
        )

    def test_shape_checks_named_security_pins_and_non_tests_pass(self):
        pin = "actions/checkout@v4"  # hygiene-allow: test-pin example of the fault
        good = (
            'SHAPE = r"actions/checkout@[0-9a-f]{40}"\n'
            f'A = "{pin}"  # hygiene-allow: test-pin known bad release\n'
            "# hygiene-allow: test-pin known bad release\n"
            f'B = "{pin}"\n'
            'C = "github.com/example/module@v1.2.3"\n'  # hygiene-allow: test-pin not an action
        )
        files = {
            "tests/test_good.py": good,
            "scripts/tool.py": f'A = "{pin}"\n',
            "tests/fixtures/workflow.py": f'A = "{pin}"\n',
        }
        self.assertEqual(self.violations_for(files), [])

    def test_wording_copied_from_a_workflow_or_doc_fails(self):
        sentence = "Deploys wait for the previous rollout to finish"
        step = "name: Publish every package to the registry"
        self.write("docs/guide.md", sentence + ".\n")
        self.write(".github/workflows/ship.yml", step + "\n")
        base = self.commit("sources")
        bad = f'DOC = "docs/guide.md"\nA = "{sentence}"\nB = "{step}"\n'
        violations = self.violations_for({"tests/test_words.py": bad}, base)
        self.assert_violation_lines(violations, ["tests/test_words.py:2", "tests/test_words.py:3"])
        self.assertIn("docs/guide.md", " ".join(violations))
        self.assertIn(".github/workflows/ship.yml", " ".join(violations))

    def test_own_wording_short_strings_and_named_exception_pass(self):
        sentence = "Deploys wait for the previous rollout to finish"
        self.write("docs/guide.md", sentence + ".\nrunner label\n")
        base = self.commit("sources")
        files = {
            "tests/test_words.py": (
                'DOC = "docs/guide.md"\n'
                'A = "A sentence that only the test itself contains"\n'
                'B = "runner label"\n'
                f'C = "{sentence}"  # hygiene-allow: copied-wording legal notice\n'
            ),
            # This test reads no workflow or doc, so a shared message is its own.
            "tests/test_message.py": f'A = "{sentence}"\n',
        }
        self.assertEqual(self.violations_for(files, base), [])

    def test_annotation_escaping_prevents_workflow_command_injection(self):
        self.write("scripts/bad%0A::warning::injected.sh", "#!/usr/bin/env bash\n")
        head = self.commit("weird name")
        result = self.run_cli(self.base, head)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("scripts/bad%250A::warning::injected.sh", result.stdout)
        self.assertNotIn("\n::warning::injected", result.stdout)

    def test_pr_metadata_workflow_wires_opt_in_repo_hygiene(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("check-repo-hygiene:", text)
        self.assertIn("inputs.check-repo-hygiene", text)
        self.assertIn(
            'python3 -I judge/scripts/pr-metadata/repo_hygiene.py head "$BASE_SHA" "$HEAD_SHA"',
            text,
        )
        # Verify default is false so existing callers are never broken before opting in.
        block = text.split("check-repo-hygiene:", 1)[1].split("\n\n", 1)[0]
        self.assertRegex(block, r"type:\s*boolean")
        self.assertRegex(block, r"default:\s*false")
        # Verify ENABLED, head checkout if:, and head fetch-depth: all reference check-repo-hygiene.
        enabled_line = next(line for line in text.splitlines() if "ENABLED:" in line)
        self.assertIn("inputs.check-repo-hygiene", enabled_line)
        head_section = text.split("- name: Checkout the pull request head", 1)[1].split(
            "- name:", 1
        )[0]
        head_if = next(line for line in head_section.splitlines() if "if:" in line)
        head_depth = next(line for line in head_section.splitlines() if "fetch-depth:" in line)
        self.assertIn("inputs.check-repo-hygiene", head_if)
        self.assertIn("inputs.check-repo-hygiene", head_depth)
        # Ensure BASE_SHA and HEAD_SHA are passed through env, not direct expression interpolation in run.
        hygiene_section = text.split("- name: Check repository hygiene", 1)[1].split(
            "\n      - name:", 1
        )[0]
        self.assertIn("BASE_SHA: ${{ github.event.pull_request.base.sha }}", hygiene_section)
        self.assertIn("HEAD_SHA: ${{ github.event.pull_request.head.sha }}", hygiene_section)
        self.assertNotIn("${{ github.event", hygiene_section.split("run:", 1)[1])


if __name__ == "__main__":
    unittest.main()
