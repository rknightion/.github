"""Classify a pull request's changes so a caller's CI can skip application suites.

Run by .github/workflows/changes.yml, checked out from this repository at the commit
the caller pinned. Reads the pull request's changed files from the compare API at the
event's exact base and head commits (no checkout of the pull request), and writes five
'true'/'false' outputs:

  hub_pins_only  a Renovate pull request whose every changed line moves the SHA (and
                 version comment) of a job-level
                 "uses: rknightion/.github/.github/workflows/<file>@<sha>" pin, in
                 place, under .github/workflows/. A composite-action pin or any other
                 change makes it false.
  release_only   only changelogs, .release-please-manifest.json and the caller's
                 version files change; the manifest keeps the same entries and only
                 their versions change. In a version file only its designated version
                 fields change, each to a new version in the manifest. A file can also
                 hold just the version.
  vended_only    only files matching the caller's vended-paths globs change.
  docs_only      only ordinary Markdown documentation files at the repository root or
                 under docs/ change (including both names on a rename).
  app            not any of the above: the application suites must run.

plus hub_workflows, a JSON list of the reusable workflow file names whose pins moved
(empty unless hub_pins_only), and reason, one line saying why.

With the tested-check input (check run names, one a line) it also writes tested_tree:
'true' only for a push to the default branch whose commit is the merge of one pull
request that already tested the same tree (see tested_tree below). Off, or in any doubt,
it is 'false', with why appended to reason. It never changes the other outputs.

It fails closed: an event other than pull_request, an unreadable event payload, an API
error, a listing that may be incomplete or any unexpected error gives app=true and the
other four false, so everything runs. Only a failure to write the outputs file fails
the step.

Docs: docs/changes/README.md. Tests: tests/test_changes_classifier.py.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# The compare API lists at most 300 changed files for the whole comparison; at that
# count the list may be cut short, so it is never trusted.
COMPARE_FILE_LIMIT = 300
# The pull request files API lists at most 3000; a larger pull request is never read.
PR_FILE_LIMIT = 3000
TIMEOUT_SECONDS = 20
# An API answer larger than this is not read.
MAX_FILE_BYTES = 16 * 1024 * 1024
# tested_tree reads at most this many check runs of one name, and this many pages of a
# pull request's events; more is never trusted.
CHECK_RUN_LIMIT = 100
ANNOTATION_LIMIT = 50
EVENT_PAGE_LIMIT = 10
GITHUB_ACTIONS_APP = "github-actions"
TESTED_MERGE_NOTICE_TITLE = "changes tested merge"
TESTED_MERGE_NOTICE_RE = re.compile(
    r"^pr=(?P<number>[1-9][0-9]*) head=(?P<head>[0-9a-f]{40}) merge=(?P<merge>[0-9a-f]{40})$"
)
# A pull request whose base branch was ever changed may have been tested against another base.
BASE_CHANGE_EVENTS = {
    "base_ref_changed",
    "automatic_base_change_succeeded",
    "automatic_base_change_failed",
}
ZERO_SHA = "0" * 40

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
WORKFLOW_PATH_RE = re.compile(r"^\.github/workflows/[^\x00]+\.ya?ml$")
# A job-level reusable workflow pin into this hub. No list dash: a step cannot call a
# reusable workflow, and a step-level "- uses:" is a composite or ordinary action.
PIN_RE = re.compile(
    r"^(?P<indent>[ \t]*)uses:[ \t]*(?P<q>[\"']?)"
    r"rknightion/\.github/\.github/workflows/(?P<file>[A-Za-z0-9._-]+\.ya?ml)"
    r"@(?P<sha>[0-9a-f]{40})(?P=q)(?P<comment>[ \t]+#[^\r\n]*)?[ \t]*$"
)
VERSION = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?(?:\+[0-9A-Za-z][0-9A-Za-z.-]*)?"
VERSION_RE = re.compile(r"(?<![0-9A-Za-z.])" + VERSION)
# Release markers also cover standalone tag examples like `v1.2.3`. Keep the v unmasked.
MARKER_VERSION_RE = re.compile(r"(?:(?<![0-9A-Za-z.])|(?<=(?<![0-9A-Za-z.])v))" + VERSION)
WHOLE_VERSION_RE = re.compile("^" + VERSION + "$")
# release-please's generic updater: a line carrying the inline marker, or the lines
# between the start and end markers.
INLINE_MARKER = "x-release-please-version"
START_MARKER = "x-release-please-start-version"
END_MARKER = "x-release-please-end"
JSON_PATH_RE = re.compile(r"""\.([A-Za-z0-9_-]+)|\[(?:"([^"\\]*)"|'([^'\\]*)')\]""")
TOML_KEY = r"[A-Za-z0-9_-]+"
TOML_PATH = rf"{TOML_KEY}(?:\.{TOML_KEY})*"
TOML_VERSION_LINE = re.compile(
    rf"([ \t]*{TOML_KEY}(?:[ \t]*\.[ \t]*{TOML_KEY})*[ \t]*=[ \t]*)([\"'])"
    rf"{VERSION}\2([ \t]*(?:#[^\r\n]*)?\r?)"
)
WHOLE_VERSION_FILE = re.compile(rf"({VERSION})(\r?\n)?")
CHANGELOG = "CHANGELOG.md"
MANIFEST = ".release-please-manifest.json"
DEFAULT_RENOVATE_AUTHORS = "rknightion-renovate[bot]"
# Markdown files under docs/ parsed directly by test suites or enforced as vended templates.
CONTRACT_DOC_PATHS = {
    "docs/ac-evidence/README.md",
    "docs/changes/README.md",
}

FAIL_CLOSED = {
    "app": "true",
    "hub_pins_only": "false",
    "release_only": "false",
    "vended_only": "false",
    "docs_only": "false",
    "hub_workflows": "[]",
}


