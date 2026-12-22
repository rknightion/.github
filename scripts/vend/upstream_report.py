"""Report upstream commits newer than the ones our adapted skills were compared with.

    upstream_report.py [--root VENDED_DIR]

Needs the network, so it is not part of `check-vended`. It reports and never fails: exit 0 whether
upstream has moved, has not, or cannot be read. In GitHub Actions each skill that is behind also gets
a warning annotation and the commits go to the step summary.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resync


def newer_commits(url: str, sha: str, path: str) -> list[str]:
    """`<sha> <date> <subject>` for each commit after `sha` that touches `path`, newest first."""
    with tempfile.TemporaryDirectory(prefix="vend-report-") as tmp:
        repo = Path(tmp) / "src.git"
        resync.fetch(url, sha, repo)
        out = resync.git(
            "log",
            "--format=%h %cs %s",
            "--abbrev=12",
            f"{sha}..refs/remotes/origin/HEAD",
            "--",
            resync.safe_rel(path),
            cwd=repo,
        )
    # Subjects are upstream's text, printed into a CI log: keep printable characters only.
    return ["".join(c for c in line if c.isprintable()) for line in out.split("\n") if line]


def report(root: Path) -> None:
    lock_path = root / resync.LOCK_NAME
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    ci = os.environ.get("GITHUB_ACTIONS") == "true"
    summary: list[str] = []
    for name, entry in sorted(resync.adapted_entries(lock, lock_path).items()):
        source = entry["source"]
        try:
            commits = newer_commits(lock["sources"][source]["url"], entry["sha"], entry["path"])
        except (resync.Refused, subprocess.CalledProcessError, OSError, KeyError) as exc:
            line = f"{name}: could not check {source}: {type(exc).__name__}"
            print(f"::warning::{line}" if ci else line)
            continue
        if not commits:
            print(f"{name}: no newer commits in {source}")
            continue
        head = f"{name}: {len(commits)} newer upstream commit(s) in {source} {entry['path']}"
        print(f"::warning::{head}" if ci else head)
        for commit in commits:
            print(f"  {commit}")
        summary += [head, "", *(f"    {commit}" for commit in commits), ""]
    if summary and (target := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(target, "a", encoding="utf-8") as f:
            f.write("\n".join(summary) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report newer commits for adapted skills.")
    parser.add_argument("--root", default=str(resync.DEFAULT_ROOT), help="the vended/ directory")
    args = parser.parse_args(argv)
    try:
        report(Path(args.root))
    except (resync.Refused, OSError, ValueError) as exc:
        print(f"could not read the lock: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
