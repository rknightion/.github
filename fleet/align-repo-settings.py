"""Align every owned repo's GitHub settings to fleet/repo-settings-standard.json.

One code path for both uses: a human runs it in waves (--dry-run first), and
the scheduled job runs the same script. It prints one JSON report on stdout and exits:
  0  run completed (changes may or may not have been made; read the report)
  2  one or more API errors; the report lists them

Safety rules, each one a way this could otherwise break the fleet:
- A gated `main` ruleset (PR + required `ci-success`) is only applied when
  `ci-success` has actually reported on the default branch. Gating on a check
  that never reports blocks every merge permanently.
- allow_auto_merge is only on where that gate exists, so a Renovate PR can
  never auto-merge without CI.
- Rulesets are reconciled as a floor: required rules, checks and bypass actors
  are added, never removed. Per-repo extras (a second required check, an
  Integration bypass, linear history) survive.
- The one exception: a repo with a LOOP.md whose `tracker:` key is `github`
  (or absent, which means github) lands people's and agents' changes by pull
  request. There the standard's own bypass actors are removed from every
  default-branch ruleset, and any other bypass actor is reported, not removed.
  `pull_request_repos` names repositories treated the same way without a LOOP.md.
- `tracker_bypass_actors` (the admin role, bypass_mode pull_request only) goes
  back on every tracker ruleset a merge can hit, so an admin can still merge
  a pull request past a failing or stuck check but can never push to main.
- `tracker_bypass_allow` names, per tracker repo, writers that keep pushing
  straight to main after cutover (validated before anything runs; the admin
  role only for a repo in `tracker_bypass_allow_admin`). A bypass covers a
  whole ruleset, so deletion and non_fast_forward never sit on a ruleset the
  writers bypass: a history-only ruleset needs no bypass and loses any allowed
  writer; one that can also block a push has them moved to a no-bypass
  companion (`history_name`, or an existing history-only ruleset adopted
  rather than duplicated), written first and only when needed, and only if
  the companion covers all its refs; otherwise it is reported, never
  bypassed. No other repo is affected; unlisted bypass actors stay in place
  and are reported.
- Every active default-branch ruleset counts when deciding whether the branch
  is gated, so a second, hand-made gate ruleset is not mistaken for no gate.
  The standard's bypass is only ever added to the aligner's own ruleset (or a
  repo's only one), never to a second ruleset someone made without it.
- The Actions allowlist is only applied to a repo whose workflows are fully
  covered by it; otherwise the repo is reported, not changed.
- Content is never hidden: a wiki with pages, discussions with threads, or
  private issues with open human-authored issues keep their feature on.

- Ordinary passes prune unused labels outside the managed set, keep list and
  repo-local exceptions. An assignment to any open or closed issue or pull
  request holds the label. Archived managed labels are reported, not unarchived.
- Renames and merges require --migrate-labels with one --repo and an explicit
  --standard containing only aliases reviewed for that repository. Migrations
  involving archived labels are held. Where possible a rename preserves the
  label ID. In a merge the target must be confirmed before the source is deleted.

Token: GITHUB_TOKEN, else `gh auth token`. Needs repo administration and
Actions and Issues write on every repo, plus org administration for the org-level pass.
Label definitions and references are re-read before destructive writes, but
GitHub does not make the final reads and write atomic. For a migration, review
all changes and findings in a dry run. If you cannot pause other label writers,
including automation, do not opt in.

  fleet/align-repo-settings.py --dry-run
  fleet/align-repo-settings.py --owner rknightion --dry-run
  fleet/align-repo-settings.py --repo rknightion/cf2otel
  fleet/align-repo-settings.py --repo example/widget --standard reviewed.json --migrate-labels --dry-run
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeGuard, cast

API = "https://api.github.com"
HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- transport


class ApiError(Exception):
    def __init__(self, method: str, path: str, status: int, body):
        self.method, self.path, self.status, self.body = method, path, status, body
        msg = body.get("message") if isinstance(body, dict) else str(body)[:200]
        if not msg and isinstance(body, dict) and body.get("errors"):
            msg = "; ".join(sorted({e.get("message", "") for e in body["errors"]}))
        super().__init__(f"{method} {path} -> {status}: {msg}")


class GitHub:
    def __init__(self, token: str, dry_run: bool):
        self.token, self.dry_run = token, dry_run
        self.calls = 0

    def call(
        self, method: str, path: str, body=None, raw_url: str | None = None, *, retry: bool = True
    ) -> tuple[int, Any, Any]:
        url = raw_url or (path if path.startswith("http") else API + path)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        attempts = 5 if retry else 1
        for attempt in range(attempts):
            self.calls += 1
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    txt = r.read().decode()
                    return r.status, (json.loads(txt) if txt.strip() else None), r.headers
            except urllib.error.HTTPError as e:
                txt = e.read().decode(errors="replace")
                try:
                    parsed = json.loads(txt)
                except json.JSONDecodeError:
                    parsed = txt
                limited = e.code == 429 or (e.code == 403 and "rate limit" in txt.lower())
                # GitHub answers a passing fault with 500 as well as 502-504; a destructive write
                # opts out of every retry with retry=False.
                if (limited or e.code in (500, 502, 503, 504)) and attempt + 1 < attempts:
                    time.sleep(int(e.headers.get("Retry-After") or 0) or 2 ** (attempt + 2))
                    continue
                return e.code, parsed, e.headers
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt + 1 < attempts:
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise ApiError(method, url, 0, {"message": f"network: {e}"}) from e
        raise AssertionError("unreachable")

    def get(self, path: str, ok=(200,)) -> tuple[int, Any]:
        status, body, _ = self.call("GET", path)
        if status not in ok:
            raise ApiError("GET", path, status, body)
        return status, body

    def paginate(self, path: str, key: str | None = None, *, require_list: bool = False):
        url, out = API + path, []
        visited = set()
        while url:
            try:
                status, body, headers = self.call("GET", url)
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise ApiError("GET", url, 200, {"message": "unreadable response"}) from e
            if status != 200:
                raise ApiError("GET", url, status, body)
            rows = body[key] if key else body
            links = headers.get("Link", "") or ""
            m = re.search(r'<([^>]+)>;\s*rel="next"', links)
            next_url = m.group(1) if m else None
            if require_list:
                visited.add(url)
                # A false empty inventory could authorise a deletion. Refuse malformed pages or links.
                if not isinstance(rows, list) or (next_url and not rows):
                    raise ApiError("GET", url, 200, {"message": "invalid inventory page"})
                if links and not re.fullmatch(
                    r'<[^>]+>;\s*rel="[a-z]+"(?:,\s*<[^>]+>;\s*rel="[a-z]+")*', links
                ):
                    raise ApiError("GET", url, 200, {"message": "invalid inventory pagination"})
                if next_url and (not next_url.startswith(API + "/") or next_url in visited):
                    raise ApiError("GET", url, 200, {"message": "invalid inventory next page"})
            out.extend(rows)
            url = next_url
        return out

    def write(self, method: str, path: str, body=None, ok=(200, 201, 204), *, retry: bool = True):
        if self.dry_run:
            return
        status, resp, _ = self.call(method, path, body, retry=retry)
        if status not in ok:
            raise ApiError(method, path, status, resp)
        return resp

    def graphql(self, query: str, variables: dict, write: bool = False) -> Any:
        if write and self.dry_run:
            return None
        status, body, _ = self.call("POST", "/graphql", {"query": query, "variables": variables})
        if status != 200 or body.get("errors"):
            kind = (
                {e.get("type") for e in body.get("errors") or []}
                if isinstance(body, dict)
                else set()
            )
            raise ApiError(
                "POST",
                "/graphql" + ("#limits" if "RESOURCE_LIMITS_EXCEEDED" in kind else ""),
                status,
                body,
            )
        return body["data"]


# ---------------------------------------------------------------- pure logic


def classify(repo: dict, std: dict, owner_plans: dict) -> str | None:
    """Return the profile name for a repo, or None to skip it."""
    full = repo["full_name"]
    if repo.get("fork") and std["skip"]["forks"]:
        return None
    if repo.get("archived") and std["skip"]["archived"]:
        return None
    if full in std["skip"]["repos"]:
        return None
    if full in std["scratch_repos"]:
        return "scratch"
    if repo["visibility"] == "public":
        return "oss"
    owner = repo["owner"]["login"]
    if std["owners"][owner]["kind"] == "user" or owner_plans.get(owner) == "free":
        return "personal-private"
    return "private"


GITHUB_OWNED = ("actions/", "github/")


def repository_allowlist(standard: dict, full: str) -> dict:
    """Add reviewed action commits to a single repository without changing the shared list."""
    shared = standard["actions_allowlist"]
    pins = standard.get("repository_action_pins", {}).get(full, [])
    if not pins:
        return shared
    if not isinstance(pins, list) or not all(
        isinstance(pin, str) and re.fullmatch(r"[\w.-]+/[\w.-]+@[a-f0-9]{40}", pin) for pin in pins
    ):
        raise ValueError(f"repository_action_pins requires explicit action commits for {full}")
    return dict(shared, patterns_allowed=shared["patterns_allowed"] + pins)


def action_allowed(uses: str, allow: dict) -> bool:
    """Would `uses:` run under the selected-actions policy?"""
    if uses.startswith(("./", "$/")):  # the caller's own checkout or own repository
        return True
    if allow["github_owned_allowed"] and uses.startswith(GITHUB_OWNED):
        return True
    name, _, ref = uses.partition("@")
    for pat in allow["patterns_allowed"]:
        if pat.startswith("!"):
            continue
        pname, _, pref = pat.partition("@")
        if pref:
            if fnmatch.fnmatchcase(name, pname) and fnmatch.fnmatchcase(ref, pref):
                return True
        elif fnmatch.fnmatchcase(uses, pat) or fnmatch.fnmatchcase(name, pat):
            return True
    return False


USES_RE = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^\s'\"#]+)", re.MULTILINE)


FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def unpinned(uses: set[str]) -> list[str]:
    """Action refs the SHA-pinning policy would reject. Local actions and reusable workflows are exempt."""
    out = []
    for u in uses:
        if u.startswith(("./", "$/")) or "/.github/workflows/" in u:
            continue
        if u.startswith("docker://"):
            if "@sha256:" not in u:
                out.append(u)
            continue
        if not FULL_SHA.match(u.partition("@")[2]):
            out.append(u)
    return sorted(out)


def uses_in(text: str) -> set[str]:
    return {
        u
        for u in USES_RE.findall(text)
        if not u.startswith("${{") and (u.startswith(("./", "$/", "docker://")) or "/" in u)
    }


def remote_target(uses: str) -> tuple[str, str, list[str]] | None:
    """(owner/repo, ref, candidate file paths) for a remote action or reusable workflow."""
    if uses.startswith(("./", "$/", "docker://")) or "@" not in uses:
        return None
    name, _, ref = uses.partition("@")
    parts = name.split("/")
    if len(parts) < 2:
        return None
    path = "/".join(parts[2:])
    if "/.github/workflows/" in f"/{path}":
        return "/".join(parts[:2]), ref, [path]
    return (
        "/".join(parts[:2]),
        ref,
        [f"{path}/{f}" if path else f for f in ("action.yml", "action.yaml")],
    )


def expand_nested(uses: set[str], nested_of) -> tuple[set[str], set[str]]:
    """(every action reached through a composite action or reusable workflow, the ones unreadable).

    `uses` itself is excluded. nested_of(u) returns the `uses:` inside u, or None when it cannot be
    read; an unreadable target cannot be proven covered."""
    seen: set[str] = set()
    unreadable: set[str] = set()
    queue = [u for u in uses if remote_target(u)]
    while queue:
        u = queue.pop()
        found = nested_of(u)
        if found is None:
            unreadable.add(u)
            continue
        target = remote_target(u)
        assert target is not None  # only remote targets are queued
        repo, ref, paths = target
        for n in found:
            if n.startswith("$/"):  # self-repository syntax: the repo holding this file, same ref
                n = f"{repo}/{n[2:]}@{ref}"
            elif n.startswith("./"):
                # Only a reusable-workflow call resolves in the calling workflow's repo; a `./` action
                # resolves in the caller's checkout, which the caller's own scan already covers.
                if not (
                    paths[0].startswith(".github/workflows/")
                    and n.startswith("./.github/workflows/")
                ):
                    continue
                n = f"{repo}/{n[2:]}@{ref}"
            if n in seen or n in uses:
                continue
            seen.add(n)
            if remote_target(n):
                queue.append(n)
    return seen, unreadable


def is_default_branch_ruleset(rs: dict, default_branch: str | None) -> bool:
    """Only manage rulesets that explicitly include the default branch and do not exclude it."""
    inc = ((rs.get("conditions") or {}).get("ref_name") or {}).get("include") or []
    return (
        "~DEFAULT_BRANCH" in inc or f"refs/heads/{default_branch}" in inc
    ) and applies_to_default_branch(rs, default_branch)


def _fnm_bracket(p: str, i: int, c: str) -> int | None:
    """Ruby dir.c bracket(): the index after the class if `c` matches it, else None. A malformed
    class (empty, reversed range, unterminated) simply does not match."""
    n = len(p)
    if i >= n:
        return None
    neg = p[i] in "!^"
    if neg:
        i += 1
    ok = False
    while True:
        if i >= n:
            return None
        if p[i] == "]":
            break
        t1 = i + 1 if p[i] == "\\" else i
        if t1 >= n:
            return None
        i = t1 + 1
        if i >= n:
            return None
        if p[i] == "-" and not (i + 1 < n and p[i + 1] == "]"):
            t2 = i + 1
            if t2 < n and p[t2] == "\\":
                t2 += 1
            if t2 >= n:
                return None
            i = t2 + 1
            if ok:
                continue
            if c in (p[t1], p[t2]) or ord(p[t1]) <= ord(c) <= ord(p[t2]):
                ok = True
            continue
        if not ok and p[t1] == c:
            ok = True
    return None if ok == neg else i + 1


def _fnm_segment(p: str, pi: int, s: str, si: int) -> tuple[bool, int, int]:
    """Ruby dir.c fnmatch_helper() with FNM_PATHNAME: match one path segment."""

    def pend(i):
        return i >= len(p) or p[i] == "/"

    def send(i):
        return i >= len(s) or s[i] == "/"

    def unesc(i):
        return i + 1 if i < len(p) and p[i] == "\\" else i

    def at(i):
        return p[i] if i < len(p) else ""

    if si < len(s) and s[si] == "." and at(unesc(pi)) != ".":  # leading period
        return False, pi, si
    ptmp: int | None = None
    stmp = 0
    while True:
        ch = at(pi)
        matched = False
        if ch == "*":
            while at(pi) == "*":
                pi += 1
            if pend(unesc(pi)):
                return True, unesc(pi), si
            if send(si):
                return False, pi, si
            ptmp, stmp = pi, si
            continue
        if ch == "?":
            if send(si):
                return False, pi, si
            pi, si = pi + 1, si + 1
            continue
        if ch == "[":
            if send(si):
                return False, pi, si
            t = _fnm_bracket(p, pi + 1, s[si])
            if t is not None:
                pi, si = t, si + 1
                continue
        else:
            pi = unesc(pi)
            if send(si):
                return pend(pi), pi, si
            if not pend(pi) and p[pi] == s[si]:
                pi, si = pi + 1, si + 1
                matched = True
        if matched:
            continue
        if ptmp is None:  # failed: try the next position for the last '*'
            return False, pi, si
        stmp += 1
        pi, si = ptmp, stmp


def ref_pattern_match(ref: str, pattern) -> bool:
    """Ruby File.fnmatch(pattern, ref, File::FNM_PATHNAME), which GitHub uses for ruleset ref
    patterns: `*`, `?` and classes never cross `/`; `**/` matches zero or more whole segments, and
    `**` anywhere else is a plain `*`; a leading `.` needs an explicit `.`. A malformed pattern
    matches nothing and never raises, so live ruleset data cannot abort a run."""
    if not isinstance(pattern, str) or not isinstance(ref, str):
        return False
    try:
        p, s = pattern, ref
        pi = si = 0
        ptmp: int | None = None
        stmp = 0
        while True:
            if p.startswith("**/", pi):
                while p.startswith("**/", pi):  # Ruby 3.3 does not skip a further "/" here
                    pi += 3
                ptmp, stmp = pi, si
            ok, npi, nsi = _fnm_segment(p, pi, s, si)
            if ok:
                pi, si = npi, nsi
                while si < len(s) and s[si] != "/":
                    si += 1
                if pi < len(p) and si < len(s):
                    pi, si = pi + 1, si + 1
                    continue
                if pi >= len(p) and si >= len(s):
                    return True
            if ptmp is not None and not (stmp < len(s) and s[stmp] == "."):
                while stmp < len(s) and s[stmp] != "/":
                    stmp += 1
                if stmp < len(s):
                    stmp += 1
                    pi, si = ptmp, stmp
                    continue
            return False
    except Exception:  # noqa: BLE001 - An unforeseen pattern is a non-match, never a crash.
        return False


def applies_to_default_branch(rs: dict, default_branch: str | None) -> bool:
    """A branch ruleset whose patterns reach the default branch (~ALL, ~DEFAULT_BRANCH or a
    matching glob), whether or not is_default_branch_ruleset recognises it."""
    if rs.get("target") != "branch" or not default_branch:
        return False
    ref = (rs.get("conditions") or {}).get("ref_name") or {}
    me = f"refs/heads/{default_branch}"

    def hit(pats):
        return any(p in ("~ALL", "~DEFAULT_BRANCH") or ref_pattern_match(me, p) for p in pats or [])

    return hit(ref.get("include")) and not hit(ref.get("exclude"))


def loopmd_keys(text: str | None) -> dict[str, str]:
    """The opening `key: value` lines of a LOOP.md. Same rule as agent-docs loop-lint
    (parse_loopmd_keys and numbered): lines before the first `## ` heading, a fence closes only on
    the marker that opened it, fenced lines skipped, the first occurrence of a key wins."""
    keys: dict[str, str] = {}
    fence = None
    for line in (text or "").splitlines():
        stripped = line.lstrip()
        marker = stripped[:3] if stripped[:3] in ("```", "~~~") else None
        if fence is None and marker:
            fence = marker
            continue
        if fence is not None:
            if marker == fence:
                fence = None
            continue
        if line.startswith("## "):
            break
        m = re.match(r"^([a-z][a-z0-9-]*):\s*(.*?)\s*$", line)
        if m and m.group(1) not in keys:
            keys[m.group(1)] = m.group(2)
    return keys


def loopmd_tracker(text: str | None) -> str:
    """The `tracker:` key of a LOOP.md, `github` when absent."""
    return loopmd_keys(text).get("tracker", "github")


def is_standard_bypass(actor: dict, std: dict) -> bool:
    return any(
        actor.get("actor_type") == s["actor_type"] and actor.get("actor_id") == s["actor_id"]
        for s in std["rulesets"]["bypass_actors"]
    )


HISTORY_RULES = ("deletion", "non_fast_forward")
ALLOW_ACTOR_TYPES = ("Integration", "RepositoryRole", "Team")
ALLOW_BYPASS_MODES = ("always", "pull_request")


RELEASE_PLEASE_CONFIGS = ("release-please-config.json", ".release-please-config.json")
LABEL_STATUSES = {
    "needs-triage",
    "ready",
    "queued",
    "in-progress",
    "blocked",
    "blocked-upstream",
    "needs-owner",
}
LABEL_PRIORITIES = {"p1", "p2", "p3"}


def label_name_ok(name: object) -> TypeGuard[str]:
    # Dot segments must not become a DELETE on a parent URL. Names may otherwise contain / or spaces.
    return (
        isinstance(name, str)
        and bool(name)
        and name == name.strip()
        and name not in (".", "..")
        and not any(ord(c) < 32 or ord(c) == 127 for c in name)
    )


def validate_label_standard(cfg, owners: dict) -> None:
    if not isinstance(cfg, dict) or set(cfg) != {"managed", "renames", "keep", "repo_local"}:
        raise ValueError("labels needs exactly managed, renames, keep and repo_local")
    managed = cfg["managed"]
    if not isinstance(managed, list) or not managed:
        raise ValueError("labels.managed must be a non-empty list")
    names: dict[str, str] = {}
    for label in managed:
        if (
            not isinstance(label, dict)
            or set(label) != {"name", "color", "description"}
            or not label_name_ok(label["name"])
            or not isinstance(label["color"], str)
            or not re.fullmatch(r"[0-9a-fA-F]{6}", label["color"])
            or not isinstance(label["description"], str)
            or len(label["description"]) > 100
        ):
            raise ValueError(
                "labels.managed entries need a name, a six-digit hex color and a short description"
            )
        name = label["name"]
        if name.casefold() in names:
            raise ValueError(f"labels.managed repeats {name!r} (case-insensitive)")
        names[name.casefold()] = name
    renames = cfg["renames"]
    if not isinstance(renames, dict) or any(
        not label_name_ok(source)
        or not label_name_ok(target)
        or names.get(target.casefold()) != target
        or names.get(source.casefold(), target) != target
        or source == target
        for source, target in renames.items()
    ):
        raise ValueError(
            "labels.renames must map legacy names to managed names without moving managed labels"
        )
    keep = cfg["keep"]
    if not isinstance(keep, list) or not all(label_name_ok(p) for p in keep):
        raise ValueError("labels.keep must be a list of label names or globs")
    if any(fnmatch.fnmatchcase(name, p.casefold()) for name in names for p in keep):
        raise ValueError("labels.keep must not match managed labels")
    repo_local = cfg["repo_local"]
    if not isinstance(repo_local, dict):
        raise ValueError("labels.repo_local must be an object of owner/repo -> label list")  # noqa: TRY004 - The CLI reports invalid configuration via ValueError.
    owners_folded = {o.casefold() for o in owners}
    repos_seen = set()
    for full, local in repo_local.items():
        if (
            not isinstance(full, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full)
            or full.split("/")[0].casefold() not in owners_folded
            or full.casefold() in repos_seen
        ):
            raise ValueError(
                "labels.repo_local keys must be unique owner/repo names under configured owners"
            )
        if not isinstance(local, list) or not all(
            label_name_ok(n) and n.casefold() not in names for n in local
        ):
            raise ValueError(
                f"labels.repo_local[{full!r}] must list only names outside the managed set"
            )
        repos_seen.add(full.casefold())


def validate_standard(std: dict) -> None:
    """Reject malformed per-repository settings before reading or writing any repository."""
    if "labels" in std:  # Older custom standards opt out by omitting the entire block.
        validate_label_standard(std["labels"], std["owners"])
    required = std.get("required_check") or {}
    if "expansion" in required:
        raise ValueError("required_check.expansion was replaced by required_check.metadata")
    if "metadata" in required:
        if required.get("integration_id") != 15368:
            raise ValueError("required_check.metadata requires the GitHub Actions integration")
        meta = required["metadata"]
        if not isinstance(meta, dict) or set(meta) != {"context"}:
            raise ValueError("required_check.metadata needs exactly a context")
        check = meta["context"]
        if (
            not isinstance(check, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", check)
            or check == required.get("context")
        ):
            raise ValueError("required_check.metadata.context must be a distinct, simple job name")
    rcfg = std.get("rulesets") or {}
    allow = rcfg.get("tracker_bypass_allow")
    allow = {} if allow is None else allow
    if not isinstance(allow, dict):
        raise ValueError(  # noqa: TRY004 - The CLI reports invalid configuration via ValueError.
            "rulesets.tracker_bypass_allow must be an object of owner/repo -> actor list"
        )
    name = rcfg.get("history_name")
    if not isinstance(name, str) or not name or name == rcfg.get("main_name"):
        raise ValueError("rulesets.history_name must be a non-empty name distinct from main_name")
    admin_ok = rcfg.get("tracker_bypass_allow_admin")
    admin_ok = [] if admin_ok is None else admin_ok
    if not isinstance(admin_ok, list) or not all(isinstance(r, str) for r in admin_ok):
        raise ValueError("rulesets.tracker_bypass_allow_admin must be a list of owner/repo")
    for full, actors in allow.items():
        where = f"rulesets.tracker_bypass_allow[{full!r}]"
        if not isinstance(full, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full):
            raise ValueError(f"{where}: key must be owner/repo")
        if not isinstance(actors, list):
            raise ValueError(f"{where}: must be a list of actors")  # noqa: TRY004 - The CLI reports invalid configuration via ValueError.
        for a in actors:
            if not isinstance(a, dict) or set(a) != {"actor_type", "actor_id", "bypass_mode"}:
                raise ValueError(
                    f"{where}: each actor needs exactly actor_type, actor_id and bypass_mode: {a!r}"
                )
            if a["actor_type"] not in ALLOW_ACTOR_TYPES:
                raise ValueError(f"{where}: actor_type must be one of {ALLOW_ACTOR_TYPES}: {a!r}")
            if type(a["actor_id"]) is not int:
                raise ValueError(f"{where}: actor_id must be an integer: {a!r}")
            if a["bypass_mode"] not in ALLOW_BYPASS_MODES:
                raise ValueError(f"{where}: bypass_mode must be one of {ALLOW_BYPASS_MODES}: {a!r}")
            if is_standard_bypass(a, std) and full not in admin_ok:
                raise ValueError(
                    f"{where}: the standard admin bypass is allowed only for a repo named in "
                    f"rulesets.tracker_bypass_allow_admin: {a!r}"
                )
    tag_repos = (rcfg.get("release_tags") or {}).get("repos")
    tag_repos = [] if tag_repos is None else tag_repos
    if (
        not isinstance(tag_repos, list)
        or not all(
            isinstance(r, str)
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r)
            and r.split("/")[0] in std["owners"]
            for r in tag_repos
        )
        or len(set(tag_repos)) != len(tag_repos)
    ):
        raise ValueError(
            "rulesets.release_tags.repos must be a unique list of owner/repo under configured owners"
        )
    pr_repos = rcfg.get("pull_request_repos")
    pr_repos = [] if pr_repos is None else pr_repos
    if (
        not isinstance(pr_repos, list)
        or not all(
            isinstance(r, str)
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r)
            and r.split("/")[0] in std["owners"]
            for r in pr_repos
        )
        or len(set(pr_repos)) != len(pr_repos)
    ):
        raise ValueError(
            "rulesets.pull_request_repos must be a unique list of owner/repo under configured owners"
        )
    pr = rcfg.get("tracker_bypass_actors")
    pr = [] if pr is None else pr
    if not isinstance(pr, list):
        raise ValueError("rulesets.tracker_bypass_actors must be a list of actors")  # noqa: TRY004 - The CLI reports invalid configuration via ValueError.
    for a in pr:
        if (
            not isinstance(a, dict)
            or set(a) != {"actor_type", "actor_id", "bypass_mode"}
            or a["actor_type"] not in ALLOW_ACTOR_TYPES
            or type(a["actor_id"]) is not int
        ):
            raise ValueError(
                f"rulesets.tracker_bypass_actors: each actor needs exactly actor_type, an integer "
                f"actor_id and bypass_mode: {a!r}"
            )
        if a["bypass_mode"] != "pull_request":  # a tracker repo never takes a direct push
            raise ValueError(
                f"rulesets.tracker_bypass_actors: bypass_mode must be pull_request: {a!r}"
            )
    for full in admin_ok:  # entries are well formed by now
        if not any(is_standard_bypass(a, std) for a in allow.get(full) or []):
            raise ValueError(
                f"rulesets.tracker_bypass_allow_admin: {full!r} must also list the admin "
                "bypass in tracker_bypass_allow"
            )


def tracker_pr_actors(std: dict, full: str) -> list[dict]:
    """Bypass actors every tracker repo gets on each default-branch ruleset that can block a merge,
    at bypass_mode pull_request: they can merge a pull request past a failing check but can never
    push to the branch, so deletion and force-push rules still bind them and nothing is split. An
    actor the repo's tracker_bypass_allow already lists keeps that entry instead."""
    allow = tracker_allow(std, full)
    return [
        dict(a)
        for a in std["rulesets"].get("tracker_bypass_actors") or []
        if not any(same_actor(a, w) for w in allow)
    ]


