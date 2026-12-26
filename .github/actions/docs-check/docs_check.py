#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11.5"
# dependencies = [
#   "markdown==3.11.5",
#   "markdown-it-py==4.4.0",
#   "mdit-py-plugins==0.8.0",
#   "pygments==2.21.0",
#   "pymdown-extensions==14.0.1",
#   "pyyaml==6.0.5",
# ]
# ///
"""Check a repository's published docs: page kinds, links and headings, and settings pages.

The rules and the caller snippet are in docs/docs-check/README.md. Real parsers read the pages: the
docs site's own, Python-Markdown with its extensions, or a GitHub one where there is no site. The
composite action installs them from docs_check.py.lock, apart from the caller's environment.
"""

import argparse
import html
import os
import re
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

import pymdownx.emoji
import pymdownx.slugs
import yaml
from markdown import Markdown
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor, ReferenceInlineProcessor
from markdown.treeprocessors import Treeprocessor
from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline
from mdit_py_plugins.footnote import footnote_plugin

KINDS = ("guide", "explanation", "reference", "design")
READERS = ("operator", "user", "integrator", "contributor")
DESIGN_STATUSES = ("proposed", "approved", "built", "superseded")
DESIGN_GROUP = "Design records"

# Pages with no single job: a landing page, the release history and the error page.
EXEMPT_NAMES = {"index.md", "readme.md", "changelog.md", "404.md"}
# Files the docs hub never publishes (its exclude_docs.py and apply_page_meta.py hold the originals).
UNPUBLISHED = ("**/CLAUDE.md", "**/AGENTS.md", "**/GEMINI.md", ".claude/**", "superpowers/**")
SNIPPET_DIRS = {"includes", "snippets", "_includes", "_snippets"}
# Files the docs hub adds at build time, so a link to one is not dead.
HUB_DIRS = ("overrides/", "stylesheets/", "javascripts/", "fonts/")
HUB_FILES = {
    "assets/social-card.png",
    "assets/social-card.svg",
    "assets/project-icon.svg",
    "assets/project-icon-solid.svg",
}

# The Markdown extensions of the docs sites. Keep in step with the docs hub's shared configuration;
# options that change only the look of a page are left out.
SITE_EXTENSIONS = [
    "abbr",
    "admonition",
    "attr_list",
    "def_list",
    "footnotes",
    "md_in_html",
    "tables",
    "toc",
    "pymdownx.arithmatex",
    "pymdownx.betterem",
    "pymdownx.blocks.admonition",
    "pymdownx.caret",
    "pymdownx.critic",
    "pymdownx.details",
    "pymdownx.emoji",
    "pymdownx.highlight",
    "pymdownx.inlinehilite",
    "pymdownx.keys",
    "pymdownx.mark",
    "pymdownx.smartsymbols",
    "pymdownx.snippets",
    "pymdownx.superfences",
    "pymdownx.tabbed",
    "pymdownx.tasklist",
    "pymdownx.tilde",
]
SITE_OPTIONS: dict[str, dict[str, Any]] = {
    "pymdownx.arithmatex": {"generic": True},
    "pymdownx.betterem": {"smart_enable": "all"},
    "pymdownx.emoji": {
        "emoji_index": pymdownx.emoji.twemoji,
        "emoji_generator": pymdownx.emoji.to_svg,
    },
    "pymdownx.tabbed": {
        "alternate_style": True,
        "combine_header_slug": True,
        "slugify": pymdownx.slugs.slugify(case="lower"),
    },
    "pymdownx.tasklist": {"custom_checkbox": True},
}
# Set on a link written in Markdown, to tell it from raw HTML in the rendered page.
MARK = "data-docs-check"


@dataclass
class Finding:
    path: str
    line: int
    message: str
    warning: bool = False


@dataclass
class Link:
    target: str
    from_html: bool
    in_opening: bool = False  # before the page's first section
    line: int = 1