class Closed(Exception):
    """A reason to run everything."""


class NotTested(Exception):
    """A reason tested_tree is 'false'."""


# -------------------------------------------------------------------------------------
# Inputs


def parse_list(raw: str) -> list[str]:
    """Newline- or comma-separated entries; blanks and '#' comment lines are dropped."""
    out = []
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        out.extend(part.strip() for part in stripped.split(",") if part.strip())
    return out


def parse_lines(raw: str) -> list[str]:
    """Newline-separated entries; blanks and '#' comment lines are dropped."""
    out = []
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            out.append(stripped)
    return out


def glob_to_regex(pattern: str) -> re.Pattern:
    """A path glob: '**' spans directories, '*' and '?' stay inside one segment."""
    pattern = re.sub(r"^\./", "", pattern, count=1)
    if not pattern or pattern.startswith("/") or "\\" in pattern:
        raise Closed(f"unusable path pattern {pattern!r}")
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:[^/]+/)*")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matcher(patterns: list[str]):
    compiled = [glob_to_regex(p) for p in patterns]
    return lambda path: any(r.match(path) for r in compiled)


def parse_json_path(selector: str) -> tuple[str, ...]:
    """'$.a.b', '$.packages[""].version': the keys from the root, objects only."""
    if not selector.startswith("$"):
        raise Closed(f"version field {selector!r} is not a JSON path starting with $")
    keys, i = [], 1
    while i < len(selector):
        m = JSON_PATH_RE.match(selector, i)
        if not m:
            raise Closed(f"version field {selector!r} is not a supported JSON path")
        keys.append(next(g for g in m.groups() if g is not None))
        i = m.end()
    if not keys:
        raise Closed(f"version field {selector!r} names no key")
    return tuple(keys)


def parse_changelog_paths(raw: str) -> frozenset[str]:
    """Exact repository-relative paths, or the root changelog by default."""
    paths = parse_lines(raw)
    for path in paths:
        if (
            path == MANIFEST
            or re.search(r"[\x00-\x1f\\*?]", path)
            or any(part in ("", ".", "..") for part in path.split("/"))
        ):
            raise Closed(f"unusable changelog path {path!r}")
    return frozenset(paths or [CHANGELOG])


class VersionFiles:
    """Entries are glob (markers), glob:$.json.path, glob:toml:dotted.key or glob:whole."""

    def __init__(self, entries: list[str]):
        self.entries: list[tuple[re.Pattern, str, tuple[str, ...]]] = []
        for entry in entries:
            path, sep, selector = entry.partition(":")
            if not sep:
                kind, keys = "markers", ()
            elif selector == "whole":
                kind, keys = "whole", ()
            elif selector.startswith("toml:"):
                _, _, key = selector.partition(":")
                if not re.fullmatch(TOML_PATH, key):
                    raise Closed(f"version field {key!r} is not a TOML dotted key")
                kind, keys = "toml", tuple(key.split("."))
            else:
                kind, keys = "json_path", parse_json_path(selector)
            self.entries.append((glob_to_regex(path), kind, keys))

    def __call__(self, name: str) -> bool:
        return any(r.match(name) for r, _, _ in self.entries)

    def fields(self, name: str) -> dict[str, set[tuple[str, ...]]]:
        """Version fields for a file, grouped by entry kind."""
        matched: dict[str, set[tuple[str, ...]]] = {}
        for glob, kind, keys in self.entries:
            if glob.match(name):
                matched.setdefault(kind, set()).add(keys)
        return matched


# -------------------------------------------------------------------------------------
# Diffs

# A change block is (removed lines, added lines, inside flags): for each added line,
# whether it sits between release-please start and end markers.


def change_blocks(patch: str) -> list[tuple[list[str], list[str], list[bool]]] | None:
    """Split a unified diff into change blocks: each run of '-' and '+' lines.

    Returns [(removed, added, inside)] with the leading marker stripped, or None for
    text that is not a unified diff body. The marker state starts unknown (outside) at
    each hunk, so a start marker beyond the diff's context never counts.
    """
    blocks: list[tuple[list[str], list[str], list[bool]]] = []
    removed: list[str] = []
    added: list[str] = []
    inside_flags: list[bool] = []
    seen_hunk = False
    inside = False

    def flush():
        if removed or added:
            blocks.append((list(removed), list(added), list(inside_flags)))
        removed.clear()
        added.clear()
        inside_flags.clear()

    def track(text):
        nonlocal inside
        if START_MARKER in text:
            inside = True
        elif END_MARKER in text:
            inside = False

    for line in patch.split("\n"):
        if line.startswith("@@"):
            if not re.match(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", line):
                return None
            flush()
            seen_hunk = True
            inside = False
        elif not seen_hunk:
            return None
        elif line.startswith("\\"):
            continue  # "\ No newline at end of file"
        elif line.startswith("-"):
            if added:  # a '-' after a '+' starts a new block
                flush()
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
            inside_flags.append(inside)
            track(line[1:])
        else:
            flush()
            track(line[1:])
    flush()
    return blocks if seen_hunk else None


def pin_key(line: str):
    """The parts of a pin line that must not change: indent, quoting, reusable."""
    m = PIN_RE.match(line)
    if not m:
        return None
    return m.group("indent"), m.group("q"), m.group("file")


def read_patch(f: dict) -> list[tuple[list[str], list[str], list[bool]]] | None:
    """The change blocks of a file entry's diff, only when it is there and complete.

    Its line counts must equal the entry's additions and deletions, so a cut-short diff
    is never read.
    """
    patch = f.get("patch")
    if not isinstance(patch, str):
        return None
    blocks = change_blocks(patch)
    if not blocks:
        return None
    additions, deletions = f.get("additions"), f.get("deletions")
    counts = (additions, deletions)
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in counts):
        return None
    if sum(len(b[1]) for b in blocks) != additions:
        return None
    if sum(len(b[0]) for b in blocks) != deletions:
        return None
    return blocks


