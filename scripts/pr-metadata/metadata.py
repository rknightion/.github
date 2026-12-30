"""Classify the pinned pull request diff and select the lint configuration."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

COMMIT = re.compile(rb"[0-9a-f]{40}")
DEFAULT_ZIZMOR_CONFIG = Path(".github/zizmor.yml")
ZIZMOR_INPUT_NAMES = {
    b"action.yml",
    b"action.yaml",
    b"dependabot.yml",
    b"dependabot.yaml",
    b".pre-commit-config.yml",
    b".pre-commit-config.yaml",
    b".pre-commit-hooks.yml",
    b".pre-commit-hooks.yaml",
}
ACTIONLINT_INPUT_RE = re.compile(
    r"^(?:\.github/(?:workflows|actions)/|\.github/(?:arbitre|actionlint)\.ya?ml$|(?:.+/)?action\.ya?ml$)"
)
DEPENDENCY_REVIEW_INPUT_RE = re.compile(
    r"(?:^|/)(?:package(?:-lock)?\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?"
    r"|requirements[^/]*\.(?:txt|in)|constraints\.txt|Pipfile(?:\.lock)?|poetry\.lock|pyproject\.toml"
    r"|uv\.lock|pdm\.lock|setup\.(?:py|cfg)|environment\.ya?ml|go\.(?:mod|sum|work)|Cargo\.(?:toml|lock)"
    r"|pom\.xml|build\.gradle(?:\.kts)?|settings\.gradle(?:\.kts)?|gradle\.lockfile|libs\.versions\.toml"
    r"|build\.sbt|Gemfile(?:\.lock)?|[^/]*\.gemspec|composer\.(?:json|lock)"
    r"|[^/]*\.(?:csproj|fsproj|vbproj|sln|nuspec)|packages\.(?:config|lock\.json)"
    r"|Directory\.(?:Packages|Build)\.(?:props|targets)|paket\.(?:dependencies|lock)"
    r"|Package(?:\.resolved|\.swift)|Podfile(?:\.lock)?|Cartfile(?:\.resolved)?"
    r"|pubspec\.(?:ya?ml|lock)|mix\.(?:exs|lock)|rebar\.config|project\.clj|deps\.edn"
    r"|vcpkg\.json|conanfile\.(?:txt|py)|Dockerfile[^/]*|[^/]*\.dockerfile"
    r"|docker-compose[^/]*\.ya?ml|compose[^/]*\.ya?ml|[^/]*\.tf|\.terraform\.lock\.hcl"
    r"|action\.ya?ml)$|^\.github/(?:workflows|actions)/|^\.github/dependabot\.ya?ml$"
)


def git(repository, *args):
    # Callers provide fixed Git subcommands and flags. Commit arguments have been
    # checked as full SHAs, and the checkout path is a separate -C argument.
    return subprocess.check_output(["git", "-C", str(repository), *args], shell=False)  # nosec B603


def changed_files(repository, base, head):
    if not COMMIT.fullmatch(base.encode("ascii")) or not COMMIT.fullmatch(head.encode("ascii")):
        raise ValueError("the pull request base or head is not a full commit SHA")
    if git(repository, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("the checkout has shallow history")
    if git(repository, "rev-parse", "HEAD").strip() != head.encode("ascii"):
        raise ValueError("the checkout is at a different commit than the PR head")
    merge_bases = git(repository, "merge-base", "--all", base, head).splitlines()
    if len(merge_bases) != 1 or not COMMIT.fullmatch(merge_bases[0]):
        raise ValueError("the PR does not have exactly one merge base")
    # Keep both sides of a move as separate paths. A workflow moved out of .github still
    # needs lint.
    # Override .gitmodules and local config: ignoring a gitlink change can hide a lint input.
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
        merge_bases[0].decode("ascii"),
        head,
        "--",
    )
    if not diff:
        return []
    items = diff.split(b"\0")
    if items.pop() != b"" or len(items) % 2:
        raise ValueError("git returned a malformed file list")
    files = []
    for header, name in zip(items[::2], items[1::2], strict=True):
        old_mode, new_mode, _, _, status = header.split()
        if not old_mode.startswith(b":") or status not in (b"A", b"D", b"M", b"T") or not name:
            raise ValueError("git returned an unexpected file status or empty path")
        # A gitlink or symlink can itself occupy a path with a Markdown suffix.
        plain_file = old_mode[1:] in (b"000000", b"100644") and new_mode in (b"000000", b"100644")
        files.append((status.decode("ascii"), os.fsdecode(name), plain_file))
    return files


def is_documentation(name):
    path = Path(name)
    return path.suffix == ".md" and (len(path.parts) == 1 or path.parts[0] == "docs")


def is_actionlint_input(name):
    return bool(ACTIONLINT_INPUT_RE.match(name))


def is_dependency_review_input(name):
    return bool(DEPENDENCY_REVIEW_INPUT_RE.search(name))


def _tree_entries(repository, revision):
    tree = git(repository, "ls-tree", "-r", "-t", "-z", "--full-tree", revision)
    entries = tree.split(b"\0")
    if entries.pop() != b"":
        raise ValueError("git returned a malformed tree listing")
    parsed = []
    for entry in entries:
        header, path = entry.split(b"\t", 1)
        # The collector reports non-UTF-8 paths before filtering by file name.
        path.decode("utf-8")
        parsed.append((header, path))
    return parsed


def has_unverified_zizmor_input(repository, revision):
    # Zizmor collects workflow, action, Dependabot and pre-commit YAML files. A
    # YAML symlink can direct that read to a changed Markdown path. Also include
    # links along the explicit default policy path.
    for header, path in _tree_entries(repository, revision):
        if path == os.fsencode(DEFAULT_ZIZMOR_CONFIG) and not header.startswith(
            (b"100644 ", b"100755 ")
        ):
            return True
        if not header.startswith(b"120000 "):
            continue
        parts = path.split(b"/")
        workflow = parts[-3:-1] == [b".github", b"workflows"] and parts[-1].endswith(
            (b".yml", b".yaml")
        )
        workflow_directory = parts[-1] == b".github" or parts[-2:] == [b".github", b"workflows"]
        if workflow or workflow_directory or parts[-1] in ZIZMOR_INPUT_NAMES:
            return True
    return False


def has_unverified_actionlint_input(repository, revision):
    for header, path in _tree_entries(repository, revision):
        if not header.startswith(b"120000 "):
            continue
        parts = path.split(b"/")
        if parts == [b".github"]:
            return True
        if len(parts) >= 2 and parts[0] == b".github" and parts[1] in (b"workflows", b"actions"):
            return True
        if parts in (
            [b".github", b"arbitre.yml"],
            [b".github", b"arbitre.yaml"],
            [b".github", b"actionlint.yml"],
            [b".github", b"actionlint.yaml"],
        ):
            return True
        if parts[-1] in (b"action.yml", b"action.yaml"):
            return True
    return False


def has_unverified_dependency_review_input(repository, revision):
    for header, path in _tree_entries(repository, revision):
        if not header.startswith(b"120000 "):
            continue
        text = path.decode("utf-8")
        if text in (
            ".github",
            ".github/workflows",
            ".github/actions",
        ) or is_dependency_review_input(text):
            return True
    return False


def classify(
    repository,
    base,
    head,
    *,
    zizmor_policy=None,
    actionlint_scope=False,
    dependency_review_scope=False,
):
    try:
        files = changed_files(repository, base, head)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"Pull request file list unavailable. Running full lint. ({error})", file=sys.stderr)
        return {
            "skip-zizmor": "false",
            "skip-actionlint": "false",
            "skip-dependency-review": "false",
        }

    # Custom policy paths can overlap the documentation paths, including after a rename.
    default_policy = zizmor_policy is not None and Path(zizmor_policy) == DEFAULT_ZIZMOR_CONFIG
    skip_zizmor = (
        default_policy
        and bool(files)
        and all(regular and is_documentation(name) for _, name, regular in files)
    )
    if skip_zizmor:
        try:
            skip_zizmor = not any(
                has_unverified_zizmor_input(repository, ref) for ref in (base, head)
            )
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            print(
                f"Zizmor inputs could not be verified. Running Zizmor. ({error})", file=sys.stderr
            )
            skip_zizmor = False

    skip_actionlint = (
        actionlint_scope
        and bool(files)
        and all(regular and not is_actionlint_input(name) for _, name, regular in files)
    )
    if skip_actionlint:
        try:
            skip_actionlint = not any(
                has_unverified_actionlint_input(repository, ref) for ref in (base, head)
            )
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            print(
                f"Actionlint inputs could not be verified. Running actionlint. ({error})",
                file=sys.stderr,
            )
            skip_actionlint = False

    skip_dependency_review = (
        dependency_review_scope
        and bool(files)
        and all(regular and not is_dependency_review_input(name) for _, name, regular in files)
    )
    if skip_dependency_review:
        try:
            skip_dependency_review = not any(
                has_unverified_dependency_review_input(repository, ref) for ref in (base, head)
            )
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            print(
                f"Dependency review inputs could not be verified. Running dependency review. ({error})",
                file=sys.stderr,
            )
            skip_dependency_review = False

    print(f"Classified {len(files)} changed paths from the pinned pull request commits.")
    return {
        "skip-zizmor": str(skip_zizmor).lower(),
        "skip-actionlint": str(skip_actionlint).lower(),
        "skip-dependency-review": str(skip_dependency_review).lower(),
    }


def zizmor_config(tree, name):
    relative = Path(name)
    if (
        relative.is_absolute()
        or relative == Path(".")
        or ".." in relative.parts
        or any(c in name for c in "\r\n")
    ):
        raise ValueError("zizmor-config must be a relative file path in the lint checkout")
    candidate = tree / relative
    if candidate.resolve() != tree.resolve() / relative:
        raise ValueError("zizmor-config must not traverse symlinks")
    if candidate.is_file():
        return str(candidate)
    if relative == DEFAULT_ZIZMOR_CONFIG and not candidate.exists():
        return "judge/scripts/pr-metadata/zizmor-default.yml"
    raise ValueError("zizmor-config is not a regular file in the lint checkout")


def read_args():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    classification = commands.add_parser("classify")
    classification.add_argument("tree", type=Path)
    classification.add_argument("base")
    classification.add_argument("head")
    classification.add_argument("--zizmor-policy")
    classification.add_argument("--actionlint-scope", action="store_true")
    classification.add_argument("--dependency-review-scope", action="store_true")
    config = commands.add_parser("zizmor-config")
    config.add_argument("tree", type=Path)
    config.add_argument("name")
    return parser.parse_args()


def main():
    args = read_args()
    if args.command == "classify":
        outputs = classify(
            args.tree,
            args.base,
            args.head,
            zizmor_policy=args.zizmor_policy,
            actionlint_scope=args.actionlint_scope,
            dependency_review_scope=args.dependency_review_scope,
        )
    else:
        try:
            outputs = {"path": zizmor_config(args.tree, args.name)}
        except ValueError as error:
            sys.exit(f"::error title=Zizmor configuration::{error}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for key, value in outputs.items():
            print(f"{key}={value}", file=output)


if __name__ == "__main__":
    main()