@dataclass
class Page:
    name: str  # path from docs/, with forward slashes
    path: Path
    meta: dict[str, tuple[str, int]] = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)
    anchors: set[str] = field(default_factory=set)
    # Each table as rows, each row as its first cell: the text, the code spans in it, and the line.
    tables: list[list[tuple[str, list[str], int]]] = field(default_factory=list)


class MarkdownLinks(Treeprocessor):
    """Mark links made by Markdown. Raw HTML is still a placeholder when this runs."""

    def run(self, root: ElementTree.Element) -> None:
        for element in root.iter():
            if element.tag in ("a", "img"):
                element.set(MARK, "")


class ReferenceProbe(ReferenceInlineProcessor):
    """Python-Markdown's [text][label] links, noting each label that has no definition."""

    def __init__(self, md: Markdown, missing: dict[str, None]) -> None:
        super().__init__(r"\[", md)
        self.missing = missing

    def evalId(self, data: str, index: int, text: str) -> tuple[str | None, int, bool]:
        label, end, handled = super().evalId(data, index, text)
        known = self.md.references if self.md else {}
        if handled and label and " ".join(label.split()) not in known:
            self.missing[label] = None
        return label, end, handled


class Icon(InlineProcessor):
    """The site theme's own icons, such as :material-check:, which are not in the emoji index."""

    def handleMatch(self, m: re.Match[str], data: str) -> tuple[ElementTree.Element, int, int]:
        return ElementTree.Element("span"), m.start(0), m.end(0)


class SiteChecks(Extension):
    def __init__(self, missing: dict[str, None]) -> None:
        super().__init__()
        self.missing = missing

    def extendMarkdown(self, md: Markdown) -> None:
        md.treeprocessors.register(MarkdownLinks(md), "docs-check-links", 1)
        md.inlinePatterns.register(ReferenceProbe(md, self.missing), "reference", 170)
        icon = Icon(r":(?:material|fontawesome|octicons|simple)-[\w-]+:", md)
        md.inlinePatterns.register(icon, "docs-check-icon", 76)


def render_for_site(text: str, root: Path) -> tuple[str, list[str], list[str]]:
    """The page as the docs site renders it, its link definitions and the undefined references."""
    missing: dict[str, None] = {}
    # The hub puts a file from outside docs/, such as the changelog, into the page that includes it.
    snippets = {
        "base_path": [str(root / "docs"), str(root)],
        "auto_append": ["includes/abbreviations.md"],
    }
    md = Markdown(
        extensions=[*SITE_EXTENSIONS, SiteChecks(missing)],
        extension_configs={**SITE_OPTIONS, "pymdownx.snippets": snippets},
    )
    rendered = md.convert(text)
    return rendered, [target for target, _ in md.references.values()], list(missing)


def render_for_github(text: str) -> tuple[str, list[str], list[str]]:
    """The same for a page read on GitHub, which uses CommonMark with tables and footnotes."""
    missing: dict[str, None] = {}

    def probe(state: StateInline, silent: bool) -> bool:
        """Note a [text][label] whose label has no definition, and leave it to the other rules."""
        if state.src[state.pos] != "[":
            return False
        helper = state.md.helpers.parseLinkLabel
        end = helper(state, state.pos)
        if end >= 0 and state.src[end + 1 : end + 2] == "[":
            close = helper(state, end + 1)
            label = state.src[end + 2 : close] if close >= 0 else ""
            known = {name.casefold() for name in state.env.get("references", {})}
            if (
                label.strip()
                and not label.startswith("^")
                and " ".join(label.split()).casefold() not in known
            ):
                missing[label] = None
        return False

    md = MarkdownIt("commonmark").enable(["table", "strikethrough"]).use(footnote_plugin)
    md.inline.ruler.before("link", "docs-check-reference", probe)
    env: dict[str, Any] = {}
    tokens = md.parse(text, env)
    for token in tokens:
        for child in token.children or []:
            if child.type in ("link_open", "image"):
                child.attrSet(MARK, "")
    definitions = [entry["href"] for entry in env.get("references", {}).values()]
    return md.renderer.render(tokens, md.options, env), definitions, list(missing)


