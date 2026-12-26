#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Sync the vended contributor kit from rknightion/.github into a repository checkout.

    vend.py apply --target DIR --repo OWNER/NAME [--ref TAG] [--sha SHA] [--force] [--dry-run]
    vend.py list

`apply` exits 0 when the target changed or was already current and prints a JSON summary on
stdout, 1 when it refused (a local edit, a name clash, an unsafe path) and wrote nothing, 2 on a
usage or input error. `list` prints the enrolled repositories one per line.

Stdlib only, Python 3.15+. See vended/README.md for what lands in a repository.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refs

SOURCE_NAME = "rknightion/.github"
RECORD_PATH = ".vended.json"
SKILLS_DIR = ".agents/skills"
CLAUDE_SKILLS_DIR = ".claude/skills"
CONTRIBUTING_PATH = "CONTRIBUTING.md"
AGENTS_PATH = "AGENTS.md"
# The pull request template block is vended/pull-request-block.md, inside the managed region of the
# repository's own template. A repository with no template gets the hub's full template, which is the
# same block with the sections above it (PR_TEMPLATE_FULL). GitHub reads a single template from .github/,
# the repository root or docs/, and matches the file name without regard to case.
PR_TEMPLATE_NAME = "pull_request_template.md"
PR_TEMPLATE_DIRS = (".github", "", "docs")
PR_TEMPLATE_DEFAULT = f".github/{PR_TEMPLATE_NAME}"
PR_BLOCK_SRC = "pull-request-block.md"
PR_TEMPLATE_FULL = "docs/ac-evidence/pull_request_template.md"
# Files copied from vended/privacy/ into .github/privacy/. The per-repo patterns.txt,
# allow.txt and exempt.txt are never written.
PRIVACY_FILES = ("sweep", "identifier-patterns.txt")
PRIVACY_DEST = ".github/privacy"
# vended/docs-style.md becomes .github/docs-style.md, the fleet documentation style guide. On by
# default; "docs_style": false stops it and leaves the repository's copy in place.
DOCS_STYLE_SRC = "docs-style.md"
DOCS_STYLE_PATH = ".github/docs-style.md"
# vended/grafana/Dockerfile becomes .grafana/Dockerfile, the Grafana Assistant sandbox image, in a
# repository whose manifest entry sets grafana_sandbox. Opt-in: the rest of .grafana/ is the repository's.
GRAFANA_FILES = ("Dockerfile",)
GRAFANA_DEST = ".grafana"
# SHA-256 of vended/grafana/Dockerfile at b767c331ae0743b3322984ac41a1ed0c86f94974.
GRAFANA_LEGACY_DOCKERFILE_SHA256 = (
    "dd2b228027aa332f7728b6f89a478b98e3520c8dee110b10cf6f413dddc6704d"
)

# These two files replace local copies in exporters that opt in with grafana_prune.
GRAFANA_PRUNE_SRC = "vended/grafana/prune"
GRAFANA_PRUNE_PATHS = ("scripts/grafana-prune-rules.py", "scripts/test_grafana_prune_rules.py")

# vended/workflow-policy/ becomes .github/workflow-policy/, the engine and self-test of the trusted
# workflow policy check, in a repository whose manifest entry sets workflow_policy. Opt-in: the
# repository's own workflow and policy.json are never written.
WORKFLOW_POLICY_FILES = ("collect.rb", "self-test")
WORKFLOW_POLICY_DEST = ".github/workflow-policy"

# vended/DESIGN.md becomes DESIGN.md, the generated summary of the Orbit design system
# (https://design.m7kni.io/DESIGN.md), in a repository whose manifest entry sets design_md. Opt-in:
# elsewhere a root DESIGN.md is the repository's own document.
DESIGN_MD_SRC = "vended/DESIGN.md"
DESIGN_MD_PATH = "DESIGN.md"
# SHA-256 of the summary some repositories copied by hand before it was vended.
DESIGN_MD_LEGACY_SHA256 = "24e7e6e42513a5d7816e53d21654cb33d1b3a23d4f5bdc9026711e0291093396"

# Known originals that a first sync may replace although no record names them.
ADOPTABLE = {
    f"{GRAFANA_DEST}/Dockerfile": GRAFANA_LEGACY_DOCKERFILE_SHA256,
    DESIGN_MD_PATH: DESIGN_MD_LEGACY_SHA256,
    # The original copies from graph2otel and tailscale2otel, before shared lint and type checks.
    "scripts/grafana-prune-rules.py": "7dda60337bd3e4b9a4238da62f46af87953a27fbc265176d72d63a4ed1802cf1",
    "scripts/test_grafana_prune_rules.py": "3dbc71fbc15f31b234074b71963228371fa55ae6d303bb21d88842728f4dd43c",
}

# vended/telemetry/names.md becomes .github/telemetry-names.md, the names exporters share, in a repository
# whose manifest entry sets telemetry_names. The fragment adds one line to its AGENTS.md block.
TELEMETRY_NAMES_SRC = "vended/telemetry/names.md"
TELEMETRY_NAMES_PATH = ".github/telemetry-names.md"
TELEMETRY_AGENTS_SRC = "vended/telemetry/AGENTS-fragment.md"

# Only Python consumers that have adopted the standard opt in to these payloads.
RUFF_BASE_SRC = "vended/python/ruff.toml"
RUFF_BASE_DEST = ".github/python/ruff.toml"
PYTHON_AGENTS_SRC = "vended/python/AGENTS-fragment.md"

AGENTS_BEGIN = "<!-- BEGIN vended: rknightion/.github -->"
AGENTS_END = "<!-- END vended: rknightion/.github -->"
FACTS_BEGIN = "<!-- vended:repo-facts:begin -->"
FACTS_END = "<!-- vended:repo-facts:end -->"

REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
SKILL_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
MANIFEST_FLAGS = (
    "contributing",
    "agents_block",
    "privacy_sweep",
    "grafana_sandbox",
    "grafana_prune",
    "pr_template",
    "python_standard",
    "docs_style",
    "design_md",
    "telemetry_names",
    "workflow_policy",
)
MANIFEST_KEYS = {"repo", "skills", *MANIFEST_FLAGS}


class UsageError(Exception):
    """Bad input: exit 2."""