def pin_only_patch(
    blocks: list[tuple[list[str], list[str], list[bool]]],
) -> list[str] | None:
    """The reusables whose pins move, when every change replaces a pin line in place."""
    moved = []
    for removed, added, _ in blocks:
        if not removed or len(removed) != len(added):
            return None
        for old, new in zip(removed, added, strict=True):
            old_key, new_key = pin_key(old), pin_key(new)
            if old_key is None or new_key is None or old_key != new_key:
                return None
            moved.append(new_key[2])
    return moved


def version_only_patch(
    blocks: list[tuple[list[str], list[str], list[bool]]], designated=None
) -> list[str] | None:
    """The versions on added lines, when only versions differ. If supplied, designated
    returns the version pattern for a version line and None for other lines."""
    versions = []
    for removed, added, inside in blocks:
        if not removed or len(removed) != len(added):
            return None
        for old, new, between in zip(removed, added, inside, strict=True):
            version_re = VERSION_RE if designated is None else designated(new, between)
            if version_re is None:
                return None
            found = version_re.findall(new)
            if not found or version_re.sub("\x00", old) != version_re.sub("\x00", new):
                return None
            versions.extend(found)
    return versions


def yaml_key_line(keys: list[str]):
    """A top-level 'key: <version>' line, optionally quoted, optionally commented."""
    alternatives = "|".join(re.escape(k) for k in keys)
    return re.compile(rf"^(?:{alternatives}):[ \t]*([\"']?){VERSION}\1[ \t]*(?:#[^\r\n]*)?$")


# -------------------------------------------------------------------------------------
# Version files read at both commits


def _no_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def load_json(data: bytes):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicate_keys)


def manifest_versions(manifest, read_file, base, head):
    """Return new versions from changed entries of the same manifest at both commits."""
    blocks = read_patch(manifest)
    if manifest.get("status") != "modified" or blocks is None:
        return None, f"{MANIFEST} has no complete in-place diff to read"
    if version_only_patch(blocks) is None:
        return None, f"{MANIFEST} changes more than version numbers"
    if read_file is None or not base or not head:
        return None, f"{MANIFEST} cannot be read at both commits"
    try:
        old, new = (load_json(read_file(MANIFEST, commit)) for commit in (base, head))
    except (Closed, ValueError) as exc:
        return None, f"{MANIFEST} could not be read as unambiguous JSON ({type(exc).__name__})"
    if not all(
        isinstance(doc, dict)
        and all(isinstance(v, str) and WHOLE_VERSION_RE.fullmatch(v) for v in doc.values())
        for doc in (old, new)
    ):
        return None, f"{MANIFEST} does not contain only version entries at both commits"
    if old.keys() != new.keys():
        return None, f"{MANIFEST} does not keep the same entries at both commits"
    versions = {version for key, version in new.items() if old[key] != version}
    if not versions:
        return None, f"{MANIFEST} does not change any entry's version"
    return versions, ""


MISSING = object()


def get_field(doc, keys):
    for key in keys:
        if not isinstance(doc, dict) or key not in doc:
            return MISSING
        doc = doc[key]
    return doc


def set_field(doc, keys, value):
    for key in keys[:-1]:
        doc = doc[key]
    doc[keys[-1]] = value


def json_release_check(name, fields, read_file, base, head, new_versions):
    """The file at head equals the file at the merge base with only its version fields
    moved, each to a version the manifest records."""
    if read_file is None or not base or not head:
        return False, f"{name} cannot be read at both commits"
    try:
        old, new = load_json(read_file(name, base)), load_json(read_file(name, head))
    except (Closed, ValueError) as exc:
        return False, f"{name} could not be read as JSON at both commits ({exc})"
    expected = copy.deepcopy(old)
    for keys in fields:
        before, after = get_field(old, keys), get_field(new, keys)
        shown = "$" + "".join(f"[{json.dumps(k)}]" for k in keys)
        if not all(isinstance(v, str) and WHOLE_VERSION_RE.match(v) for v in (before, after)):
            return False, f"{name} {shown} is not a version at both commits"
        if after not in new_versions:
            return False, f"{name} {shown} moves to a version the manifest lacks"
        set_field(expected, keys, after)
    if json.dumps(expected, sort_keys=True) != json.dumps(new, sort_keys=True):
        return False, f"{name} changes more than its version fields"
    return True, ""


def toml_parent(name, doc, keys):
    """The table owning a key. uv.lock selects a unique local root package by name."""
    if name.rsplit("/", 1)[-1] == "uv.lock" and len(keys) == 3 and keys[0] == "package":
        packages = doc.get("package")
        if not isinstance(packages, list) or keys[-1] != "version":
            return MISSING
        matches = [p for p in packages if isinstance(p, dict) and p.get("name") == keys[1]]
        if len(matches) == 1 and matches[0].get("source") in ({"editable": "."}, {"virtual": "."}):
            return matches[0]
        return MISSING
    return get_field(doc, keys[:-1])


def toml_version_changes(old_text, new_text):
    """Count literal version assignments that changed, or None for any other edit."""
    old_lines, new_lines = old_text.split("\n"), new_text.split("\n")
    if len(old_lines) != len(new_lines):
        return None
    changes = 0
    for old, new in zip(old_lines, new_lines, strict=True):
        if old == new:
            continue
        before, after = TOML_VERSION_LINE.fullmatch(old), TOML_VERSION_LINE.fullmatch(new)
        if not before or not after or before.groups() != after.groups():
            return None
        changes += 1
    return changes