def with_pr_actors(actors: list[dict], rs: dict, pr: Sequence[dict]) -> list[dict]:
    """actors plus the tracker pull-request bypass, where the ruleset has a rule a merge can hit."""
    return ensure_actors(actors, pr) if pr and rule_types(rs) - set(HISTORY_RULES) else actors


def history_covered(rs: dict, default_branch: str | None) -> bool:
    """The companion history ruleset (~DEFAULT_BRANCH only) covers every ref this ruleset targets,
    so its history rules can move there without leaving any ref unprotected."""
    if rs.get("target") != "branch":
        return False
    inc = ((rs.get("conditions") or {}).get("ref_name") or {}).get("include") or []
    ok = {"~DEFAULT_BRANCH"} | ({f"refs/heads/{default_branch}"} if default_branch else set())
    return bool(inc) and all(isinstance(i, str) and i in ok for i in inc)


def is_own_history_ruleset(rs: dict) -> bool:
    """An existing ruleset with the companion's name may be adopted only if it already targets
    exactly the default branch; anything else is someone else's and is left alone."""
    ref = (rs.get("conditions") or {}).get("ref_name") or {}
    return (
        rs.get("target") == "branch"
        and (ref.get("include") or []) == ["~DEFAULT_BRANCH"]
        and not (ref.get("exclude") or [])
    )