# Pinned upstream skills are copied unchanged into vended/skills/ (the lock and `check-vended`
# insist). A few carry text that points at something these repositories never receive; the copy
# written into a consumer is adjusted instead, here, and the source stays byte for byte upstream.
# Keyed by (skill, path inside the skill); each edit is (exact text, replacement) and the text must
# occur exactly once, so a resync that moves it fails loudly instead of leaving a dead link.
SKILL_REWRITES: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {
    # The upstream category directories are flattened in consumer installs.
    ("audit-tests", "SKILL.md"): (
        (
            "[write-tests](../../implement/write-tests/SKILL.md) owns",
            "[write-tests](../write-tests/SKILL.md) owns",
        ),
        (
            "using [write-tests](../../implement/write-tests/SKILL.md)",
            "using [write-tests](../write-tests/SKILL.md)",
        ),
        (
            "[write-tests](../../implement/write-tests/SKILL.md).",
            "[write-tests](../write-tests/SKILL.md).",
        ),
        (
            "[review](../review/SKILL.md) owns",
            "[pre-pr-review](../pre-pr-review/SKILL.md) owns",
        ),
        (
            "Run [review](../review/SKILL.md),",
            "Run [pre-pr-review](../pre-pr-review/SKILL.md),",
        ),
    ),
    ("write-tests", "SKILL.md"): (
        (
            "[audit-tests](../../review/audit-tests/SKILL.md)",
            "[audit-tests](../audit-tests/SKILL.md)",
        ),
        # Adapt the pinned workflow at publication, keeping the upstream files reproducible.
        (
            (
                "1. **Write ONE test at a time.** Assert first, watch it go red on the un-fixed\n"
                "   code, make the code earn green, learn, then write the next. Never a batch up\n"
                "   front: a batch written against *imagined* behavior pins what you guessed —\n"
                "   those tests pass when the mechanism breaks and fail when it's fine. Each\n"
                "   green cycle tells you what the next test should actually assert.\n"
                "2. **Iterate on the fastest focused runner** (one file, one test name), and run\n"
                "   the full suite only as a final gate before handing off. Check the exit code,\n"
                "   not just the output — a runner that prints nothing and a green run look the\n"
                "   same. On failures, read EVERY red test before fixing one; they often share a\n"
                "   root cause.\n"
                "3. **Before calling it done**, prove the test can fail (below) and walk the\n"
                "   review checklist."
            ),
            (
                "1. Choose the smallest real entry point that shows the intended outcome. Test order is flexible.\n"
                "2. Run the fastest relevant check and inspect its output. Leave the full suite to the required gate.\n"
                "3. For a regression, show that the check fails on the base for the right reason and passes on the fix.\n"
                "   Follow the repository's proof rules for other changes."
            ),
        ),
        (
            (
                "A test you never saw fail is decoration. For any regression test — especially\n"
                "one written *after* the fix — falsify it once: revert or break the production\n"
                "code the way the bug would, confirm red *for the expected reason*, restore,\n"
                "confirm green. Verify the revert actually took: a stash or checkout with a\n"
                'wrong pathspec reverts nothing, silently, and the "red" run quietly tests the\n'
                'fixed code. The tell: the "red" numbers equal the green numbers.'
            ),
            (
                "For a later regression test, replay it against a verified, isolated base revision or in CI.\n"
                "Leave the shared working tree and index intact. For a new feature show the real outcome.\n"
                "For a refactor compare equivalent inputs before and after."
            ),
        ),
        (
            "Walk this on any test diff, apply fixes in the same pass, re-run the suite:",
            "Apply relevant fixes together and rerun the affected checks.",
        ),
        (
            "7. Can it fail for the right reason? → falsify once to confirm.",
            "7. Does the check distinguish the intended result from a plausible error?",
        ),
    ),
    # `find-overengineering` is deliberately not vended: these projects have users.
    ("refactor-change", "SKILL.md"): (
        (
            (
                " To roll back protective code and migrations\n"
                "  that cost more than they protect, use\n"
                "  [find-overengineering](../find-overengineering/SKILL.md)."
            ),
            "",
        ),
    ),
}


class RewriteError(Exception):
    """A SKILL_REWRITES edit that does not match its file exactly once."""


def apply_rewrites(name: str, relf: str, text: str) -> str:
    """`text` of skill file `name`/`relf` as a consumer receives it."""
    for old, new in SKILL_REWRITES.get((name, relf), ()):
        if text.count(old) != 1:
            raise RewriteError(
                f"SKILL_REWRITES edit does not match {name}/{relf} exactly once "
                f"({text.count(old)} matches); update the edit in scripts/vend/vend.py: {old[:60]!r}"
            )
        text = text.replace(old, new)
    return text


def render_skill_file(name: str, relf: str, data: bytes) -> bytes:
    """The bytes written into a consumer for one skill file."""
    if (name, relf) not in SKILL_REWRITES:
        return data
    try:
        return apply_rewrites(name, relf, data.decode("utf-8")).encode("utf-8")
    except (RewriteError, UnicodeDecodeError) as exc:
        raise UsageError(str(exc)) from exc


# ---------------------------------------------------------------------------------------------
# Frontmatter (shared with check_skills.py)


def split_frontmatter(text: str) -> tuple[list[str] | None, int]:
    """Return (frontmatter lines, index of the first body line) or (None, 0)."""
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return None, 0
    for i in range(1, len(lines)):
        if lines[i].rstrip() in ("---", "..."):
            return lines[1:i], i + 1
    return None, 0