def toml_release_check(name, fields, old_text, new_text, new_versions):
    """Check both the exact text changes and the parsed identities of the version keys."""
    try:
        import tomllib
    except ModuleNotFoundError:
        return False, f"{name}: TOML version fields need Python 3.11 or newer"
    try:
        old, new = tomllib.loads(old_text), tomllib.loads(new_text)
    except ValueError:
        return False, f"{name} could not be parsed as TOML at both commits"
    changed_fields = 0
    for keys in fields:
        old_table, new_table = toml_parent(name, old, keys), toml_parent(name, new, keys)
        key, shown = keys[-1], ".".join(keys)
        before, after = get_field(old_table, (key,)), get_field(new_table, (key,))
        if not all(isinstance(v, str) and WHOLE_VERSION_RE.fullmatch(v) for v in (before, after)):
            return False, f"{name} {shown} is not an unambiguous version at both commits"
        if before != after:
            if after not in new_versions:
                return False, f"{name} {shown} moves to a version the manifest lacks"
            old_table[key] = after
            changed_fields += 1
    if (
        not changed_fields
        or old != new
        or toml_version_changes(old_text, new_text) != changed_fields
    ):
        return False, f"{name} changes more than its designated TOML version fields"
    return True, ""


def text_version_file_check(f, kind, fields, read_file, base, head, new_versions):
    name = f["filename"]
    if read_patch(f) is None:
        return False, f"{name} has no complete diff to read"
    if read_file is None or not base or not head:
        return False, f"{name} cannot be read at both commits"
    try:
        old, new = (read_file(name, commit).decode("utf-8") for commit in (base, head))
    except (Closed, UnicodeError) as exc:
        return False, f"{name} could not be read as text at both commits ({type(exc).__name__})"
    if kind == "toml":
        return toml_release_check(name, fields, old, new, new_versions)
    before, after = WHOLE_VERSION_FILE.fullmatch(old), WHOLE_VERSION_FILE.fullmatch(new)
    if not before or not after or before[2] != after[2] or old == new:
        return False, f"{name} does not change just its whole-file version"
    if after[1] not in new_versions:
        return False, f"{name} moves to a version the manifest lacks"
    return True, ""


# -------------------------------------------------------------------------------------
# Classification


def is_hub_pins_only(files, author, renovate_authors, same_repo):
    if author not in renovate_authors:
        return None, f"author {author} is not a Renovate author"
    if not same_repo:
        return None, "the head is a fork"
    moved = set()
    for f in files:
        name = f["filename"]
        if f.get("status") != "modified" or not WORKFLOW_PATH_RE.match(name):
            return None, f"{name} ({f.get('status')}) is not a modified workflow file"
        blocks = read_patch(f)
        if blocks is None:
            return None, f"{name} has no complete diff to read"
        files_moved = pin_only_patch(blocks)
        if files_moved is None:
            return None, f"{name} changes more than hub reusable workflow pins"
        moved.update(files_moved)
    return sorted(moved), "every change moves a hub reusable workflow pin"


def version_file_check(f, version_files, new_versions, read_file, base, head):
    name = f["filename"]
    if f.get("status") != "modified":
        return False, f"{name} is {f.get('status')}, not modified in place"
    matched = version_files.fields(name)
    for kind in ("whole", "toml"):
        if kind in matched:
            if len(matched) != 1:
                return False, f"{name} matches incompatible version-files entries"
            return text_version_file_check(
                f, kind, sorted(matched[kind]), read_file, base, head, new_versions
            )
    markers = "markers" in matched
    fields = sorted(matched.get("json_path", ()))
    if name.endswith(".json"):
        if not fields:
            return False, f"{name} is a JSON version file with no version field named"
        return json_release_check(name, fields, read_file, base, head, new_versions)
    if any(len(k) != 1 for k in fields) or (fields and not name.endswith((".yaml", ".yml"))):
        return False, f"{name}: only a top-level key of a YAML file can be named"
    key_line = yaml_key_line([k[0] for k in fields]) if fields else None

    def designated(line, between):
        if markers and (between or INLINE_MARKER in line):
            return MARKER_VERSION_RE
        return VERSION_RE if key_line and key_line.match(line) else None

    blocks = read_patch(f)
    if blocks is None:
        return False, f"{name} has no complete diff to read"
    versions = version_only_patch(blocks, designated)
    if versions is None:
        return False, f"{name} changes more than its designated version fields"
    if not set(versions) <= new_versions:
        return False, f"{name} moves to a version the manifest does not record"
    return True, ""


def is_release_only(files, version_files, changelogs, read_file=None, base=None, head=None):
    by_name = {f["filename"]: f for f in files}
    names = set(by_name)
    for name in sorted(names):
        if name in changelogs:
            status = by_name[name].get("status")
            if status not in ("modified", "added"):
                return False, f"{name} is {status}"
        elif name != MANIFEST and not version_files(name):
            return False, f"{name} is not a changelog, manifest or version file"
    if names <= changelogs:
        return True, "only the changelog changes" if len(names) == 1 else "only changelogs change"
    manifest = by_name.get(MANIFEST)
    if manifest is None:
        return False, "version files change without the release-please manifest"
    new_versions, reason = manifest_versions(manifest, read_file, base, head)
    if new_versions is None:
        return False, reason
    for name in sorted(names - changelogs - {MANIFEST}):
        ok, reason = version_file_check(
            by_name[name], version_files, new_versions, read_file, base, head
        )
        if not ok:
            return False, reason
    return True, "only release files change, to the versions the manifest records"


def is_vended_only(files, vended):
    if vended is None:
        return False, "no vended-paths given"
    for f in files:
        for name in (f["filename"], f.get("previous_filename")):
            if name is not None and not vended(name):
                return False, f"{name} is not a vended path"
    return True, "only vended files change"


