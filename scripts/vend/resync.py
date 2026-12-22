"""Pin upstream skills at a commit: refresh vended/upstream.lock.json and the pinned skill dirs.

    resync.py --sha SHA [--root VENDED_DIR] [--source NAME] [--url GIT_URL]
              [--add NAME=UPSTREAM_PATH ...] [--dry-run]

Every locked skill of the source is re-read at SHA. A skill with `"vend": true` is copied byte for
byte into `<root>/skills/<name>/` with the source's root LICENSE beside it (as LICENSE.root when the
skill has its own LICENSE, which is kept); a `"vend": false` skill is
pinned for other consumers (the owner's agent homes) and not vended. `--add` adds an entry with
vend false; flip it to true by editing the lock.

Upstream is read from git objects at SHA, never from a checkout, so no symlink, submodule or
checkout filter can pull in anything but the committed bytes, and no upstream code runs. SHA must be
reachable from the source's default branch. Vended copies are staged and swapped in only after every
skill has been read and checked.

A skill under the lock's `"adapted"` key is one we have changed. It records the upstream commit it
was last compared with, and `<root>/upstream-base/<name>/` keeps upstream's text at that commit.
Resyncing its source merges three ways (that base, upstream at SHA, our copy), so our edits stay.
A conflict refuses the whole run; `--resolved NAME` then records that our copy, edited by hand,
already holds what we want from SHA.

Prints one line per skill (`unchanged`, `changed`, `added`). Exit 0 on success, 1 when it refuses
(a missing upstream path, a symlink or submodule, an unreachable SHA, an unsafe path) and writes
nothing, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LOCK_NAME = "upstream.lock.json"
# Upstream's own text of each adapted skill, the base of the next merge. Never sent to consumers.
BASE_DIR = "upstream-base"
# Where the source's root LICENSE goes in a vended skill that carries its own LICENSE upstream.
ROOT_LICENSE_COPY = "LICENSE.root"
DEFAULT_ROOT = Path(__file__).resolve().parent.parent.parent / "vended"
DEFAULT_SOURCE = "dzhng/skills"
REGULAR = ("100644", "100755")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# One path component of a vended file: portable on every OS and filesystem git checks out to.
COMPONENT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
# Windows device names: no path component may use one as its stem, with or without an extension.
RESERVED_STEMS = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)
# A full (unfiltered) fetch with fsck refusing entries named with a slash, `..`, `.` or `.git`;
# safe_rel checks every vended path again before anything is written.
FSCK = (
    "-c",
    "fetch.fsckObjects=true",
    "-c",
    "fetch.fsck.fullPathname=error",
    "-c",
    "fetch.fsck.hasDotdot=error",
    "-c",
    "fetch.fsck.hasDot=error",
)
# Only https and local paths may be fetched: never ext::, ssh or any other transport.
GIT_ENV = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ALLOW_PROTOCOL": "https:file",
    "GIT_PROTOCOL_FROM_USER": "0",
    "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
}


def safe_url(url: str) -> str:
    """An https URL or an absolute local path; nothing git could read as an option or a transport."""
    if not (
        re.fullmatch(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9._/-]+", url)
        or re.fullmatch(r"/[A-Za-z0-9._/-]+", url)
    ):
        raise Refused(f"{url!r}: the source url must be https:// or an absolute local path")
    return url


class Refused(Exception):
    """Resync cannot go ahead; nothing was written."""


# No background work: git runs `maintenance run --auto` detached after a fetch, and a detached
# process still writing into the scratch repo's objects/ races the temporary directory's removal
# (ENOTEMPTY) when the run refuses early.
NO_MAINTENANCE = ("-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "gc.autoDetach=false")


def git_bytes(*args: str, cwd: Path) -> bytes:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *NO_MAINTENANCE, *args],
        cwd=cwd,
        env={**GIT_ENV, "HOME": str(cwd)},
        check=True,
        capture_output=True,
    ).stdout


def git(*args: str, cwd: Path) -> str:
    return git_bytes(*args, cwd=cwd).decode("utf-8", "surrogateescape")


def safe_rel(path: str) -> str:
    """A relative POSIX path whose every component is portable: letters, digits, `.`, `_`, `-`,
    not starting with a dot, not ending with one, and no `git~1` alias."""
    parts = path.split("/")
    if any(p.split(".", 1)[0].casefold() in RESERVED_STEMS for p in parts):
        raise Refused(
            f"{path!r}: a component uses a Windows device name (CON, PRN, AUX, NUL, COM1-9, LPT1-9)"
        )
    if any(not COMPONENT_RE.fullmatch(p) or p.endswith(".") or p.lower() == "git~1" for p in parts):
        raise Refused(f"{path!r}: not a safe repository-relative path")
    return path


def safe_name(name: str) -> str:
    if not NAME_RE.fullmatch(name):
        raise Refused(f"{name!r}: a skill name is lower-case letters, digits and hyphens")
    if name in RESERVED_STEMS:  # it becomes a directory name
        raise Refused(
            f"{name!r}: a skill name may not be a Windows device name (CON, PRN, AUX, NUL, COM1-9, LPT1-9)"
        )
    return name


def fetch(url: str, sha: str, repo: Path) -> None:
    """Fetch `sha` and the default branch into a bare repo; `sha` must be on that branch."""
    repo.mkdir(parents=True)
    git("init", "-q", "--bare", cwd=repo)
    git("remote", "add", "--end-of-options", "origin", safe_url(url), cwd=repo)
    git(*FSCK, "fetch", "-q", "origin", "HEAD:refs/remotes/origin/HEAD", cwd=repo)
    try:
        git("cat-file", "-e", f"{sha}^{{commit}}", cwd=repo)
    except subprocess.CalledProcessError:
        git(*FSCK, "fetch", "-q", "origin", "--end-of-options", sha, cwd=repo)
    try:
        git("merge-base", "--is-ancestor", sha, "refs/remotes/origin/HEAD", cwd=repo)
    except subprocess.CalledProcessError:
        raise Refused(f"{sha}: not on the default branch of {url}") from None


def entries(repo: Path, sha: str, *args: str) -> list[tuple[str, str, str, str]]:
    """(mode, type, object, path) records from `git ls-tree -z` at `sha`."""
    out = (
        git("ls-tree", "-z", "--full-tree", *args, sha, cwd=repo)
        if not args
        else git("ls-tree", "-z", "--full-tree", *args[:-1], sha, "--", args[-1], cwd=repo)
    )
    recs = []
    for rec in filter(None, out.split("\0")):
        meta, name = rec.split("\t", 1)
        mode, kind, obj = meta.split()
        recs.append((mode, kind, obj, name))
    return recs


def check_parents(repo: Path, sha: str, path: str) -> None:
    """Every directory on the way to `path` must be a real tree, not a symlink or submodule."""
    parts = path.split("/")
    for i in range(1, len(parts) + 1):
        prefix = "/".join(parts[:i])
        recs = entries(repo, sha, prefix)
        if not recs or recs[0][3] != prefix:
            raise Refused(f"{path}: no such directory upstream")
        if recs[0][1] != "tree":
            raise Refused(
                f"{prefix}: mode {recs[0][0]} upstream; only plain directories are followed"
            )


def read_tree(repo: Path, sha: str, path: str) -> dict[str, tuple[str, bytes]]:
    """{relpath: (git mode, bytes)} for every file under the directory `path` at `sha`."""
    check_parents(repo, sha, path)
    files: dict[str, tuple[str, bytes]] = {}
    for mode, kind, obj, name in entries(repo, sha, "-r", f"{path}/"):
        if mode not in REGULAR or kind != "blob":
            raise Refused(f"{name!r}: mode {mode} upstream; only regular files are vended")
        if not name.startswith(f"{path}/"):
            raise Refused(f"{name!r}: outside {path} upstream")
        rel = safe_rel(name[len(path) + 1 :])
        files[rel] = (mode, git_bytes("cat-file", "blob", obj, cwd=repo))
    # stage_skill adds the root LICENSE to every skill. A skill's own file named exactly LICENSE is
    # kept and the root one goes beside it; anything else that would take either name is refused.
    for rel in files:
        head = rel.split("/", 1)[0].casefold()
        if head == "license" and rel != "LICENSE":
            raise Refused(f"{path}: {rel!r} would collide with the root LICENSE")
        if "LICENSE" in files and head == ROOT_LICENSE_COPY.casefold():
            raise Refused(
                f"{path}: {rel!r} would collide with the copy of the root LICENSE, "
                f"{ROOT_LICENSE_COPY}"
            )
    # Every directory on the way counts too: Ref/a.md and ref/b.md merge on a case-insensitive disk.
    folded: dict[str, str] = {}
    for rel in files:
        parts = rel.split("/")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            other = folded.setdefault(prefix.casefold(), prefix)
            if other != prefix:
                raise Refused(
                    f"{prefix!r} and {other!r}: names that differ only by case collide "
                    "on case-insensitive filesystems"
                )
    if not files:
        raise Refused(f"{path}: empty upstream")
    return files


def read_file(repo: Path, sha: str, path: str) -> bytes:
    """A regular file at `sha`; a symlink or anything else is refused."""
    if "/" in path:
        check_parents(repo, sha, path.rsplit("/", 1)[0])
    recs = entries(repo, sha, path)
    if not recs or recs[0][3] != path:
        raise Refused(f"{path}: no such file upstream")
    mode, kind, obj, _ = recs[0]
    if mode not in REGULAR or kind != "blob":
        raise Refused(f"{path}: mode {mode} upstream; only a regular file is accepted")
    return git_bytes("cat-file", "blob", obj, cwd=repo)


def root_license_name(files: dict) -> str:
    return ROOT_LICENSE_COPY if "LICENSE" in files else "LICENSE"


def matches_lock(dest: Path, files: dict, license_sha256: str | None) -> bool:
    """True when dest holds exactly the locked files plus the root LICENSE, byte for byte."""
    if not dest.is_dir() or dest.is_symlink() or not files:
        return False
    have = {
        f.relative_to(dest).as_posix() for f in dest.rglob("*") if f.is_file() or f.is_symlink()
    }
    if have != set(files) | {root_license_name(files)}:
        return False
    for rel, spec in files.items():
        f = dest / rel
        if (
            f.is_symlink()
            or not isinstance(spec, dict)
            or hashlib.sha256(f.read_bytes()).hexdigest() != spec.get("sha256")
        ):
            return False
    lic = dest / root_license_name(files)
    return not lic.is_symlink() and hashlib.sha256(lic.read_bytes()).hexdigest() == license_sha256


def stage_skill(dest: Path, files: dict[str, tuple[str, bytes]], license_bytes: bytes) -> None:
    dest.mkdir(parents=True)
    inside = dest.resolve()
    for rel, (mode, data) in files.items():
        out = dest / safe_rel(rel)
        if inside not in out.resolve().parents:
            raise Refused(f"{rel!r}: would be written outside {dest}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        out.chmod(0o755 if mode == "100755" else 0o644)
    lic = dest / root_license_name(files)
    lic.write_bytes(license_bytes)
    lic.chmod(0o644)


def base_path(root: Path, name: str, rel: str) -> Path:
    # The suffix keeps agent tools from reading a kept SKILL.md as a second skill.
    return root / BASE_DIR / safe_name(name) / f"{safe_rel(rel)}.base"


def adapted_entries(lock: dict, lock_path: Path) -> dict[str, dict]:
    adapted = lock.get("adapted", {})
    if not isinstance(adapted, dict) or not all(
        isinstance(e, dict)
        and all(isinstance(e.get(k), str) for k in ("source", "path", "sha"))
        and re.fullmatch(r"[0-9a-f]{40}", e["sha"])
        and isinstance(e.get("files"), dict)
        and e["files"]
        and all(isinstance(f, dict) for f in e["files"].values())
        for e in adapted.values()
    ):
        raise Refused(f"{lock_path}: every adapted skill needs source, path, sha and files")
    return adapted


def merge_file(ours: Path, base: Path, theirs: bytes, scratch: Path) -> tuple[bytes, int]:
    """`git merge-file`: the merged text and the number of conflicts in it."""
    scratch.mkdir(parents=True, exist_ok=True)
    incoming = scratch / "theirs"
    incoming.write_bytes(theirs)
    labels = ("-L", "ours", "-L", "old upstream", "-L", "new upstream")
    # git runs in the scratch directory, where a relative --root would not resolve.
    paths = (ours.resolve(), base.resolve(), incoming)
    done = subprocess.run(
        ["git", "merge-file", "-p", "--diff3", *labels, *paths],
        cwd=scratch,
        env={**GIT_ENV, "HOME": str(scratch)},
        check=False,
        capture_output=True,
    )
    if not 0 <= done.returncode < 128:
        err = done.stderr.decode("utf-8", "replace").strip()
        raise Refused(f"{ours}: git merge-file failed: {err}")
    return done.stdout, done.returncode


def conflict_hunks(merged: bytes) -> str:
    out: list[str] = []
    inside = False
    for line in merged.decode("utf-8", "replace").splitlines():
        inside = inside or line == "<<<<<<< ours"
        if inside:
            out.append(line)
        inside = inside and line != ">>>>>>> new upstream"
    return "\n".join(out)


def merge_adapted(
    root: Path,
    adapted: dict[str, dict],
    source: str,
    sha: str,
    repo: Path,
    scratch: Path,
    resolved: set[str] | frozenset[str],
) -> tuple[dict[Path, bytes], list[str]]:
    """What to write for this source's adapted skills, and a report line each. Writes nothing."""
    writes: dict[Path, bytes] = {}
    report: list[str] = []
    conflicts: list[str] = []
    mine = {n: e for n, e in sorted(adapted.items()) if e["source"] == source}
    if unknown := sorted(resolved - set(mine)):
        raise Refused(f"--resolved {unknown[0]}: not an adapted skill of {source}")
    for name, entry in mine.items():
        state = "unchanged"
        for rel, spec in sorted(entry["files"].items()):
            ours = root / "skills" / safe_name(name) / safe_rel(rel)
            base = base_path(root, name, rel)
            for f in (ours, base):
                if f.is_symlink() or not f.is_file() or root.resolve() not in f.resolve().parents:
                    raise Refused(f"{f}: not a regular file inside {root}")
            # An edited base would merge our own changes away, then be re-hashed as sound.
            if hashlib.sha256(base.read_bytes()).hexdigest() != spec.get("sha256"):
                raise Refused(f"{base}: not upstream's text at the locked commit; restore it")
            theirs = read_file(repo, sha, f"{safe_rel(entry['path'])}/{rel}")
            if theirs == base.read_bytes():
                continue
            if name in resolved:
                state = "upstream taken as resolved; our copy kept"
            else:
                merged, count = merge_file(ours, base, theirs, scratch / name)
                if count:
                    conflicts.append(f"{ours}:\n{conflict_hunks(merged)}")
                    continue
                state = "merged"
                writes[ours] = merged
            writes[base] = theirs
            spec["sha256"] = hashlib.sha256(theirs).hexdigest()
        entry["sha"] = sha
        report.append(f"{name}: {state} (adapted)")
    if conflicts:
        names = " ".join(
            f"--resolved {n}" for n in mine if any(f"/skills/{n}/" in c for c in conflicts)
        )
        raise Refused(
            "merge conflict between our edits and upstream; nothing was written.\n"
            + "\n".join(conflicts)
            + "\nEdit our copy to hold what you want from upstream, then rerun with "
            + f"--source {source} {names}"
        )
    return writes, report


