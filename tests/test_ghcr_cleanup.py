"""Offline regression tests for .github/workflows/ghcr-cleanup.yml.

Simulates the workflow's real steps (any embedded planning script against a local
GitHub Packages HTTP server, plus each dataaxiom/ghcr-cleanup-action step using
v1.3.0's filtering/untag/keep-n semantics) against offline GHCR package fixtures:
  1. Catches any retained dev or RC chart whose exact pinned image tag would be
     deleted or untagged (including images carrying both RC and main-* tags).
  2. Allows expired dev chart/edge image pairs and old RC chart/image pairs to be
     removed together cleanly.
  3. Preserves matched stable charts and images, and preserves any image digest
     that also carries a stable tag.
"""

from __future__ import annotations

import copy
import fnmatch
import http.server
import json
import os
import re
import socketserver
import subprocess
import tempfile
import threading
import unittest
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Self
from urllib.parse import parse_qs, unquote, urlparse

from gh_expr import evaluate

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ghcr-cleanup.yml"

MAX_USER_REGEX_LENGTH = 1000
UNIT_SECONDS = {
    "second": 1,
    "seconds": 1,
    "minute": 60,
    "minutes": 60,
    "hour": 3600,
    "hours": 3600,
    "day": 86400,
    "days": 86400,
    "week": 7 * 86400,
    "weeks": 7 * 86400,
    "month": 2628000,
    "months": 2628000,
    "year": 31536000,
    "years": 31536000,
}


def parse_yaml_scalar(raw: str) -> Any:
    value = raw.strip()
    if value in ("true", "false"):
        return value == "true"
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if (value.startswith("'") and value.endswith("'")) or (
        value.startswith('"') and value.endswith('"')
    ):
        quote = value[0]
        inner = value[1:-1]
        if quote == "'":
            return inner.replace("''", "'")
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return value


