"""Opt-in repository hygiene checks for pull request diffs."""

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


def _check_markdown_dashes(
    repository: Path,
    merge_base: str,
    head: str,
    path: str,
) -> list[str]:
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
    violations: list[str] = []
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
            kind = _dash_kind(line[1:])
            if kind is not None:
                violations.append(
                    f"{path}:{line_no}: newly added Markdown line contains {kind}; "
                    "use a spaced hyphen ( - ) instead"
                )
            line_no += 1
            remaining_new -= 1
    return violations


def check_hygiene(repository: Path, base: str, head: str) -> list[str]:
    merge_base = _resolve_merge_base(repository, base, head)
    entries = _changed_entries(repository, merge_base, head)
    violations: list[str] = []
    markdown_paths: list[str] = []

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
        ):
            markdown_paths.append(name)

    for path in markdown_paths:
        violations.extend(_check_markdown_dashes(repository, merge_base, head, path))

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