def resync(
    root: Path,
    source: str,
    sha: str,
    url: str | None,
    adds: dict[str, str],
    dry_run: bool,
    resolved: set[str] | frozenset[str] = frozenset(),
) -> list[str]:
    lock_path = root / LOCK_NAME
    try:
        lock = (
            json.loads(lock_path.read_text(encoding="utf-8"))
            if lock_path.is_file()
            else {"schema": 1, "sources": {}, "skills": {}}
        )
    except json.JSONDecodeError as exc:
        raise Refused(f"{lock_path}: not valid JSON ({exc.msg} at line {exc.lineno})") from None
    if not isinstance(lock, dict) or lock.get("schema") != 1:
        raise Refused(f"{lock_path}: schema must be 1")
    sources, skills = lock.get("sources"), lock.get("skills")
    if (
        not isinstance(sources, dict)
        or not isinstance(skills, dict)
        or not all(isinstance(v, dict) for v in (*sources.values(), *skills.values()))
        or not all(
            isinstance(v.get("url", ""), str)
            and isinstance(v.get("license_path", "LICENSE"), str)
            and v.get("license_path", "LICENSE")
            for v in sources.values()
        )
        or not all(
            isinstance(e.get("source"), str)
            and isinstance(e.get("path"), str)
            and isinstance(e.get("vend"), bool)
            and isinstance(e.get("files"), dict)
            for e in skills.values()
        )
    ):
        raise Refused(
            f"{lock_path}: sources and skills must be objects; every skill needs "
            "source, path, vend and files"
        )
    adapted = adapted_entries(lock, lock_path)
    # A directory is ours to replace or remove only while it still matches what the lock pinned.
    old_license = (sources.get(source) or {}).get("license_sha256")
    ours = {
        name
        for name, entry in skills.items()
        if matches_lock(root / "skills" / name, entry["files"], old_license)
    }
    src_entry = sources.setdefault(
        source, {"url": f"https://github.com/{source}.git", "license_path": "LICENSE"}
    )
    fetch_url = url or src_entry.get("url")
    if not fetch_url:
        raise Refused(f"{source}: the lock source has no url; pass --url")
    for name, path in adds.items():
        if name in skills:
            raise Refused(f"{name}: already in the lock")
        if (root / "skills" / name).exists():
            raise Refused(f"{name}: a skill of that name already exists and is not pinned")
        skills[safe_name(name)] = {
            "source": source,
            "path": safe_rel(path),
            "vend": False,
            "files": {},
        }
    report: list[str] = []
    with tempfile.TemporaryDirectory(prefix="vend-resync-") as tmp:
        repo = Path(tmp) / "src.git"
        fetch(fetch_url, sha, repo)
        license_bytes = read_file(repo, sha, safe_rel(src_entry.get("license_path", "LICENSE")))
        trees = {
            safe_name(name): read_tree(repo, sha, safe_rel(entry["path"]))
            for name, entry in sorted(skills.items())
            if entry["source"] == source
        }
        writes, merged_report = merge_adapted(
            root, adapted, source, sha, repo, Path(tmp) / "merge", resolved
        )
        report.extend(merged_report)
        # Everything is read and checked. Stage the vended copies, then swap them in.
        staging = Path(tmp) / "stage"
        for name, files in trees.items():
            entry = skills[name]
            locked = {
                rel: {"sha256": hashlib.sha256(data).hexdigest(), "mode": mode}
                for rel, (mode, data) in files.items()
            }
            state = (
                "added"
                if name in adds
                else ("unchanged" if entry["files"] == locked else "changed")
            )
            entry["files"] = locked
            report.append(f"{name}: {state}{'' if entry['vend'] else ' (not vended)'}")
            if entry["vend"] and not dry_run:
                stage_skill(staging / name, files, license_bytes)
            elif not entry["vend"] and name in ours:
                report[-1] += "; its vended copy is removed"
        src_entry["sha"] = sha
        license_sha256 = hashlib.sha256(license_bytes).hexdigest()
        # An adapted skill keeps its own LICENSE file, so a new upstream one needs a person.
        if merged_report and src_entry.get("license_sha256") not in (None, license_sha256):
            report.append(
                f"{source}: the upstream LICENSE changed; check the adapted skills' copies"
            )
        src_entry["license_sha256"] = license_sha256
        if not dry_run:
            if (root / "skills").is_symlink():
                raise Refused(f"{root / 'skills'}: a symlink, not the skills directory")
            for name in trees:  # every refusal happens before any directory is touched
                dest = root / "skills" / name
                if dest.is_symlink():
                    raise Refused(f"{dest}: a symlink, not a skill directory")
                if dest.exists() and name not in ours and skills[name]["vend"]:
                    raise Refused(f"{dest}: exists but is not the pinned copy; not replacing it")
            for name in trees:
                dest = root / "skills" / name
                if dest.exists() and name not in ours:
                    continue  # not a pinned copy (vend false): not ours to remove
                if dest.exists():
                    shutil.rmtree(dest)
                if skills[name]["vend"]:
                    shutil.move(str(staging / name), str(dest))
            for path, data in writes.items():
                path.write_bytes(data)
            lock_path.write_text(
                json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pin upstream skills at a commit.")
    parser.add_argument("--sha", required=True, help="full 40-hex upstream commit")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="the vended/ directory")
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="source name in the lock")
    parser.add_argument("--url", help="git URL to fetch from (default: the lock's URL)")
    parser.add_argument(
        "--add",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="add a skill at an upstream path (vend false)",
    )
    parser.add_argument(
        "--resolved",
        action="append",
        default=[],
        metavar="NAME",
        help="an adapted skill we merged by hand: keep our copy and move its base to --sha",
    )
    parser.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if len(args.sha) != 40 or any(c not in "0123456789abcdef" for c in args.sha):
        print("error: --sha must be a full lower-case 40-hex commit", file=sys.stderr)
        return 2
    adds: dict[str, str] = {}
    for item in args.add:
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            print(f"error: --add wants NAME=PATH, got {item!r}", file=sys.stderr)
            return 2
        adds[name] = path
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        for line in resync(
            root, args.source, args.sha, args.url, adds, args.dry_run, set(args.resolved)
        ):
            print(line)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        err = (
            exc.stderr.decode("utf-8", "replace").strip()
            if isinstance(exc.stderr, bytes)
            else exc.stderr
        )
        print(
            f"refused: git {' '.join(exc.cmd[3 + len(NO_MAINTENANCE) :])} failed: {err}",
            file=sys.stderr,
        )
        return 1
    except OSError as exc:
        print(
            f"failed while writing: {exc}; restore {root} from git (checkout, and remove any new "
            f"skill directory) and rerun",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