def allow_plan(rs: dict, default_branch: str | None, can_split: bool) -> str:
    """What a listed tracker repo's allowed writers need from one default-branch ruleset:
    'skip'     it cannot block an ordinary push (history rules or nothing): no writer is needed
               on it, and one that would be exempt from its history rules is dropped;
    'add'      no history rules here, but it can block a push: writers added;
    'split'    it can block a push and its history rules can move to the companion: they move,
               writers added;
    'conflict' it can block a push and carries history rules the companion cannot take over:
               writers not added (that would exempt them from the history rules), reported."""
    types = rule_types(rs)
    if not types - set(HISTORY_RULES):
        return "skip"
    if not types & set(HISTORY_RULES):
        return "add"
    return "split" if can_split and history_covered(rs, default_branch) else "conflict"


def rule_types(rs: dict | None) -> set:
    """Rule types of a ruleset as read from the API, tolerating odd shapes."""
    return {r.get("type") for r in (rs or {}).get("rules") or [] if isinstance(r, dict)}


def is_pure_history(rs: dict) -> bool:
    types = rule_types(rs)
    return bool(types) and types <= set(HISTORY_RULES)


def plan_actors(
    actors: list[dict], allow: Sequence[dict], plan: str, has_history: bool
) -> list[dict]:
    """Bypass actors after a plan, the standard admin bypass already stripped from `actors`."""
    if plan in ("split", "add"):
        return ensure_actors(actors, allow)
    if plan == "skip" and has_history:  # an allowed writer here would be exempt from history rules
        return [a for a in actors if not any(same_actor(a, w) for w in allow)]
    return [dict(a) for a in actors]


def same_actor(a: dict, b: dict) -> bool:
    return a.get("actor_type") == b.get("actor_type") and a.get("actor_id") == b.get("actor_id")


def tracker_allow(std: dict, full: str) -> list[dict]:
    """Bypass actors a tracker repo keeps on purpose (machine writers that push straight to main;
    the admin role only for a repo in tracker_bypass_allow_admin)."""
    admin_ok = full in (std["rulesets"].get("tracker_bypass_allow_admin") or [])
    return [
        dict(a)
        for a in (std["rulesets"].get("tracker_bypass_allow") or {}).get(full) or []
        if admin_ok or not is_standard_bypass(a, std)
    ]


def ensure_actors(actors: list[dict], allow: Sequence[dict]) -> list[dict]:
    """actors with every allowed actor present at its listed bypass_mode; nothing removed."""
    out = [dict(a) for a in actors]
    for want in allow:
        hit = next((a for a in out if same_actor(a, want)), None)
        if hit is None:
            out.append(dict(want))
        else:
            hit["bypass_mode"] = want["bypass_mode"]
    return out


def ruleset_body(rs: dict) -> dict:
    """The writable fields of a ruleset as read back from the API."""
    return {
        k: json.loads(json.dumps(rs.get(k)))
        for k in ("name", "target", "enforcement", "conditions", "bypass_actors", "rules")
        if rs.get(k) is not None
    }


def reconcile_main_ruleset(
    existing: dict | None,
    gated: bool,
    std: dict,
    tracker: bool = False,
    add_bypass: bool = True,
    allow: Sequence[dict] = (),
    split: bool | None = None,
    drop: Sequence[dict] = (),
    keep_live: Sequence[dict] = (),
    pr: Sequence[dict] = (),
    metadata: bool = False,
) -> dict:
    """Desired ruleset body: the standard as a floor over whatever exists.

    tracker: the repo lands only by pull request, so the standard's bypass actors are removed
    instead of added. Other bypass actors are left for a human (the caller reports them), except
    `allow` (the repo's tracker_bypass_allow entry), which is ensured present. With `allow`, the
    history rules (deletion, non_fast_forward) are dropped here: a bypass would exempt the allowed
    actors from them, so they live on the no-bypass history ruleset (history_ruleset_body) instead.
    add_bypass=False: the target is a second ruleset the aligner does not own; leave its bypass
    list as it is and do not add a pull request rule on a non-tracker repo without admin bypass.
    pr (tracker_pr_actors) is ensured on a tracker ruleset a merge can hit.
    metadata: add required_check.metadata's context to a gated ruleset (the caller has seen it report);
    an entry already there is kept and bound to the Actions app whether or not it was asked for."""
    rcfg, check = std["rulesets"], std["required_check"]
    body: dict[str, Any] = {
        "name": (existing or {}).get("name") or rcfg["main_name"],
        "target": "branch",
        "enforcement": "active",
        "conditions": (existing or {}).get("conditions")
        or {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [dict(a) for a in (existing or {}).get("bypass_actors") or []],
        "rules": [json.loads(json.dumps(r)) for r in (existing or {}).get("rules") or []],
    }
    if tracker:  # keep_live: allowed entries kept exactly as found (a conflict), the admin included
        body["bypass_actors"] = ensure_actors(
            [
                a
                for a in body["bypass_actors"]
                if (not is_standard_bypass(a, std) or any(same_actor(a, k) for k in keep_live))
                and not any(same_actor(a, d) for d in drop)
            ],
            allow,
        )
    for actor in [] if tracker or not add_bypass else rcfg["bypass_actors"]:
        if not any(
            a.get("actor_type") == actor["actor_type"] and a.get("actor_id") == actor["actor_id"]
            for a in body["bypass_actors"]
        ):
            body["bypass_actors"].append(dict(actor))
    split = tracker and bool(allow) if split is None else (tracker and split)
    if split:
        body["rules"] = [r for r in body["rules"] if r["type"] not in HISTORY_RULES]
    rules = {r["type"]: r for r in body["rules"]}
    for t in () if split else HISTORY_RULES:
        if t not in rules:
            body["rules"].append({"type": t})
    if (
        gated
        and "pull_request" not in rules
        and (
            tracker or add_bypass or any(is_standard_bypass(a, std) for a in body["bypass_actors"])
        )
    ):
        body["rules"].append(
            {
                "type": "pull_request",
                "parameters": {
                    "allowed_merge_methods": list(rcfg["allowed_merge_methods"]),
                    "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_approving_review_count": 0,
                    "required_review_thread_resolution": False,
                },
            }
        )
    for r in body["rules"]:
        if r["type"] == "pull_request":
            params = r.setdefault("parameters", {})
            params["allowed_merge_methods"] = list(rcfg["allowed_merge_methods"])
            # Copilot's pull requests merge on the same terms as anyone else's.
            params["require_extra_approval_for_unattributed_changes"] = bool(
                rcfg.get("require_extra_approval_for_unattributed_changes", False)
            )
    if gated:
        rsc: dict[str, Any] | None = next(
            (r for r in body["rules"] if r["type"] == "required_status_checks"), None
        )
        if rsc is None:
            rsc = {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "do_not_enforce_on_create": False,
                    "required_status_checks": [],
                },
            }
            body["rules"].append(rsc)
        checks = cast(list[dict], rsc["parameters"].setdefault("required_status_checks", []))
        mine = [c for c in checks if c.get("context") == check["context"]]
        if not mine:
            checks.append({"context": check["context"], "integration_id": check["integration_id"]})
        for c in mine:  # bound to the GitHub Actions app, so no other app or status can satisfy it
            c["integration_id"] = check["integration_id"]
        meta = (check.get("metadata") or {}).get("context")
        present = [c for c in checks if meta and c.get("context") == meta]
        if metadata and meta and not present:
            checks.append({"context": meta, "integration_id": check["integration_id"]})
        for c in present:  # a floor like ci-success: never removed, bound to the Actions app
            c["integration_id"] = check["integration_id"]
    if tracker:
        body["bypass_actors"] = with_pr_actors(body["bypass_actors"], body, pr)
    return body