def is_doc_path(name: str) -> bool:
    """True for ordinary non-hidden Markdown files at the root or under docs/,
    excluding pull request templates and test-parsed contract docs."""
    if not name or "\x00" in name or "\r" in name or "\n" in name or "\\" in name:
        return False
    if name.startswith("/") or name.endswith("/"):
        return False
    parts = name.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return False
    if not name.endswith(".md"):
        return False
    if parts[-1].lower() == "pull_request_template.md" or name in CONTRACT_DOC_PATHS:
        return False
    return len(parts) == 1 or parts[0] == "docs"


def is_docs_only(files):
    for f in files:
        for name in (f["filename"], f.get("previous_filename")):
            if name is not None and not is_doc_path(name):
                return False, f"{name} is not a documentation Markdown path"
    return True, "only documentation Markdown files change"


def classify(
    files,
    *,
    author,
    same_repo,
    renovate_authors,
    version_files,
    vended,
    changelogs=frozenset({CHANGELOG}),
    read_file=None,
    base=None,
    head=None,
):
    """Outputs for a complete list of changed files (each a compare API file entry).

    read_file(path, commit) returns a file's bytes from the merge base and head for
    the release manifest and JSON, TOML and whole-file version entries.
    """
    if not files:
        raise Closed("the comparison lists no changed files")
    moved, pins_reason = is_hub_pins_only(files, author, renovate_authors, same_repo)
    release, release_reason = is_release_only(
        files, version_files, changelogs, read_file, base, head
    )
    vended_flag, vended_reason = is_vended_only(files, vended)
    docs_flag, docs_reason = is_docs_only(files)
    hub = moved is not None
    out = {
        "hub_pins_only": "true" if hub else "false",
        "release_only": "true" if release else "false",
        "vended_only": "true" if vended_flag else "false",
        "docs_only": "true" if docs_flag else "false",
        "hub_workflows": json.dumps(moved if hub else [], separators=(",", ":")),
    }
    out["app"] = "false" if (hub or release or vended_flag or docs_flag) else "true"
    if hub:
        out["reason"] = f"hub_pins_only: {pins_reason} ({', '.join(moved)})"
    elif release:
        out["reason"] = f"release_only: {release_reason}"
    elif vended_flag:
        out["reason"] = f"vended_only: {vended_reason}"
    elif docs_flag:
        out["reason"] = f"docs_only: {docs_reason}"
    else:
        out["reason"] = f"app: {pins_reason}; {release_reason}; {vended_reason}; {docs_reason}"
    return out


# -------------------------------------------------------------------------------------
# The API