def _scalar(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("#"):
        return ""
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    # strip a trailing comment on a plain scalar
    m = re.match(r"^(.*?)\s+#.*$", raw)
    return (m.group(1) if m else raw).strip()


def _flow_map(raw: str) -> dict[str, str]:
    inner = raw.strip()[1:-1]
    out: dict[str, str] = {}
    for part in inner.split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            out[_scalar(k)] = _scalar(v)
    return out


def parse_frontmatter(lines: list[str]) -> dict:
    """Parse the subset of YAML skill frontmatter uses.

    Top-level `key: value` scalars (plain, quoted, or `>`/`|` block scalars, plus plain
    continuation lines), one level of nested mapping (`metadata:` then indented `k: v`, or a
    flow map `{k: v}`). A list value is kept as a list of item strings. Good enough to read
    `name`, `description`, `license`, `allowed-tools` and `metadata.vended`.
    """
    data: dict = {}
    i = 0
    n = len(lines)
    top = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")
    while i < n:
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = top.match(line)
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2).strip()
        i += 1
        # collect the indented continuation
        cont: list[str] = []
        while i < n and (not lines[i].strip() or lines[i][:1] in (" ", "\t")):
            cont.append(lines[i])
            i += 1
        while cont and not cont[-1].strip():
            cont.pop()
        if rest[:1] in (">", "|"):
            parts = [c.strip() for c in cont]
            sep = " " if rest[0] == ">" else "\n"
            data[key] = sep.join(p for p in parts if p).strip()
        elif rest.startswith("{") and rest.endswith("}"):
            data[key] = _flow_map(rest)
        elif (
            rest == ""
            and cont
            and all(not c.strip() or re.match(r"^\s+[A-Za-z0-9_-]+:", c) for c in cont)
        ):
            sub: dict[str, str] = {}
            for c in cont:
                if c.strip():
                    k, v = c.strip().split(":", 1)
                    sub[k.strip()] = _scalar(v)
            data[key] = sub
        elif rest == "" and cont and all(not c.strip() or c.strip().startswith("- ") for c in cont):
            data[key] = [_scalar(c.strip()[2:]) for c in cont if c.strip()]
        else:
            parts = [_scalar(rest)] + [c.strip() for c in cont]
            data[key] = " ".join(p for p in parts if p).strip()
    return data


def read_frontmatter(path: Path) -> dict | None:
    lines, _ = split_frontmatter(path.read_text(encoding="utf-8"))
    return None if lines is None else parse_frontmatter(lines)


def is_opt_in(meta: dict | None) -> bool:
    if not meta:
        return False
    md = meta.get("metadata")
    return isinstance(md, dict) and md.get("vended") == "opt-in"


# ---------------------------------------------------------------------------------------------
# Text helpers


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def uses_crlf(text: str) -> bool:
    crlf = text.count("\r\n")
    return crlf > 0 and crlf >= text.count("\n") - crlf


def to_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def from_lf(text: str, crlf: bool) -> str:
    return text.replace("\n", "\r\n") if crlf else text


def find_region(text: str, begin: str, end: str, label: str) -> tuple[int, int] | None:
    """Return (start of begin marker, end of end marker) or None when both are absent."""
    nb, ne = text.count(begin), text.count(end)
    if nb == 0 and ne == 0:
        return None
    if nb != 1 or ne != 1:
        raise RegionError(f"{label}: expected one begin and one end marker, found {nb} and {ne}")
    b, e = text.index(begin), text.index(end)
    if e < b:
        raise RegionError(f"{label}: end marker comes before begin marker")
    return b, e + len(end)


class RegionError(Exception):
    pass


def contributing_parts(text: str) -> tuple[str, str, str] | None:
    """Split LF text into (before region inner, region inner, after region inner)."""
    span = find_region(text, FACTS_BEGIN, FACTS_END, CONTRIBUTING_PATH)
    if span is None:
        return None
    b, e = span
    inner_start = b + len(FACTS_BEGIN)
    inner_end = e - len(FACTS_END)
    return text[:inner_start], text[inner_start:inner_end], text[inner_end:]


def outside_region(lf_text: str) -> str:
    """CONTRIBUTING text with the repo-facts region blanked, line numbers kept: the vended part."""
    parts = contributing_parts(lf_text)
    if parts is None:
        return lf_text
    return parts[0] + "\n" * parts[1].count("\n") + parts[2]


def contributing_managed_hash(lf_text: str) -> str | None:
    parts = contributing_parts(lf_text)
    if parts is None:
        return None
    return sha256((parts[0] + parts[2]).encode())


def agents_block_inner(lf_text: str) -> str | None:
    span = find_region(lf_text, AGENTS_BEGIN, AGENTS_END, AGENTS_PATH)
    if span is None:
        return None
    b, e = span
    return lf_text[b + len(AGENTS_BEGIN) : e - len(AGENTS_END)]


def render_agents_block(body: str) -> str:
    if not body.endswith("\n"):
        body += "\n"
    return f"{AGENTS_BEGIN}\n{body}{AGENTS_END}"


def agents_insert(lf_text: str, block: str) -> str:
    """Insert the block after the first H1 section's first paragraph, or at the top."""
    lines = lf_text.split("\n")
    fence = None
    h1 = None
    for idx, line in enumerate(lines):
        s = line.lstrip()
        fm = re.match(r"^(`{3,}|~{3,})", s)
        if fm:
            mark = fm.group(1)
            if fence is None:
                fence = mark[0] * len(mark)
            elif s.startswith(fence):
                fence = None
            continue
        if fence is None and re.match(r"^ {0,3}#(\s|$)", line):
            h1 = idx
            break
    if h1 is None:
        rest = lf_text
        return block + "\n" + ("\n" + rest if rest.strip() else "")
    j = h1 + 1
    while j < len(lines) and not lines[j].strip():
        j += 1
    if j < len(lines) and not re.match(r"^ {0,3}#{1,6}(\s|$)", lines[j]):
        while (
            j < len(lines) and lines[j].strip() and not re.match(r"^ {0,3}#{1,6}(\s|$)", lines[j])
        ):
            j += 1
        cut = j
    else:
        cut = h1 + 1
    before = "\n".join(lines[:cut])
    after = "\n".join(lines[cut:])
    if cut >= len(lines):
        # the paragraph or heading runs to the end of the file
        return before.rstrip("\n") + "\n\n" + block + "\n"
    sep_after = "\n" if after.startswith("\n") or after == "" else "\n\n"
    return before + "\n\n" + block + sep_after + after


# ---------------------------------------------------------------------------------------------
# Source and manifest


def default_source() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def load_manifest(source: Path) -> dict:
    path = source / "vended" / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UsageError(f"cannot read {path}: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema") != 1
        or not isinstance(data.get("repos"), list)
    ):
        raise UsageError(f'{path}: expected {{"schema": 1, "repos": [...]}}')
    seen = set()
    for entry in data["repos"]:
        if not isinstance(entry, dict):
            raise UsageError(f"{path}: every repos entry must be an object")
        extra = set(entry) - MANIFEST_KEYS
        if extra:
            raise UsageError(f"{path}: unknown keys {sorted(extra)}")
        repo = entry.get("repo")
        if not isinstance(repo, str) or not REPO_RE.match(repo):
            raise UsageError(f"{path}: bad repo {repo!r}")
        if repo.lower() in seen:
            raise UsageError(f"{path}: {repo} is listed twice")
        seen.add(repo.lower())
        if "skills" in entry and (
            not isinstance(entry["skills"], list)
            or not all(isinstance(s, str) and SKILL_RE.match(s) for s in entry["skills"])
        ):
            raise UsageError(f"{path}: {repo}: skills must be a list of skill names")
        for key in MANIFEST_FLAGS:
            if key in entry and not isinstance(entry[key], bool):
                raise UsageError(f"{path}: {repo}: {key} must be true or false")
    return data


