#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Check a repository's published docs: page kinds, links and headings, and settings pages.

The rules and the caller snippet are in docs/docs-check/README.md. Standard library only, and
Python 3.11 syntax, because the composite action runs it with the runner's own python3.
"""

import argparse
import html
import os
import re
import subprocess
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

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

FENCE_RE = re.compile(r"^[\s>]*(`{3,}|~{3,})(.*)$")
# A code span may wrap onto the next line of its paragraph, but not into another block.
CODE_SPAN_RE = re.compile(
    r"(?<![`\\])(`+)(?!`)((?:[^\n]|\n(?!\s*(?:\n|#|\||[-*+]\s|\d+[.)]\s)))+?)(?<!`)\1(?!`)"
)
ESCAPE_RE = re.compile(r"\\[\\`\[\]]")
RAW_TEXT_RE = re.compile(r"<(pre|script|style)\b[^<>]*>.*?</\1\s*>", re.DOTALL | re.IGNORECASE)
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
LINK_RE = re.compile(
    r"""\]\(\s*(<[^>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+(?:"[^"]*"|'[^']*'|\([^()]*\)))?\s*\)"""
)
DEFINITION_RE = re.compile(r"^[ ]{0,3}\[(?!\^)([^\]\n]+)\]:[ \t]*(<[^>\n]+>|\S+)", re.MULTILINE)
REFERENCE_RE = re.compile(r"\[[^\[\]\n]+\]\[(?!\^)([^\[\]\n]+)\]")
HTML_LINK_RE = re.compile(r"<[a-zA-Z][^<>]*?\s(?:href|src)\s*=\s*[\"']([^\"']+)")
ID_RE = re.compile(r"<[a-zA-Z][^<>]*?\s(?:id|name)\s*=\s*[\"']([^\"']+)")
ATTR_ID_RE = re.compile(r"\{:?[^{}\n]*#([^\s{}]+)[^{}\n]*\}")

# Lines whose indented content is still text: list items, admonitions, tabs, footnotes, definitions.
CONTAINER_RE = re.compile(r"\s*(?:[-*+]\s|\d+[.)]\s|!!!|\?\?\?|===|\[\^[^\]]+\]:|:\s)")
BLOCK_TAG_RE = re.compile(
    r"<(/?)(?:article|aside|blockquote|center|details|div|dl|figure|footer|header|main|nav|ol|p"
    r"|picture|section|svg|table|ul)\b[^<>]*>",
    re.IGNORECASE,
)


@dataclass
class Finding:
    path: str
    line: int
    message: str
    warning: bool = False


@dataclass
class Page:
    """One Markdown file. Text keeps its line numbers: removed parts become blank."""

    name: str  # path from docs/, with forward slashes
    path: Path
    meta: dict[str, tuple[str, int]] = field(default_factory=dict)
    prose: str = ""  # no front matter, comments or code blocks
    links: list[tuple[str, int, bool]] = field(default_factory=list)  # target, line, from HTML
    anchors: set[str] | None = None  # None when a snippet hides some of the headings


def blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match[0])


def split_front_matter(text: str) -> tuple[dict[str, tuple[str, int]], str]:
    """Top-level scalar fields with their line numbers, and the text with the front matter blanked."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return {}, text
    end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip() in ("---", "...")), None)
    if end is None:
        return {}, text
    meta = {}
    for number, line in enumerate(lines[1:end], 2):
        match = re.match(r"([A-Za-z_][\w-]*):(?:\s+(.*))?$", line.rstrip())
        if match:
            value = (match[2] or "").strip()
            quoted = re.match(r"""(["'])(.*?)\1\s*(?:#.*)?$""", value)
            value = quoted[2] if quoted else re.sub(r"(?:^|\s+)#.*$", "", value)
            meta[match[1]] = (value, number)
    return meta, "\n".join([""] * (end + 1) + lines[end + 1 :])


def without_fences(text: str) -> str:
    kept = []
    fence = ""
    for line in text.split("\n"):
        match = FENCE_RE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
            kept.append("")
        elif match and not (match[1][0] == "`" and "`" in match[2]):
            fence = match[1]
            kept.append("")
        else:
            kept.append(line)
    return "\n".join(kept)


def without_indented_code(text: str) -> str:
    """Blank code blocks marked by indentation, but not the indented content of lists and the like."""
    kept = []
    containers: list[int] = []  # indentation of each enclosing container's first line
    after_blank, in_code, tags = True, False, 0
    for line in text.split("\n"):
        if not line.strip():
            after_blank = True
            kept.append(line)
            continue
        indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
        if after_blank:
            while containers and indent < containers[-1] + 2:
                containers.pop()
        inside = containers[-1] + 4 if containers else 0
        in_code = (after_blank or in_code) and not tags and indent >= inside + 4
        after_blank = False
        kept.append("" if in_code else line)
        if in_code:
            continue
        if CONTAINER_RE.match(line):
            while containers and indent <= containers[-1]:
                containers.pop()
            containers.append(indent)
        for tag in BLOCK_TAG_RE.finditer(CODE_SPAN_RE.sub(blank, line)):
            tags = max(0, tags - 1) if tag[1] else tags + 1
    return "\n".join(kept)


def slug(text: str) -> str:
    """Python-Markdown's slugify_unicode, which names the headings on the docs sites."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", text)


def github_slug(text: str) -> str:
    """GitHub drops punctuation too, but turns every space into a hyphen: "a / b" is a--b."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def heading_text(source: str) -> str:
    """The text a heading renders to. Only what can change its slug is handled."""
    parts = []
    position = 0
    for match in [*CODE_SPAN_RE.finditer(source), None]:
        plain = source[position : match.start() if match else len(source)]
        plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", plain)
        plain = re.sub(r"\]\([^)]*\)|\]\[[^\]]*\]", "", plain)
        plain = re.sub(r"</?[a-zA-Z][^<>]*>", "", plain)
        plain = re.sub(r"(?<![\w\\])_+(?=\S)|(?<=[^\s\\])_+(?!\w)", "", plain)
        parts.append(html.unescape(plain))
        if match:
            parts.append(match[2])
            position = match.end()
    return "".join(parts)


def heading_anchors(prose: str, published: bool) -> set[str] | None:
    """Anchors on the docs site, or on GitHub for docs that are not published there."""
    if published and re.search(r"^\s*-+8<-+", prose, re.MULTILINE):
        return None
    visible = visible_text(prose)
    anchors = set(ID_RE.findall(visible))
    if published:
        anchors.update(ATTR_ID_RE.findall(visible))
    github: set[str] = set()
    lines = prose.split("\n")
    for index, line in enumerate(lines):
        match = re.match(r"[\s>]*(?:(?:[-*+]|\d+[.)])\s+)*#{1,6}(.+?)#*\s*$", line)
        underlined = (
            line.strip()
            and (index == 0 or not lines[index - 1].strip())
            and index + 1 < len(lines)
            and re.fullmatch(r"\s*(?:=+|-+)\s*", lines[index + 1])
        )
        if not match and not underlined:
            continue
        heading = match[1].strip() if match else line.strip()
        if not published:
            base = anchor = github_slug(heading_text(heading))
            count = 0
            while anchor in github:
                count += 1
                anchor = f"{base}-{count}"
            github.add(anchor)
            continue
        if re.search(r"\{:?[^{}]*#[^{}]*\}\s*$", heading):
            continue  # its own id, found above, replaces the slug
        anchor = slug(heading_text(re.sub(r"\{:?[^{}]*\}\s*$", "", heading)))
        while anchor in anchors or not anchor:
            numbered = re.fullmatch(r"(.*)_(\d+)", anchor)
            anchor = f"{numbered[1]}_{int(numbered[2]) + 1}" if numbered else f"{anchor}_1"
        anchors.add(anchor)
    return anchors | github


def visible_text(prose: str) -> str:
    """The prose without code spans, raw blocks and escaped punctuation, none of which make links."""
    text = CODE_SPAN_RE.sub(blank, RAW_TEXT_RE.sub(blank, prose))
    return ESCAPE_RE.sub(blank, text)


def opens_link(text: str, close: int) -> bool:
    """Whether the ] at close has its [ in the same paragraph."""
    depth = 0
    for match in re.finditer(r"[\[\]]", text[text.rfind("\n\n", 0, close) + 1 : close][::-1]):
        depth += 1 if match[0] == "]" else -1
        if depth < 0:
            return True
    return False


def read_page(docs: Path, path: Path, findings: list[Finding], published: bool) -> Page:
    page = Page(path.relative_to(docs).as_posix(), path)
    page.meta, text = split_front_matter(path.read_text(encoding="utf-8-sig"))
    page.prose = without_indented_code(COMMENT_RE.sub(blank, without_fences(text)))
    page.anchors = heading_anchors(page.prose, published)
    visible = visible_text(page.prose)

    def line_of(offset: int) -> int:
        return visible.count("\n", 0, offset) + 1

    for match in LINK_RE.finditer(visible):
        if not opens_link(visible, match.start()):
            continue
        page.links.append((html.unescape(match[1].strip("<>")), line_of(match.start()), False))
    for match in HTML_LINK_RE.finditer(visible):
        page.links.append((html.unescape(match[1]), line_of(match.start()), True))
    defined = set()
    for match in DEFINITION_RE.finditer(visible):
        defined.add(" ".join(match[1].split()).casefold())
        page.links.append((html.unescape(match[2].strip("<>")), line_of(match.start()), False))
    for match in REFERENCE_RE.finditer(visible):
        if " ".join(match[1].split()).casefold() not in defined:
            findings.append(
                Finding(
                    f"docs/{page.name}",
                    line_of(match.start()),
                    f"link reference [{match[1]}] has no definition",
                )
            )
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
        for target, line, from_html in page.links:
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
            elif parsed.fragment and name in pages:
                anchors = pages[name].anchors
                if anchors is not None and unquote(parsed.fragment) not in anchors:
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
        first_section = re.search(r"^##", page.prose, re.MULTILINE)
        opening = page.prose.count("\n", 0, first_section.start()) + 1 if first_section else None
        for target, line, from_html in page.links:
            if opening is not None and line >= opening:
                continue
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = resolve(docs, page, unquote(parsed.path), from_html)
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
    tables = 0
    lines = page.prose.split("\n")
    in_table = False
    for index, line in enumerate(lines):
        if "|" not in line:
            in_table = False
            continue
        cell = re.split(r"(?<!\\)\|", line.strip().removeprefix("|"), maxsplit=1)[0].strip()
        if index + 1 < len(lines) and re.fullmatch(r"\s*\|?[\s|:-]*-[\s|:-]*", lines[index + 1]):
            in_table = cell.casefold() == column.casefold()
            tables += in_table
        elif in_table and not re.fullmatch(r":?-+:?", cell):
            spans = [match[2].strip() for match in CODE_SPAN_RE.finditer(cell)]
            if not spans:
                message = f"settings row does not name its setting in backticks: {cell}"
                findings.append(Finding(f"docs/{page.name}", index + 1, message))
            for name in spans:
                names.setdefault(name, index + 1)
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