def api_get(url: str, token: str, accept: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "rknightion-github-changes",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read(MAX_FILE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise Closed(f"the API answered HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Closed(f"the API could not be read ({type(exc).__name__})") from None
    if len(data) > MAX_FILE_BYTES:
        raise Closed("the API answer is too large")
    return data


def compare_files(api_url, token, repo, base, head):
    """The changed files of base...head, and the merge base when the API gives one."""
    url = f"{api_url.rstrip('/')}/repos/{repo}/compare/{base}...{head}"
    try:
        body = json.loads(api_get(url, token, "application/vnd.github+json").decode("utf-8"))
    except Closed as exc:
        raise Closed(str(exc).replace("the API", "the compare API", 1)) from None
    except ValueError:
        raise Closed("the compare API answer is not JSON") from None
    files = body.get("files") if isinstance(body, dict) else None
    if not isinstance(files, list) or not all(
        isinstance(f, dict) and isinstance(f.get("filename"), str) and f["filename"] for f in files
    ):
        raise Closed("the compare API answer has no usable file list")
    merge_base = (body.get("merge_base_commit") or {}).get("sha")
    if not (isinstance(merge_base, str) and SHA_RE.match(merge_base)):
        merge_base = None
    return files, merge_base


def file_reader(api_url, token, repo):
    def read_file(path, commit):
        quoted = urllib.parse.quote(path, safe="/")
        url = f"{api_url.rstrip('/')}/repos/{repo}/contents/{quoted}?ref={commit}"
        return api_get(url, token, "application/vnd.github.raw+json")

    return read_file


def outputs_for(env: dict) -> dict:
    event_name = env.get("GITHUB_EVENT_NAME", "")
    if event_name != "pull_request":
        raise Closed(f"event {event_name or '(none)'} is not a pull_request")
    try:
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            event = json.load(fh)
        pr = event["pull_request"]
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        changed = pr["changed_files"]
        author = pr["user"]["login"]
        base_repo = pr["base"]["repo"]["full_name"]
        head_repo = (pr["head"].get("repo") or {}).get("full_name")
    except (KeyError, TypeError, ValueError, OSError) as _:
        raise Closed("the pull request event payload is unreadable") from None
    repo = env.get("GITHUB_REPOSITORY", "")
    commits = (base, head)
    if not all(isinstance(s, str) and SHA_RE.match(s) for s in commits):
        raise Closed("the pull request base or head commit is malformed")
    if not (REPO_RE.match(repo) and base_repo == repo):
        raise Closed("the repository name is malformed or is not the pull request base")
    if not isinstance(changed, int) or isinstance(changed, bool) or changed < 0:
        raise Closed("the pull request file count is malformed")
    if changed > PR_FILE_LIMIT:
        raise Closed(f"{changed} changed files is more than the API lists")
    if changed >= COMPARE_FILE_LIMIT:
        raise Closed(f"{changed} changed files may be more than the compare API lists")
    token = env.get("GH_TOKEN", "")
    if not token:
        raise Closed("no token to read the comparison with")
    api_url = env.get("GITHUB_API_URL") or "https://api.github.com"
    files, merge_base = compare_files(api_url, token, repo, base, head)
    if len(files) != changed:
        raise Closed(f"the comparison lists {len(files)} files, the pull request {changed}")
    if len({f["filename"] for f in files}) != len(files):
        raise Closed("the comparison lists a file twice")
    renovate = parse_list(env.get("INPUT_RENOVATE_AUTHORS", DEFAULT_RENOVATE_AUTHORS))
    version_entries = parse_lines(env.get("INPUT_VERSION_FILES", ""))
    vended_globs = parse_list(env.get("INPUT_VENDED_PATHS", ""))
    return classify(
        files,
        author=author if isinstance(author, str) else "",
        same_repo=head_repo == base_repo,
        renovate_authors=renovate,
        version_files=VersionFiles(version_entries),
        changelogs=parse_changelog_paths(env.get("INPUT_CHANGELOG_PATHS", "")),
        vended=matcher(vended_globs) if vended_globs else None,
        read_file=file_reader(api_url, token, repo),
        base=merge_base,
        head=head,
    )


# -------------------------------------------------------------------------------------
# tested_tree: a push whose tree its merged pull request already tested


def api_json(api_url, token, path):
    try:
        data = api_get(api_url.rstrip("/") + path, token, "application/vnd.github+json")
    except Closed as exc:
        raise NotTested(f"{path.split('?')[0]}: {exc}") from None
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        raise NotTested(f"{path.split('?')[0]}: the answer is not JSON") from None


def _sha(value) -> bool:
    return isinstance(value, str) and bool(SHA_RE.match(value))


def _dig(doc, *keys):
    for key in keys:
        if not isinstance(doc, dict):
            return None
        doc = doc.get(key)
    return doc


def push_facts(env: dict) -> tuple[str, str, str, str]:
    """(repository, default branch, before, after) of a push to the default branch."""
    event_name = env.get("GITHUB_EVENT_NAME", "")
    if event_name != "push":
        raise NotTested(f"event {event_name or '(none)'} is not a push")
    try:
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            event = json.load(fh)
    except (KeyError, TypeError, ValueError, OSError) as _:
        raise NotTested("the push event payload is unreadable") from None
    if not isinstance(event, dict):
        raise NotTested("the push event payload is unreadable")
    repo = env.get("GITHUB_REPOSITORY", "")
    if not (REPO_RE.match(repo) and _dig(event, "repository", "full_name") == repo):
        raise NotTested("the repository name is malformed or is not the pushed repository")
    default = _dig(event, "repository", "default_branch")
    if not isinstance(default, str) or not default or event.get("ref") != f"refs/heads/{default}":
        raise NotTested("the push is not to the default branch")
    before, after = event.get("before"), event.get("after")
    if not (_sha(before) and _sha(after)) or before == ZERO_SHA:
        raise NotTested("the push has no previous head or its commits are malformed")
    if env.get("GITHUB_SHA", after) != after:
        raise NotTested("the pushed commit is not the commit this run is for")
    for flag in ("created", "deleted", "forced"):
        if event.get(flag) is not False:
            raise NotTested(f"the push is {flag} or does not say")
    return repo, default, before, after


def merged_pull_request(get, repo, default, after) -> tuple[int, str]:
    """(number, head commit) of the one pull request merged as the pushed commit."""
    pulls = get(f"/repos/{repo}/commits/{after}/pulls?per_page=100")
    if not isinstance(pulls, list) or len(pulls) != 1 or not isinstance(pulls[0], dict):
        count = len(pulls) if isinstance(pulls, list) else "no"
        raise NotTested(f"{count} pull requests are associated with the pushed commit, not one")
    pr = pulls[0]
    number, head = pr.get("number"), _dig(pr, "head", "sha")
    if not isinstance(number, int) or isinstance(number, bool) or not _sha(head):
        raise NotTested("the associated pull request is malformed")
    if not (isinstance(pr.get("merged_at"), str) and pr["merged_at"]):
        raise NotTested(f"pull request #{number} is not merged")
    if pr.get("merge_commit_sha") != after:
        raise NotTested(f"pull request #{number} was not merged as the pushed commit")
    if _dig(pr, "base", "ref") != default or _dig(pr, "base", "repo", "full_name") != repo:
        raise NotTested(f"pull request #{number} is not into the default branch")
    if _dig(pr, "head", "repo", "full_name") != repo:
        raise NotTested(f"pull request #{number} has its head in a fork")
    return number, head


def never_retargeted(get, repo, number):
    """A pull request whose base was ever changed may have passed against another base."""
    for page in range(1, EVENT_PAGE_LIMIT + 1):
        events = get(f"/repos/{repo}/issues/{number}/events?per_page=100&page={page}")
        if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
            raise NotTested(f"the events of pull request #{number} are unreadable")
        if any(e.get("event") in BASE_CHANGE_EVENTS for e in events):
            raise NotTested(f"pull request #{number} changed its base branch")
        if len(events) < 100:
            return
    raise NotTested(f"pull request #{number} has more events than are read")


def check_passed(get, repo, head, name) -> dict:
    quoted = urllib.parse.quote(name, safe="")
    path = f"/repos/{repo}/commits/{head}/check-runs?check_name={quoted}&filter=all&per_page=100"
    body = get(path)
    total, runs = _dig(body, "total_count"), _dig(body, "check_runs")
    if (
        not isinstance(total, int)
        or isinstance(total, bool)
        or not isinstance(runs, list)
        or total > CHECK_RUN_LIMIT
    ):
        raise NotTested(f"the check runs named {name!r} cannot all be read")
    ours = [
        r
        for r in runs
        if isinstance(r, dict)
        and r.get("name") == name
        and r.get("head_sha") == head
        and _dig(r, "app", "slug") == GITHUB_ACTIONS_APP
        and isinstance(r.get("id"), int)
        and not isinstance(r.get("id"), bool)
    ]
    if not ours:
        raise NotTested(f"no GitHub Actions check run named {name!r} on the head")
    # Check run ids only grow, so the newest is the latest run or re-run of the check.
    newest = max(ours, key=lambda r: r["id"])
    if newest.get("status") != "completed" or newest.get("conclusion") != "success":
        state = newest.get("conclusion") or newest.get("status")
        raise NotTested(f"the newest check run named {name!r} on the head is {state}")
    return newest


def pull_request_merge_notice(env: dict) -> str:
    """Workflow notice binding this pull_request run to its test merge commit, or ''."""
    if env.get("GITHUB_EVENT_NAME") != "pull_request":
        return ""
    if not parse_lines(env.get("INPUT_TESTED_CHECK", "")):
        return ""
    merge_sha = env.get("GITHUB_SHA", "")
    if not _sha(merge_sha):
        return ""
    try:
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            event = json.load(fh)
    except (KeyError, TypeError, ValueError, OSError) as _:
        return ""
    pr = _dig(event, "pull_request")
    number = _dig(pr, "number")
    head = _dig(pr, "head", "sha")
    repo = env.get("GITHUB_REPOSITORY", "")
    if not (
        isinstance(number, int)
        and not isinstance(number, bool)
        and number > 0
        and _sha(head)
        and REPO_RE.match(repo)
        and _dig(pr, "base", "repo", "full_name") == repo
        and _dig(pr, "head", "repo", "full_name") == repo
        and env.get("GITHUB_REF") == f"refs/pull/{number}/merge"
    ):
        return ""
    return f"::notice title={TESTED_MERGE_NOTICE_TITLE}::pr={number} head={head} merge={merge_sha}"


def tested_merge_commit(get, repo, number, head, passed_runs: list[dict]) -> str:
    """The test merge commit recorded by classify in the shared passing check suite."""
    suite_ids: set[int] = set()
    for run_obj in passed_runs:
        sid = _dig(run_obj, "check_suite", "id")
        if not isinstance(sid, int) or isinstance(sid, bool):
            raise NotTested("the passing check runs are not in one check suite")
        suite_ids.add(sid)
    if len(suite_ids) != 1:
        raise NotTested("the passing check runs are not in one check suite")
    suite_id = next(iter(suite_ids))

    body = get(f"/repos/{repo}/check-suites/{suite_id}/check-runs?filter=all&per_page=100")
    total, runs = _dig(body, "total_count"), _dig(body, "check_runs")
    if (
        not isinstance(total, int)
        or isinstance(total, bool)
        or not isinstance(runs, list)
        or total > CHECK_RUN_LIMIT
    ):
        raise NotTested(f"the check runs of check suite {suite_id} cannot all be read")

    by_name: dict[str, list[dict]] = {}
    for r in runs:
        rname = r.get("name") if isinstance(r, dict) else None
        if (
            isinstance(r, dict)
            and isinstance(rname, str)
            and rname.endswith(" / classify")
            and r.get("head_sha") == head
            and _dig(r, "app", "slug") == GITHUB_ACTIONS_APP
            and isinstance(r.get("id"), int)
            and not isinstance(r.get("id"), bool)
        ):
            by_name.setdefault(rname, []).append(r)
    if not by_name:
        raise NotTested(f"no classify check run was found in check suite {suite_id}")

    found_merges: set[str] = set()
    saw_mismatch = False
    for rname in sorted(by_name):
        newest = max(by_name[rname], key=lambda r: r["id"])
        if newest.get("status") != "completed" or newest.get("conclusion") != "success":
            state = newest.get("conclusion") or newest.get("status")
            raise NotTested(
                f"the newest classify check run {rname!r} in check suite {suite_id} is {state}"
            )
        run_id = newest["id"]
        ann_count = _dig(newest, "output", "annotations_count")
        has_count = isinstance(ann_count, int) and not isinstance(ann_count, bool)
        if has_count and ann_count == 0:
            continue
        if has_count and ann_count > ANNOTATION_LIMIT:
            raise NotTested(f"the annotations of check run {run_id} cannot all be read")
        anns = get(f"/repos/{repo}/check-runs/{run_id}/annotations?per_page={ANNOTATION_LIMIT}")
        if not isinstance(anns, list) or not all(isinstance(a, dict) for a in anns):
            raise NotTested(f"the annotations of check run {run_id} are unreadable")
        if has_count and len(anns) < ann_count:
            raise NotTested(f"the annotations of check run {run_id} cannot all be read")
        for ann in anns:
            if (
                ann.get("annotation_level") != "notice"
                or ann.get("title") != TESTED_MERGE_NOTICE_TITLE
            ):
                continue
            msg = ann.get("message")
            match = TESTED_MERGE_NOTICE_RE.match(msg) if isinstance(msg, str) else None
            if not match:
                saw_mismatch = True
                continue
            if int(match.group("number")) != number or match.group("head") != head:
                saw_mismatch = True
                continue
            found_merges.add(match.group("merge"))

    if saw_mismatch or len(found_merges) > 1:
        raise NotTested(
            f"the recorded tested merge annotation in check suite {suite_id} does not match "
            f"pull request #{number}"
        )
    if not found_merges:
        raise NotTested(f"no tested merge commit was recorded in check suite {suite_id}")
    return next(iter(found_merges))


def tested_tree(env: dict, names: list[str], get) -> str:
    """Why the pushed tree was already tested, or NotTested.

    True only when: the event is a push to the default branch, which refuses force pushes;
    exactly one pull request is associated with the pushed commit, merged into that branch
    from a branch of this repository with the pushed commit as its merge commit, and never
    retargeted; the newest GitHub Actions check run of each name on the head completed
    with success; and either:
      1. the previous branch head is the pull request head or an ancestor of it, and the
         pushed commit's tree is the pull request head's tree, or
      2. all passing check runs belong to one check suite whose classify job recorded the
         pull request's test merge commit, and that test merge commit merges the pull
         request head and has the exact same tree as the pushed commit.
    """
    repo, default, before, after = push_facts(env)
    rules = get(f"/repos/{repo}/rules/branches/{urllib.parse.quote(default, safe='')}")
    if not isinstance(rules, list) or not any(
        isinstance(r, dict) and r.get("type") == "non_fast_forward" for r in rules
    ):
        raise NotTested("the default branch does not refuse force pushes")
    number, head = merged_pull_request(get, repo, default, after)
    never_retargeted(get, repo, number)
    compare = get(f"/repos/{repo}/compare/{before}...{head}?per_page=1")
    head_up_to_date = (
        isinstance(compare, dict)
        and compare.get("status") in ("ahead", "identical")
        and compare.get("behind_by") == 0
        and _dig(compare, "merge_base_commit", "sha") == before
    )
    after_tree = _dig(get(f"/repos/{repo}/git/commits/{after}"), "tree", "sha")
    if not _sha(after_tree):
        raise NotTested("the pushed commit's tree is unreadable")

    if head_up_to_date:
        head_tree = _dig(get(f"/repos/{repo}/git/commits/{head}"), "tree", "sha")
        if _sha(head_tree) and after_tree == head_tree:
            for name in names:
                check_passed(get, repo, head, name)
            return f"pull request #{number} passed {', '.join(names)} on this tree ({head[:12]})"
        head_miss = f"the pushed tree is not pull request #{number}'s head tree"
    else:
        head_miss = f"the previous head is not an ancestor of pull request #{number}'s head"

    passed = [check_passed(get, repo, head, name) for name in names]
    try:
        merge_sha = tested_merge_commit(get, repo, number, head, passed)
        merge_commit = get(f"/repos/{repo}/git/commits/{merge_sha}")
        parents = merge_commit.get("parents") if isinstance(merge_commit, dict) else None
        if not (
            isinstance(parents, list)
            and len(parents) == 2
            and all(isinstance(p, dict) and _sha(p.get("sha")) for p in parents)
            and parents[1]["sha"] == head
        ):
            raise NotTested(
                f"the recorded test merge commit {merge_sha[:12]} is not a merge of "
                f"pull request #{number}'s head"
            )
        merge_tree = _dig(merge_commit, "tree", "sha")
        if not _sha(merge_tree):
            raise NotTested(f"the recorded test merge commit {merge_sha[:12]} has no readable tree")
        if merge_tree != after_tree:
            raise NotTested(
                f"the pushed tree ({after_tree[:12]}) does not match pull request #{number}'s "
                f"tested merge tree ({merge_tree[:12]})"
            )
    except NotTested as exc:
        raise NotTested(f"{head_miss}; {exc}") from None
    return (
        f"pull request #{number} passed {', '.join(names)} on this tree via test merge "
        f"({merge_sha[:12]})"
    )


def tested_tree_output(env: dict) -> tuple[str, str]:
    """('true' or 'false', why) for the tested-check input; ('false', '') when it is off."""
    names = parse_lines(env.get("INPUT_TESTED_CHECK", ""))
    if not names:
        return "false", ""
    token = env.get("GH_TOKEN", "")
    api_url = env.get("GITHUB_API_URL") or "https://api.github.com"
    try:
        if not token:
            raise NotTested("no token to read the API with")
        why = tested_tree(env, names, lambda path: api_json(api_url, token, path))
    except NotTested as exc:
        return "false", f"tested_tree false: {exc}"
    except Exception as exc:  # noqa: BLE001 - Any surprise must leave the suites running.
        return "false", f"tested_tree false: unexpected {type(exc).__name__}"
    return "true", f"tested_tree true: {why}"


def classify_outputs(env: dict) -> dict:
    try:
        return outputs_for(env)
    except Closed as exc:
        return dict(FAIL_CLOSED, reason=f"fail closed, everything runs: {exc}")
    except Exception as exc:  # noqa: BLE001 - Any surprise must run everything, not skip checks.
        name = type(exc).__name__
        return dict(FAIL_CLOSED, reason=f"fail closed, everything runs: unexpected {name}")


def run(env: dict) -> dict:
    out = classify_outputs(env)
    out["tested_tree"], why = tested_tree_output(env)
    if why:
        out["reason"] = f"{out['reason']}; {why}"
    return out


def tested_tree_summary_reason(out: dict) -> str:
    """Clear tested_tree hit or miss reason for the job summary."""
    reason = out["reason"]
    marker = "; tested_tree "
    if marker in reason:
        _, detail = reason.split(marker, 1)
        if ": " in detail:
            return detail.split(": ", 1)[1]
        return detail
    return "tested-check input is empty (disabled)"


def main() -> int:
    env = dict(os.environ)
    out = run(env)
    reason = out["reason"].replace("\r", " ").replace("\n", " ")
    tested_reason = tested_tree_summary_reason(out).replace("\r", " ").replace("\n", " ")
    keys = (
        "app",
        "hub_pins_only",
        "release_only",
        "vended_only",
        "docs_only",
        "hub_workflows",
        "tested_tree",
    )
    lines = [f"{key}={out[key]}" for key in keys]
    lines.append(f"reason={reason}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    notice = pull_request_merge_notice(env)
    if notice:
        print(notice)
    if out["app"] == "true" and reason.startswith("fail closed"):
        print(f"::warning title=changes::{reason}")
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### changes\n\n")
            fh.writelines(f"- {key}: {out[key]}\n" for key in (*keys[:5], "tested_tree"))
            fh.write(f"- tested_tree_reason: {tested_reason}\n")
            fh.write(f"- {reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