def available_skills(source: Path) -> dict[str, bool]:
    """Map skill name to whether it is opt-in."""
    out: dict[str, bool] = {}
    root = source / "vended" / "skills"
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        skill_md = d / "SKILL.md"
        if d.is_dir() and not d.is_symlink() and SKILL_RE.match(d.name) and skill_md.is_file():
            out[d.name] = is_opt_in(read_frontmatter(skill_md))
    return out


def skill_files(skill_dir: Path) -> list[tuple[str, Path]]:
    """Every regular file under a source skill dir, as (posix relative path, path)."""
    out = []
    for dirpath, dirnames, filenames in os.walk(skill_dir, followlinks=False):
        dp = Path(dirpath)
        for name in dirnames:
            if (dp / name).is_symlink():
                raise UsageError(f"source skill has a symlinked dir: {dp / name}")
        dirnames.sort()
        for name in sorted(filenames):
            p = dp / name
            if p.is_symlink() or not p.is_file():
                raise UsageError(f"source skill has a non-regular file: {p}")
            out.append((p.relative_to(skill_dir).as_posix(), p))
    return out


# ---------------------------------------------------------------------------------------------
# Target safety


def check_rel(rel: str) -> None:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts or "\\" in rel:
        raise UnsafePath(f"{rel}: path escapes the target")


class UnsafePath(Exception):
    pass


def recordable(rel: str) -> bool:
    """True for a path the engine can own, so a record key outside it is never deleted.

    Skill files, the two privacy files, the docs style guide, the telemetry names page, the Grafana
    Dockerfile and prune helpers, the workflow policy engine, the Ruff base, DESIGN.md,
    CONTRIBUTING.md, AGENTS.md and a pull request template. The .claude/skills/ links are found from
    the skill names.
    """
    if rel in (CONTRIBUTING_PATH, AGENTS_PATH) or rel in {
        f"{PRIVACY_DEST}/{n}" for n in PRIVACY_FILES
    }:
        return True
    if rel in (
        RUFF_BASE_DEST,
        DOCS_STYLE_PATH,
        DESIGN_MD_PATH,
        TELEMETRY_NAMES_PATH,
    ) or is_pr_template_path(rel):
        return True
    if rel in GRAFANA_PRUNE_PATHS or rel in {f"{GRAFANA_DEST}/{n}" for n in GRAFANA_FILES}:
        return True
    if rel in {f"{WORKFLOW_POLICY_DEST}/{n}" for n in WORKFLOW_POLICY_FILES}:
        return True
    parts = PurePosixPath(rel).parts
    return (
        len(parts) >= 4
        and "/".join(parts[:2]) == SKILLS_DIR
        and bool(SKILL_RE.match(parts[2]))
        and "\\" not in rel
        and ".." not in parts
    )


def is_pr_template_path(rel: str) -> bool:
    """True for a place GitHub reads a single pull request template from, in any letter case."""
    if "\\" in rel:
        return False
    parts = PurePosixPath(rel).parts
    if not parts or parts[-1].lower() != PR_TEMPLATE_NAME:
        return False
    return len(parts) == 1 or (len(parts) == 2 and parts[0] in (".github", "docs"))


def find_pr_template(target: Path) -> str:
    """The template file already in the repository (.github/, then root, then docs/), else the default path."""
    for d in PR_TEMPLATE_DIRS:
        folder = target / d if d else target
        if not folder.is_dir() or folder.is_symlink():
            continue
        for entry in sorted(os.listdir(folder)):
            if entry.lower() == PR_TEMPLATE_NAME and (folder / entry).is_file():
                return f"{d}/{entry}" if d else entry
    return PR_TEMPLATE_DEFAULT


def safe_target(target: Path, rel: str) -> Path:
    """Return target/rel after refusing escapes and symlinked parents."""
    check_rel(rel)
    parts = PurePosixPath(rel).parts
    cur = target
    for part in parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise UnsafePath(f"{rel}: parent {cur.relative_to(target).as_posix()} is a symlink")
        if cur.exists() and not cur.is_dir():
            raise UnsafePath(
                f"{rel}: parent {cur.relative_to(target).as_posix()} is not a directory"
            )
    return target / rel


def read_target(target: Path, rel: str) -> bytes | None:
    p = safe_target(target, rel)
    if p.is_symlink():
        raise UnsafePath(f"{rel}: is a symlink")
    if not p.exists():
        return None
    if not p.is_file():
        raise UnsafePath(f"{rel}: is not a regular file")
    return p.read_bytes()


# ---------------------------------------------------------------------------------------------
# Planning


@dataclass
class Plan:
    writes: dict[str, tuple[bytes, int | None]] = field(default_factory=dict)  # rel -> (data, mode)
    chmods: dict[str, int] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)  # rel -> link target
    unlinks: list[str] = field(default_factory=list)
    refusals: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    record_files: dict[str, str] = field(default_factory=dict)

    def refuse(self, path: str, reason: str) -> None:
        self.refusals.append({"path": path, "reason": reason})


def load_record(target: Path, force: bool, plan: Plan) -> dict | None:
    raw = read_target(target, RECORD_PATH)
    if raw is None:
        return None
    try:
        rec = json.loads(raw)
        if (
            not isinstance(rec, dict)
            or rec.get("schema") != 1
            or not isinstance(rec.get("files"), dict)
        ):
            raise ValueError("unexpected shape")
        return rec
    except ValueError as exc:
        if force:
            plan.notes.append(f"{RECORD_PATH} unreadable ({exc}); --force treats it as absent")
            return None
        raise UsageError(f"{RECORD_PATH}: cannot parse ({exc}); fix it or pass --force") from exc


