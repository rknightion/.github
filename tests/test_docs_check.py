"""Run the docs-check composite action's own shell over small documentation trees.

Each test starts from a tree that passes and plants one fault, so a check that stops looking
shows up as a missing failure.
"""

import hashlib
import io
import os
import platform
import re
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from test_action_shell import step_script

ACTION = Path(__file__).resolve().parents[1] / ".github/actions/docs-check"
INSTALL_STEP = "    - name: Install uv for the check"
CHECK_STEP = "    - name: Check the docs"


def pinned_uv() -> str:
    found = re.search(r'DOCS_CHECK_UV_VERSION: "([0-9.]+)"', (ACTION / "action.yml").read_text())
    assert found
    return found[1]


MANIFEST = """[site]
name = "example"

[[site.nav]]
Home = "index.md"

[[site.nav]]
Guides = [{ "Install" = "install.md" }, { "Settings" = "settings.md" }]

[[site.nav]]
"Design records" = [{ "Engine" = "designs/engine.md" }]
"""
INDEX = "# Example\n\nStart with [the install guide](install.md#1-get-the-image).\n"
INSTALL = """---
description: Install it.
kind: guide  # a comment
reader: "operator"
---

# Install

## 1. Get the image

See [settings](settings.md) and [a section](#series-cap-kill-switch).

~~~sh
# not a heading, and [not a link](nowhere.md)
~~~

## Series cap / kill switch

Text, and `[code](nowhere.md)`.
"""
SETTINGS = """---
kind: reference
reader: operator
---

# Settings

| Setting | Default |
| --- | --- |
| `listen.port` | `8080` |
| `log.level` | `info` |

| Metric | Unit |
| --- | --- |
| `not.a.setting` | 1 |
"""
DESIGN = """---
kind: design
reader: contributor
design_status: built
---

# Engine design

This records a design. [Install](../install.md) says how it works today.

## Overview

Text.
"""
CASE = "---\nkind: guide\nreader: user\n---\n\n# Case\n\n{}\n"
COMMAND = "printf 'listen.port\\nlog.level\\n'"


