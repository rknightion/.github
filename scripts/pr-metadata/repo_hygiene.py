"""Opt-in repository hygiene checks for pull request diffs."""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

COMMIT = re.compile(rb"[0-9a-f]{40}")
HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
EM_DASH = "\u2014"
EN_DASH = "\u2013"
REGULAR_FILE_MODES = (b"100644", b"100755")
# Markdown the pull request cannot reword, so the dash check leaves it alone: skills
# copied byte for byte from upstream, and the changelog release-please generates.
COPIED_SKILL_DIRS = ("vended/skills/", ".agents/skills/")
GENERATED_CHANGELOG = "CHANGELOG.md"

# Test habits. A named exception is `hygiene-allow: <name> <reason>`, on a flagged
# line or in a comment line directly above it.
ALLOW_UNSPECCED_MOCK = "unspecced-mock"
ALLOW_PINNED_VERSION = "test-pin"
ALLOW_COPIED_WORDING = "copied-wording"
TEST_EXTENSIONS = (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".go", ".sh", ".rs")
TEST_NAME = re.compile(r"^(?:test_.*\.py|conftest\.py|.*(?:_test|\.test|\.spec)\.\w+)$")
# owner/repo[/path]@vN or @<40 hex>. GitHub owners have no dots, so module paths
# such as github.com/owner/repo@v1.2.3 do not match.
ACTION_PIN = re.compile(
    r"(?<![\w./@-])[A-Za-z0-9-]+(?:/[A-Za-z0-9._-]+)+@(?:v\d+(?:\.\d+)*|[0-9a-f]{40})(?![\w.-])"
)
STRING_LITERAL = re.compile(r""""((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)'|`((?:\\.|[^`\\])*)`""")
READS_WORKFLOW_OR_DOC = re.compile(r"\.ya?ml\b|\.md\b|workflows")
# Shorter or fewer words than this is usually a name or a key, not wording.
WORDING_MIN_LENGTH = 30
WORDING_MIN_SPACES = 3
WORDING_SOURCES = (
    ":(glob)**/*.md",
    ":(glob).github/workflows/*.yml",
    ":(glob).github/workflows/*.yaml",
    ":(glob).github/actions/**/*.yml",
    ":(glob).github/actions/**/*.yaml",
)


def git(repository: Path, *args: str) -> bytes:
    # Callers provide fixed Git subcommands and flags. Commit arguments have been
    # checked as full SHAs, and the checkout path is a separate -C argument.
    return subprocess.check_output(["git", "-C", str(repository), *args], shell=False)  # nosec B603


def escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _resolve_merge_base(repository: Path, base: str, head: str) -> str:
    if not COMMIT.fullmatch(base.encode("ascii", errors="strict")) or not COMMIT.fullmatch(
        head.encode("ascii", errors="strict")
    ):
        raise ValueError("the pull request base or head is not a full commit SHA")
    if git(repository, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("the checkout has shallow history")
    if git(repository, "rev-parse", "HEAD").strip() != head.encode("ascii"):
        raise ValueError("the checkout is at a different commit than the PR head")
    merge_bases = git(repository, "merge-base", "--all", base, head).splitlines()
    if len(merge_bases) != 1 or not COMMIT.fullmatch(merge_bases[0]):
        raise ValueError("the PR does not have exactly one merge base")
    return merge_bases[0].decode("ascii")


def _changed_entries(repository: Path, merge_base: str, head: str) -> list[tuple[str, bytes, str]]:
    diff = git(
        repository,
        "diff",
        "--raw",
        "--no-abbrev",
        "-z",
        "--no-renames",
        "--ignore-submodules=none",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        merge_base,
        head,
        "--",
    )
    if not diff:
        return []
    items = diff.split(b"\0")
    if items.pop() != b"" or len(items) % 2:
        raise ValueError("git returned a malformed file list")
    entries: list[tuple[str, bytes, str]] = []
    for header, name in zip(items[::2], items[1::2], strict=True):
        old_mode, new_mode, _, _, status = header.split()
        if not old_mode.startswith(b":") or status not in (b"A", b"D", b"M", b"T") or not name:
            raise ValueError("git returned an unexpected file status or empty path")
        entries.append((status.decode("ascii"), new_mode, os.fsdecode(name)))
    return entries


def _dash_kind(line: str) -> str | None:
    has_em = EM_DASH in line
    has_en = EN_DASH in line
    if has_em and has_en:
        return "em dash (U+2014) and en dash (U+2013)"
    if has_em:
        return "em dash (U+2014)"
    if has_en:
        return "en dash (U+2013)"
    return None


def _added_lines(
    repository: Path,
    merge_base: str,
    head: str,
    path: str,
) -> dict[int, str]:
    diff_bytes = git(
        repository,
        "diff",
        "-U0",
        "--text",
        "--no-renames",
        "--ignore-submodules=none",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        merge_base,
        head,
        "--",
        path,
    )
    diff_text = diff_bytes.decode("utf-8", errors="replace")
    added: dict[int, str] = {}
    line_no = 0
    remaining_new = 0
    for raw_line in diff_text.split("\n"):
        line = raw_line.removesuffix("\r")
        if remaining_new == 0:
            header = HUNK_HEADER.match(line)
            if header:
                line_no = int(header.group(1))
                count = header.group(2)
                remaining_new = 1 if count is None else int(count)
            continue
        if line.startswith("+"):
            added[line_no] = line[1:]
            line_no += 1
            remaining_new -= 1
    return added


def _check_markdown_dashes(
    repository: Path,
    merge_base: str,
    head: str,
    path: str,
) -> list[str]:
    violations: list[str] = []
    for line_no, text in _added_lines(repository, merge_base, head, path).items():
        kind = _dash_kind(text)
        if kind is not None:
            violations.append(
                f"{path}:{line_no}: newly added Markdown line contains {kind}; "
                "use a spaced hyphen ( - ) instead"
            )
    return violations


def _allowed(lines: list[str], first: int, last: int, name: str) -> bool:
    marker = re.compile(rf"hygiene-allow:\s*{name}\b\W*\w")
    if any(marker.search(line) for line in lines[first - 1 : last]):
        return True
    above = lines[first - 2].lstrip() if first > 1 else ""
    return above.startswith(("#", "//")) and marker.search(above) is not None


def _is_test_file(path: str) -> bool:
    pure = PurePosixPath(path)
    parts = pure.parts[:-1]
    if pure.suffix not in TEST_EXTENSIONS or {"fixtures", "testdata"} & set(parts):
        return False
    return bool(TEST_NAME.match(pure.name)) or bool({"test", "tests", "__tests__"} & set(parts))


def _mock_names(tree: ast.AST) -> set[str]:
    names = {"MagicMock"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update(a.asname for a in node.names if a.name == "MagicMock" and a.asname)
    return names


def _names_real_thing(call: ast.Call) -> bool:
    specs = [k.value for k in call.keywords if k.arg in ("spec", "spec_set")]
    specs += call.args[:1]  # MagicMock's first positional parameter is spec.
    return any(not (isinstance(v, ast.Constant) and v.value is None) for v in specs)


def _check_mocks(path: str, source: str, added: dict[int, str]) -> list[str]:
    if "MagicMock" not in source:
        return []
    lines = source.split("\n")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        # The runner's Python may be older than the caller's. Only fail when the
        # change itself appears to add a mock that cannot be inspected.
        return [
            f"{path}:{line_no}: cannot parse the file to check this MagicMock for spec="
            for line_no, text in added.items()
            if "MagicMock(" in text and not _allowed(lines, line_no, line_no, ALLOW_UNSPECCED_MOCK)
        ]
    names = _mock_names(tree)
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        line_no = func.end_lineno or func.lineno
        if called not in names or line_no not in added or _names_real_thing(node):
            continue
        if _allowed(lines, node.lineno, node.end_lineno or node.lineno, ALLOW_UNSPECCED_MOCK):
            continue
        violations.append(
            f"{path}:{line_no}: new MagicMock has no spec= or spec_set=; name the real thing "
            f"it stands in for, or add 'hygiene-allow: {ALLOW_UNSPECCED_MOCK} <reason>'"
        )
    return violations


def _in_workflow_or_doc(repository: Path, head: str, text: str) -> str | None:
    try:
        found = git(
            repository, "grep", "-a", "-l", "-z", "-F", "-e", text, head, "--", *WORDING_SOURCES
        )
    except subprocess.CalledProcessError as error:
        if error.returncode == 1:
            return None
        raise
    return os.fsdecode(found.split(b"\0")[0]).removeprefix(f"{head}:")


def _check_test_habits(
    repository: Path,
    head: str,
    path: str,
    source: str,
    added: dict[int, str],
) -> list[str]:
    lines = source.split("\n")
    reads_sources = READS_WORKFLOW_OR_DOC.search(source) is not None
    violations: list[str] = []
    for line_no, text in added.items():
        pin = ACTION_PIN.search(text)
        if pin and not _allowed(lines, line_no, line_no, ALLOW_PINNED_VERSION):
            violations.append(
                f"{path}:{line_no}: new test line pins an action version ({pin.group(0)}); "
                "check the shape of the pin instead, or for a deliberate security pin add "
                f"'hygiene-allow: {ALLOW_PINNED_VERSION} <reason>'"
            )
        if not reads_sources or _allowed(lines, line_no, line_no, ALLOW_COPIED_WORDING):
            continue
        for match in STRING_LITERAL.finditer(text):
            literal = next(group for group in match.groups() if group is not None).strip()
            if len(literal) < WORDING_MIN_LENGTH or literal.count(" ") < WORDING_MIN_SPACES:
                continue
            origin = _in_workflow_or_doc(repository, head, literal)
            if origin is not None:
                violations.append(
                    f"{path}:{line_no}: new test line copies wording from {origin}; "
                    "test behaviour instead, or add "
                    f"'hygiene-allow: {ALLOW_COPIED_WORDING} <reason>'"
                )
                break
    return violations


def check_hygiene(repository: Path, base: str, head: str) -> list[str]:
    merge_base = _resolve_merge_base(repository, base, head)
    entries = _changed_entries(repository, merge_base, head)
    violations: list[str] = []
    markdown_paths: list[str] = []
    code_paths: list[str] = []

    for status, new_mode, name in entries:
        parts = PurePosixPath(name).parts
        if status == "A" and name == "Makefile":
            violations.append(
                f"{name}: newly added root Makefile is not allowed; use a justfile instead"
            )
        if status == "A" and len(parts) >= 2 and parts[0] == "scripts" and name.endswith(".sh"):
            violations.append(
                f"{name}: newly added shell script under scripts/ is not allowed; "
                "put tasks in a justfile instead"
            )
        if status in ("A", "M", "T") and parts and parts[0] == "codex":
            violations.append(
                f"{name}: files under codex/ are machine-local and must not be committed"
            )
        if (
            status in ("A", "M", "T")
            and new_mode in REGULAR_FILE_MODES
            and name.lower().endswith(".md")
            and not name.startswith(COPIED_SKILL_DIRS)
            and name != GENERATED_CHANGELOG
        ):
            markdown_paths.append(name)
        if (
            status in ("A", "M", "T")
            and new_mode in REGULAR_FILE_MODES
            and (name.endswith(".py") or _is_test_file(name))
        ):
            code_paths.append(name)

    for path in markdown_paths:
        violations.extend(_check_markdown_dashes(repository, merge_base, head, path))

    for path in code_paths:
        added = _added_lines(repository, merge_base, head, path)
        if not added:
            continue
        blob = git(repository, "cat-file", "blob", f"{head}:{path}")
        source = blob.decode("utf-8", errors="replace")
        if path.endswith(".py"):
            violations.extend(_check_mocks(path, source, added))
        if _is_test_file(path):
            violations.extend(_check_test_habits(repository, head, path, source, added))

    return violations


def read_args(argv: list[str] | None = None) -> tuple[Path, str, str]:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        raise ValueError("usage: repo_hygiene.py <tree> <base-sha> <head-sha>")
    return Path(args[0]), args[1], args[2]


def main(argv: list[str] | None = None) -> int:
    try:
        tree, base, head = read_args(argv)
        violations = check_hygiene(tree, base, head)
    except (OSError, subprocess.CalledProcessError, UnicodeEncodeError, ValueError) as error:
        print(
            "::error title=Repository hygiene::"
            f"{escape_data(f'could not check repository hygiene: {error}')}"
        )
        return 1
    if violations:
        for violation in violations:
            print(f"::error title=Repository hygiene::{escape_data(violation)}")
        return 1
    print("Repository hygiene check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