def plan_whole_file(
    target: Path, rel: str, data: bytes, mode: int, recorded: dict, force: bool, plan: Plan
) -> None:
    want = sha256(data)
    plan.record_files[rel] = want
    current = read_target(target, rel)
    if current is None:
        plan.writes[rel] = (data, mode)
        return
    have = sha256(current)
    if have != want:
        rec = recorded.get(rel)
        if rec is None and not force:
            # Only the matching opt-in plans these paths. A present record key is never eligible.
            if rel in recorded or have != ADOPTABLE.get(rel):
                plan.refuse(rel, "exists and was not vended; move it aside or pass --force")
                return
            plan.notes.append(f"{rel}: adopting an exact copy of a known original")
        elif rec is not None and have != rec and not force:
            plan.refuse(rel, "edited since the last sync; upstream the fix or pass --force")
            return
        plan.writes[rel] = (data, mode)
        return
    p = target / rel
    if stat.S_IMODE(p.stat().st_mode) != mode:
        plan.chmods[rel] = mode


def plan_contributing(target: Path, template: str, recorded: dict, force: bool, plan: Plan) -> None:
    rel = CONTRIBUTING_PATH
    try:
        tparts = contributing_parts(template)
    except RegionError as exc:
        raise UsageError(f"vended/CONTRIBUTING.md (the template): {exc}") from exc
    if tparts is None:
        raise UsageError("vended/CONTRIBUTING.md has no repo-facts region")
    current = read_target(target, rel)
    if current is None:
        new_lf, crlf = template, False
    else:
        text = current.decode("utf-8")
        crlf = uses_crlf(text)
        lf = to_lf(text)
        try:
            parts = contributing_parts(lf)
        except RegionError as exc:
            plan.refuse(rel, str(exc))
            return
        rec = recorded.get(rel)
        if parts is None:
            if not force:
                why = "lost its repo-facts markers" if rec else "exists and was not vended"
                plan.refuse(
                    rel, f"{why}; move its facts into the repo-facts region or pass --force"
                )
                return
            plan.notes.append(f"{rel}: --force replaced a file without a repo-facts region")
            inner = tparts[1]
        else:
            inner = parts[1]
            have = sha256((parts[0] + parts[2]).encode())
            want_now = sha256((tparts[0] + tparts[2]).encode())
            if rec is not None and have not in (rec, want_now) and not force:
                plan.refuse(
                    rel, "edited outside the repo-facts region since the last sync; pass --force"
                )
                return
            if rec is None and have != want_now:
                # Adoption without a record: only an exact copy of the template outside the
                # region is ours to take over (how a migration pre-seeds the file).
                if not force:
                    plan.refuse(
                        rel,
                        "was not vended and differs from the template outside the repo-facts "
                        "region; make it match or pass --force",
                    )
                    return
                plan.notes.append(
                    f"{rel}: --force replaced unvended text outside the repo-facts region"
                )
        new_lf = tparts[0] + inner + tparts[2]
    plan.record_files[rel] = sha256((tparts[0] + tparts[2]).encode())
    data = from_lf(new_lf, crlf).encode("utf-8")
    if current != data:
        plan.writes[rel] = (data, None)


def plan_agents(
    target: Path, repo: str, body: str, recorded: dict, force: bool, plan: Plan
) -> None:
    rel = AGENTS_PATH
    block = render_agents_block(to_lf(body))
    want_inner = block[len(AGENTS_BEGIN) : -len(AGENTS_END)]
    plan.record_files[rel] = sha256(want_inner.encode())
    current = read_target(target, rel)
    text = current.decode("utf-8") if current is not None else f"# {repo.split('/', 1)[1]}\n"
    crlf = uses_crlf(text)
    lf = to_lf(text)
    try:
        inner = agents_block_inner(lf)
    except RegionError as exc:
        plan.refuse(rel, str(exc))
        return
    if inner is None:
        new_lf = agents_insert(lf, block)
    else:
        rec = recorded.get(rel)
        have = sha256(inner.encode())
        if rec is not None and have not in (rec, plan.record_files[rel]) and not force:
            plan.refuse(rel, "the vended block was edited since the last sync; pass --force")
            return
        b = lf.index(AGENTS_BEGIN)
        e = lf.index(AGENTS_END) + len(AGENTS_END)
        new_lf = lf[:b] + block + lf[e:]
    # Report possible local exceptions against what the contributor will actually read.
    # Never change local text or let an unreadable, unmanaged loop guide stop the sync.
    guides = {rel: new_lf}
    try:
        loop = read_target(target, "LOOP.md")
        if loop is not None:
            guides["LOOP.md"] = loop.decode("utf-8")
    except OSError, UnsafePath, UnicodeDecodeError:
        plan.notes.append("LOOP.md: unable to check local instructions")
    plan.notes.extend(refs.guide_findings(guides))
    data = from_lf(new_lf, crlf).encode("utf-8")
    if data != current:
        plan.writes[rel] = (data, None)


def legacy_tail_start(lf_text: str) -> int | None:
    """Offset of a trailing "## Issue" section followed only by "## Acceptance evidence", or None.

    This is the tail the older templates carry. It is replaced only when nothing in it but comments,
    blank lines and the evidence table would be lost.
    """
    heads: list[tuple[int, str]] = []
    fence = None
    off = 0
    for line in lf_text.splitlines(keepends=True):
        s = line.lstrip()
        fm = re.match(r"^(`{3,}|~{3,})", s)
        if fm:
            mark = fm.group(1)
            if fence is None:
                fence = mark[0] * len(mark)
            elif s.startswith(fence):
                fence = None
        elif fence is None:
            m = re.match(r"^ {0,3}(#{1,2})[ \t]+(.*?)[ \t]*#*[ \t]*$", line.rstrip("\n"))
            if m:
                heads.append((off, m.group(2).strip().lower() if len(m.group(1)) == 2 else "#"))
        off += len(line)
    if len(heads) < 2 or [h[1] for h in heads[-2:]] != ["issue", "acceptance evidence"]:
        return None
    start = heads[-2][0]
    rest = re.sub(r"<!--.*?-->", "", lf_text[start:], flags=re.DOTALL)
    body = [ln for ln in rest.splitlines()[1:] if ln.strip()]
    heading_count = sum(1 for ln in body if re.match(r"^ {0,3}#{1,6}[ \t]+", ln))
    if heading_count != 1 or any(
        not (ln.lstrip().startswith("|") or re.match(r"^ {0,3}#{1,6}[ \t]+", ln)) for ln in body
    ):
        return None
    return start