# Markdown that hand-written patterns once got wrong, or could: what it is, the page's text, and the
# finding expected on the docs site and on GitHub. None means that the page is right.
DEAD = "dead link: gone.md"
MISSING = "link to a missing heading: #"
CASES = [
    # Links in each form.
    ("inline", "[x](gone.md)", DEAD, DEAD),
    ("image", "![x](gone.md)", DEAD, DEAD),
    ("title", "[x](ok.md \"Title\") [x](ok.md 'Title')", None, None),
    ("title on the next line", '[x](gone.md\n"Title")', DEAD, DEAD),
    ("angle brackets", "[x](<ok 2.md>)", None, None),
    ("brackets in the address", "[x](ok_(1).md)", None, None),
    ("text over two lines", "[a\nb](gone.md)", DEAD, DEAD),
    ("nested brackets", "[a [b] c](gone.md)", DEAD, DEAD),
    ("badge", "[![x](https://example.com/x.png)](gone.md)", DEAD, DEAD),
    ("reference", "[x][here]\n\n[here]: gone.md", DEAD, DEAD),
    ("reference that works", "[x][here]\n\n[here]: ok.md#case", None, None),
    ("unused definition", "[here]: gone.md", DEAD, DEAD),
    (
        "undefined reference",
        "[x][gone]",
        "link reference [gone] has no",
        "link reference [gone] has no",
    ),
    ("other sites", "[x](https://example.com/gone.md) [x](mailto:a@example.com)", None, None),
    ("raw HTML", '<a href="gone.md">x</a>', DEAD, DEAD),
    ("raw HTML in single quotes", "<a href='gone.md'>x</a>", DEAD, DEAD),
    ("raw HTML over two lines", '<a\n  href="gone.md">x</a>', DEAD, DEAD),
    ("raw HTML page address", '<a href="ok/">x</a>', None, None),
    ("raw HTML site address", '<a href="/example/anything/">x</a>', None, None),
    (
        "Markdown site address",
        "[x](/gone/)",
        "not relative to the page",
        "not relative to the page",
    ),
    # Where a link sits.
    ("in a list", "- item\n\n    [x](gone.md)", DEAD, DEAD),
    ("in a nested list", "1. a\n    - b\n\n        [x](gone.md)", DEAD, DEAD),
    ("in a table", "| a | b |\n| - | - |\n| c | [x](gone.md) |", DEAD, DEAD),
    ("in a footnote", "Text[^1].\n\n[^1]: [x](gone.md)", DEAD, DEAD),
    ("in an indented HTML block", "<div>\n    <a href='gone.md'>x</a>\n</div>", DEAD, DEAD),
    ("indented, in a paragraph", "text\n    [x](gone.md)", DEAD, DEAD),
    ("in an HTML block marked as Markdown", "<div markdown>\n\n[x](gone.md)\n\n</div>", DEAD, DEAD),
    # The site leaves Markdown in a plain HTML block as text. GitHub makes it a link.
    ("in a plain HTML block", "<div>\n\n[x](gone.md)\n\n</div>", None, DEAD),
    # Only the site has admonitions. On GitHub the indented text is code.
    ("in an admonition", "!!! note\n\n    [x](gone.md)", DEAD, None),
    # Text that only looks like a link.
    ("code", "`[x](gone.md)`", None, None),
    ("code over two lines", "`[x](gone.md)\nstill code`", None, None),
    ("code with a backtick in it", "``a ` [x](gone.md)``", None, None),
    ("a stray backtick in each item", "- a ` b\n- c ` [x](gone.md)", DEAD, DEAD),
    ("fenced code", "~~~sh\n[x](gone.md)\n~~~", None, None),
    ("fenced code with a title", '```yaml title="a.yaml"\n# [x](gone.md)\n```', None, None),
    ("fenced code in a list", "- a\n\n    ```sh\n    [x](gone.md)\n    ```", None, None),
    ("indented code", "Text.\n\n    [x](gone.md)\n    <a href='gone.md'>x</a>", None, None),
    ("indented code in a list", "- item\n\n        [x](gone.md)", None, None),
    ("comment", "<!-- [x](gone.md)\n<a href='gone.md'>x</a> -->", None, None),
    ("pre", "<pre>\n[x](gone.md)\n</pre>", None, None),
    ("escaped opening bracket", "\\[x](gone.md)", None, None),
    ("escaped closing bracket", "[x\\](gone.md)", None, None),
    ("escaped bracket in the text", "[a \\] b](gone.md)", DEAD, DEAD),
    ("escaped backslash before a link", "\\\\[x](gone.md)", DEAD, DEAD),
    ("no opening bracket", "x](gone.md)", None, None),
    # Escapes and character references in the address.
    ("backslash escape", "[x](foo\\_bar.txt)", None, None),
    (
        "backslash in raw HTML",
        "<a href='foo\\_bar.txt'>x</a>",
        "dead link: foo\\_bar",
        "dead link: foo\\_bar",
    ),
    ("character reference", "[x](a&amp;b.txt) <a href='a&amp;b.txt'>x</a>", None, None),
    ("percent encoding", "[x](ok%202.md)", None, None),
    # Headings and the anchors they get.
    ("separator dropped", "[x](#a-b)\n\n## A / b", None, MISSING + "a-b"),
    ("separator as two hyphens", "[x](#a--b)\n\n## A / b", MISSING + "a--b", None),
    ("repeated, site form", "[x](#a_1)\n\n## A\n\n## A", None, MISSING + "a_1"),
    ("repeated, GitHub form", "[x](#a-1)\n\n## A\n\n## A", MISSING + "a-1", None),
    ("accents, site form", "[x](#cafe)\n\n## Café", None, MISSING + "cafe"),
    ("accents, GitHub form", "[x](#café)\n\n## Café", MISSING + "caf", None),
    ("explicit id", "[x](#mine)\n\n## A {#mine}", None, MISSING + "mine"),
    ("explicit id replaces the slug", "[x](#a)\n\n## A {#mine}", MISSING + "a", MISSING + "a"),
    ("code and emphasis", "[x](#log_level-is-on)\n\n## `log_level` *is* _on_", None, None),
    ("link in a heading", "[x](#see-this)\n\n## See [this](ok.md)", None, None),
    ("theme icon", "[x](#fast)\n\n## :material-flash: Fast", None, MISSING + "fast"),
    ("underlined heading", "[x](#a-b)\n\nA b\n---", None, None),
    ("heading in a list", "[x](#a)\n\n- ## A", None, None),
    ("heading in fenced code", "[x](#a)\n\n~~~sh\n# a\n~~~", MISSING + "a", MISSING + "a"),
    ("heading in indented code", "[x](#a)\n\nText.\n\n    # a", MISSING + "a", MISSING + "a"),
    ("tab", '[x](#case-b)\n\n=== "B"\n\n    Text.', None, MISSING + "case-b"),
    ("HTML id", '[x](#mine)\n\n<a id="mine"></a>', None, None),
    ("HTML id in code", '[x](#mine) `<a id="mine">`', MISSING + "mine", MISSING + "mine"),
    # An include puts the changelog's headings and links into the page. GitHub shows the directive.
    ("include", '[x](#100)\n\n--8<-- "CHANGELOG.md"', None, MISSING + "100"),
    ("link in an include", '--8<-- "BAD.md"', DEAD, None),
]


class DocsCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.temp = Path(directory.name).resolve()
        output = cls.temp / "output"
        output.touch()
        # The uv on PATH if it is the pinned version, else the real download.
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", step_script("docs-check", INSTALL_STEP)],
            env=dict(
                os.environ,
                RUNNER_TEMP=str(cls.temp),
                RUNNER_OS="macOS" if platform.system() == "Darwin" else "Linux",
                RUNNER_ARCH="ARM64" if platform.machine() in ("arm64", "aarch64") else "X64",
                GITHUB_OUTPUT=str(output),
                DOCS_CHECK_UV_VERSION=pinned_uv(),
            ),
            check=True,
        )
        cls.uv = output.read_text().removeprefix("path=").strip()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        for name, text in {
            "docs.toml": MANIFEST,
            "docs/index.md": INDEX,
            "docs/install.md": INSTALL,
            "docs/settings.md": SETTINGS,
            "docs/designs/engine.md": DESIGN,
            "README.md": "# Example\n",
        }.items():
            self.write(name, text)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def change(self, name, old, new):
        path = self.root / name
        text = path.read_text()
        self.assertEqual(text.count(old), 1, f"{old!r} in {name}")
        path.write_text(text.replace(old, new))

    def check(self, *, kinds="fail", command="", pages="", column="Setting", annotate=False, **env):
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", step_script("docs-check", CHECK_STEP)],
            cwd=self.root,
            env={
                "PATH": os.environ["PATH"],
                "HOME": os.environ["HOME"],
                "RUNNER_TEMP": str(self.temp),
                "DOCS_CHECK_UV": self.uv,
                "GITHUB_ACTION_PATH": str(ACTION),
                "GITHUB_ACTIONS": "true" if annotate else "false",
                "PAGE_KINDS": kinds,
                "SETTINGS_COMMAND": command,
                "SETTINGS_PAGES": pages,
                "SETTINGS_COLUMN": column,
                **env,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def assert_fails(self, message, **inputs):
        code, output = self.check(**inputs)
        self.assertIn(message, output)
        self.assertEqual(code, 1, output)
        self.assertIn(": 1 errors, 0 warnings", output)

    def test_a_correct_tree_passes_every_check(self):
        code, output = self.check(command=COMMAND, pages="settings.md")
        self.assertEqual(code, 0, output)
        self.assertIn("4 pages, 4 links, 2 settings: 0 errors, 0 warnings", output)

    def test_page_kind_faults_fail(self):
        faults = {
            "docs/install.md:1: error: front matter needs kind": (
                "docs/install.md",
                "kind: guide  # a comment\n",
                "",
            ),
            "docs/install.md:3: error: kind is 'tutorial'": (
                "docs/install.md",
                "guide  #",
                "tutorial  #",
            ),
            "front matter needs reader": ("docs/settings.md", "reader: operator\n", ""),
            "reader is 'admin'": ("docs/settings.md", "reader: operator", "reader: admin"),
            "front matter needs design_status": (
                "docs/designs/engine.md",
                "design_status: built\n",
                "",
            ),
            "design_status is 'done'": ("docs/designs/engine.md", "status: built", "status: done"),
            "a design page has reader: contributor": (
                "docs/designs/engine.md",
                "reader: contributor",
                "reader: operator",
            ),
            "links, before its first section": (
                "docs/designs/engine.md",
                "[Install](../install.md) says how it works today.\n\n## Overview",
                "\n\n## Overview\n\n[Install](../install.md)",
            ),
            "design_status is only for kind: design": (
                "docs/settings.md",
                "reader: operator",
                "reader: operator\ndesign_status: built",
            ),
            "design pages belong in a 'Design records' group, not 'Design'": (
                "docs.toml",
                "Design records",
                "Design",
            ),
        }
        for message, (name, old, new) in faults.items():
            with self.subTest(message):
                before = (self.root / name).read_text()
                self.change(name, old, new)
                self.assert_fails(message)
                self.write(name, before)

    def test_a_link_to_another_design_is_not_a_link_to_a_current_page(self):
        self.write("docs/designs/other.md", DESIGN.replace("../install.md", "engine.md"))
        self.assert_fails("docs/designs/other.md:1: error: a design page links")

    def test_design_records_are_the_last_menu_group(self):
        with (self.root / "docs.toml").open("a") as manifest:
            manifest.write('\n[[site.nav]]\nMore = "install.md"\n')
        self.assert_fails("must be the last group")

    def test_warn_mode_reports_page_kinds_but_still_fails_a_dead_link(self):
        self.change("docs/install.md", "kind: guide  # a comment\n", "")
        code, output = self.check(kinds="warn")
        self.assertEqual(code, 0, output)
        self.assertIn("docs/install.md:1: warning: front matter needs kind", output)
        self.change("docs/install.md", "(settings.md)", "(setting.md)")
        code, output = self.check(kinds="warn")
        self.assertEqual(code, 1, output)
        self.assertIn(": 1 errors, 1 warnings", output)

    def test_index_changelog_and_unpublished_pages_need_no_kind(self):
        for name in ("changelog.md", "404.md", "sub/index.md", "AGENTS.md", "includes/words.md"):
            self.write(f"docs/{name}", "# Page\n")
        self.write("docs/notes/scratch.md", "[dead](nowhere.md)\n")
        self.change("docs.toml", 'name = "example"', 'name = "example"\nexclude = ["notes/**"]')
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_markdown_is_read_as_the_docs_site_and_github_read_it(self):
        for name in ("ok.md", "ok 2.md", "ok_(1).md", "foo_bar.txt", "a&b.txt"):
            self.write(f"docs/cases/{name}", CASE.format("Text."))
        self.write("CHANGELOG.md", "## 1.0.0\n")
        self.write("BAD.md", "[x](gone.md)\n")
        for number, (_, text, _, _) in enumerate(CASES):
            self.write(f"docs/cases/{number}.md", CASE.format(text))
        for column, renderer in ((2, "site"), (3, "GitHub")):
            if renderer == "GitHub":
                (self.root / "docs.toml").unlink()
            code, output = self.check()
            self.assertEqual(code, 1, output)
            for number, case in enumerate(CASES):
                with self.subTest(case[0], renderer=renderer):
                    prefix = f"docs/cases/{number}.md:"
                    found = [line for line in output.splitlines() if line.startswith(prefix)]
                    if case[column] is None:
                        self.assertEqual(found, [])
                    else:
                        self.assertEqual(len(found), 1, found)
                        self.assertIn(case[column], found[0])

    def test_link_faults_fail(self):
        faults = {
            "docs/install.md:11: error: dead link: gone.md": "[x](gone.md)",
            "docs/install.md:13: error: dead link: a_b.md": "\n\n[x](a\\_b.md)",
            "docs/install.md:11: error: link to a missing heading: settings.md#default": (
                "[x](settings.md#default)"
            ),
            "link leaves docs/": "[x](../README.md)",
        }
        for message, link in faults.items():
            with self.subTest(message):
                self.write("docs/install.md", INSTALL.replace("[settings](settings.md)", link))
                self.assert_fails(message)

    def test_a_link_to_a_file_the_hub_adds_passes(self):
        self.change("docs/install.md", "[settings](settings.md)", "![x](assets/social-card.png)")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_docs_read_only_on_github_may_link_to_the_repository(self):
        (self.root / "docs.toml").unlink()
        self.change("docs/install.md", "#series-cap-kill-switch", "#series-cap--kill-switch")
        self.change("docs/install.md", "(settings.md)", "(../README.md#example)")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_front_matter_that_is_not_yaml_fails(self):
        self.change("docs/settings.md", "kind: reference", "kind: [reference")
        code, output = self.check(kinds="warn")
        self.assertEqual(code, 1, output)
        self.assertIn("docs/settings.md:1: error: front matter is not YAML", output)

    def test_the_caller_and_the_check_do_not_disturb_each_other(self):
        for name in ("markdown", "yaml", "tomllib"):
            self.write(f"{name}.py", "raise SystemExit('imported a module of the caller')\n")
        command = 'test "$UV_PYTHON $PYTHONPATH $PATH" = "$WANT"; ' + COMMAND
        path = os.environ["PATH"]
        with tempfile.TemporaryDirectory() as directory:
            code, output = self.check(
                command=command,
                pages="settings.md",
                RUNNER_TEMP=directory,
                UV_PYTHON="2.7",
                UV_DEFAULT_INDEX="https://packages.example.invalid/simple",
                PYTHONPATH=str(self.root),
                WANT=f"2.7 {self.root} {path}",
            )
        self.assertEqual(code, 0, output)

    def test_uv_is_installed_only_when_its_checksum_matches(self):
        def install(broken):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                name = "uv-x86_64-unknown-linux-musl"
                payload = b"#!/bin/sh\necho uv\n"
                archive = root / f"{name}.tar.gz"
                with tarfile.open(archive, "w:gz") as tar:
                    member = tarfile.TarInfo(f"{name}/uv")
                    member.size, member.mode = len(payload), 0o755
                    tar.addfile(member, io.BytesIO(payload))
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                sums = "" if broken == "empty" else f"{digest}  {name}.tar.gz\n"
                (root / f"{name}.tar.gz.sha256").write_text(sums)
                if broken == "tampered":
                    archive.write_bytes(archive.read_bytes() + b"x")
                (root / "bin").mkdir()
                curl = root / "bin/curl"
                curl.write_text(
                    "#!/bin/bash\nset -eu\n"
                    "while (($#)); do [[ $1 != --output ]] || out=$2; url=$1; shift; done\n"
                    f'cp "{root}/${{url##*/}}" "$out"\n'
                )
                curl.chmod(0o755)
                output = root / "output"
                output.touch()
                result = subprocess.run(
                    ["bash", "-euo", "pipefail", "-c", step_script("docs-check", INSTALL_STEP)],
                    env={
                        "PATH": f"{root}/bin:/usr/bin:/bin",
                        "RUNNER_TEMP": directory,
                        "RUNNER_OS": "Linux",
                        "RUNNER_ARCH": "X64",
                        "GITHUB_OUTPUT": str(output),
                        "DOCS_CHECK_UV_VERSION": "0.0.1",
                    },
                    capture_output=True,
                    text=True,
                    check=False,
                )
                path = output.read_text().removeprefix("path=").strip()
                return result.returncode, bool(path) and os.access(path, os.X_OK), result.stdout

        self.assertEqual(install(None)[:2], (0, True))
        for broken in ("tampered", "empty"):
            with self.subTest(broken):
                code, installed, output = install(broken)
                self.assertEqual((code, installed), (1, False), output)
                self.assertIn("checksum mismatch", output)

    def test_a_menu_entry_without_a_page_fails(self):
        self.change("docs.toml", '"install.md"', '"installing.md"')
        self.assert_fails("the menu names a page that does not exist: installing.md")

    def test_settings_are_compared_both_ways(self):
        self.assert_fails(
            "docs/settings.md:1: error: setting is in the code but not documented: log.format",
            command=COMMAND + "; echo log.format",
            pages="settings.md",
        )
        self.assert_fails(
            "docs/settings.md:11: error: documented setting is not in the code: log.level",
            command="echo listen.port",
            pages="docs/settings.md",
        )

    def test_a_settings_check_that_sees_nothing_fails(self):
        for command, pages, message in (
            ("true", "settings.md", "printed no settings"),
            (COMMAND + "; false", "settings.md", "failed with exit 1"),
            (COMMAND, "gone.md", "not a published page: gone.md"),
            (COMMAND, "", "go together"),
        ):
            with self.subTest(message):
                code, output = self.check(command=command, pages=pages)
                self.assertNotEqual(code, 0, output)
                self.assertIn(message, output)
        code, output = self.check(command=COMMAND, pages="settings.md", column="Key")
        self.assertEqual(code, 1, output)
        self.assertIn("no table on this settings page has 'Key' as its first column", output)

    def test_findings_become_annotations_that_page_text_cannot_forge(self):
        self.change("docs/settings.md", "reader: operator", "reader: 100%0A::error::x")
        code, output = self.check(annotate=True)
        self.assertEqual(code, 1, output)
        self.assertIn(
            "::error file=docs/settings.md,line=3::reader is '100%250A::error::x'", output
        )

    def test_a_repository_without_docs_is_an_error(self):
        (self.root / "docs").rename(self.root / "pages")
        code, output = self.check()
        self.assertEqual(code, 2, output)
        self.assertIn("no docs directory", output)


if __name__ == "__main__":
    unittest.main()