def history_ruleset_body(std: dict, name: str | None = None) -> dict:
    """The companion ruleset of a tracker repo with allowed bypass actors: the history rules alone,
    on the default branch, with no bypass actor at all. It never blocks a fast-forward push."""
    return {
        "name": name or std["rulesets"]["history_name"],
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [],
        "rules": [{"type": t} for t in HISTORY_RULES],
    }


def pick_main_ruleset(branch_rulesets: list[dict], context: str, main_name: str) -> dict | None:
    """The default-branch ruleset the standard is reconciled onto, in this order: an active one
    already requiring the check (the standard's own name first), an active one with the standard's
    name, the first active one, else (none active) the first, as before this order existed."""
    active = [r for r in branch_rulesets if r.get("enforcement") == "active"]
    gated = [r for r in active if ruleset_is_gated(r, context)]
    gated_named = [r for r in gated if r.get("name") == main_name]
    active_named = [r for r in active if r.get("name") == main_name]
    return (gated_named or gated or active_named or active or branch_rulesets or [None])[0]


def owns_ruleset(rs: dict | None, branch_rulesets: list[dict], main_name: str) -> bool:
    """The standard's bypass may be added: a ruleset the aligner is creating, one with the
    standard's name, or the repo's only default-branch ruleset (today's behaviour)."""
    return rs is None or rs.get("name") == main_name or len(branch_rulesets) == 1


def required_contexts(rs: dict | None) -> list[str]:
    return [
        c.get("context")
        for r in (rs or {}).get("rules") or []
        if r["type"] == "required_status_checks"
        for c in r["parameters"].get("required_status_checks", [])
    ]


def ruleset_is_gated(rs: dict | None, context: str) -> bool:
    for r in (rs or {}).get("rules") or []:
        if r["type"] == "required_status_checks" and any(
            c.get("context") == context for c in r["parameters"].get("required_status_checks", [])
        ):
            return True
    return False


def normalise_ruleset(rs: dict) -> str:
    """Comparable form: order-insensitive, API-only fields dropped."""
    keep = {k: rs.get(k) for k in ("name", "target", "enforcement", "conditions")}
    keep["bypass_actors"] = sorted(
        (
            {
                "actor_type": a.get("actor_type"),
                "actor_id": a.get("actor_id"),
                "bypass_mode": a.get("bypass_mode"),
            }
            for a in rs.get("bypass_actors") or []
        ),
        key=lambda a: json.dumps(a, sort_keys=True),
    )
    rules = []
    for r in rs.get("rules") or []:
        p = json.loads(json.dumps(r.get("parameters") or {}))
        if "required_status_checks" in p:
            p["required_status_checks"] = sorted(
                p["required_status_checks"], key=lambda c: c.get("context", "")
            )
        if "allowed_merge_methods" in p:
            p["allowed_merge_methods"] = sorted(p["allowed_merge_methods"])
        rules.append({"type": r["type"], "parameters": p})
    keep["rules"] = sorted(rules, key=lambda r: r["type"])
    return json.dumps(keep, sort_keys=True)


PULL_REF = re.compile(r"^refs/pull/(\d+)/(merge|head)$")
TAG_REF = re.compile(r"^refs/(heads/refs/)?tags/")


def caches_to_delete(
    caches: list[dict], pr_state: dict[int, str], now: dt.datetime, tag_age_h: int
):
    """Caches that can never be restored again: closed-PR refs, and tag refs past their age."""
    out = []
    for c in caches:
        ref = c.get("ref", "")
        m = PULL_REF.match(ref)
        if m and pr_state.get(int(m.group(1))) == "closed":
            out.append((c, "closed pull request"))
        elif TAG_REF.match(ref):
            last = dt.datetime.fromisoformat(c["last_accessed_at"].replace("Z", "+00:00"))  # noqa: FURB162 - Preserve the existing input normalisation.
            if now - last > dt.timedelta(hours=tag_age_h):
                out.append((c, "tag ref"))
    return out


def finding_key(f: dict) -> str:
    return f"{f['scope']}|{f['kind']}|{f['detail']}"


def ignored_security_detail(key: str, status: str) -> str:
    return f"{key}: GitHub accepted but did not apply '{status}'"


# ---------------------------------------------------------------- aligner


def artifact_retention_days(std: dict, owner: str, profile_days: int) -> int:
    """A repo cannot exceed its org's artifact and log retention cap (the PUT 409s), so clamp to it."""
    cap = std.get("orgs", {}).get(owner, {}).get("artifact_retention_days")
    return min(profile_days, cap) if cap else profile_days