def plan_pr_template(
    target: Path, body: str, full: str, recorded: dict, force: bool, plan: Plan
) -> None:
    """Manage the block between the vended markers in the repository's pull request template.

    A template without markers gets the block in place of its legacy Issue and Acceptance evidence tail,
    or at the end when it has any other shape; a repository with no template gets the hub's full one.
    """
    rel = find_pr_template(target)
    block = render_agents_block(to_lf(body))
    want_inner = block[len(AGENTS_BEGIN) : -len(AGENTS_END)]
    plan.record_files[rel] = sha256(want_inner.encode())
    current = read_target(target, rel)
    if current is None:
        try:
            span = find_region(to_lf(full), AGENTS_BEGIN, AGENTS_END, PR_TEMPLATE_FULL)
        except RegionError as exc:
            raise UsageError(str(exc)) from exc
        if span is None:
            raise UsageError(f"{PR_TEMPLATE_FULL} has no vended block markers")
        lf_full = to_lf(full)
        plan.writes[rel] = ((lf_full[: span[0]] + block + lf_full[span[1] :]).encode("utf-8"), None)
        return
    text = current.decode("utf-8")
    crlf = uses_crlf(text)
    lf = to_lf(text)
    try:
        span = find_region(lf, AGENTS_BEGIN, AGENTS_END, rel)
    except RegionError as exc:
        plan.refuse(rel, str(exc))
        return
    if span is None:
        tail = legacy_tail_start(lf)
        if tail is not None:
            new_lf = lf[:tail] + block + "\n"
        elif not lf.strip():
            new_lf = block + "\n"
        else:
            new_lf = lf.rstrip("\n") + "\n\n" + block + "\n"
    else:
        rec = recorded.get(rel)
        have = sha256(lf[span[0] + len(AGENTS_BEGIN) : span[1] - len(AGENTS_END)].encode())
        if rec is not None and have not in (rec, plan.record_files[rel]) and not force:
            plan.refuse(rel, "the vended block was edited since the last sync; pass --force")
            return
        new_lf = lf[: span[0]] + block + lf[span[1] :]
    data = from_lf(new_lf, crlf).encode("utf-8")
    if data != current:
        plan.writes[rel] = (data, None)


def plan_link(target: Path, name: str, plan: Plan) -> None:
    rel = f"{CLAUDE_SKILLS_DIR}/{name}"
    want = f"../../{SKILLS_DIR}/{name}"
    try:
        p = safe_target(target, rel)
    except UnsafePath as exc:
        plan.refuse(rel, str(exc))
        return
    if p.is_symlink():
        if os.readlink(p) != want:
            plan.refuse(rel, f"is a symlink to {os.readlink(p)}, not the vended skill")
        return
    if p.exists():
        plan.refuse(rel, "a repo-owned skill of the same name exists; rename one of them")
        return
    plan.links[rel] = want


def plan_unlink(target: Path, name: str, plan: Plan) -> None:
    rel = f"{CLAUDE_SKILLS_DIR}/{name}"
    try:
        p = safe_target(target, rel)
    except UnsafePath:
        return
    if p.is_symlink() and os.readlink(p) == f"../../{SKILLS_DIR}/{name}":
        plan.unlinks.append(rel)