def parse_workflow(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parse workflow_call input defaults and all jobs from ghcr-cleanup.yml."""
    lines = path.read_text(encoding="utf-8").splitlines()
    inputs: dict[str, Any] = {}
    jobs: list[dict[str, Any]] = []

    in_inputs = False
    current_input: str | None = None
    in_jobs = False
    current_job: dict[str, Any] | None = None
    in_job_outputs = False
    in_job_matrix = False
    in_steps = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        if line == "    inputs:":
            in_inputs = True
            i += 1
            continue
        if in_inputs:
            if not line.startswith("      "):
                in_inputs = False
                current_input = None
            elif re.match(r"^      [A-Za-z0-9_-]+:$", line):
                current_input = stripped[:-1]
                inputs.setdefault(current_input, None)
                i += 1
                continue
            elif current_input and line.startswith("        default:"):
                inputs[current_input] = parse_yaml_scalar(line.split(":", 1)[1])
                i += 1
                continue

        if line == "jobs:":
            in_jobs = True
            i += 1
            continue

        if in_jobs and re.match(r"^  [A-Za-z0-9_-]+:$", line):
            current_job = {
                "id": stripped[:-1],
                "if": None,
                "outputs": {},
                "matrix": {},
                "steps": [],
            }
            jobs.append(current_job)
            in_job_outputs = False
            in_job_matrix = False
            in_steps = False
            i += 1
            continue

        if current_job is not None:
            if line == "    outputs:":
                in_job_outputs = True
                in_job_matrix = False
                in_steps = False
                i += 1
                continue
            if line == "      matrix:":
                in_job_matrix = True
                in_job_outputs = False
                in_steps = False
                i += 1
                continue
            if line == "    steps:":
                in_steps = True
                in_job_outputs = False
                in_job_matrix = False
                i += 1
                continue

            if in_job_outputs:
                if not line.startswith("      "):
                    in_job_outputs = False
                else:
                    k, v = stripped.split(":", 1)
                    current_job["outputs"][k.strip()] = parse_yaml_scalar(v)
                    i += 1
                    continue

            if in_job_matrix:
                if not line.startswith("        "):
                    in_job_matrix = False
                else:
                    k, v = stripped.split(":", 1)
                    current_job["matrix"][k.strip()] = parse_yaml_scalar(v)
                    i += 1
                    continue

            if not in_steps and re.match(r"^    if: ", line):
                current_job["if"] = parse_yaml_scalar(stripped.split(":", 1)[1])
                i += 1
                continue

            if in_steps:
                if not line.startswith("      "):
                    in_steps = False
                    continue
                if line.startswith("      - name:"):
                    step: dict[str, Any] = {
                        "name": parse_yaml_scalar(line.split(":", 1)[1]),
                        "id": None,
                        "if": None,
                        "uses": None,
                        "with": {},
                        "env": {},
                        "run": None,
                    }
                    i += 1
                    while i < len(lines):
                        sline = lines[i]
                        if sline.startswith("      - name:") or (
                            sline and not sline.startswith("      ")
                        ):
                            break
                        s_stripped = sline.strip()
                        if not s_stripped or s_stripped.startswith("#"):
                            i += 1
                            continue
                        if re.match(r"^        (id|if|uses): ", sline):
                            key, val = s_stripped.split(":", 1)
                            step[key] = parse_yaml_scalar(val)
                            i += 1
                            continue
                        if sline in ("        with:", "        env:"):
                            section = s_stripped[:-1]
                            i += 1
                            while i < len(lines):
                                sub = lines[i]
                                if not sub.strip() or sub.strip().startswith("#"):
                                    i += 1
                                    continue
                                if not sub.startswith("          "):
                                    break
                                k, v = sub.strip().split(":", 1)
                                step[section][k] = parse_yaml_scalar(v)
                                i += 1
                            continue
                        if sline == "        run: |":
                            i += 1
                            block: list[str] = []
                            while i < len(lines):
                                rline = lines[i]
                                if rline and not rline.startswith("          "):
                                    break
                                block.append(rline[10:] if len(rline) >= 10 else "")
                                i += 1
                            step["run"] = "\n".join(block) + "\n"
                            continue
                        i += 1
                    current_job["steps"].append(step)
                    continue
        i += 1

    return inputs, jobs


def parse_interval(raw: str) -> timedelta:
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*([a-zA-Z]+)", raw)
    if not matches:
        raise ValueError(f"cannot parse interval: {raw!r}")
    total_seconds = 0.0
    for amount, unit in matches:
        factor = UNIT_SECONDS.get(unit.lower())
        if factor is None:
            raise ValueError(f"unsupported interval unit {unit!r} in {raw!r}")
        total_seconds += float(amount) * factor
    return timedelta(seconds=total_seconds)


def resolve_value(val: Any, context: dict[str, Any]) -> Any:
    if not isinstance(val, str) or "${{" not in val:
        return val
    stripped = val.strip()
    if stripped.startswith("${{") and stripped.endswith("}}") and stripped.count("${{") == 1:
        return evaluate(stripped, context)
    return re.sub(r"\$\{\{.*?\}\}", lambda m: str(evaluate(m.group(0), context)), val)


def parse_ts(raw: str) -> datetime:
    return datetime.fromisoformat(raw.removesuffix("Z") + "+00:00" if raw.endswith("Z") else raw)


def wildcard_to_regex(pattern: str) -> re.Pattern[str]:
    # Wildcard matching covers whole string; commas split multiple patterns.
    return re.compile("^" + fnmatch.translate(pattern).rstrip(r"\Z") + "$")


def make_matcher(pattern_str: str, use_regex: bool, source: str) -> Any:
    if use_regex:
        if len(pattern_str) > MAX_USER_REGEX_LENGTH:
            raise AssertionError(
                f"{source}: regex pattern exceeds {MAX_USER_REGEX_LENGTH} chars ({len(pattern_str)})"
            )
        compiled = re.compile(pattern_str)
        return lambda value: bool(compiled.search(value))
    patterns = [p.strip() for p in pattern_str.split(",") if p.strip()]
    matchers = [wildcard_to_regex(p) for p in patterns]
    return lambda value: any(m.match(value) for m in matchers)


@dataclass
class RegistryState:
    owner: str
    owner_type: str  # "User" or "Organization"
    packages: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def clone(self) -> RegistryState:
        return RegistryState(
            owner=self.owner,
            owner_type=self.owner_type,
            packages=copy.deepcopy(self.packages),
        )

    def tag_map(self, package: str) -> dict[str, dict[str, Any]]:
        mapping: dict[str, dict[str, Any]] = {}
        for ver in self.packages.get(package, []):
            for tag in ver["metadata"]["container"]["tags"]:
                mapping[tag] = ver
        return mapping


class PackagesHTTPServer:
    """Minimal offline GitHub Packages REST API server with Link pagination."""

    def __init__(self, state: RegistryState, per_page_cap: int = 100) -> None:
        self.state = state
        self.per_page_cap = per_page_cap
        self.requests: list[str] = []
        self._server: socketserver.TCPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> Self:
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                parent.requests.append(self.path)
                parsed = urlparse(self.path)
                path = parsed.path

                if path == f"/users/{parent.state.owner}":
                    body = json.dumps(
                        {"login": parent.state.owner, "type": parent.state.owner_type}
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                expected_prefix = (
                    f"/users/{parent.state.owner}/packages/container/"
                    if parent.state.owner_type == "User"
                    else f"/orgs/{parent.state.owner}/packages/container/"
                )
                if path.startswith(expected_prefix) and path.endswith("/versions"):
                    encoded_pkg = path[len(expected_prefix) : -len("/versions")]
                    pkg_name = unquote(encoded_pkg)
                    versions = parent.state.packages.get(pkg_name)
                    if versions is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    qs = parse_qs(parsed.query)
                    per_page = min(int(qs.get("per_page", ["100"])[0]), parent.per_page_cap)
                    page = int(qs.get("page", ["1"])[0])
                    start = (page - 1) * per_page
                    end = start + per_page
                    slice_versions = versions[start:end]
                    total_pages = max(1, (len(versions) + per_page - 1) // per_page)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    if page < total_pages:
                        next_url = (
                            f"{parent.base_url}{path}?state=active&per_page={per_page}"
                            f"&page={page + 1}"
                        )
                        last_url = (
                            f"{parent.base_url}{path}?state=active&per_page={per_page}"
                            f"&page={total_pages}"
                        )
                        self.send_header(
                            "Link", f'<{next_url}>; rel="next", <{last_url}>; rel="last"'
                        )
                    body = json.dumps(slice_versions).encode("utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                self.send_response(404)
                self.end_headers()

        class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
            allow_reuse_address = True

        self._server = ReusableTCPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()


def simulate_ghcr_cleanup_step(
    state: RegistryState,
    step_with: dict[str, Any],
    now: datetime,
) -> None:
    """Simulate dataaxiom/ghcr-cleanup-action v1.3.0 against RegistryState."""
    if bool(step_with.get("dry-run", False)):
        return

    packages = [p.strip() for p in str(step_with["packages"]).split(",") if p.strip()]
    use_regex = bool(step_with.get("use-regex", False))
    delete_tags_raw = step_with.get("delete-tags") or ""
    exclude_tags_raw = step_with.get("exclude-tags") or ""
    older_than_raw = step_with.get("older-than") or ""
    keep_n_tagged = step_with.get("keep-n-tagged")
    keep_n_untagged = step_with.get("keep-n-untagged")
    delete_untagged = step_with.get("delete-untagged")
    if (
        not delete_tags_raw
        and keep_n_tagged is None
        and keep_n_untagged is None
        and delete_untagged is None
    ):
        delete_untagged = True

    exclude_match = (
        make_matcher(str(exclude_tags_raw), use_regex, "exclude-tags") if exclude_tags_raw else None
    )
    delete_match = (
        make_matcher(str(delete_tags_raw), use_regex, "delete-tags") if delete_tags_raw else None
    )
    cutoff = now - parse_interval(str(older_than_raw)) if older_than_raw else None

    for pkg in packages:
        versions = state.packages.get(pkg, [])
        # filterSet holds digests eligible for pruning after exclude-tags and older-than.
        filter_set: set[str] = {v["name"] for v in versions}
        by_digest = {v["name"]: v for v in versions}

        if exclude_match is not None:
            for digest, ver in by_digest.items():
                if exclude_match(digest) or any(
                    exclude_match(t) for t in ver["metadata"]["container"]["tags"]
                ):
                    filter_set.discard(digest)

        if cutoff is not None:
            for digest in list(filter_set):
                ver = by_digest[digest]
                if parse_ts(ver["updated_at"]) >= cutoff:
                    filter_set.discard(digest)

        delete_set: set[str] = set()

        if delete_match is not None:
            # Determine keep-n-tagged protection set if keep-n-tagged is configured.
            protected_by_keep_n: set[str] = set()
            if keep_n_tagged is not None:
                candidates = [
                    by_digest[d]
                    for d in filter_set
                    if any(delete_match(t) for t in by_digest[d]["metadata"]["container"]["tags"])
                ]
                candidates.sort(key=lambda v: parse_ts(v["updated_at"]), reverse=True)
                protected_by_keep_n = {v["name"] for v in candidates[: int(keep_n_tagged)]}

            for digest in list(filter_set):
                ver = by_digest[digest]
                tags = list(ver["metadata"]["container"]["tags"])
                matched = [t for t in tags if delete_match(t)]
                if not matched:
                    continue
                if len(tags) > 1:
                    if digest in protected_by_keep_n:
                        continue
                    # performUntagging strips up to len(tags) - 1 matched tags, then reloads.
                    untaggable = matched[: max(0, len(tags) - 1)]
                    ver["metadata"]["container"]["tags"] = [t for t in tags if t not in untaggable]
                    if (
                        len(ver["metadata"]["container"]["tags"]) == 1
                        and delete_match(ver["metadata"]["container"]["tags"][0])
                        and keep_n_tagged is None
                    ):
                        delete_set.add(digest)
                        filter_set.discard(digest)
                elif keep_n_tagged is None:
                    delete_set.add(digest)
                    filter_set.discard(digest)

        if keep_n_tagged is not None:
            if delete_match is not None:
                candidates = [
                    by_digest[d]
                    for d in filter_set
                    if any(delete_match(t) for t in by_digest[d]["metadata"]["container"]["tags"])
                ]
            else:
                candidates = [
                    by_digest[d]
                    for d in filter_set
                    if by_digest[d]["metadata"]["container"]["tags"]
                ]
            candidates.sort(key=lambda v: parse_ts(v["updated_at"]), reverse=True)
            for ver in candidates[int(keep_n_tagged) :]:
                delete_set.add(ver["name"])
                filter_set.discard(ver["name"])

        untagged = [
            by_digest[d] for d in filter_set if not by_digest[d]["metadata"]["container"]["tags"]
        ]
        if keep_n_untagged is not None:
            untagged.sort(key=lambda v: parse_ts(v["updated_at"]), reverse=True)
            for ver in untagged[int(keep_n_untagged) :]:
                delete_set.add(ver["name"])
        elif delete_untagged:
            for ver in untagged:
                delete_set.add(ver["name"])

        if delete_set:
            state.packages[pkg] = [v for v in versions if v["name"] not in delete_set]


def run_job_steps(
    steps: list[dict[str, Any]],
    context: dict[str, Any],
    working: RegistryState,
    now: datetime,
    step_outputs: dict[str, dict[str, str]],
) -> None:
    for step in steps:
        if step["if"] is not None and not evaluate(step["if"], context):
            continue

        if step["run"] is not None:
            with tempfile.NamedTemporaryFile("w+", encoding="utf-8", delete=False) as out_file:
                out_path = Path(out_file.name)
            try:
                env = dict(os.environ)
                for k, v in step["env"].items():
                    env[k] = str(resolve_value(v, context))
                env["GITHUB_OUTPUT"] = str(out_path)
                proc = subprocess.run(
                    ["bash", "-euo", "pipefail", "-c", step["run"]],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if proc.returncode != 0:
                    raise AssertionError(
                        f"step {step['name']!r} failed ({proc.returncode}):\n"
                        f"{proc.stdout}\n{proc.stderr}"
                    )
                outputs: dict[str, str] = {}
                for line in out_path.read_text(encoding="utf-8").splitlines():
                    if "=" in line:
                        ok, ov = line.split("=", 1)
                        outputs[ok] = ov
                        if step["id"]:
                            context[f"steps.{step['id']}.outputs.{ok}"] = ov
                if step["id"]:
                    step_outputs[step["id"]] = outputs
            finally:
                out_path.unlink(missing_ok=True)
            continue

        if step["uses"] and "dataaxiom/ghcr-cleanup-action" in step["uses"]:
            resolved_with = {k: resolve_value(v, context) for k, v in step["with"].items()}
            simulate_ghcr_cleanup_step(working, resolved_with, now)


def run_workflow(
    state: RegistryState,
    *,
    packages: str,
    now: datetime,
    dry_run: bool = False,
    overrides: dict[str, Any] | None = None,
    per_page_cap: int = 100,
) -> tuple[RegistryState, dict[str, dict[str, str]]]:
    """Execute ghcr-cleanup.yml jobs and matrix legs against an offline RegistryState."""
    defaults, jobs = parse_workflow(WORKFLOW)
    inputs = dict(defaults)
    inputs["packages"] = packages
    inputs["dry-run"] = dry_run
    if overrides:
        inputs.update(overrides)

    base_context: dict[str, Any] = {f"inputs.{k}": v for k, v in inputs.items() if v is not None}
    base_context["github.repository_owner"] = state.owner
    base_context["github.token"] = "offline-test-token"

    step_outputs: dict[str, dict[str, str]] = {}
    working = state.clone()

    with PackagesHTTPServer(working, per_page_cap=per_page_cap) as server:
        base_context["github.api_url"] = server.base_url
        for job in jobs:
            if job["if"] is not None and not evaluate(job["if"], base_context):
                continue

            if job["matrix"]:
                matrix_items: list[dict[str, Any]] = [{}]
                for key, raw_expr in job["matrix"].items():
                    values = resolve_value(raw_expr, base_context)
                    matrix_items = [{**item, key: val} for item in matrix_items for val in values]
                for item in matrix_items:
                    leg_context = dict(base_context)
                    for key, val in item.items():
                        if isinstance(val, dict):
                            for field_name, field_val in val.items():
                                leg_context[f"matrix.{key}.{field_name}"] = field_val
                        else:
                            leg_context[f"matrix.{key}"] = val
                    run_job_steps(job["steps"], leg_context, working, now, step_outputs)
            else:
                job_context = dict(base_context)
                run_job_steps(job["steps"], job_context, working, now, step_outputs)
                for out_name, out_expr in job["outputs"].items():
                    base_context[f"needs.{job['id']}.outputs.{out_name}"] = resolve_value(
                        out_expr, job_context
                    )

    return working, step_outputs


def expected_image_tag_for_chart(chart_tag: str) -> str | None:
    if m := re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-main\.(?:t\d+\.g|g)?([0-9a-f]+)", chart_tag):
        return f"main-{m.group(1)}"
    if re.fullmatch(r".*-rc\.[0-9]+", chart_tag):
        return chart_tag
    if re.fullmatch(r"v?[0-9.]+", chart_tag):
        return chart_tag.lstrip("v")
    return None


def find_retention_violations(
    before: RegistryState,
    after: RegistryState,
    *,
    chart_pkg: str,
    image_pkg: str,
    protected_pattern: str = r"^(latest|main|artifacthub\.io|v?[0-9.]+)$",
) -> list[str]:
    """Return human-readable violations for dangling pins or broken stable protections."""
    violations: list[str] = []
    protected_re = re.compile(protected_pattern)

    before_images = before.tag_map(image_pkg)
    after_images = after.tag_map(image_pkg)
    after_charts = after.tag_map(chart_pkg)

    # 1. No retained chart may lose an exact pinned image tag that existed before cleanup.
    for chart_tag in sorted(after_charts):
        pinned = expected_image_tag_for_chart(chart_tag)
        if pinned and pinned in before_images and pinned not in after_images:
            violations.append(
                f"retained chart {chart_pkg}:{chart_tag} lost pinned image {image_pkg}:{pinned}"
            )

    # 2. Every stable chart and every stable-tagged image version must be preserved in full.
    for chart_tag in sorted(before.tag_map(chart_pkg)):
        if protected_re.search(chart_tag) and chart_tag not in after_charts:
            violations.append(f"stable chart {chart_pkg}:{chart_tag} was deleted")

    after_by_digest = {v["name"]: v for v in after.packages.get(image_pkg, [])}
    for ver in before.packages.get(image_pkg, []):
        tags = ver["metadata"]["container"]["tags"]
        if any(protected_re.search(t) for t in tags):
            surviving = after_by_digest.get(ver["name"])
            if surviving is None:
                violations.append(
                    f"stable-tagged image {image_pkg}@{ver['name']} ({tags}) was deleted"
                )
            else:
                missing_tags = set(tags) - set(surviving["metadata"]["container"]["tags"])
                if missing_tags:
                    violations.append(
                        f"stable-tagged image {image_pkg}@{ver['name']} lost tags {sorted(missing_tags)}"
                    )

    return violations


def version(
    vid: int,
    digest: str,
    tags: list[str],
    *,
    now: datetime,
    age: timedelta,
) -> dict[str, Any]:
    return {
        "id": vid,
        "name": digest,
        "updated_at": (now - age).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metadata": {"container": {"tags": list(tags)}},
    }


def sha256_digest(seed: str) -> str:
    return "sha256:" + (seed * 64)[:64]


class GhcrCleanupRetentionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.NOW = datetime.now(UTC).replace(microsecond=0)

    def test_dev_chart_and_edge_image_retention_aligns_and_removes_expired_pairs(self) -> None:
        state = RegistryState(
            owner="example-owner",
            owner_type="User",
            packages={
                "app": [
                    # Expired 10d edge image: must be deleted together with its 10d dev chart.
                    version(
                        1,
                        sha256_digest("1"),
                        ["main-aaaa11111111"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    # Fresh 3d edge image: must survive alongside its 3d dev chart.
                    version(
                        2,
                        sha256_digest("2"),
                        ["main-bbbb22222222"],
                        now=self.NOW,
                        age=timedelta(days=3),
                    ),
                    # Skewed 7d boundary: image is 7d+5m old while dev chart is 7d-5m old.
                    version(
                        3,
                        sha256_digest("3"),
                        ["main-cccc33333333"],
                        now=self.NOW,
                        age=timedelta(days=7, minutes=5),
                    ),
                    # Multi-tagged 10d digest (edge + retained RC): edge tag untags cleanly, RC stays.
                    version(
                        4,
                        sha256_digest("4"),
                        ["main-dddd44444444", "5.0.1-rc.22"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                ],
                "charts/app": [
                    version(
                        101,
                        sha256_digest("a"),
                        ["0.0.0-main.t1700000001.gaaaa11111111"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        102,
                        sha256_digest("b"),
                        ["0.0.0-main.t1700000002.gbbbb22222222"],
                        now=self.NOW,
                        age=timedelta(days=3),
                    ),
                    version(
                        103,
                        sha256_digest("c"),
                        ["0.0.0-main.t1700000003.gcccc33333333"],
                        now=self.NOW,
                        age=timedelta(days=6, hours=23, minutes=55),
                    ),
                    version(
                        104,
                        sha256_digest("d"),
                        ["0.0.0-main.t1700000004.gdddd44444444"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        105,
                        sha256_digest("e"),
                        ["5.0.1-rc.22"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                ],
            },
        )

        after, _ = run_workflow(state, packages="app,charts/app", now=self.NOW)
        violations = find_retention_violations(
            state, after, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")

        chart_tags = set(after.tag_map("charts/app"))
        image_tags = set(after.tag_map("app"))
        # 10-day dev chart/image pair removed together cleanly.
        self.assertNotIn("0.0.0-main.t1700000001.gaaaa11111111", chart_tags)
        self.assertNotIn("main-aaaa11111111", image_tags)
        self.assertNotIn("0.0.0-main.t1700000004.gdddd44444444", chart_tags)
        self.assertNotIn("main-dddd44444444", image_tags)
        # 3-day and boundary-skewed dev charts + pinned images retained.
        self.assertIn("0.0.0-main.t1700000002.gbbbb22222222", chart_tags)
        self.assertIn("main-bbbb22222222", image_tags)
        self.assertIn("0.0.0-main.t1700000003.gcccc33333333", chart_tags)
        self.assertIn("main-cccc33333333", image_tags)
        # Retained RC tag on the formerly multi-tagged digest remains intact.
        self.assertIn("5.0.1-rc.22", chart_tags)
        self.assertIn("5.0.1-rc.22", image_tags)

    def test_rc_chart_and_image_same_tag_prune_and_multi_tagged_rc_main(self) -> None:
        image_versions: list[dict[str, Any]] = []
        chart_versions: list[dict[str, Any]] = []

        # 12 RCs in charts/app (5.0.1-rc.20 .. 5.0.1-rc.31): newest 10 are rc.22 .. rc.31.
        for idx, rc_num in enumerate(range(20, 32)):
            age = timedelta(days=12 - idx)
            chart_versions.append(
                version(
                    200 + rc_num,
                    sha256_digest(f"{rc_num:02x}"),
                    [f"5.0.1-rc.{rc_num}"],
                    now=self.NOW,
                    age=age,
                )
            )
            tags = [f"5.0.1-rc.{rc_num}"]
            if rc_num == 20:
                # Expired 12d RC carrying both RC and main-* tags + matching 12d dev chart.
                tags.append("main-202020202020")
                chart_versions.append(
                    version(
                        320,
                        sha256_digest("d2"),
                        ["0.0.0-main.t1700000020.g202020202020"],
                        now=self.NOW,
                        age=age,
                    )
                )
            elif rc_num == 21:
                # Pruned RC (outside top 10) whose digest ALSO carries a fresh 2d main-* tag.
                tags.append("main-212121212121")
                image_versions.append(
                    version(
                        rc_num,
                        sha256_digest(f"a{rc_num:02x}"),
                        tags,
                        now=self.NOW,
                        age=timedelta(days=2),
                    )
                )
                chart_versions.append(
                    version(
                        321,
                        sha256_digest("d3"),
                        ["0.0.0-main.t1700000021.g212121212121"],
                        now=self.NOW,
                        age=timedelta(days=2),
                    )
                )
                continue
            elif rc_num == 22:
                # Retained RC (10th newest chart RC) carrying both RC and expired main-* tags.
                tags.append("main-222222222222")
            image_versions.append(
                version(rc_num, sha256_digest(f"a{rc_num:02x}"), tags, now=self.NOW, age=age)
            )

        # Two newer image-only RCs (e.g. chart publish failed) shift independent keep-n-tagged: 10
        # so an uncoordinated image prune would drop 5.0.1-rc.22 and 5.0.1-rc.23.
        for extra_idx, rc_num in enumerate((32, 33), start=1):
            image_versions.append(
                version(
                    rc_num,
                    sha256_digest(f"b{rc_num:02x}"),
                    [f"5.0.1-rc.{rc_num}"],
                    now=self.NOW,
                    age=timedelta(hours=12 - extra_idx),
                )
            )

        state = RegistryState(
            owner="example-owner",
            owner_type="User",
            packages={"app": image_versions, "charts/app": chart_versions},
        )

        after, _ = run_workflow(state, packages="app,charts/app", now=self.NOW)
        violations = find_retention_violations(
            state, after, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")

        chart_tags = set(after.tag_map("charts/app"))
        image_tags = set(after.tag_map("app"))
        # Kept RCs match on charts and images (including rc.22 with former main-* tag, and rc.23).
        for rc_num in range(22, 32):
            self.assertIn(f"5.0.1-rc.{rc_num}", chart_tags)
            self.assertIn(f"5.0.1-rc.{rc_num}", image_tags)
        self.assertNotIn("main-222222222222", image_tags)

        # Pruned rc.20 pair (chart + RC image + expired dev chart/main-*) removed together cleanly.
        self.assertNotIn("5.0.1-rc.20", chart_tags)
        self.assertNotIn("5.0.1-rc.20", image_tags)
        self.assertNotIn("0.0.0-main.t1700000020.g202020202020", chart_tags)
        self.assertNotIn("main-202020202020", image_tags)

        # Pruned rc.21 removed from both chart and image, while its fresh 2d main-* stays for 2d dev chart.
        self.assertNotIn("5.0.1-rc.21", chart_tags)
        self.assertNotIn("5.0.1-rc.21", image_tags)
        self.assertIn("0.0.0-main.t1700000021.g212121212121", chart_tags)
        self.assertIn("main-212121212121", image_tags)

    def test_preserves_stable_charts_images_and_stable_tagged_multitag_versions(self) -> None:
        versions_img = [
            version(
                1,
                sha256_digest("50"),
                ["5.0.0", "5.0", "5"],
                now=self.NOW,
                age=timedelta(days=90),
            ),
            # Digest carrying BOTH stable tags and old edge/RC tags must be preserved intact.
            version(
                2,
                sha256_digest("51"),
                ["5.0.1", "5.0", "5", "latest", "main-501501501501", "5.0.1-rc.10"],
                now=self.NOW,
                age=timedelta(days=40),
            ),
            # Moving main pointer carrying main + old sha tag must be preserved.
            version(
                3,
                sha256_digest("52"),
                ["main", "main-999999999999"],
                now=self.NOW,
                age=timedelta(days=20),
            ),
        ]
        versions_chart = [
            version(101, sha256_digest("c0"), ["5.0.0"], now=self.NOW, age=timedelta(days=90)),
            version(102, sha256_digest("c1"), ["5.0.1"], now=self.NOW, age=timedelta(days=40)),
            version(
                103, sha256_digest("c2"), ["5.0.1-rc.10"], now=self.NOW, age=timedelta(days=40)
            ),
        ]
        # Add 10 newer RCs so 5.0.1-rc.10 is outside keep-n-rc=10.
        for i in range(11, 21):
            age = timedelta(days=21 - i)
            versions_img.append(
                version(10 + i, sha256_digest(f"e{i}"), [f"5.0.2-rc.{i}"], now=self.NOW, age=age)
            )
            versions_chart.append(
                version(110 + i, sha256_digest(f"f{i}"), [f"5.0.2-rc.{i}"], now=self.NOW, age=age)
            )

        state = RegistryState(
            owner="example-org",
            owner_type="Organization",
            packages={"app": versions_img, "charts/app": versions_chart},
        )

        after, _ = run_workflow(state, packages="app,charts/app", now=self.NOW, per_page_cap=5)
        violations = find_retention_violations(
            state, after, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")

        # Separate chart 5.0.1-rc.10 was pruned, while stable 5.0.0 / 5.0.1 and the multi-tagged
        # image digest (5.0.1 + latest + 5.0.1-rc.10 + main-501501501501) remain completely intact.
        self.assertNotIn("5.0.1-rc.10", after.tag_map("charts/app"))
        self.assertIn("5.0.0", after.tag_map("charts/app"))
        self.assertIn("5.0.1", after.tag_map("charts/app"))
        stable_digest = sha256_digest("51")
        surviving_stable = next(v for v in after.packages["app"] if v["name"] == stable_digest)
        self.assertEqual(
            set(surviving_stable["metadata"]["container"]["tags"]),
            {"5.0.1", "5.0", "5", "latest", "main-501501501501", "5.0.1-rc.10"},
        )
        self.assertIn("main", after.tag_map("app"))
        self.assertIn("main-999999999999", after.tag_map("app"))

    def test_dangling_pin_detector_catches_and_allows_expected_cases(self) -> None:
        before = RegistryState(
            owner="example-owner",
            owner_type="User",
            packages={
                "app": [
                    version(
                        1,
                        sha256_digest("1"),
                        ["main-1111aaaa"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        2,
                        sha256_digest("2"),
                        ["5.0.1-rc.22", "main-2222bbbb"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        3,
                        sha256_digest("3"),
                        ["5.0.0", "latest"],
                        now=self.NOW,
                        age=timedelta(days=30),
                    ),
                ],
                "charts/app": [
                    version(
                        11,
                        sha256_digest("a"),
                        ["0.0.0-main.t1.g1111aaaa"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        12,
                        sha256_digest("b"),
                        ["5.0.1-rc.22"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        13, sha256_digest("c"), ["5.0.0"], now=self.NOW, age=timedelta(days=30)
                    ),
                ],
            },
        )

        # 1. Catch dev/RC chart whose pinned image (including RC+main-* digest) was deleted.
        dangling = before.clone()
        dangling.packages["app"] = [dangling.packages["app"][2]]  # only stable image survived
        caught = find_retention_violations(
            before, dangling, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(len(caught), 2)
        self.assertIn("0.0.0-main.t1.g1111aaaa", caught[0])
        self.assertIn("5.0.1-rc.22", caught[1])

        # 2. Allow chart/image pair removed together cleanly while preserving stable pair.
        clean = before.clone()
        clean.packages["app"] = [clean.packages["app"][2]]
        clean.packages["charts/app"] = [clean.packages["charts/app"][2]]
        self.assertEqual(
            find_retention_violations(before, clean, chart_pkg="charts/app", image_pkg="app"),
            [],
        )

    def test_image_only_packages_and_many_retained_rcs_avoid_regex_limit(self) -> None:
        # Image-only packages continue to retain keep-n-rc and prune >7d edge images.
        img_only = RegistryState(
            owner="example-owner",
            owner_type="User",
            packages={
                "app": [
                    version(
                        1,
                        sha256_digest("1"),
                        ["main-aaaa1111"],
                        now=self.NOW,
                        age=timedelta(days=10),
                    ),
                    version(
                        2,
                        sha256_digest("2"),
                        ["main-bbbb2222"],
                        now=self.NOW,
                        age=timedelta(days=3),
                    ),
                    *[
                        version(
                            10 + i,
                            sha256_digest(f"c{i:02x}"),
                            [f"1.0.0-rc.{i}"],
                            now=self.NOW,
                            age=timedelta(days=20 - i),
                        )
                        for i in range(1, 15)
                    ],
                ]
            },
        )
        after_img, _ = run_workflow(img_only, packages="app", now=self.NOW)
        self.assertNotIn("main-aaaa1111", after_img.tag_map("app"))
        self.assertIn("main-bbbb2222", after_img.tag_map("app"))
        self.assertNotIn("1.0.0-rc.4", after_img.tag_map("app"))
        self.assertIn("1.0.0-rc.5", after_img.tag_map("app"))

        # Large keep-n-rc (>60 tags, >1000 regex chars) stays aligned without hitting regex cap.
        large_state = RegistryState(
            owner="example-org",
            owner_type="Organization",
            packages={
                "app": [
                    version(
                        i,
                        sha256_digest(f"d{i:02x}"),
                        [f"6.0.0-rc.{i}"],
                        now=self.NOW,
                        age=timedelta(days=80 - i),
                    )
                    for i in range(1, 75)
                ],
                "charts/app": [
                    version(
                        200 + i,
                        sha256_digest(f"e{i:02x}"),
                        [f"6.0.0-rc.{i}"],
                        now=self.NOW,
                        age=timedelta(days=80 - i),
                    )
                    for i in range(1, 71)
                ],
            },
        )
        after_large, _ = run_workflow(
            large_state,
            packages="app,charts/app",
            now=self.NOW,
            overrides={"keep-n-rc": 65},
            per_page_cap=20,
        )
        violations = find_retention_violations(
            large_state, after_large, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")
        self.assertNotIn("6.0.0-rc.5", after_large.tag_map("charts/app"))
        self.assertNotIn("6.0.0-rc.5", after_large.tag_map("app"))
        self.assertIn("6.0.0-rc.6", after_large.tag_map("charts/app"))
        self.assertIn("6.0.0-rc.6", after_large.tag_map("app"))

    def test_unmatched_image_keeps_independent_rc_and_edge_retention_next_to_matched_chart(
        self,
    ) -> None:
        state = RegistryState(
            owner="example-owner",
            owner_type="User",
            packages={
                "app": [
                    version(
                        1, sha256_digest("1"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        2, sha256_digest("2"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)
                    ),
                    version(
                        3,
                        sha256_digest("3"),
                        ["main-cccc33333333"],
                        now=self.NOW,
                        age=timedelta(days=7, minutes=5),
                    ),
                ],
                "worker": [
                    version(
                        11, sha256_digest("4"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        12,
                        sha256_digest("5"),
                        ["main-cccc33333333"],
                        now=self.NOW,
                        age=timedelta(days=7, minutes=5),
                    ),
                ],
                "charts/app": [
                    version(
                        21, sha256_digest("6"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        22, sha256_digest("7"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)
                    ),
                    version(
                        23,
                        sha256_digest("8"),
                        ["0.0.0-main.t1700000003.gcccc33333333"],
                        now=self.NOW,
                        age=timedelta(days=6, hours=23, minutes=55),
                    ),
                ],
            },
        )

        after, _ = run_workflow(
            state,
            packages="app,worker,charts/app",
            now=self.NOW,
            overrides={"keep-n-rc": 1},
        )
        violations = find_retention_violations(
            state, after, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")

        # charts/app and matched app prune 1.0.0-rc.1 together while keeping 1.0.0-rc.2.
        self.assertNotIn("1.0.0-rc.1", after.tag_map("charts/app"))
        self.assertNotIn("1.0.0-rc.1", after.tag_map("app"))
        self.assertIn("1.0.0-rc.2", after.tag_map("charts/app"))
        self.assertIn("1.0.0-rc.2", after.tag_map("app"))
        # Unmatched worker keeps its newest (and only) RC independently.
        self.assertIn("1.0.0-rc.1", after.tag_map("worker"))
        # Dev chart edge protection scopes to matched app only, not unmatched worker.
        self.assertIn("main-cccc33333333", after.tag_map("app"))
        self.assertNotIn("main-cccc33333333", after.tag_map("worker"))

    def test_multi_chart_packages_isolate_per_chart_retention_on_conflicting_tags(self) -> None:
        state = RegistryState(
            owner="example-org",
            owner_type="Organization",
            packages={
                "a": [
                    version(
                        1, sha256_digest("1"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        2, sha256_digest("2"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)
                    ),
                ],
                "charts/a": [
                    version(
                        11, sha256_digest("3"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        12, sha256_digest("4"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)
                    ),
                ],
                "b": [
                    version(
                        21, sha256_digest("5"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                ],
                "charts/b": [
                    version(
                        31, sha256_digest("6"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                ],
            },
        )

        after, _ = run_workflow(
            state,
            packages="a,charts/a,b,charts/b",
            now=self.NOW,
            overrides={"keep-n-rc": 1},
        )
        self.assertEqual(
            find_retention_violations(state, after, chart_pkg="charts/a", image_pkg="a"),
            [],
        )
        self.assertEqual(
            find_retention_violations(state, after, chart_pkg="charts/b", image_pkg="b"),
            [],
        )
        self.assertNotIn("1.0.0-rc.1", after.tag_map("charts/a"))
        self.assertNotIn("1.0.0-rc.1", after.tag_map("a"))
        self.assertIn("1.0.0-rc.2", after.tag_map("charts/a"))
        self.assertIn("1.0.0-rc.2", after.tag_map("a"))
        self.assertIn("1.0.0-rc.1", after.tag_map("charts/b"))
        self.assertIn("1.0.0-rc.1", after.tag_map("b"))

    def test_namespace_qualified_chart_matching_avoids_ambiguous_basename(self) -> None:
        base_packages = {
            "alpha/app": [
                version(1, sha256_digest("1"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)),
                version(2, sha256_digest("2"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)),
            ],
            "beta/app": [
                version(
                    11, sha256_digest("3"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                ),
            ],
            "charts/alpha/app": [
                version(
                    21, sha256_digest("4"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                ),
                version(
                    22, sha256_digest("5"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=1)
                ),
            ],
        }
        state = RegistryState(
            owner="example-org", owner_type="Organization", packages=base_packages
        )

        after, _ = run_workflow(
            state,
            packages="alpha/app,beta/app,charts/alpha/app",
            now=self.NOW,
            overrides={"keep-n-rc": 1},
        )
        self.assertEqual(
            find_retention_violations(
                state, after, chart_pkg="charts/alpha/app", image_pkg="alpha/app"
            ),
            [],
        )
        self.assertNotIn("1.0.0-rc.1", after.tag_map("charts/alpha/app"))
        self.assertNotIn("1.0.0-rc.1", after.tag_map("alpha/app"))
        self.assertIn("1.0.0-rc.2", after.tag_map("charts/alpha/app"))
        self.assertIn("1.0.0-rc.2", after.tag_map("alpha/app"))
        # beta/app shares the basename 'app' but must stay independent of charts/alpha/app.
        self.assertIn("1.0.0-rc.1", after.tag_map("beta/app"))

        # Ambiguous basename without an exact match (charts/app next to alpha/app, beta/app)
        # leaves both images independent.
        ambiguous = RegistryState(
            owner="example-org",
            owner_type="Organization",
            packages={
                "alpha/app": base_packages["alpha/app"],
                "beta/app": base_packages["beta/app"],
                "charts/app": base_packages["charts/alpha/app"],
            },
        )
        after_ambiguous, _ = run_workflow(
            ambiguous,
            packages="alpha/app,beta/app,charts/app",
            now=self.NOW,
            overrides={"keep-n-rc": 1},
        )
        self.assertNotIn("1.0.0-rc.1", after_ambiguous.tag_map("charts/app"))
        self.assertNotIn("1.0.0-rc.1", after_ambiguous.tag_map("alpha/app"))
        self.assertIn("1.0.0-rc.2", after_ambiguous.tag_map("alpha/app"))
        self.assertIn("1.0.0-rc.1", after_ambiguous.tag_map("beta/app"))

    def test_three_mutually_conflicting_chart_units_run_in_isolated_matrix_batches(self) -> None:
        state = RegistryState(
            owner="example-org",
            owner_type="Organization",
            packages={
                "a": [
                    version(
                        1, sha256_digest("1"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        2, sha256_digest("2"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=2)
                    ),
                ],
                "charts/a": [
                    version(
                        11, sha256_digest("3"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        12, sha256_digest("4"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=2)
                    ),
                ],
                "b": [
                    version(
                        21, sha256_digest("5"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                ],
                "charts/b": [
                    version(
                        31, sha256_digest("6"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                ],
                "c": [
                    version(
                        41, sha256_digest("7"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        42, sha256_digest("8"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=2)
                    ),
                    version(
                        43, sha256_digest("9"), ["1.0.0-rc.3"], now=self.NOW, age=timedelta(days=1)
                    ),
                ],
                "charts/c": [
                    version(
                        51, sha256_digest("a"), ["1.0.0-rc.1"], now=self.NOW, age=timedelta(days=5)
                    ),
                    version(
                        52, sha256_digest("b"), ["1.0.0-rc.2"], now=self.NOW, age=timedelta(days=2)
                    ),
                    version(
                        53, sha256_digest("c"), ["1.0.0-rc.3"], now=self.NOW, age=timedelta(days=1)
                    ),
                ],
            },
        )

        after, step_outputs = run_workflow(
            state,
            packages="a,charts/a,b,charts/b,c,charts/c",
            now=self.NOW,
            overrides={"keep-n-rc": 1},
        )
        batches = json.loads(step_outputs["plan"]["batches"])
        self.assertEqual(len(batches), 3)

        for pkg in ("a", "charts/a", "b", "charts/b", "c", "charts/c"):
            if pkg.startswith("charts/"):
                img = pkg[len("charts/") :]
                self.assertEqual(
                    find_retention_violations(state, after, chart_pkg=pkg, image_pkg=img),
                    [],
                )

        self.assertEqual(set(after.tag_map("a")), {"1.0.0-rc.2"})
        self.assertEqual(set(after.tag_map("charts/a")), {"1.0.0-rc.2"})
        self.assertEqual(set(after.tag_map("b")), {"1.0.0-rc.1"})
        self.assertEqual(set(after.tag_map("charts/b")), {"1.0.0-rc.1"})
        self.assertEqual(set(after.tag_map("c")), {"1.0.0-rc.3"})
        self.assertEqual(set(after.tag_map("charts/c")), {"1.0.0-rc.3"})

    def test_legacy_semver_dev_charts_pruned_and_artifacthub_metadata_preserved(self) -> None:
        state = RegistryState(
            owner="example-user",
            owner_type="User",
            packages={
                "app": [
                    version(
                        1,
                        sha256_digest("1"),
                        ["main-09cb233"],
                        now=self.NOW,
                        age=timedelta(days=30),
                    ),
                    version(
                        2,
                        sha256_digest("2"),
                        ["main-e551861"],
                        now=self.NOW,
                        age=timedelta(days=30),
                    ),
                    # Boundary-skewed image pinned by a surviving legacy dev chart.
                    version(
                        3,
                        sha256_digest("3"),
                        ["main-aabbccdd"],
                        now=self.NOW,
                        age=timedelta(days=7, minutes=5),
                    ),
                    version(
                        4,
                        sha256_digest("4"),
                        ["1.0.0", "latest"],
                        now=self.NOW,
                        age=timedelta(days=90),
                    ),
                ],
                "charts/app": [
                    version(
                        101,
                        sha256_digest("a"),
                        ["0.2.0-main.09cb233"],
                        now=self.NOW,
                        age=timedelta(days=30),
                    ),
                    version(
                        102,
                        sha256_digest("b"),
                        ["0.7.3-main.ge551861"],
                        now=self.NOW,
                        age=timedelta(days=30),
                    ),
                    version(
                        103,
                        sha256_digest("c"),
                        ["0.7.3-main.gaabbccdd"],
                        now=self.NOW,
                        age=timedelta(days=6, hours=23, minutes=55),
                    ),
                    version(
                        104,
                        sha256_digest("d"),
                        ["1.0.0"],
                        now=self.NOW,
                        age=timedelta(days=90),
                    ),
                    version(
                        105,
                        sha256_digest("e"),
                        ["artifacthub.io"],
                        now=self.NOW,
                        age=timedelta(days=90),
                    ),
                ],
            },
        )

        after, _ = run_workflow(state, packages="app,charts/app", now=self.NOW)
        violations = find_retention_violations(
            state, after, chart_pkg="charts/app", image_pkg="app"
        )
        self.assertEqual(violations, [], f"retention violations: {violations}")

        chart_tags = set(after.tag_map("charts/app"))
        image_tags = set(after.tag_map("app"))
        self.assertNotIn("0.2.0-main.09cb233", chart_tags)
        self.assertNotIn("main-09cb233", image_tags)
        self.assertNotIn("0.7.3-main.ge551861", chart_tags)
        self.assertNotIn("main-e551861", image_tags)
        self.assertIn("0.7.3-main.gaabbccdd", chart_tags)
        self.assertIn("main-aabbccdd", image_tags)
        self.assertIn("1.0.0", chart_tags)
        self.assertIn("artifacthub.io", chart_tags)
        self.assertIn("1.0.0", image_tags)


if __name__ == "__main__":
    unittest.main()