class Aligner:
    def __init__(
        self,
        gh: GitHub,
        std: dict,
        sweep: bool,
        blob_cache: dict | None = None,
        *,
        migrate_labels: bool = False,
        known_findings: set[str] | None = None,
    ):
        validate_standard(std)
        self.gh, self.std, self.sweep = gh, std, sweep
        self.migrate_labels = migrate_labels
        self.blob_cache = (
            blob_cache if blob_cache is not None else {}
        )  # blob sha -> uses (immutable)
        self._org_actions: dict[str, dict] = {}
        self.changes, self.findings, self.errors = [], [], []
        self.reclaimed = {"caches": 0, "bytes": 0}
        # finding_key()s of the last full run: a security setting GitHub ignored then is not re-sent.
        self.known_findings = known_findings or set()

    # -- bookkeeping
    def change(self, scope: str, area: str, detail: str):
        self.changes.append({"scope": scope, "area": area, "detail": detail})

    def finding(self, scope: str, kind: str, detail: str):
        self.findings.append({"scope": scope, "kind": kind, "detail": detail})

    def guarded(self, scope: str, area: str, fn, *args):
        try:
            fn(*args)
        except ApiError as e:
            self.errors.append({"scope": scope, "area": area, "error": str(e)})

    # -- helpers
    CI_QUERY = """query($o:String!,$n:String!,$c:String!,$k:Int!,$s:Int!){repository(owner:$o,name:$n){
      defaultBranchRef{target{... on Commit{history(first:$k){nodes{...runs}}}}}
      pullRequests(first:10,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{commits(last:1){nodes{commit{...runs}}}}}}}
      fragment runs on Commit{checkSuites(first:$s){nodes{ci:checkRuns(first:1,filterBy:{checkName:$c}){totalCount}}}}"""
    # The metadata workflow runs on pull requests only, so only pull request heads can carry its
    # check. Suites are filtered to the GitHub Actions app: a busy public repo's heads carry more
    # suites from other apps than the combined query above can read once it falls back to ten.
    META_QUERY = """query($o:String!,$n:String!,$m:String!,$a:Int!){repository(owner:$o,name:$n){
      pullRequests(first:10,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{commits(last:1){nodes{commit{
      checkSuites(first:50,filterBy:{appId:$a}){nodes{checkRuns(first:1,filterBy:{checkName:$m}){totalCount}}}}}}}}}}"""

    def ci_success_reported(self, full: str) -> bool:
        """Has the required check reported recently, on the default branch or on a PR head?

        Many repos run their aggregator on pull_request only; a ruleset evaluates the PR head,
        so a PR-only check is still a working gate. One GraphQL call per repo."""
        owner, name = full.split("/")
        rc = self.std["required_check"]
        d = None
        for k, suites in ((rc["lookback_commits"], 20), (5, 10)):
            try:
                d = self.gh.graphql(
                    self.CI_QUERY, {"o": owner, "n": name, "c": rc["context"], "k": k, "s": suites}
                )["repository"]
                break
            except ApiError as e:
                if not e.path.endswith("#limits") or suites == 10:
                    raise
        assert d is not None
        commits = []
        target = (d.get("defaultBranchRef") or {}).get("target") or {}
        commits += (target.get("history") or {}).get("nodes") or []
        for pr in (d.get("pullRequests") or {}).get("nodes") or []:
            commits += [n["commit"] for n in pr["commits"]["nodes"]]
        return any(cs["ci"]["totalCount"] for c in commits for cs in c["checkSuites"]["nodes"])

    def metadata_reported(self, full: str) -> bool:
        """Has the metadata check reported from the GitHub Actions app on a recent PR head?"""
        owner, name = full.split("/")
        rc = self.std["required_check"]
        meta = (rc.get("metadata") or {}).get("context")
        if not meta:
            return False
        d = self.gh.graphql(
            self.META_QUERY, {"o": owner, "n": name, "m": meta, "a": rc["integration_id"]}
        )["repository"]
        return any(
            cs["checkRuns"]["totalCount"]
            for pr in (d.get("pullRequests") or {}).get("nodes") or []
            for c in pr["commits"]["nodes"]
            for cs in c["commit"]["checkSuites"]["nodes"]
        )

    def workflow_uses(self, full: str) -> set[str]:
        status, tree, _ = self.gh.call("GET", f"/repos/{full}/git/trees/HEAD?recursive=1")
        if status == 409:  # empty repository
            return set()
        if status != 200:
            raise ApiError("GET", f"/repos/{full}/git/trees/HEAD", status, tree)
        uses: set[str] = set()
        for n in tree.get("tree", []):
            p = n["path"]
            if n["type"] != "blob" or not p.endswith((".yml", ".yaml")):
                continue
            if not (
                p.startswith((".github/workflows/", ".github/actions/"))
                or p.endswith(("/action.yml", "/action.yaml"))
                or p in ("action.yml", "action.yaml")
            ):
                continue
            cached = self.blob_cache.get(n["sha"])
            if cached is None:
                _, blob = self.gh.get(f"/repos/{full}/git/blobs/{n['sha']}")
                cached = sorted(uses_in(base64.b64decode(blob["content"]).decode(errors="replace")))
                self.blob_cache[n["sha"]] = cached
            uses |= set(cached)
        return uses

    def nested_uses(self, uses: str) -> list[str] | None:
        """`uses:` inside a remote composite action or reusable workflow; None when not readable here."""
        target = remote_target(uses)
        assert target is not None  # nested uses are remote targets
        repo, ref, paths = target
        key = f"nested:{uses}"
        if key in self.blob_cache:
            return self.blob_cache[key]
        for path in paths:
            q = urllib.parse.quote(ref, safe="")
            status, body, _ = self.gh.call("GET", f"/repos/{repo}/contents/{path}?ref={q}")
            if status == 404:
                continue
            if (
                status == 403
            ):  # an owner's IP allow list refuses App tokens; public files still read anonymously
                text = self.raw_public(repo, ref, path)
                if text is None:
                    continue
            elif status != 200 or body.get("encoding") != "base64":
                raise ApiError("GET", f"/repos/{repo}/contents/{path}", status, body)
            else:
                text = base64.b64decode(body["content"]).decode(errors="replace")
            found = sorted(uses_in(text))
            if FULL_SHA.match(ref):  # immutable, safe to keep across runs
                self.blob_cache[key] = found
            return found
        return None  # a Docker action, or a private repo this token cannot read

    def org_actions(self, owner: str) -> dict:
        """The org's Actions policy, read once per run; a user account has none."""
        if owner not in self._org_actions:
            if self.std["owners"][owner].get("kind") == "user":
                self._org_actions[owner] = {}
            else:
                _, body = self.gh.get(f"/orgs/{owner}/actions/permissions")  # raises on any failure
                self._org_actions[owner] = body
        return self._org_actions[owner]

    def org_enforces_pinning(self, owner: str) -> bool:
        return bool(self.org_actions(owner).get("sha_pinning_required"))

    def org_governs_allowlist(self, owner: str) -> bool:
        """An org at allowed_actions=selected owns its repos' selected-actions list: the repo GET
        answers 200 with the org's list and the repo PUT answers 409. align_org keeps that list."""
        return self.org_actions(owner).get("allowed_actions") == "selected"

    @staticmethod
    def raw_public(repo: str, ref: str, path: str) -> str | None:
        url = f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(ref, safe='')}/{path}"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise ApiError("GET", url, e.code, {"message": "raw fetch failed"}) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise ApiError("GET", url, 0, {"message": f"raw fetch network: {e}"}) from e

    def wiki_has_pages(self, full: str) -> bool:
        url = f"https://github.com/{full}.wiki.git/info/refs?service=git-upload-pack"
        req = urllib.request.Request(url)
        req.add_header(
            "Authorization",
            "Basic " + base64.b64encode(f"x-access-token:{self.gh.token}".encode()).decode(),
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return b"refs/heads/" in r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:  # no wiki repository: nothing to keep
                return False
            raise ApiError("GET", url, e.code, {"message": "wiki probe failed"}) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise ApiError("GET", url, 0, {"message": f"wiki probe network: {e}"}) from e

    def discussion_count(self, owner: str, name: str) -> int:
        d = self.gh.graphql(
            "query($o:String!,$n:String!){repository(owner:$o,name:$n){discussions{totalCount}}}",
            {"o": owner, "n": name},
        )
        return d["repository"]["discussions"]["totalCount"]

    def human_open_issues(self, full: str) -> int:
        issues = self.gh.paginate(f"/repos/{full}/issues?state=open&per_page=100")
        return sum(
            1
            for i in issues
            if "pull_request" not in i and (i.get("user") or {}).get("type") != "Bot"
        )

    # -- per-repo areas
    def align_general(self, repo: dict, profile: dict):
        full = repo["full_name"]
        want = dict(profile["general"])
        want.update(self.std["owners"][repo["owner"]["login"]].get("general", {}))
        if repo["owner"]["login"] != "rknightion" and repo["visibility"] == "private":
            want.pop("allow_forking", None)  # org policy owns forking of private repos
        if repo.get("has_wiki") and not want.get("has_wiki", True) and self.wiki_has_pages(full):
            want["has_wiki"] = True
            self.finding(full, "kept", "wiki has pages; has_wiki left on")
        if (
            repo.get("has_discussions")
            and not want.get("has_discussions", True)
            and self.discussion_count(repo["owner"]["login"], repo["name"]) > 0
        ):
            want["has_discussions"] = True
            self.finding(full, "kept", "discussions exist; has_discussions left on")
        if repo.get("has_issues") and want.get("has_issues") is False:
            n = self.human_open_issues(full)
            if n:
                want["has_issues"] = True
                self.finding(full, "kept", f"{n} open human-authored issue(s); has_issues left on")
        diff = {k: v for k, v in want.items() if repo.get(k) != v}
        if diff:
            self.gh.write("PATCH", f"/repos/{full}", diff)
            for k, v in diff.items():
                self.change(full, "general", f"{k}: {repo.get(k)} -> {v}")

    def align_labels(self, repo: dict):
        cfg = self.std["labels"]
        full = repo["full_name"]
        base = f"/repos/{full}"
        path = f"{base}/labels"
        current = {}
        seen = set()
        for label in self.gh.paginate(f"{path}?per_page=100", require_list=True):
            name = label.get("name") if isinstance(label, dict) else None
            if not label_name_ok(name) or name.casefold() in seen:
                raise ApiError(
                    "GET",
                    path,
                    200,
                    {"message": "invalid or ambiguous label name; no label writes made"},
                )
            seen.add(name.casefold())
            current[name] = label
        managed = {label["name"]: label for label in cfg["managed"]}
        canonical = {name.casefold(): name for name in managed}
        local = next(
            (
                names
                for key, names in cfg["repo_local"].items()
                if key.casefold() == full.casefold()
            ),
            [],
        )
        keep = [p.casefold() for p in cfg["keep"]]
        local = {n.casefold() for n in local}
        aliases = {}
        extras = []
        for name in sorted(current.keys() - managed.keys()):
            folded = name.casefold()
            if folded in local or any(fnmatch.fnmatchcase(folded, p) for p in keep):
                continue
            target = canonical.get(folded) or cfg["renames"].get(name)
            if target:
                aliases[name] = target
            else:
                extras.append(name)

        issue_path = f"{base}/issues?state=all&per_page=100&direction=asc"

        def read_items(endpoint):
            found = {}
            for item in self.gh.paginate(endpoint, require_list=True):
                row = item if isinstance(item, dict) else {}
                number, state, labels = row.get("number"), row.get("state"), row.get("labels")
                if (
                    type(number) is not int
                    or number <= 0
                    or number in found
                    or state not in ("open", "closed")
                    or not isinstance(labels, list)
                ):
                    raise ApiError(
                        "GET",
                        endpoint,
                        200,
                        {"message": "ambiguous issue or pull request inventory"},
                    )
                names = [
                    label.get("name") if isinstance(label, dict) else label for label in labels
                ]
                if not all(label_name_ok(name) for name in names):
                    raise ApiError(
                        "GET",
                        endpoint,
                        200,
                        {"message": "invalid issue or pull request label inventory"},
                    )
                found[number] = (set(names), state == "open", "pull_request" in item)
            return found

        def references(name, inventory):
            folded = name.casefold()
            return sorted(
                n
                for n, (names, _, _) in inventory.items()
                if any(s.casefold() == folded for s in names)
            )

        # Both issues and PRs can carry history, even when no alias is present.
        items = read_items(issue_path) if aliases or extras else {}

        def label_path(name):
            return f"{path}/{urllib.parse.quote(name, safe='')}"

        def archived(label):
            return label.get("archived_at") is not None

        def check_label(name):
            endpoint = label_path(name)
            try:
                status, live = self.gh.get(endpoint, ok=(200, 404))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise ApiError(
                    "GET", endpoint, 200, {"message": "unreadable label definition"}
                ) from e
            before = current.get(name)
            if before is None and status == 404:
                return
            fields = ("id", "name", "color", "description", "archived_at")
            if (
                before is not None
                and status == 200
                and isinstance(live, dict)
                and before.get("name") == name
                and type(before.get("id")) is int
                and type(live.get("id")) is int
                and before["id"] > 0
                and isinstance(before.get("color"), str)
                and all(live.get(key) == before.get(key) for key in fields)
            ):
                return
            raise ApiError(
                "GET",
                endpoint,
                status,
                {"message": "label definition changed or unreadable; label writes stopped"},
            )

        def source_issue_path(source):
            # A comma cannot be represented in the REST label filter. Do not filter on archived labels.
            if "," in source or archived(current[source]):
                return issue_path
            return issue_path + "&" + urllib.parse.urlencode({"labels": source})

        def revalidate(source, target):
            if self.gh.dry_run:
                return  # the migration preview models earlier writes without applying them to GitHub
            endpoint = source_issue_path(source)
            expected = {n: item for n, item in items.items() if source in item[0]}
            observed = read_items(endpoint)
            fresh = {n: item for n, item in observed.items() if source in item[0]}
            if fresh != expected or (endpoint != issue_path and len(fresh) != len(observed)):
                raise ApiError(
                    "GET",
                    endpoint,
                    200,
                    {"message": f"{source!r} references changed; migration stopped"},
                )
            # A case-only rename addresses the same GitHub resource, not an absent target.
            if target.casefold() != source.casefold():
                check_label(target)
            check_label(source)

        def create(name):
            result = self.gh.write("POST", path, managed[name])
            current[name] = managed[name] if self.gh.dry_run else result
            self.change(full, "labels", f"created {managed[name]!r}")

        def delete(name):
            # Do not retry a destructive write against potentially stale revalidation.
            self.gh.write("DELETE", label_path(name), retry=False)
            del current[name]
            self.change(full, "labels", f"deleted {name!r}")

        # Case-only corrections first; thereafter canonical priorities win over imported ones.
        def alias_order(pair):
            source, target = pair
            return source.casefold() != target.casefold(), target, source

        areas = {name for name in managed if name.startswith("area:")}
        ordered_items = sorted(items.items())
        for source, target in sorted(aliases.items(), key=alias_order):
            case_only = source.casefold() == target.casefold()
            if archived(current[source]) or archived(current.get(target, {})):
                self.finding(
                    full,
                    "label-archived",
                    f"{source!r} -> {target!r} involves an archived label; source kept",
                )
                continue
            if not self.migrate_labels:
                if (
                    case_only
                ):  # GitHub treats this as the managed label; never delete it to correct casing.
                    self.finding(
                        full,
                        "label-migration-held",
                        f"{source!r} -> {target!r} needs scoped approval; source kept",
                    )
                else:
                    extras.append(source)
                continue
            refs, add, conflicts = [], [], []
            for number, (names, opened, is_pr) in ordered_items:
                if source not in names:
                    continue
                refs.append(number)
                if target in names:
                    continue
                if not case_only:
                    if target in LABEL_PRIORITIES and names & LABEL_PRIORITIES:
                        continue  # don't replace an already assigned standard priority
                    if (
                        opened
                        and not is_pr
                        and (
                            (target in LABEL_STATUSES and names & LABEL_STATUSES)
                            or (target in areas and len(names & areas) >= 2)
                        )
                    ):
                        conflicts.append(number)
                        continue
                add.append(number)
            if conflicts:
                self.finding(
                    full,
                    "label-migration-held",
                    f"{source!r} -> {target!r} needs triage on "
                    + ", ".join(f"#{n}" for n in conflicts)
                    + "; source kept",
                )
                continue
            want = managed[target]
            revalidate(source, target)
            if target not in current and len(add) == len(refs):
                body = {
                    "new_name": target,
                    "color": want["color"],
                    "description": want["description"],
                }
                result = self.gh.write("PATCH", label_path(source), body, retry=False)
                current[target] = want if self.gh.dry_run else result
                del current[source]
                for number in add:
                    items[number][0].add(target)
                self.change(full, "labels", f"renamed {source!r} -> {want!r}")
            else:
                if target not in current:
                    create(target)
                for number in add:
                    endpoint = f"{base}/issues/{number}/labels"
                    applied = self.gh.write("POST", endpoint, {"labels": [target]})
                    if not self.gh.dry_run and not (
                        isinstance(applied, list)
                        and any(
                            isinstance(label, dict) and label.get("name") == target
                            for label in applied
                        )
                    ):
                        raise ApiError(
                            "POST",
                            endpoint,
                            200,
                            {"message": "target label not applied; source kept"},
                        )
                    items[number][0].add(target)
                    self.change(
                        full, "labels", f"added {target!r} to #{number} before removing {source!r}"
                    )
                # Confirm no new source refs, missing target assignments or definition drift since the adds.
                revalidate(source, target)
                delete(source)
            for number in refs:
                items[number][0].discard(source)

        occupied = {name.casefold() for name in current}
        for name, want in managed.items():
            if name not in current:
                if (
                    name.casefold() not in occupied
                ):  # a held case-only alias occupies the canonical name
                    create(name)
                continue
            label = current[name]
            if archived(label):
                self.finding(
                    full,
                    "label-archived",
                    f"managed label {name!r} is archived and cannot be applied",
                )
            elif (
                label["color"].lower() != want["color"].lower()
                or (label.get("description") or "") != want["description"]
            ):
                body = {"color": want["color"], "description": want["description"]}
                self.gh.write("PATCH", label_path(name), body)
                self.change(full, "labels", f"corrected {name!r} -> {body!r}")

        for name in sorted(extras):
            uses = references(name, items)
            if uses:
                numbers = ", ".join(f"#{n}" for n in uses)
                if name in aliases:
                    self.finding(
                        full,
                        "label-migration-held",
                        f"{name!r} -> {aliases[name]!r} needs scoped approval; "
                        f"source kept on issues or pull requests {numbers}",
                    )
                else:
                    self.finding(
                        full,
                        "label-deletion-held",
                        f"unmapped {name!r} still used on issues or pull requests "
                        f"{numbers}; label kept",
                    )
                continue
            endpoint = source_issue_path(name)
            fresh = read_items(endpoint)
            # Any result from the filtered query is either a new reference or an uncertain read.
            if (endpoint != issue_path and fresh) or references(name, fresh):
                raise ApiError(
                    "GET",
                    endpoint,
                    200,
                    {"message": f"{name!r} references changed; label writes stopped"},
                )
            check_label(name)
            delete(name)

    def align_graphql(self, repo: dict, profile: dict):
        want = profile.get("graphql") or {}
        if not want:
            return
        fields = " ".join(want)
        d = self.gh.graphql(
            f"query($o:String!,$n:String!){{repository(owner:$o,name:$n){{id {fields}}}}}",
            {"o": repo["owner"]["login"], "n": repo["name"]},
        )["repository"]
        diff = {k: v for k, v in want.items() if d.get(k) != v}
        if diff:
            self.gh.graphql(
                "mutation($i:UpdateRepositoryInput!){updateRepository(input:$i){clientMutationId}}",
                {"i": {"repositoryId": d["id"], **diff}},
                write=True,
            )
            for k, v in diff.items():
                self.change(repo["full_name"], "general", f"{k}: {d.get(k)} -> {v}")

    def align_actions(self, repo: dict, profile: dict):
        full, a = repo["full_name"], profile["actions"]
        allow = repository_allowlist(self.std, full)
        _, perms = self.gh.get(f"/repos/{full}/actions/permissions")
        want = dict(a["permissions"])
        uses = self.workflow_uses(full)
        uncovered = sorted(u for u in uses if not action_allowed(u, allow))
        # Composite actions and reusable workflows run their own `uses:` under this repo's policy.
        nested, unreadable = expand_nested(uses, self.nested_uses)
        uncovered += sorted(f"{u} (nested)" for u in nested if not action_allowed(u, allow))
        uncovered += sorted(f"{u} (unreadable, cannot check what it calls)" for u in unreadable)
        if uncovered:
            self.finding(
                full,
                "actions-not-allowlisted",
                "allowlist not applied; add or replace: " + ", ".join(uncovered),
            )
            if perms.get("allowed_actions") is None:
                want.pop("allowed_actions")
            else:
                want["allowed_actions"] = perms["allowed_actions"]
        loose = unpinned(
            uses | nested
        )  # the pinning policy also rejects a tag-pinned nested action
        if loose and want.get("sha_pinning_required"):
            # Enforced pinning fails the whole job at "Set up job", nested refs included, so it stays
            # off until every ref is pinned; a repo already enforcing it is switched off, not left broken.
            if self.org_enforces_pinning(
                repo["owner"]["login"]
            ):  # a repo cannot loosen its org (409)
                self.finding(
                    full,
                    "actions-not-pinned",
                    "org enforces SHA pinning, so jobs using these fail; pin or replace: "
                    + ", ".join(loose),
                )
                want["sha_pinning_required"] = perms.get("sha_pinning_required")
            else:
                self.finding(
                    full, "actions-not-pinned", "SHA pinning not enforced; pin: " + ", ".join(loose)
                )
                want["sha_pinning_required"] = False
        if {k: perms.get(k) for k in want} != want:
            self.gh.write("PUT", f"/repos/{full}/actions/permissions", want)
            self.change(full, "actions", f"permissions -> {want}")
        if want.get("allowed_actions") == "selected" and not self.org_governs_allowlist(
            repo["owner"]["login"]
        ):
            status, sel, _ = self.gh.call(
                "GET", f"/repos/{full}/actions/permissions/selected-actions"
            )
            cur = sel if status == 200 else {}
            if (
                cur.get("github_owned_allowed") != allow["github_owned_allowed"]
                or cur.get("verified_allowed") != allow["verified_allowed"]
                or sorted(cur.get("patterns_allowed") or []) != sorted(allow["patterns_allowed"])
            ):
                self.gh.write("PUT", f"/repos/{full}/actions/permissions/selected-actions", allow)
                self.change(
                    full,
                    "actions",
                    f"selected-actions allowlist ({len(allow['patterns_allowed'])} patterns)",
                )
        self._put_if_diff(full, "actions/permissions/workflow", a["workflow"])
        if a.get("fork_pr_contributor_approval"):
            self._put_if_diff(
                full,
                "actions/permissions/fork-pr-contributor-approval",
                {"approval_policy": a["fork_pr_contributor_approval"]},
            )
        if a.get("fork_pr_workflows_private"):
            self._put_if_diff(
                full,
                "actions/permissions/fork-pr-workflows-private-repos",
                a["fork_pr_workflows_private"],
                skip_status=(403, 409, 422),
            )
        self._put_if_diff(
            full,
            "actions/cache/storage-limit",
            {"max_cache_size_gb": a["cache"]["max_cache_size_gb"]},
            skip_status=(402, 403),
        )
        self._put_if_diff(
            full,
            "actions/cache/retention-limit",
            {"max_cache_retention_days": a["cache"]["max_cache_retention_days"]},
            skip_status=(402, 403),
        )
        self._put_if_diff(
            full,
            "actions/permissions/artifact-and-log-retention",
            {
                "days": artifact_retention_days(
                    self.std, repo["owner"]["login"], a["artifact_retention_days"]
                )
            },
        )

    def _put_if_diff(self, scope_repo: str, sub: str, want: dict, skip_status=(), base="/repos"):
        path = f"{base}/{scope_repo}/{sub}"
        status, cur, _ = self.gh.call("GET", path)
        if status in skip_status:
            return
        if status != 200:
            raise ApiError("GET", path, status, cur)
        if {k: cur.get(k) for k in want} != want:
            self.gh.write("PUT", path, want)
            self.change(
                scope_repo,
                "actions",
                f"{sub.rsplit('/', 1)[-1]}: { ({k: cur.get(k) for k in want}) } -> {want}",
            )

    def align_security(self, repo: dict, profile: dict):
        sec = profile.get("security")
        if not sec:
            return
        full = repo["full_name"]
        cur = repo.get("security_and_analysis") or {}
        diff = {
            k: {"status": v}
            for k, v in sec["security_and_analysis"].items()
            if (cur.get(k) or {}).get("status") != v
        }
        # GitHub ignored these last run (a licence the account lacks): sending them again only
        # risks a failed write. Report them again so they stay known; removing the finding from
        # findings-seen.json makes the next run try once more.
        for k in list(diff):
            detail = ignored_security_detail(k, diff[k]["status"])
            key = finding_key({"scope": full, "kind": "security-unavailable", "detail": detail})
            if key in self.known_findings:
                self.finding(full, "security-unavailable", detail)
                del diff[k]
        if diff:
            try:
                self.gh.write("PATCH", f"/repos/{full}", {"security_and_analysis": diff})
            except ApiError as e:
                if e.status != 422:
                    raise
                self.finding(full, "security-unavailable", str(e))
                diff = {}
            if diff and not self.gh.dry_run:
                # GitHub accepts some of these with a 200 and silently ignores them (a setting that
                # needs a licence the account lacks). Read back so they are reported, not re-applied.
                after = self.gh.get(f"/repos/{full}")[1].get("security_and_analysis") or {}
                for k in list(diff):
                    if (after.get(k) or {}).get("status") != diff[k]["status"]:
                        self.finding(
                            full,
                            "security-unavailable",
                            ignored_security_detail(k, diff[k]["status"]),
                        )
                        del diff[k]
            for k, v in diff.items():
                self.change(full, "security", f"{k} -> {v['status']}")
        status, _, _ = self.gh.call("GET", f"/repos/{full}/vulnerability-alerts")
        if (status == 204) != sec["vulnerability_alerts"]:
            self.gh.write(
                "PUT" if sec["vulnerability_alerts"] else "DELETE",
                f"/repos/{full}/vulnerability-alerts",
            )
            self.change(full, "security", f"dependabot alerts -> {sec['vulnerability_alerts']}")
        _, asf = self.gh.get(f"/repos/{full}/automated-security-fixes", ok=(200, 404))
        if bool((asf or {}).get("enabled")) != sec["automated_security_fixes"]:
            self.gh.write(
                "PUT" if sec["automated_security_fixes"] else "DELETE",
                f"/repos/{full}/automated-security-fixes",
            )
            self.change(
                full,
                "security",
                f"dependabot security updates -> {sec['automated_security_fixes']}",
            )
        _, pvr = self.gh.get(f"/repos/{full}/private-vulnerability-reporting")
        if bool(pvr.get("enabled")) != sec["private_vulnerability_reporting"]:
            self.gh.write(
                "PUT" if sec["private_vulnerability_reporting"] else "DELETE",
                f"/repos/{full}/private-vulnerability-reporting",
            )
            self.change(
                full,
                "security",
                f"private vulnerability reporting -> {sec['private_vulnerability_reporting']}",
            )

    def align_rulesets(self, repo: dict, profile: dict) -> str:
        """How the default branch ends up gated: 'ci' (ci-success), 'other' (other required checks), 'none'."""
        cfg = profile.get("rulesets")
        if not cfg:
            return "none"
        full, ctx = repo["full_name"], self.std["required_check"]["context"]
        listed = self.gh.paginate(f"/repos/{full}/rulesets?includes_parents=false&per_page=100")
        detailed = [self.gh.get(f"/repos/{full}/rulesets/{r['id']}")[1] for r in listed]
        tracker = self.is_tracker_repo(full)
        allow = tracker_allow(self.std, full) if tracker else []
        pr = tracker_pr_actors(self.std, full) if tracker else []
        hname = self.std["rulesets"]["history_name"]
        named, can_split = None, False
        if allow:  # the aligner owns a companion with the history name outright
            named = next((r for r in detailed if r.get("name") == hname), None)
            extra = sorted(str(t) for t in rule_types(named) - set(HISTORY_RULES))
            if named is not None and (not is_own_history_ruleset(named) or extra):
                why = (
                    f"carries other rule(s) {', '.join(extra)}"
                    if is_own_history_ruleset(named)
                    else "does not target exactly the default branch"
                )
                self.finding(
                    full,
                    "tracker-history-ruleset",
                    f"ruleset '{named.get('name')}' exists but {why}; not adopted or rewritten as the "
                    "history ruleset, so no history rule is moved for the allowed writers",
                )
                named = None
            else:
                can_split = True
        db = repo.get("default_branch")
        # A foreign ruleset with the companion's name is still an ordinary default-branch ruleset if it
        # targets the default branch: it gets the normal tracker treatment, it is just never adopted.
        branch = [r for r in detailed if r is not named and is_default_branch_ruleset(r, db)]
        main = pick_main_ruleset(branch, ctx, self.std["rulesets"]["main_name"])
        others = [r for r in branch if r is not main]
        live_others = [r for r in others if r.get("enforcement") == "active"]
        # pick_main_ruleset prefers an active gated ruleset, so another one being gated means main
        # is gated too; it still gets the full floor (pull_request rule, Actions-bound check).
        add_ci = ruleset_is_gated(main, ctx) or any(ruleset_is_gated(r, ctx) for r in live_others)
        if not add_ci and full not in self.std["ungated_repos"]:
            add_ci = self.ci_success_reported(full)
        # A ruleset that already requires other checks is a working gate even without ci-success.
        gated = add_ci or any(required_contexts(r) for r in [main, *live_others])
        if not add_ci and full not in self.std["ungated_repos"]:
            self.finding(
                full,
                "needs-aggregator",
                f"no {ctx} check reported recently; "
                + (
                    "gated on its existing checks" if gated else "base ruleset only, auto-merge off"
                ),
            )
        # The metadata check joins ci-success as a floor once it has reported; never on a repo not
        # gated on ci-success, and no query when the ruleset already requires it.
        meta = (self.std["required_check"].get("metadata") or {}).get("context")
        add_meta = False
        if meta and add_ci and meta not in required_contexts(main):
            try:
                add_meta = self.metadata_reported(full)
            except (
                ApiError
            ) as e:  # the rest of the floor still applies; the check waits for a later run
                self.errors.append({"scope": full, "area": "rulesets", "error": str(e)})
        owned = owns_ruleset(main, branch, self.std["rulesets"]["main_name"])
        floor = reconcile_main_ruleset(
            main, add_ci, self.std, tracker, add_bypass=owned, split=False
        )
        plan, history = "skip", named
        if allow:  # judged on the floor the main ruleset gets without the writers
            plans = [allow_plan(floor, db, can_split)] + [
                allow_plan(r, db, can_split) for r in others
            ]
            if "split" in plans and history is None:
                # Adopt an existing history-only ruleset on exactly the default branch (such as a
                # hand-made integrity ruleset) rather than create a second one beside it.
                history = next(
                    (r for r in others if is_own_history_ruleset(r) and is_pure_history(r)), None
                )
                others = [r for r in others if r is not history]
            if "split" in plans or named is not None:  # before any history rule is moved off
                self.ensure_history_ruleset(full, history)
            plan = plans[0]
            if plan == "conflict":
                self.allow_conflict(
                    full, main or {"name": self.std["rulesets"]["main_name"]}, allow
                )
        want = reconcile_main_ruleset(
            main,
            add_ci,
            self.std,
            tracker,
            add_bypass=owned,
            allow=allow if plan in ("split", "add") else [],
            split=plan == "split",
            drop=allow if plan == "skip" and set(HISTORY_RULES) & rule_types(floor) else [],
            keep_live=allow if plan == "conflict" else [],
            pr=pr,
            metadata=add_meta,
        )
        if add_ci and "pull_request" not in rule_types(want):
            self.finding(
                full,
                "ruleset-pr-held",
                f"ruleset '{want['name']}' is not owned by the aligner and has no admin bypass; "
                "pull request rule not added",
            )
        added_check = meta if add_meta else None
        if main is None:
            self.gh.write("POST", f"/repos/{full}/rulesets", want)
            self.change(
                full,
                "rulesets",
                f"created '{want['name']}' ({'gated' if gated else 'base'}"
                + (f", added required check {added_check}" if added_check else "")
                + ")",
            )
        elif normalise_ruleset(want) != normalise_ruleset(main):
            self.gh.write("PUT", f"/repos/{full}/rulesets/{main['id']}", want)
            admin = next(
                (
                    a.get("bypass_mode")
                    for a in want["bypass_actors"]
                    if is_standard_bypass(a, self.std)
                ),
                None,
            )
            self.change(
                full,
                "rulesets",
                f"updated '{want['name']}' ({'gated' if gated else 'base'} floor"
                + (f", added required check {added_check}" if added_check else "")
                + (
                    (
                        ", tracker repo: "
                        + {
                            None: "no admin bypass",
                            "pull_request": "admin bypass on pull requests only",
                        }.get(admin, "allowed admin bypass")
                    )
                    if tracker
                    else ""
                )
                + {
                    "split": ", allowed bypass actors"
                    + (
                        ", history rules moved off)"
                        if rule_types(main) & set(HISTORY_RULES)
                        else ")"
                    ),
                    "add": ", allowed bypass actors)",
                }.get(plan, ")"),
            )
        if tracker:
            self.strip_tracker_bypass(full, others, want, allow, db, can_split, pr)
        if allow:
            self.report_unreached(full, detailed, db)
        if cfg.get("release_tags"):
            self.align_release_tags(repo, detailed)
        return "ci" if add_ci else ("other" if gated else "none")

    def is_tracker_repo(self, full: str) -> bool:
        """A LOOP.md on the default branch declares `tracker: github` or no `tracker:` key. No LOOP.md is not a tracker repo,
        unless rulesets.pull_request_repos names it (a public repository whose LOOP.md is private). An unreadable file raises,
        so the rulesets pass stops instead of putting a bypass back on a tracker repo."""
        if full in (self.std["rulesets"].get("pull_request_repos") or []):
            return True
        status, body, _ = self.gh.call("GET", f"/repos/{full}/contents/LOOP.md")
        if status == 404:
            return False
        if (
            status != 200
            or not isinstance(body, dict)
            or body.get("encoding") != "base64"
            or not isinstance(body.get("content"), str)
        ):
            raise ApiError("GET", f"/repos/{full}/contents/LOOP.md", status, body)
        return (
            loopmd_tracker(base64.b64decode(body["content"]).decode(errors="replace")) == "github"
        )

    def ensure_history_ruleset(self, full: str, existing: dict | None):
        want = history_ruleset_body(self.std, (existing or {}).get("name"))
        if existing is None:
            self.gh.write("POST", f"/repos/{full}/rulesets", want)
            self.change(
                full,
                "rulesets",
                f"created '{want['name']}' (deletion and force-push blocked, no bypass)",
            )
        elif normalise_ruleset(want) != normalise_ruleset(existing):
            self.gh.write("PUT", f"/repos/{full}/rulesets/{existing['id']}", want)
            dropped = sorted(
                f"{a.get('actor_type')}:{a.get('actor_id')}"
                for a in existing.get("bypass_actors") or []
            )
            self.change(
                full,
                "rulesets",
                f"updated '{want['name']}' as the history ruleset (deletion and force-push "
                "blocked, no bypass"
                + (f"; removed bypass {', '.join(dropped)}" if dropped else "")
                + ")",
            )

    def allow_conflict(self, full: str, rs: dict, allow: Sequence[dict]):
        present = sorted(
            f"{a.get('actor_type')}:{a.get('actor_id')}"
            for a in rs.get("bypass_actors") or []
            if any(same_actor(a, w) for w in allow)
        )
        self.finding(
            full,
            "tracker-bypass-allow-conflict",
            f"ruleset '{rs.get('name')}' can block a push to the default branch and carries deletion or "
            "force-push rules the no-bypass history ruleset does not cover; the allowed writers were not "
            "added, since a bypass would exempt them from those rules"
            + (
                f"; allowed writer(s) {', '.join(present)} already bypass it and so are exempt from its "
                "deletion or force-push rules"
                if present
                else ""
            ),
        )

    def report_unreached(self, full: str, detailed: list[dict], default_branch: str | None):
        """A listed tracker repo's push-blocking ruleset that reaches the default branch only through a
        wider pattern (~ALL, refs/heads/*) is outside the default-branch set: report it."""
        for r in detailed:
            if (
                r.get("enforcement") != "active"
                or is_default_branch_ruleset(r, default_branch)
                or not applies_to_default_branch(r, default_branch)
            ):
                continue
            if rule_types(r) - set(HISTORY_RULES):
                self.finding(
                    full,
                    "tracker-bypass-allow-unreached",
                    f"ruleset '{r.get('name')}' reaches the default branch through a wider pattern and "
                    "can block a push; the aligner does not manage it, so the allowed writers are not on "
                    "it and their pushes may be refused",
                )

    def strip_tracker_bypass(
        self,
        full: str,
        others: list[dict],
        main_want: dict,
        allow: Sequence[dict] = (),
        default_branch: str | None = None,
        can_split: bool = False,
        pr: Sequence[dict] = (),
    ):
        """Tracker repos: remove the standard's bypass actors from every other default-branch
        ruleset too, and report any bypass actor left, which a human has to decide on. The repo's
        allowed actors go on every one that can block an ordinary push (a push must clear every
        ruleset) and are never reported; history rules move to the no-bypass history ruleset only
        from rulesets it fully covers (allow_plan). The pull-request-only bypass (pr) goes on every one a
        merge can hit and is never reported either."""

        def key(a):
            return f"{a.get('actor_type')}:{a.get('actor_id')}"

        allowed = {key(a) for a in list(allow) + list(pr)}
        left = {key(a) for a in main_want.get("bypass_actors") or []}
        for r in others:
            actors = r.get("bypass_actors") or []
            stripped = [a for a in actors if not is_standard_bypass(a, self.std)]
            plan = allow_plan(r, default_branch, can_split) if allow else "none"
            if plan == "conflict":
                self.allow_conflict(full, r, allow)
            if plan == "conflict":  # live allowed entries untouched, the admin included
                keep = [
                    dict(a)
                    for a in actors
                    if not is_standard_bypass(a, self.std) or any(same_actor(a, w) for w in allow)
                ]
            else:
                keep = plan_actors(stripped, allow, plan, bool(rule_types(r) & set(HISTORY_RULES)))
            keep = with_pr_actors(keep, r, pr)
            left |= {key(a) for a in keep}
            rules = r.get("rules") or []
            rules_keep = (
                [x for x in rules if not isinstance(x, dict) or x.get("type") not in HISTORY_RULES]
                if plan == "split"
                else rules
            )
            if normalise_ruleset({"bypass_actors": keep}) != normalise_ruleset(
                {"bypass_actors": actors}
            ) or len(rules_keep) != len(rules):
                body = ruleset_body(r)
                body["bypass_actors"] = keep
                body["rules"] = json.loads(json.dumps(rules_keep))
                self.gh.write("PUT", f"/repos/{full}/rulesets/{r['id']}", body)

                def admin_mode(xs):
                    return next(
                        (a.get("bypass_mode") for a in xs if is_standard_bypass(a, self.std)), None
                    )

                was, now = admin_mode(actors), admin_mode(keep)
                # the pr actors are their own change line; judge the allowed writers without them
                keep_w = [a for a in keep if not any(same_actor(a, p) for p in pr)]
                stripped = [a for a in stripped if not any(same_actor(a, p) for p in pr)]
                what = (
                    (["removed admin bypass from"] if was and not now else [])
                    + (
                        ["set admin bypass to pull requests only on"]
                        if now == "pull_request" != was
                        else []
                    )
                    + (
                        ["ensured allowed bypass actors on"]
                        if len(keep_w) > len(stripped)
                        or (keep_w != stripped and len(keep_w) == len(stripped))
                        else []
                    )
                    + (
                        ["removed allowed bypass actors exempt from history rules on"]
                        if len(keep_w) < len(stripped)
                        else []
                    )
                    + (["moved history rules off"] if len(rules_keep) != len(rules) else [])
                )
                self.change(
                    full, "rulesets", f"{' and '.join(what)} '{r.get('name')}' (tracker repo)"
                )
        left -= allowed
        if left:
            self.finding(
                full,
                "tracker-bypass",
                "tracker repo keeps bypass actor(s) "
                + ", ".join(sorted(left))
                + " on the default branch; the protocol wants none beyond tracker_bypass_allow",
            )

    def align_release_tags(self, repo: dict, detailed: list[dict]):
        full, tcfg = repo["full_name"], self.std["rulesets"]["release_tags"]
        listed = full in (tcfg.get("repos") or [])
        # Either spelling of the release-please config marks a release repo: some repos keep it as a dotfile.
        if not listed and not any(
            self.gh.call("GET", f"/repos/{full}/contents/{name}")[0] == 200
            for name in RELEASE_PLEASE_CONFIGS
        ):
            return
        for r in detailed:
            inc = ((r.get("conditions") or {}).get("ref_name") or {}).get("include") or []
            types = {x["type"] for x in r.get("rules") or []}
            if (
                r.get("target") == "tag"
                and set(tcfg["include"]) <= set(inc)
                and set(tcfg["rules"]) <= types
                and r.get("enforcement") == "active"
            ):
                return
        existing = next((r for r in detailed if r.get("name") == tcfg["name"]), None)
        include = list(tcfg["include"])
        exclude: list[str] = []
        rules = [{"type": t} for t in tcfg["rules"]]
        if existing and existing.get("target") == "tag":
            cur_ref = (existing.get("conditions") or {}).get("ref_name") or {}
            include = list(cur_ref.get("include") or [])
            for pat in tcfg["include"]:
                if pat not in include:
                    include.append(pat)
            exclude = list(cur_ref.get("exclude") or [])
            rules = json.loads(json.dumps(existing.get("rules") or []))
            have_types = {x["type"] for x in rules if isinstance(x, dict) and "type" in x}
            for t in tcfg["rules"]:
                if t not in have_types:
                    rules.append({"type": t})
        body = {
            "name": tcfg["name"],
            "target": "tag",
            "enforcement": "active",
            "bypass_actors": [],
            "conditions": {"ref_name": {"include": include, "exclude": exclude}},
            "rules": rules,
        }
        if existing:
            self.gh.write("PUT", f"/repos/{full}/rulesets/{existing['id']}", body)
        else:
            self.gh.write("POST", f"/repos/{full}/rulesets", body)
        self.change(
            full,
            "rulesets",
            f"release tag ruleset '{tcfg['name']}' (no delete, no move of {', '.join(tcfg['include'])})",
        )

    def align_auto_merge(self, repo: dict, gate: str):
        """On where ci-success gates (the contract Renovate's platformAutomerge relies on), off where
        nothing gates. A repo gated only by its own checks keeps whatever it has: turning auto-merge
        on there (an IaC repo, say) is a human decision."""
        if gate == "other":
            return
        full, want = repo["full_name"], gate == "ci"
        if bool(repo.get("allow_auto_merge")) != want:
            self.gh.write("PATCH", f"/repos/{full}", {"allow_auto_merge": want})
            self.change(
                full,
                "general",
                f"allow_auto_merge: {repo.get('allow_auto_merge')} -> {want}"
                + ("" if want else " (no required-check gate)"),
            )

    def sweep_caches(self, repo: dict):
        full = repo["full_name"]
        caches = self.gh.paginate(
            f"/repos/{full}/actions/caches?per_page=100", key="actions_caches"
        )
        prs = {int(m.group(1)) for c in caches if (m := PULL_REF.match(c.get("ref", "")))}
        state = {}
        if prs:
            open_prs = {
                p["number"]
                for p in self.gh.paginate(f"/repos/{full}/pulls?state=open&per_page=100")
            }
            state = {n: ("open" if n in open_prs else "closed") for n in prs}
        now = dt.datetime.now(dt.UTC)
        doomed = caches_to_delete(
            caches, state, now, self.std["cache_sweep"]["tag_ref_max_age_hours"]
        )
        for c, _why in doomed:
            self.gh.write("DELETE", f"/repos/{full}/actions/caches/{c['id']}")
        if doomed:
            gb = sum(c["size_in_bytes"] for c, _ in doomed)
            self.reclaimed["caches"] += len(doomed)
            self.reclaimed["bytes"] += gb
            self.change(
                full, "cache", f"deleted {len(doomed)} unrestorable caches ({gb / 1e9:.2f} GB)"
            )

    def align_repo(self, repo: dict, profile_name: str):
        full, profile = repo["full_name"], self.std["profiles"][profile_name]
        self.guarded(full, "general", self.align_general, repo, profile)
        self.guarded(full, "general", self.align_graphql, repo, profile)
        if "labels" in self.std:
            self.guarded(full, "labels", self.align_labels, repo)
        self.guarded(full, "actions", self.align_actions, repo, profile)
        self.guarded(full, "security", self.align_security, repo, profile)
        try:
            gate = self.align_rulesets(repo, profile)
        except ApiError as e:
            self.errors.append({"scope": full, "area": "rulesets", "error": str(e)})
            gate = "other"  # unknown: leave auto-merge as it is
        self.guarded(full, "general", self.align_auto_merge, repo, gate)
        if self.sweep:
            self.guarded(full, "cache", self.sweep_caches, repo)

    # -- org level
    def align_org_caps(self, org: str, cfg: dict):
        """Org-level ceilings that cap repo values. Runs BEFORE the repo pass: an org retention cap
        below the repo target makes every repo PUT fail with 'must be between 1 and <cap>'."""
        if cfg.get("cache"):
            self._put_if_diff(
                org,
                "actions/cache/retention-limit",
                {"max_cache_retention_days": cfg["cache"]["max_cache_retention_days"]},
                skip_status=(402,),
                base="/orgs",
            )
            self._put_if_diff(
                org,
                "actions/cache/storage-limit",
                {"max_cache_size_gb": cfg["cache"]["max_cache_size_gb"]},
                skip_status=(402,),
                base="/orgs",
            )
        if cfg.get("artifact_retention_days"):
            self._put_if_diff(
                org,
                "actions/permissions/artifact-and-log-retention",
                {"days": cfg["artifact_retention_days"]},
                base="/orgs",
            )
        if cfg.get("actions"):
            # A repo cannot allow what its org forbids (409), so the org's workflow permissions go first.
            wf = self.std["profiles"]["private"]["actions"]["workflow"]
            self._put_if_diff(org, "actions/permissions/workflow", wf, base="/orgs")

    def align_org(self, org: str, cfg: dict, blocked: list[str] | None = None):
        allow = self.std["actions_allowlist"]
        if cfg.get("actions") and blocked:
            self.finding(
                org,
                "org-actions-held",
                "org Actions policy not tightened until these repos are covered: "
                + ", ".join(blocked),
            )
        if cfg.get("actions") and not blocked:
            _, cur = self.gh.get(f"/orgs/{org}/actions/permissions")
            want = {
                "enabled_repositories": "all",
                "allowed_actions": "selected",
                "sha_pinning_required": True,
            }
            if {k: cur.get(k) for k in want} != want:
                self.gh.write("PUT", f"/orgs/{org}/actions/permissions", want)
                self.change(org, "actions", f"org permissions -> {want}")
            status, sel, _ = self.gh.call(
                "GET", f"/orgs/{org}/actions/permissions/selected-actions"
            )
            cur = sel if status == 200 else {}
            if (
                cur.get("github_owned_allowed") != allow["github_owned_allowed"]
                or cur.get("verified_allowed") != allow["verified_allowed"]
                or sorted(cur.get("patterns_allowed") or []) != sorted(allow["patterns_allowed"])
            ):
                self.gh.write("PUT", f"/orgs/{org}/actions/permissions/selected-actions", allow)
                self.change(org, "actions", "org selected-actions allowlist")
        if cfg.get("fork_pr_contributor_approval"):
            self._put_if_diff(
                org,
                "actions/permissions/fork-pr-contributor-approval",
                {"approval_policy": cfg["fork_pr_contributor_approval"]},
                base="/orgs",
            )
        csc = cfg.get("code_security_configuration")
        if csc:
            _, confs = self.gh.get(f"/orgs/{org}/code-security/configurations")
            conf = next((c for c in confs if c["name"] == csc["name"]), None)
            if conf is None:
                self.finding(
                    org, "missing", f"code security configuration '{csc['name']}' not found"
                )
            else:
                diff = {k: v for k, v in csc["set"].items() if conf.get(k) != v}
                if diff:
                    self.gh.write(
                        "PATCH", f"/orgs/{org}/code-security/configurations/{conf['id']}", diff
                    )
                    self.change(
                        org, "security", f"code security configuration '{csc['name']}': {diff}"
                    )


# ---------------------------------------------------------------- entry point


def list_repos(gh: GitHub, owner: str, kind: str) -> list[dict]:
    if gh.token.startswith(
        "ghs_"
    ):  # GitHub App installation token: list what the installation covers
        repos = gh.paginate("/installation/repositories?per_page=100", key="repositories")
    elif kind == "user":
        repos = gh.paginate("/user/repos?affiliation=owner&per_page=100")
    else:
        repos = gh.paginate(f"/orgs/{owner}/repos?type=all&per_page=100")
    return [r for r in repos if r["owner"]["login"] == owner]


def token_for(owner: str) -> str:
    """GITHUB_TOKEN_<OWNER> (e.g. GITHUB_TOKEN_BROTEK_SOLUTIONS), else GITHUB_TOKEN, else `gh auth token`.

    Per-owner tokens exist because a GitHub App installation token is scoped to one owner, and an
    App's rate limit is its own rather than the shared per-user one."""
    env = "GITHUB_TOKEN_" + re.sub(r"[^A-Z0-9]", "_", owner.upper())
    tok = os.environ.get(env) or os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    return subprocess.run(
        ["gh", "auth", "token"], capture_output=True, text=True, check=True
    ).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--standard",
        help="read a complete standard from this path (default: repo-settings-standard.json)",
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="report changes without writing to GitHub"
    )
    ap.add_argument("--owner", action="append", help="limit to an owner (repeatable)")
    ap.add_argument("--repo", action="append", help="limit to owner/name (repeatable)")
    ap.add_argument(
        "--migrate-labels",
        action="store_true",
        help="allow label renames and deletions; requires one --repo and an explicit --standard",
    )
    ap.add_argument("--no-org", action="store_true", help="skip the org-level pass")
    ap.add_argument("--no-cache-sweep", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument(
        "--state-dir",
        default=os.path.expanduser("~/.cache/align-repo-settings"),
        help="where the workflow-blob cache lives between runs",
    )
    args = ap.parse_args()
    if args.migrate_labels and (
        not args.standard
        or len(args.repo or []) != 1
        or args.owner
        or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo[0])
    ):
        ap.error(
            "--migrate-labels requires one --repo (owner/name) and an explicit --standard, without --owner"
        )

    standard_path = args.standard or os.path.join(HERE, "repo-settings-standard.json")
    with open(standard_path, encoding="utf-8") as fh:
        std = json.load(fh)
    try:
        validate_standard(std)
    except ValueError as e:
        print(f"invalid standard {standard_path}: {e}", file=sys.stderr)
        return 2
    if args.migrate_labels and args.repo[0].split("/", 1)[0] not in std["owners"]:
        ap.error("--migrate-labels requires a repository under an owner in the standard")
    os.makedirs(args.state_dir, exist_ok=True)
    blob_path = os.path.join(args.state_dir, "workflow-blobs.json")
    try:
        with open(blob_path) as fh:
            blob_cache = json.load(fh)
    except OSError, json.JSONDecodeError:
        blob_cache = {}
    seen_path = os.path.join(args.state_dir, "findings-seen.json")
    try:
        with open(seen_path) as fh:
            seen = set(json.load(fh))
    except OSError, json.JSONDecodeError:
        seen = set()

    owners = args.owner or list(std["owners"])
    if args.repo:
        owners = sorted({r.split("/")[0] for r in args.repo})
    changes, findings, errors, calls = [], [], [], 0
    reclaimed = {"caches": 0, "bytes": 0}
    total = 0
    for o in owners:
        gh = GitHub(token_for(o), args.dry_run)
        al = Aligner(
            gh,
            std,
            sweep=not args.no_cache_sweep,
            blob_cache=blob_cache,
            migrate_labels=args.migrate_labels,
            known_findings=seen,
        )
        kind = std["owners"][o]["kind"]
        plans = {}
        try:
            if kind == "org":
                plans[o] = (gh.get(f"/orgs/{o}")[1].get("plan") or {}).get("name")
                if not args.no_org and not args.repo and o in std.get("orgs", {}):
                    al.guarded(o, "org", al.align_org_caps, o, std["orgs"][o])
            targets = []
            for r in list_repos(gh, o, kind):
                if args.repo and r["full_name"] not in args.repo:
                    continue
                prof = classify(r, std, plans)
                if prof:
                    # listings omit security_and_analysis; the single-repo GET carries it
                    targets.append((gh.get(f"/repos/{r['full_name']}")[1], prof))
            if args.migrate_labels and (
                len(targets) != 1 or targets[0][0].get("full_name") != args.repo[0]
            ):
                raise ApiError(
                    "GET",
                    f"/repos/{args.repo[0]}",
                    200,
                    {
                        "message": "label migration needs one eligible repository; no repository writes made"
                    },
                )
            with ThreadPoolExecutor(args.workers) as ex:
                list(ex.map(lambda t, aligner=al: aligner.align_repo(*t), targets))
            total += len(targets)
            # Org pass AFTER the repos: an org-level Actions policy caps every repo, so it may only
            # tighten once every repo in the org is covered and pinned.
            if kind == "org" and not args.no_org and not args.repo and o in std.get("orgs", {}):
                blocked = sorted(
                    {
                        f["scope"]
                        for f in al.findings
                        if f["kind"] in ("actions-not-allowlisted", "actions-not-pinned")
                        and f["scope"].startswith(o + "/")
                    }
                    | {
                        e["scope"]
                        for e in al.errors
                        if e["area"] == "actions" and e["scope"].startswith(o + "/")
                    }
                )
                al.guarded(o, "org", al.align_org, o, std["orgs"][o], blocked)
        except ApiError as e:
            al.errors.append({"scope": o, "area": "listing", "error": str(e)})
        changes += al.changes
        findings += al.findings
        errors += al.errors
        reclaimed["caches"] += al.reclaimed["caches"]
        reclaimed["bytes"] += al.reclaimed["bytes"]
        calls += gh.calls

    tmp = blob_path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(blob_cache, fh)
    os.replace(tmp, blob_path)

    # Findings persist until fixed; only report the ones not seen last run, so a scheduled caller
    # can stay quiet when nothing is new. Scoped runs (--owner/--repo) and dry runs never update it.
    keys = {finding_key(f): f for f in findings}
    new_findings = [f for k, f in sorted(keys.items()) if k not in seen]
    if not args.dry_run and not args.owner and not args.repo:
        tmp = seen_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(sorted(keys), fh)
        os.replace(tmp, seen_path)
    report = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "dry_run": args.dry_run,
        "repos": total,
        "changes": sorted(changes, key=lambda c: (c["scope"], c["area"])),
        "findings": sorted(findings, key=lambda f: (f["scope"], f["kind"])),
        "new_findings": new_findings,
        "cache_reclaimed": {
            "caches": reclaimed["caches"],
            "gb": round(reclaimed["bytes"] / 1e9, 2),
        },
        "errors": errors,
        "api_calls": calls,
    }
    json.dump(report, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