def build_plan(source: Path, target: Path, repo: str, force: bool) -> Plan:
    plan = Plan()
    manifest = load_manifest(source)
    entry = next((e for e in manifest["repos"] if e["repo"].lower() == repo.lower()), None)
    if entry is None:
        raise UsageError(f"{repo} is not enrolled in vended/manifest.json")
    python_standard = entry.get("python_standard", False)
    skills = available_skills(source)
    if "skills" in entry:
        missing = [s for s in entry["skills"] if s not in skills]
        if missing:
            raise UsageError(f"{repo}: unknown skills {missing}")
        chosen = sorted(set(entry["skills"]))
    else:
        chosen = [s for s, opt in skills.items() if not opt]

    record = load_record(target, force, plan)
    recorded: dict[str, str] = dict(record["files"]) if record else {}
    for rel in recorded:
        try:
            check_rel(rel)
        except UnsafePath as exc:
            raise UsageError(f"{RECORD_PATH}: {exc}") from exc
    foreign = sorted(rel for rel in recorded if not recordable(rel))
    if foreign:
        # --force may drop the record, never use it as authority to delete outside the vended set.
        if not force:
            raise UsageError(
                f"{RECORD_PATH}: {', '.join(foreign)}: not a path the engine vends; fix the record or pass --force"
            )
        plan.notes.append(
            f"{RECORD_PATH} names paths the engine does not vend; --force treats it as absent"
        )
        recorded = {}

    def guarded(fn, rel, *args):
        try:
            fn(*args)
        except UnsafePath as exc:
            plan.refuse(rel, str(exc))

    vended_text: dict[
        str, str
    ] = {}  # rel -> text a consumer will read, for the dead-reference check
    for name in chosen:
        for relf, src in skill_files(source / "vended" / "skills" / name):
            rel = f"{SKILLS_DIR}/{name}/{relf}"
            mode = stat.S_IMODE(src.stat().st_mode)
            data = render_skill_file(name, relf, src.read_bytes())
            guarded(plan_whole_file, rel, target, rel, data, mode, recorded, force, plan)
            with contextlib.suppress(UnicodeDecodeError):
                vended_text[rel] = data.decode("utf-8")
        plan_link(target, name, plan)

    if entry.get("contributing", True):
        tmpl = (source / "vended" / "CONTRIBUTING.md").read_text(encoding="utf-8")
        guarded(plan_contributing, CONTRIBUTING_PATH, target, to_lf(tmpl), recorded, force, plan)
        vended_text[CONTRIBUTING_PATH] = outside_region(to_lf(tmpl))
    elif CONTRIBUTING_PATH in recorded:
        plan.notes.append(f"{CONTRIBUTING_PATH}: no longer vended; left in place")

    if entry.get("agents_block", True):
        body = (source / "vended" / "AGENTS-block.md").read_text(encoding="utf-8")
        for flag, fragment_src in (
            ("telemetry_names", TELEMETRY_AGENTS_SRC),
            ("python_standard", PYTHON_AGENTS_SRC),
        ):
            if not entry.get(flag, False):
                continue
            fragment = source / fragment_src
            if not fragment.is_file() or fragment.is_symlink():
                raise UsageError(f"{repo}: {flag} is set but {fragment_src} does not exist")
            body = body.rstrip("\n") + "\n\n" + fragment.read_text(encoding="utf-8")
        guarded(plan_agents, AGENTS_PATH, target, repo, body, recorded, force, plan)
        vended_text[AGENTS_PATH] = to_lf(body)
    elif AGENTS_PATH in recorded:
        plan.notes.append(f"{AGENTS_PATH}: block no longer vended; left in place")

    if entry.get("pr_template", True):
        block_src = source / "vended" / PR_BLOCK_SRC
        full_src = source / PR_TEMPLATE_FULL
        for p in (block_src, full_src):
            if not p.is_file() or p.is_symlink():
                raise UsageError(
                    f"pr_template is on but {p.relative_to(source).as_posix()} does not exist in the source"
                )
        guarded(
            plan_pr_template,
            find_pr_template(target),
            target,
            block_src.read_text(encoding="utf-8"),
            full_src.read_text(encoding="utf-8"),
            recorded,
            force,
            plan,
        )
    elif any(is_pr_template_path(r) for r in recorded):
        plan.notes.append("pull request template: block no longer vended; left in place")

    if entry.get("privacy_sweep", True):
        for name in PRIVACY_FILES:
            src = source / "vended" / "privacy" / name
            rel = f"{PRIVACY_DEST}/{name}"
            if not src.is_file() or src.is_symlink():
                plan.notes.append(
                    f"{rel}: vended/privacy/{name} does not exist in the source yet; skipped"
                )
                if rel in recorded:
                    plan.record_files[rel] = recorded[rel]
                continue
            mode = stat.S_IMODE(src.stat().st_mode)
            guarded(
                plan_whole_file, rel, target, rel, src.read_bytes(), mode, recorded, force, plan
            )

    if entry.get("docs_style", True):
        src = source / "vended" / DOCS_STYLE_SRC
        if not src.is_file() or src.is_symlink():
            raise UsageError(
                f"docs_style is on but vended/{DOCS_STYLE_SRC} does not exist in the source"
            )
        guarded(
            plan_whole_file,
            DOCS_STYLE_PATH,
            target,
            DOCS_STYLE_PATH,
            src.read_bytes(),
            stat.S_IMODE(src.stat().st_mode),
            recorded,
            force,
            plan,
        )
    elif DOCS_STYLE_PATH in recorded:
        plan.notes.append(f"{DOCS_STYLE_PATH}: no longer vended; left in place")

    if entry.get("grafana_sandbox", False):
        for name in GRAFANA_FILES:
            src = source / "vended" / "grafana" / name
            rel = f"{GRAFANA_DEST}/{name}"
            if not src.is_file() or src.is_symlink():
                raise UsageError(
                    f"{repo}: grafana_sandbox is set but vended/grafana/{name} does not exist"
                )
            mode = stat.S_IMODE(src.stat().st_mode)
            guarded(
                plan_whole_file, rel, target, rel, src.read_bytes(), mode, recorded, force, plan
            )

    if entry.get("grafana_prune", False):
        for rel in GRAFANA_PRUNE_PATHS:
            src = source / GRAFANA_PRUNE_SRC / PurePosixPath(rel).name
            if not src.is_file() or src.is_symlink():
                raise UsageError(
                    f"{repo}: grafana_prune is set but {src.relative_to(source)} does not exist"
                )
            mode = stat.S_IMODE(src.stat().st_mode)
            guarded(
                plan_whole_file, rel, target, rel, src.read_bytes(), mode, recorded, force, plan
            )

    if entry.get("workflow_policy", False):
        for name in WORKFLOW_POLICY_FILES:
            src = source / "vended" / "workflow-policy" / name
            rel = f"{WORKFLOW_POLICY_DEST}/{name}"
            if not src.is_file() or src.is_symlink():
                raise UsageError(
                    f"{repo}: workflow_policy is set but vended/workflow-policy/{name} does not exist"
                )
            mode = stat.S_IMODE(src.stat().st_mode)
            guarded(
                plan_whole_file, rel, target, rel, src.read_bytes(), mode, recorded, force, plan
            )

    if python_standard:
        src = source / RUFF_BASE_SRC
        if not src.is_file() or src.is_symlink():
            raise UsageError(f"{repo}: python_standard is set but {RUFF_BASE_SRC} does not exist")
        guarded(
            plan_whole_file,
            RUFF_BASE_DEST,
            target,
            RUFF_BASE_DEST,
            src.read_bytes(),
            stat.S_IMODE(src.stat().st_mode),
            recorded,
            force,
            plan,
        )

    if entry.get("design_md", False):
        src = source / DESIGN_MD_SRC
        if not src.is_file() or src.is_symlink():
            raise UsageError(f"{repo}: design_md is set but {DESIGN_MD_SRC} does not exist")
        guarded(
            plan_whole_file,
            DESIGN_MD_PATH,
            target,
            DESIGN_MD_PATH,
            src.read_bytes(),
            stat.S_IMODE(src.stat().st_mode),
            recorded,
            force,
            plan,
        )

    if entry.get("telemetry_names", False):
        src = source / TELEMETRY_NAMES_SRC
        if not src.is_file() or src.is_symlink():
            raise UsageError(
                f"{repo}: telemetry_names is set but {TELEMETRY_NAMES_SRC} does not exist"
            )
        data = src.read_bytes()
        guarded(
            plan_whole_file,
            TELEMETRY_NAMES_PATH,
            target,
            TELEMETRY_NAMES_PATH,
            data,
            stat.S_IMODE(src.stat().st_mode),
            recorded,
            force,
            plan,
        )
        vended_text[TELEMETRY_NAMES_PATH] = data.decode("utf-8")

    # Files vended before and not any more: remove them only when untouched.
    keep_as_is = {CONTRIBUTING_PATH, AGENTS_PATH, DOCS_STYLE_PATH}
    dropped_skills = set()
    for rel, rec_hash in sorted(recorded.items()):
        if rel in plan.record_files or rel in keep_as_is or is_pr_template_path(rel):
            continue
        try:
            current = read_target(target, rel)
        except UnsafePath as exc:
            plan.refuse(rel, str(exc))
            continue
        if rel.startswith(SKILLS_DIR + "/"):
            dropped = rel.split("/")[2]
            if dropped not in chosen:
                dropped_skills.add(dropped)
        if current is None:
            continue
        if sha256(current) != rec_hash and not force:
            plan.refuse(
                rel,
                "no longer vended but edited since the last sync; remove it by hand or pass --force",
            )
            continue
        plan.deletes.append(rel)
    for name in sorted(dropped_skills):
        plan_unlink(target, name, plan)
    check_references(target, vended_text, plan)
    return plan