def github_slug(text: str) -> str:
    """GitHub drops punctuation and turns every space into a hyphen: "a / b" is a--b."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


class RenderedPage(HTMLParser):
    """Collects the links, anchors and tables of a rendered page into a Page."""

    def __init__(self, page: Page, github: bool) -> None:
        super().__init__()
        self.page = page
        self.github = github
        self.opening = True
        self.heading: list[str] | None = None
        self.slugs: set[str] = set()
        self.cells = 0  # cells seen in the current table row
        self.cell: list[str] | None = None
        self.codes: list[str] = []
        self.code: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        for key in ("id", "name"):
            if value := values.get(key):
                self.page.anchors.add(value)
        for key in ("href", "src"):
            if value := values.get(key):
                self.page.links.append(Link(value, MARK not in values, self.opening))
        if re.fullmatch(r"h[1-6]", tag):
            self.heading = []
            self.opening = self.opening and tag == "h1"
        elif tag == "table":
            self.page.tables.append([])
        elif tag == "tr":
            self.cells = 0
        elif tag in ("td", "th"):
            self.cells += 1
            self.cell, self.codes = ([] if self.cells == 1 else None), []
        elif tag == "code":
            self.code = []

    def handle_endtag(self, tag: str) -> None:
        if re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            if self.github:
                base = anchor = github_slug("".join(self.heading))
                count = 0
                while anchor in self.slugs:
                    count += 1
                    anchor = f"{base}-{count}"
                self.slugs.add(anchor)
                self.page.anchors.add(anchor)
            self.heading = None
        elif tag == "code" and self.code is not None:
            self.codes.append("".join(self.code).strip())
            self.code = None
        elif tag in ("td", "th") and self.cell is not None:
            if self.page.tables:
                self.page.tables[-1].append(("".join(self.cell).strip(), self.codes, 1))
            self.cell = None

    def handle_data(self, data: str) -> None:
        for text in (self.heading, self.cell, self.code):
            if text is not None:
                text.append(data)


def split_front_matter(text: str) -> tuple[str, str]:
    """The front matter, and the text with it blanked so that line numbers stay the same."""
    lines = text.split("\n")
    if lines[0].rstrip() == "---":
        for end, line in enumerate(lines[1:], 1):
            if line.rstrip() in ("---", "..."):
                return "\n".join(lines[1:end]), "\n".join([""] * (end + 1) + lines[end + 1 :])
    return "", text


def line_finder(text: str) -> Callable[..., int]:
    """Finds the source line of something in the rendered page, which has no line numbers.

    This only places a message: the parser has already decided what is a link. Asking again for the
    same text gives the next line that has it, and 1 means that no line has it as written.
    """

    def plain(value: str) -> str:
        return unquote(html.unescape(re.sub(r"\\(?=[^\w\s]|_)", "", value)))

    lines = [plain(line) for line in text.split("\n")]
    seen: dict[str, int] = {}

    def find(value: str, beside: str = "") -> int:
        wanted = plain(value)
        # First as a link's address, so that a short one is not found in other text.
        address = re.compile(rf"[(\"'<=:]\s*{re.escape(wanted)}(?=[)\s\"'>]|$)")
        near = [(n, line) for n, line in enumerate(lines, 1) if wanted in line and beside in line]
        found = [n for n, line in near if address.search(line)] or [n for n, _ in near]
        line = next((n for n in found if n > seen.get(wanted, 0)), found[-1] if found else 1)
        seen[wanted] = line
        return line

    return find


def read_page(docs: Path, path: Path, findings: list[Finding], published: bool) -> Page:
    page = Page(path.relative_to(docs).as_posix(), path)
    front_matter, text = split_front_matter(path.read_text(encoding="utf-8-sig"))
    try:
        node = yaml.compose(front_matter, yaml.SafeLoader)
    except yaml.YAMLError as error:
        problem = " ".join(str(error).split())
        findings.append(Finding(f"docs/{page.name}", 1, f"front matter is not YAML: {problem}"))
        node = None
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            shown = value.value if isinstance(value, yaml.ScalarNode) else "a list or mapping"
            page.meta[str(key.value)] = (shown, key.start_mark.line + 2)

    render = render_for_site(text, docs.parent) if published else render_for_github(text)
    rendered, definitions, missing = render
    collector = RenderedPage(page, github=not published)
    collector.feed(rendered)
    collector.close()
    used = {link.target for link in page.links}
    page.links += [Link(target, False) for target in definitions if target not in used]
    find = line_finder(text)
    for link in page.links:
        link.line = find(link.target)
    page.tables = [
        [(cell, codes, find(f"`{codes[0]}`" if codes else cell, "|")) for cell, codes, _ in table]
        for table in page.tables
    ]
    for label in missing:
        message = f"link reference [{label}] has no definition"
        findings.append(Finding(f"docs/{page.name}", find(f"[{label}]"), message))
    return page


def resolve(docs: Path, page: Page, relative: str, from_html: bool) -> Path | None:
    """The file a relative link reaches, or None. The path may lie outside docs/."""
    if not relative:
        return page.path
    if relative.startswith("/"):
        return None
    target = Path(os.path.normpath(page.path.parent / relative))
    if target.is_file():
        return target
    # Zensical rewrites raw HTML links from the source file, as it does Markdown ones. Raw HTML may
    # also name a page by its address, other/ for other.md.
    names = [target / "index.md", *([target.with_name(target.name + ".md")] if from_html else [])]
    return next((name for name in names if name.is_file()), None)


def check_links(
    docs: Path, pages: dict[str, Page], unpublished: set[str], published: bool
) -> list[Finding]:
    """Dead links and missing headings. Without a docs.toml the docs are read on GitHub only."""
    findings = []
    for page in pages.values():
        for link in page.links:
            target, line, from_html = link.target, link.line, link.from_html
            try:
                parsed = urlsplit(target)
            except ValueError:
                findings.append(Finding(f"docs/{page.name}", line, f"malformed link: {target}"))
                continue
            if parsed.scheme or parsed.netloc:
                continue

            def report(message: str, page: Page = page, line: int = line) -> None:
                findings.append(Finding(f"docs/{page.name}", line, message))

            relative = unquote(parsed.path)
            wanted = os.path.relpath(os.path.normpath(page.path.parent / relative), docs)
            if wanted in HUB_FILES or wanted.startswith(HUB_DIRS):
                continue
            if relative.startswith("/"):
                if from_html:
                    continue  # an address on the built site, as error pages use
                report(f"link is not relative to the page: {target}")
                continue
            destination = resolve(docs, page, relative, from_html)
            if destination is None:
                report(f"dead link: {target}")
                continue
            if not destination.is_relative_to(docs):
                if published:
                    report(
                        f"link leaves docs/, so it is dead on the site; use a full URL: {target}"
                    )
                elif not destination.is_relative_to(docs.parent):
                    report(f"link leaves the repository: {target}")
                continue
            name = destination.relative_to(docs).as_posix()
            if name in unpublished:
                report(f"link to a page the site does not publish: {target}")
            elif (
                parsed.fragment
                and name in pages
                and unquote(parsed.fragment) not in pages[name].anchors
            ):
                report(f"link to a missing heading: {target}")
    return findings


def nav_pages(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if value.endswith(".md") else []
    if isinstance(value, dict):
        value = list(value.values())
    return [page for item in value for page in nav_pages(item)] if isinstance(value, list) else []


def check_nav(docs: Path, nav: object, pages: dict[str, Page], warn: bool) -> list[Finding]:
    """Every menu entry has its page, and design pages fill one group at the bottom."""
    findings = [
        Finding("docs.toml", 1, f"the menu names a page that does not exist: {name}")
        for name in nav_pages(nav)
        if not (docs / name).is_file()
    ]
    groups = [
        (str(title), nav_pages(value))
        for entry in (nav if isinstance(nav, list) else [])
        if isinstance(entry, dict)
        for title, value in entry.items()
    ]
    designs = {name for name, page in pages.items() if page.meta.get("kind", ("",))[0] == "design"}
    for index, (title, names) in enumerate(groups):
        held = designs.intersection(names)
        if not held:
            continue
        if title != DESIGN_GROUP:
            message = f"design pages belong in a '{DESIGN_GROUP}' group, not '{title}'"
            findings.append(Finding("docs.toml", 1, message, warn))
        elif index != len(groups) - 1:
            findings.append(
                Finding(
                    "docs.toml", 1, f"'{DESIGN_GROUP}' must be the last group in the menu", warn
                )
            )
        elif others := sorted(set(names) - designs):
            message = f"'{DESIGN_GROUP}' holds pages that are not design pages: {', '.join(others)}"
            findings.append(Finding("docs.toml", 1, message, warn))
    return findings


def check_kinds(docs: Path, pages: dict[str, Page], warn: bool) -> list[Finding]:
    findings = []
    for page in pages.values():
        if Path(page.name).name.lower() in EXEMPT_NAMES:
            continue

        def report(message: str, key: str = "", page: Page = page) -> None:
            line = page.meta[key][1] if key in page.meta else 1
            findings.append(Finding(f"docs/{page.name}", line, message, warn))

        def choice(key: str, allowed: tuple[str, ...], page: Page = page) -> str:
            value = page.meta.get(key, ("", 0))[0]
            if not value:
                report(f"front matter needs {key}: {', '.join(allowed)}", key)
            elif value not in allowed:
                report(f"{key} is '{value}'; use one of {', '.join(allowed)}", key)
            return value

        kind = choice("kind", KINDS)
        reader = choice("reader", READERS)
        if kind != "design":
            if "design_status" in page.meta:
                report("design_status is only for kind: design", "design_status")
            continue
        choice("design_status", DESIGN_STATUSES)
        if reader in READERS and reader != "contributor":
            report("a design page has reader: contributor", "reader")
        for link in page.links:
            parsed = urlsplit(link.target)
            if not link.in_opening or parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = resolve(docs, page, unquote(parsed.path), link.from_html)
            if destination is None or not destination.is_relative_to(docs):
                continue
            current = pages.get(destination.relative_to(docs).as_posix())
            if current and current.meta.get("kind", ("",))[0] != "design":
                break
        else:
            report(
                "a design page links, before its first section, to the page on how it works today"
            )
    return findings


def documented_settings(page: Page, column: str, findings: list[Finding]) -> dict[str, int]:
    """Names in backticks in the first column of each table whose first heading is the column."""
    names: dict[str, int] = {}
    tables = [
        table for table in page.tables if table and table[0][0].casefold() == column.casefold()
    ]
    for table in tables:
        for cell, codes, line in table[1:]:
            if not codes:
                message = f"settings row does not name its setting in backticks: {cell}"
                findings.append(Finding(f"docs/{page.name}", line, message))
            for name in codes:
                names.setdefault(name, line)
    if not tables:
        message = f"no table on this settings page has '{column}' as its first column"
        findings.append(Finding(f"docs/{page.name}", 1, message))
    return names


def check_settings(
    root: Path, pages: dict[str, Page], command: str, names: list[str], column: str
) -> tuple[list[Finding], int]:
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", command],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode:
        raise SystemExit(f"docs-check: settings command failed with exit {result.returncode}")
    in_code = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    if not in_code:
        raise SystemExit("docs-check: settings command printed no settings")
    findings: list[Finding] = []
    documented: dict[str, tuple[str, int]] = {}
    for name in names:
        page = pages.get(name.removeprefix("docs/"))
        if page is None:
            raise SystemExit(f"docs-check: settings page is not a published page: {name}")
        for setting, line in documented_settings(page, column, findings).items():
            documented.setdefault(setting, (f"docs/{page.name}", line))
    first = f"docs/{names[0].removeprefix('docs/')}"
    for setting in sorted(in_code - documented.keys()):
        findings.append(Finding(first, 1, f"setting is in the code but not documented: {setting}"))
    for setting in sorted(documented.keys() - in_code):
        path, line = documented[setting]
        findings.append(Finding(path, line, f"documented setting is not in the code: {setting}"))
    return findings, len(in_code)


def emit(finding: Finding) -> None:
    level = "warning" if finding.warning else "error"

    def escape(text: str) -> str:
        return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    if os.environ.get("GITHUB_ACTIONS") == "true":
        path = escape(finding.path).replace(":", "%3A").replace(",", "%2C")
        print(f"::{level} file={path},line={finding.line}::{escape(finding.message)}")
    else:
        print(f"{finding.path}:{finding.line}: {level}: {finding.message}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--root", type=Path, default=Path(), help="repository root")
    parser.add_argument("--page-kinds", choices=("fail", "warn"), default="fail")
    parser.add_argument(
        "--settings-command", default="", help="prints each setting on its own line"
    )
    parser.add_argument("--settings-pages", default="", help="pages under docs/, space separated")
    parser.add_argument("--settings-column", default="Setting", help="first heading of the tables")
    args = parser.parse_args()
    settings_pages = args.settings_pages.split()
    if bool(args.settings_command.strip()) != bool(settings_pages):
        parser.error("--settings-command and --settings-pages go together")

    root = args.root.resolve()
    docs = root / "docs"
    if not docs.is_dir():
        parser.error(f"no docs directory in {root}")
    manifest = root / "docs.toml"
    site: dict[str, object] = {}
    if manifest.is_file():
        try:
            site = tomllib.loads(manifest.read_text(encoding="utf-8")).get("site", {})
        except tomllib.TOMLDecodeError as error:
            parser.error(f"cannot parse docs.toml: {error}")
    exclude = site.get("exclude", [])
    patterns = [str(pattern) for pattern in (exclude if isinstance(exclude, list) else [])]
    unpublished = {
        path.relative_to(docs).as_posix()
        for pattern in (*UNPUBLISHED, *patterns)
        # Before Python 3.13 a final ** matches directories only, so ask for what they hold.
        for path in docs.glob(f"{pattern}/*" if pattern.endswith("**") else pattern)
    }

    findings: list[Finding] = []
    pages: dict[str, Page] = {}
    for path in sorted(docs.rglob("*.md")):
        name = path.relative_to(docs)
        if name.as_posix() not in unpublished and not SNIPPET_DIRS.intersection(name.parts):
            pages[name.as_posix()] = read_page(docs, path, findings, manifest.is_file())
    if not pages:
        parser.error("docs/ holds no published pages")

    warn = args.page_kinds == "warn"
    findings += check_links(docs, pages, unpublished, manifest.is_file())
    findings += check_kinds(docs, pages, warn)
    findings += check_nav(docs, site.get("nav"), pages, warn)
    summary = f"{len(pages)} pages, {sum(len(page.links) for page in pages.values())} links"
    if settings_pages:
        found, count = check_settings(
            root, pages, args.settings_command, settings_pages, args.settings_column
        )
        findings += found
        summary += f", {count} settings"
    for finding in findings:
        emit(finding)
    errors = sum(not finding.warning for finding in findings)
    print(f"docs-check: {summary}: {errors} errors, {len(findings) - errors} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
