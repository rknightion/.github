"""Run the docs-check composite action's own shell over small documentation trees.

Each test starts from a tree that passes and plants one fault, so a check that stops looking
shows up as a missing failure.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parents[1] / ".github/actions/docs-check"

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
COMMAND = "printf 'listen.port\\nlog.level\\n'"


def action_script() -> str:
    lines = (ACTION / "action.yml").read_text().splitlines()
    start = lines.index("      run: |")
    return "\n".join(line[8:] for line in lines[start + 1 :]) + "\n"


class DocsCheckTests(unittest.TestCase):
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
        python = self.root / "bin/python3"
        python.parent.mkdir()
        python.symlink_to(sys.executable)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def change(self, name, old, new):
        path = self.root / name
        text = path.read_text()
        self.assertEqual(text.count(old), 1, f"{old!r} in {name}")
        path.write_text(text.replace(old, new))

    def check(self, *, kinds="fail", command="", pages="", column="Setting", annotate=False):
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", action_script()],
            cwd=self.root,
            env={
                "PATH": f"{self.root}/bin:{os.environ['PATH']}",
                "GITHUB_ACTION_PATH": str(ACTION),
                "GITHUB_ACTIONS": "true" if annotate else "false",
                "PAGE_KINDS": kinds,
                "SETTINGS_COMMAND": command,
                "SETTINGS_PAGES": pages,
                "SETTINGS_COLUMN": column,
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

    def test_link_faults_fail(self):
        self.write("docs/assets/x.png", "")
        faults = {
            "docs/install.md:11: error: dead link: gone.md": "[x](gone.md)",
            "link to a missing heading: settings.md#default": "[x](settings.md#default)",
            # The GitHub form of the anchor. The docs site drops the separator instead.
            "link to a missing heading: #series-cap--kill-switch": "[x](#series-cap--kill-switch)",
            "link to a missing heading: #not-a-heading-and": "[x](#not-a-heading-and)",
            "link leaves docs/": "[x](../README.md)",
            "dead link: gone.png": "![x](gone.png)",
            "dead link: other.md": '<a href="other.md">x</a>',
            # The site rewrites raw HTML links from the source file, so this one ends outside it.
            "dead link: ../assets/x.png": '<img src="../assets/x.png">',
            "dead link: in-list.md": "\n\n- item\n\n    [x](in-list.md)\n\n",
            "dead link: in-nested.md": "\n\n1. a\n    - b\n\n        [x](in-nested.md)\n\n",
            "dead link: in-note.md": "\n\n!!! note\n\n    [x](in-note.md)\n\n",
            "dead link: in-html.md": "\n\n<div>\n\n    <a href='in-html.md'>x</a>\n\n</div>\n\n",
            "dead link: after-tick.md": "\n\n- a ` b\n- c ` [x](after-tick.md)\n\n",
            "dead link: escaped.md": "[a \\] b](escaped.md)",
            "dead link: wrapped.md": "[a\nb](wrapped.md)",
            "dead link: badge.md": "[![x](https://example.com/x.png)](badge.md)",
            "dead link: lazy.md": "text\n    [x](lazy.md)\n\n",
            "link to a missing heading: #code-id": '[x](#code-id) `<a id="code-id">`',
            "link to a missing heading: #in-code": "[x](#in-code)\n\n    # in code\n\n",
            "link reference [gone] has no definition": "[x][gone]",
            "dead link: gone-too.md": "[x][here]\n\n[here]: gone-too.md",
        }
        for message, link in faults.items():
            with self.subTest(message):
                self.write("docs/install.md", INSTALL.replace("[settings](settings.md)", link))
                self.assert_fails(message)

    def test_links_that_work_on_the_site_pass(self):
        self.write("docs/assets/x.png", "")
        self.write("docs/assets/a&b.txt", "")
        self.write("docs/assets/foo_bar.txt", "")
        links = [
            "[x](assets/foo\\_bar.txt)",
            "[x](https://example.com/gone.md)",
            "[x](mailto:someone@example.com)",
            '[x](settings.md "Title")',
            "[x](<settings.md>)",
            "[x][here]\n\n[here]: settings.md#settings",
            "![x](assets/social-card.png)",
            '<a href="/example/anything/">x</a>',
            '<a href="settings.md#settings">x</a>',
            '<a href="settings/">x</a>',
            '<a href="assets/a&amp;b.txt">x</a>',
            "[x](assets/a&amp;b.txt)",
            "\n\n    [x](gone.md)\n    <a href='gone.md'>x</a>\n\n",
            "\n\n- item\n\n        [x](gone.md)\n\n",
            '<img src="assets/x.png">',
            "[x](#install_1)\n\n## Install\n\n",
            "[x](#mine)\n\n## Something else {#mine}\n\n",
            "[x](#in-a-list)\n\n- ## In a list\n\n",
            "`[x](gone.md)\nstill code`",
            "\\[x](gone.md)",
            "[x\\](gone.md)",
            "x](gone.md)",
            "<pre>\n[x](gone.md)\n</pre>\n\n",
            "[x](#log_level-setting)\n\n## `log_level` *setting*\n\n",
        ]
        for link in links:
            with self.subTest(link):
                self.write("docs/install.md", INSTALL.replace("[settings](settings.md)", link))
                code, output = self.check()
                self.assertEqual(code, 0, output)

    def test_docs_read_only_on_github_use_its_anchors(self):
        (self.root / "docs.toml").unlink()
        self.change("docs/install.md", "#series-cap-kill-switch", "#series-cap--kill-switch")
        page = (self.root / "docs/install.md").read_text()
        for link in (
            "[x](../README.md#example)",
            "[x](#install-1)\n\n## Install\n\n",
            '[x](#mine)\n\n<a id="mine"></a>\n\n',
        ):
            with self.subTest(link):
                self.write("docs/install.md", page.replace("[settings](settings.md)", link))
                code, output = self.check()
                self.assertEqual(code, 0, output)
        for anchor, heading in (
            ("series-cap-kill-switch", ""),
            ("install_1", "## Install"),
            ("mine", "## Something else {#mine}"),
        ):
            with self.subTest(anchor):
                link = f"[x](#{anchor})\n\n{heading}\n\n"
                self.write("docs/install.md", page.replace("[settings](settings.md)", link))
                self.assert_fails(f"link to a missing heading: #{anchor}")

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