def check_references(target: Path, vended_text: dict[str, str], plan: Plan) -> None:
    """Refuse when vended text links a path, or names a conditional file, the repository will not have."""
    future = set(plan.record_files) | set(plan.writes) | set(plan.links)
    gone = set(plan.deletes) | set(plan.unlinks)
    planned = refs.path_set(future)

    def going(rel: str) -> bool:
        """True when the path, a parent of it, or every file under it is being removed."""
        parts = PurePosixPath(rel).parts
        if any("/".join(parts[:i]) in gone for i in range(1, len(parts) + 1)):
            return True
        p = target / rel
        if p.is_dir() and not p.is_symlink():
            files = [
                f.relative_to(target).as_posix()
                for f in p.rglob("*")
                if f.is_file() or f.is_symlink()
            ]
            return bool(files) and all(f in gone for f in files)
        return False

    def exists(rel: str) -> bool:
        if planned(rel):
            return True
        if going(rel):
            return False
        p = target / rel
        return p.exists() or p.is_symlink()

    for rel, text in sorted(vended_text.items()):
        contributor = rel in (CONTRIBUTING_PATH, AGENTS_PATH)
        for no, message in refs.dead_references(rel, text, exists, conditional=contributor):
            # A contributor file's line counts in the vended text, not in the consumer's file, which
            # has its own text around the managed part.
            where = {
                CONTRIBUTING_PATH: "of the vended template",
                AGENTS_PATH: "of the vended block",
            }.get(rel)
            place = f"line {no} {where}" if where else f"line {no}"
            plan.refuse(rel, f"{place}: {message.replace('a consumer', 'this repository')}")


# ---------------------------------------------------------------------------------------------
# Applying


def atomic_write(path: Path, data: bytes, mode: int | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".vend-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def prune_empty(target: Path, rel: str) -> None:
    parent = (target / rel).parent
    stop = {target / SKILLS_DIR, target / CLAUDE_SKILLS_DIR, target / PRIVACY_DEST}
    while parent != target and parent not in stop:
        try:
            parent.rmdir()
        except OSError:
            return
        parent = parent.parent


def record_bytes(repo_ref: str, sha: str, files: dict[str, str]) -> bytes:
    rec = {"schema": 1, "source": SOURCE_NAME, "ref": repo_ref, "sha": sha, "files": files}
    return (json.dumps(rec, indent=2, sort_keys=True) + "\n").encode()


def source_sha(source: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout.strip()
    except OSError, subprocess.SubprocessError:
        return None
    return out if SHA_RE.match(out) else None


def cmd_apply(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve() if args.source else default_source()
    target = Path(args.target)
    if not REPO_RE.match(args.repo):
        raise UsageError(f"--repo {args.repo!r} is not owner/name")
    if not target.is_dir():
        raise UsageError(f"--target {target} is not a directory")
    target = target.resolve()
    sha = args.sha or source_sha(source)
    if not sha or not SHA_RE.match(sha):
        raise UsageError("--sha must be a 40-hex commit (or run from a git checkout of the source)")
    ref = args.ref or "unreleased"
    if not REF_RE.match(ref):
        raise UsageError(f"--ref {ref!r} has characters a ref cannot carry")

    plan = build_plan(source, target, args.repo, args.force)
    for note in plan.notes:
        print(f"note: {note}", file=sys.stderr)
    if plan.refusals:
        for r in plan.refusals:
            print(f"refused: {r['path']}: {r['reason']}", file=sys.stderr)
        print(
            json.dumps(
                {"repo": args.repo, "refused": plan.refusals, "changed": []},
                indent=2,
                sort_keys=True,
            )
        )
        return 1

    files = dict(sorted(plan.record_files.items()))
    old_raw = read_target(target, RECORD_PATH)
    old = None
    if old_raw is not None:
        try:
            old = json.loads(old_raw)
        except ValueError:
            old = None
        if not isinstance(old, dict):
            # --force got past an unreadable record in load_record: rewrite it from scratch.
            old = None
    content_changes = bool(plan.writes or plan.chmods or plan.deletes or plan.links or plan.unlinks)
    write_record = (
        content_changes
        or old is None
        or old.get("files") != files
        or old.get("source") != SOURCE_NAME
    )
    new_record = record_bytes(ref, sha, files) if write_record else None
    if new_record is not None and new_record == old_raw:
        new_record = None

    changed = sorted(set(plan.writes) | set(plan.chmods) | set(plan.links))
    removed = sorted(set(plan.deletes) | set(plan.unlinks))
    if new_record is not None:
        changed.append(RECORD_PATH)
    summary = {
        "repo": args.repo,
        "changed": changed,
        "removed": removed,
        "notes": plan.notes,
        "dry_run": bool(args.dry_run),
    }
    if args.dry_run:
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    for rel, (data, mode) in sorted(plan.writes.items()):
        atomic_write(safe_target(target, rel), data, mode)
    for rel, mode in sorted(plan.chmods.items()):
        os.chmod(safe_target(target, rel), mode)
    for rel in plan.deletes:
        safe_target(target, rel).unlink()
        prune_empty(target, rel)
    for rel in plan.unlinks:
        safe_target(target, rel).unlink()
    for rel, link in sorted(plan.links.items()):
        p = safe_target(target, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(link, p)
    if new_record is not None:
        atomic_write(safe_target(target, RECORD_PATH), new_record, 0o644)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve() if args.source else default_source()
    for entry in load_manifest(source)["repos"]:
        print(entry["repo"])
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", help="source checkout (default: the repo holding this script)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ap = sub.add_parser("apply", help="sync the kit into a checkout")
    ap.add_argument("--target", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--ref")
    ap.add_argument("--sha")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--source", dest="source_sub", help=argparse.SUPPRESS)
    lp = sub.add_parser("list", help="print enrolled repos")
    lp.add_argument("--source", dest="source_sub", help=argparse.SUPPRESS)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if getattr(args, "source_sub", None):
        args.source = args.source_sub
    try:
        return cmd_apply(args) if args.cmd == "apply" else cmd_list(args)
    except (UsageError, UnsafePath, UnicodeDecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
