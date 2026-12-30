"""Structural and execution tests for `.github/workflows/secret-scan.yml`.

Reads the workflow YAML with stdlib only (matching test_judge_workflows.py and
test_trivy_install.py) and executes the embedded installer and scanner shell
steps against synthetic release tarballs, fake scanner binaries, and temporary
git repositories.
"""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from typing import TypedDict


class BetterleaksCall(TypedDict):
    args: list[str]
    config: str | None
    ignore: str | None


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/secret-scan.yml"
BETTERLEAKS_INSTALL_STEP = (
    "Install verified betterleaks release"  # hygiene-allow: copied-wording step name selector
)
TRUFFLEHOG_INSTALL_STEP = (
    "Install verified TruffleHog release"  # hygiene-allow: copied-wording step name selector
)

BETTERLEAKS_VERSION = "2.0.0-rc.17"
BETTERLEAKS_SHAS = {
    "X64": "2e554ca749def84810824c96d692c212fc59a7636add7b70925ecc2ad3f9499c",
    "ARM64": "7d18a3e3b35d70f739b95062df5022b7ac3d19163cec3fd3cc5c87ae2b476b6a",
}
BETTERLEAKS_BIN_SHAS = {
    "X64": "c3c86d18e84ff8108dfc0b67f5ad7655ad57d7af680ba15ed8b588a4d94b43a3",
    "ARM64": "2f05edf405d27a38ea051536c98e8b548ed6abdc09f748b2c22db3b679ecb8ad",
}

TRUFFLEHOG_VERSION = "3.100.1"
TRUFFLEHOG_SHAS = {
    "X64": "b2460688116f29ce33f1afe16d14fef3fa3db928e74ba55a6c9fed392c60ad69",
    "ARM64": "017b4f2124199c164579caff85c07839be1c79f6e5908b0f1dd3bccc775c6452",
}
TRUFFLEHOG_BIN_SHAS = {
    "X64": "f871f3dddc9c19e70c567e142f4a9794fedba07bdc726edb74bef59fd0feeb25",
    "ARM64": "1b29b891d1f89887a43717809d524868d6be6fd7ee5fb75823a5944b32a00924",
}


def workflow_lines() -> list[str]:
    return WORKFLOW.read_text().splitlines()


def jobs_map() -> dict[str, list[str]]:
    """Return {job_id: lines} for every job under `jobs:`."""
    lines = workflow_lines()
    start = lines.index("jobs:") + 1
    jobs: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start:]:
        m = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if m:
            current = m.group(1)
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    return jobs


def job_header(job_id: str) -> list[str]:
    out: list[str] = []
    for line in jobs_map()[job_id]:
        if line.strip() == "steps:":
            break
        out.append(line)
    return out


def job_steps(job_id: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for line in jobs_map()[job_id]:
        m = re.match(r"^      - name: (.*)$", line)
        if m:
            out.append((m.group(1), []))
        elif out and (line.startswith("        ") or not line.strip()):
            out[-1][1].append(line)
    return out


def step_env(block: list[str]) -> dict[str, str]:
    env: dict[str, str] = {}
    in_env = False
    for line in block:
        if re.match(r"^        env:\s*$", line):
            in_env = True
            continue
        if in_env:
            if line and not line.startswith("          "):
                break
            m = re.match(r"^          ([A-Z0-9_]+):\s*(.*)$", line)
            if m:
                val = m.group(2).strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                env[m.group(1)] = val
    return env


def run_block(block: list[str]) -> str:
    start = next(i for i, line in enumerate(block) if re.match(r"^\s+run: \|$", line)) + 1
    body: list[str] = []
    for line in block[start:]:
        if line and not line.startswith("          "):
            break
        body.append(line[10:])
    return "\n".join(body)


def step_by_name(job_id: str, name: str) -> list[str]:
    return dict(job_steps(job_id))[name]


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return done.stdout.strip()


def init_repo(repo: Path) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("hello\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "initial")
    return git(repo, "rev-parse", "HEAD")


class SecretScanStructureTest(unittest.TestCase):
    def test_single_job_runs_both_scanners_with_one_checkout(self):
        self.assertTrue(WORKFLOW.is_file(), f"missing {WORKFLOW}")
        text = WORKFLOW.read_text()
        self.assertIn("workflow_call:", text)
        self.assertIn("\npermissions: {}\n", text)
        jobs = jobs_map()
        self.assertEqual(list(jobs.keys()), ["secret-scan"])
        header = "\n".join(job_header("secret-scan"))
        self.assertRegex(header, r"(?m)^    name: Secret scan$")
        self.assertRegex(header, r"(?m)^    timeout-minutes: 25$")
        self.assertNotRegex(header, r"(?m)^    if:", "secret-scan must not skip via job if:")
        self.assertRegex(header, r"(?m)^      contents: read$")

        steps_by_name = dict(job_steps("secret-scan"))
        checkout = "\n".join(steps_by_name["Checkout repository"])
        self.assertIn("id: checkout", checkout)

        for step_name in (BETTERLEAKS_INSTALL_STEP, TRUFFLEHOG_INSTALL_STEP):
            block = "\n".join(steps_by_name[step_name])
            self.assertIn("!cancelled()", block, step_name)
            self.assertIn("steps.checkout.outcome == 'success'", block, step_name)

        bl_scan = "\n".join(steps_by_name["Run betterleaks scan"])
        self.assertIn("!cancelled()", bl_scan)
        self.assertIn("steps.install_betterleaks.outcome == 'success'", bl_scan)

        th_scan = "\n".join(steps_by_name["Run TruffleHog scan"])
        self.assertIn("!cancelled()", th_scan)
        self.assertIn("steps.install_trufflehog.outcome == 'success'", th_scan)

    def test_inputs_match_contract(self):
        text = WORKFLOW.read_text()
        for key in (
            "runs-on:",
            "config_path:",
            "trufflehog_verify:",
            "trufflehog_exclude_detectors:",
        ):
            self.assertIn(f"      {key}", text)
        self.assertIn('default: ".betterleaks.toml"', text)
        self.assertIn("default: true", text)
        self.assertRegex(text, r"trufflehog_exclude_detectors:[\s\S]*?default:\s*(?:''|\"\")")

        th_block = step_by_name("secret-scan", "Run TruffleHog scan")
        self.assertEqual(
            step_env(th_block).get("TRUFFLEHOG_EXCLUDE_DETECTORS"),
            "${{ inputs.trufflehog_exclude_detectors }}",
        )
        self.assertNotIn("inputs.trufflehog_exclude_detectors", run_block(th_block))

    def test_checkouts_are_sha_pinned_full_depth_and_drop_credentials(self):
        checkouts = [
            block
            for _, block in job_steps("secret-scan")
            if any("uses: actions/checkout@" in line for line in block)
        ]
        self.assertEqual(len(checkouts), 1)
        body = "\n".join(checkouts[0])
        self.assertRegex(body, r"uses: actions/checkout@[0-9a-f]{40}\b")
        self.assertIn("persist-credentials: false", body)
        self.assertIn("fetch-depth: 0", body)

    def test_tool_versions_and_checksums_are_pinned(self):
        bl_env = step_env(step_by_name("secret-scan", BETTERLEAKS_INSTALL_STEP))
        self.assertEqual(bl_env["BETTERLEAKS_VERSION"], BETTERLEAKS_VERSION)
        self.assertEqual(bl_env["BETTERLEAKS_LINUX_X64_SHA256"], BETTERLEAKS_SHAS["X64"])
        self.assertEqual(bl_env["BETTERLEAKS_LINUX_ARM64_SHA256"], BETTERLEAKS_SHAS["ARM64"])
        self.assertEqual(bl_env["BETTERLEAKS_LINUX_X64_BIN_SHA256"], BETTERLEAKS_BIN_SHAS["X64"])
        self.assertEqual(
            bl_env["BETTERLEAKS_LINUX_ARM64_BIN_SHA256"], BETTERLEAKS_BIN_SHAS["ARM64"]
        )

        th_env = step_env(step_by_name("secret-scan", TRUFFLEHOG_INSTALL_STEP))
        self.assertEqual(th_env["TRUFFLEHOG_VERSION"], TRUFFLEHOG_VERSION)
        self.assertEqual(th_env["TRUFFLEHOG_LINUX_AMD64_SHA256"], TRUFFLEHOG_SHAS["X64"])
        self.assertEqual(th_env["TRUFFLEHOG_LINUX_ARM64_SHA256"], TRUFFLEHOG_SHAS["ARM64"])
        self.assertEqual(th_env["TRUFFLEHOG_LINUX_AMD64_BIN_SHA256"], TRUFFLEHOG_BIN_SHAS["X64"])
        self.assertEqual(th_env["TRUFFLEHOG_LINUX_ARM64_BIN_SHA256"], TRUFFLEHOG_BIN_SHAS["ARM64"])

        for env_map in (bl_env, th_env):
            for key, value in env_map.items():
                if key.endswith("_SHA256"):
                    self.assertRegex(value, r"^[0-9a-f]{64}$", f"{key} must be 64-hex SHA-256")


class InstallerExecutionTest(unittest.TestCase):
    def run_installer(
        self,
        *,
        job_id: str,
        step_name: str,
        tool: str,
        version: str,
        asset_name: str,
        sha_env_key: str,
        bin_sha_env_key: str,
        version_env_key: str,
        runner_os: str = "Linux",
        runner_arch: str = "X64",
        tamper: bool = False,
        prebaked_version_output: str | None = None,
        prebaked_tamper: bool = False,
        fail_curl: bool = False,
    ) -> tuple[subprocess.CompletedProcess[str], bool, bool]:
        block = step_by_name(job_id, step_name)
        script = run_block(block)
        defaults = step_env(block)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "assets"
            assets.mkdir()
            version_line = (
                prebaked_version_output
                if prebaked_version_output is not None
                else f"fixture-{tool}"
            )
            payload = f"#!/bin/sh\necho {version_line}\n".encode()
            bin_digest = hashlib.sha256(payload).hexdigest()
            archive_path = assets / asset_name
            with tarfile.open(archive_path, "w:gz") as archive:
                info = tarfile.TarInfo(tool)
                info.size = len(payload)
                info.mode = 0o755
                archive.addfile(info, io.BytesIO(payload))
            digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()

            if tamper:
                altered = f"#!/bin/sh\necho tampered-{tool}\n".encode()
                with tarfile.open(archive_path, "w:gz") as archive:
                    info = tarfile.TarInfo(tool)
                    info.size = len(altered)
                    info.mode = 0o755
                    archive.addfile(info, io.BytesIO(altered))

            fake = root / "fake"
            fake.mkdir()
            curl_marker = root / "curl-called"
            if prebaked_version_output is not None:
                prebaked_bytes = (
                    f"#!/bin/sh\necho {prebaked_version_output}\n# tampered\n".encode()
                    if prebaked_tamper
                    else payload
                )
                prebaked_path = fake / tool
                prebaked_path.write_bytes(prebaked_bytes)
                prebaked_path.chmod(0o755)
            curl_body = (
                "#!/bin/bash\ntouch \"$CURL_MARKER\"\necho 'curl should not run' >&2\nexit 99\n"
                if fail_curl
                else (
                    "#!/bin/bash\n"
                    "set -euo pipefail\n"
                    'touch "$CURL_MARKER"\n'
                    'out=""\n'
                    'url=""\n'
                    "while (($#)); do\n"
                    '  if [[ "$1" == --output ]]; then out="$2"; shift 2; else url="$1"; shift; fi\n'
                    "done\n"
                    'cp "$ASSETS/${url##*/}" "$out"\n'
                )
            )
            (fake / "curl").write_text(curl_body)
            (fake / "curl").chmod(0o755)

            env = {
                **os.environ,
                **defaults,
                version_env_key: version,
                sha_env_key: digest,
                bin_sha_env_key: bin_digest,
                "RUNNER_OS": runner_os,
                "RUNNER_ARCH": runner_arch,
                "RUNNER_TEMP": str(root),
                "ASSETS": str(assets),
                "CURL_MARKER": str(curl_marker),
                "PATH": f"{fake}:{os.environ['PATH']}",
            }
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            installed = (root / f"{tool}-bin" / tool).exists()
            return result, installed, curl_marker.exists()

    def test_betterleaks_installer_verifies_both_linux_arches(self):
        cases = (
            (
                "X64",
                f"betterleaks_{BETTERLEAKS_VERSION}_linux_x64.tar.gz",
                "BETTERLEAKS_LINUX_X64_SHA256",
                "BETTERLEAKS_LINUX_X64_BIN_SHA256",
            ),
            (
                "ARM64",
                f"betterleaks_{BETTERLEAKS_VERSION}_linux_arm64.tar.gz",
                "BETTERLEAKS_LINUX_ARM64_SHA256",
                "BETTERLEAKS_LINUX_ARM64_BIN_SHA256",
            ),
        )
        for arch, asset, sha_key, bin_sha_key in cases:
            with self.subTest(arch=arch):
                res, installed, downloaded = self.run_installer(
                    job_id="secret-scan",
                    step_name=BETTERLEAKS_INSTALL_STEP,
                    tool="betterleaks",
                    version=BETTERLEAKS_VERSION,
                    asset_name=asset,
                    sha_env_key=sha_key,
                    bin_sha_env_key=bin_sha_key,
                    version_env_key="BETTERLEAKS_VERSION",
                    runner_arch=arch,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertTrue(installed)
                self.assertTrue(downloaded)
                self.assertIn("fixture-betterleaks", res.stdout)

    def test_betterleaks_installer_reuses_verified_prebaked_and_rejects_mismatch(self):
        asset = f"betterleaks_{BETTERLEAKS_VERSION}_linux_x64.tar.gz"
        res, installed, downloaded = self.run_installer(
            job_id="secret-scan",
            step_name=BETTERLEAKS_INSTALL_STEP,
            tool="betterleaks",
            version=BETTERLEAKS_VERSION,
            asset_name=asset,
            sha_env_key="BETTERLEAKS_LINUX_X64_SHA256",
            bin_sha_env_key="BETTERLEAKS_LINUX_X64_BIN_SHA256",
            version_env_key="BETTERLEAKS_VERSION",
            prebaked_version_output=BETTERLEAKS_VERSION,
            fail_curl=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(installed)
        self.assertFalse(downloaded)

        for label, ver, tampered in (
            ("tampered-sha", BETTERLEAKS_VERSION, True),
            ("wrong-version", "0.0.1", False),
        ):
            with self.subTest(case=label):
                res, installed, downloaded = self.run_installer(
                    job_id="secret-scan",
                    step_name=BETTERLEAKS_INSTALL_STEP,
                    tool="betterleaks",
                    version=BETTERLEAKS_VERSION,
                    asset_name=asset,
                    sha_env_key="BETTERLEAKS_LINUX_X64_SHA256",
                    bin_sha_env_key="BETTERLEAKS_LINUX_X64_BIN_SHA256",
                    version_env_key="BETTERLEAKS_VERSION",
                    prebaked_version_output=ver,
                    prebaked_tamper=tampered,
                    fail_curl=False,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertTrue(installed)
                self.assertTrue(downloaded)

    def test_betterleaks_installer_rejects_checksum_mismatch_and_bad_platform(self):
        res, installed, _ = self.run_installer(
            job_id="secret-scan",
            step_name=BETTERLEAKS_INSTALL_STEP,
            tool="betterleaks",
            version=BETTERLEAKS_VERSION,
            asset_name=f"betterleaks_{BETTERLEAKS_VERSION}_linux_x64.tar.gz",
            sha_env_key="BETTERLEAKS_LINUX_X64_SHA256",
            bin_sha_env_key="BETTERLEAKS_LINUX_X64_BIN_SHA256",
            version_env_key="BETTERLEAKS_VERSION",
            tamper=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(installed)
        self.assertNotIn("tampered-betterleaks", res.stdout)

        for runner_os, arch in (("Linux", "RISCV64"), ("macOS", "ARM64")):
            with self.subTest(os=runner_os, arch=arch):
                res, installed, _ = self.run_installer(
                    job_id="secret-scan",
                    step_name=BETTERLEAKS_INSTALL_STEP,
                    tool="betterleaks",
                    version=BETTERLEAKS_VERSION,
                    asset_name=f"betterleaks_{BETTERLEAKS_VERSION}_linux_x64.tar.gz",
                    sha_env_key="BETTERLEAKS_LINUX_X64_SHA256",
                    bin_sha_env_key="BETTERLEAKS_LINUX_X64_BIN_SHA256",
                    version_env_key="BETTERLEAKS_VERSION",
                    runner_os=runner_os,
                    runner_arch=arch,
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertFalse(installed)

    def test_trufflehog_installer_verifies_both_linux_arches(self):
        cases = (
            (
                "X64",
                f"trufflehog_{TRUFFLEHOG_VERSION}_linux_amd64.tar.gz",
                "TRUFFLEHOG_LINUX_AMD64_SHA256",
                "TRUFFLEHOG_LINUX_AMD64_BIN_SHA256",
            ),
            (
                "ARM64",
                f"trufflehog_{TRUFFLEHOG_VERSION}_linux_arm64.tar.gz",
                "TRUFFLEHOG_LINUX_ARM64_SHA256",
                "TRUFFLEHOG_LINUX_ARM64_BIN_SHA256",
            ),
        )
        for arch, asset, sha_key, bin_sha_key in cases:
            with self.subTest(arch=arch):
                res, installed, downloaded = self.run_installer(
                    job_id="secret-scan",
                    step_name=TRUFFLEHOG_INSTALL_STEP,
                    tool="trufflehog",
                    version=TRUFFLEHOG_VERSION,
                    asset_name=asset,
                    sha_env_key=sha_key,
                    bin_sha_env_key=bin_sha_key,
                    version_env_key="TRUFFLEHOG_VERSION",
                    runner_arch=arch,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertTrue(installed)
                self.assertTrue(downloaded)
                self.assertIn("fixture-trufflehog", res.stdout)

    def test_trufflehog_installer_reuses_verified_prebaked_and_rejects_mismatch(self):
        asset = f"trufflehog_{TRUFFLEHOG_VERSION}_linux_amd64.tar.gz"
        res, installed, downloaded = self.run_installer(
            job_id="secret-scan",
            step_name=TRUFFLEHOG_INSTALL_STEP,
            tool="trufflehog",
            version=TRUFFLEHOG_VERSION,
            asset_name=asset,
            sha_env_key="TRUFFLEHOG_LINUX_AMD64_SHA256",
            bin_sha_env_key="TRUFFLEHOG_LINUX_AMD64_BIN_SHA256",
            version_env_key="TRUFFLEHOG_VERSION",
            prebaked_version_output=f"trufflehog {TRUFFLEHOG_VERSION}",
            fail_curl=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(installed)
        self.assertFalse(downloaded)

        for label, ver, tampered in (
            ("tampered-sha", f"trufflehog {TRUFFLEHOG_VERSION}", True),
            ("wrong-version", "trufflehog 0.0.1", False),
        ):
            with self.subTest(case=label):
                res, installed, downloaded = self.run_installer(
                    job_id="secret-scan",
                    step_name=TRUFFLEHOG_INSTALL_STEP,
                    tool="trufflehog",
                    version=TRUFFLEHOG_VERSION,
                    asset_name=asset,
                    sha_env_key="TRUFFLEHOG_LINUX_AMD64_SHA256",
                    bin_sha_env_key="TRUFFLEHOG_LINUX_AMD64_BIN_SHA256",
                    version_env_key="TRUFFLEHOG_VERSION",
                    prebaked_version_output=ver,
                    prebaked_tamper=tampered,
                    fail_curl=False,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertTrue(installed)
                self.assertTrue(downloaded)

    def test_trufflehog_installer_rejects_checksum_mismatch_and_bad_platform(self):
        res, installed, _ = self.run_installer(
            job_id="secret-scan",
            step_name=TRUFFLEHOG_INSTALL_STEP,
            tool="trufflehog",
            version=TRUFFLEHOG_VERSION,
            asset_name=f"trufflehog_{TRUFFLEHOG_VERSION}_linux_amd64.tar.gz",
            sha_env_key="TRUFFLEHOG_LINUX_AMD64_SHA256",
            bin_sha_env_key="TRUFFLEHOG_LINUX_AMD64_BIN_SHA256",
            version_env_key="TRUFFLEHOG_VERSION",
            tamper=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(installed)
        self.assertNotIn("tampered-trufflehog", res.stdout)

        for runner_os, arch in (("Linux", "RISCV64"), ("macOS", "ARM64")):
            with self.subTest(os=runner_os, arch=arch):
                res, installed, _ = self.run_installer(
                    job_id="secret-scan",
                    step_name=TRUFFLEHOG_INSTALL_STEP,
                    tool="trufflehog",
                    version=TRUFFLEHOG_VERSION,
                    asset_name=f"trufflehog_{TRUFFLEHOG_VERSION}_linux_amd64.tar.gz",
                    sha_env_key="TRUFFLEHOG_LINUX_AMD64_SHA256",
                    bin_sha_env_key="TRUFFLEHOG_LINUX_AMD64_BIN_SHA256",
                    version_env_key="TRUFFLEHOG_VERSION",
                    runner_os=runner_os,
                    runner_arch=arch,
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertFalse(installed)


class BetterleaksScanExecutionTest(unittest.TestCase):
    def run_scan(
        self,
        repo: Path,
        *,
        event_name: str,
        base_sha: str = "",
        head_sha: str = "",
        before_sha: str = "",
        config_path: str = ".betterleaks.toml",
        fail_config_substring: str = "",
    ) -> tuple[subprocess.CompletedProcess[str], list[BetterleaksCall]]:
        script = run_block(step_by_name("secret-scan", "Run betterleaks scan"))
        with tempfile.TemporaryDirectory() as tmp:
            runner_temp = Path(tmp)
            bin_dir = runner_temp / "betterleaks-bin"
            bin_dir.mkdir()
            log_file = runner_temp / "calls.jsonl"
            fake_bin = bin_dir / "betterleaks"
            fake_bin.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "cfg_content = None\n"
                "ign_content = None\n"
                "for i, a in enumerate(args):\n"
                "    if a == '--config' and i + 1 < len(args):\n"
                "        cfg_content = Path(args[i + 1]).read_text()\n"
                "    elif a.startswith('--config='):\n"
                "        cfg_content = Path(a.split('=', 1)[1]).read_text()\n"
                "    elif a == '--ignore-file' and i + 1 < len(args):\n"
                "        ign_content = Path(args[i + 1]).read_text()\n"
                "    elif a.startswith('--ignore-file='):\n"
                "        ign_content = Path(a.split('=', 1)[1]).read_text()\n"
                "with open(os.environ['CALL_LOG'], 'a') as fh:\n"
                "    fh.write(json.dumps({'args': args, 'config': cfg_content, 'ignore': ign_content}) + '\\n')\n"
                "bad = os.environ.get('FAIL_CONFIG_SUBSTRING', '')\n"
                "if bad and args[:2] == ['config', 'check'] and cfg_content and bad in cfg_content:\n"
                "    sys.stderr.write('invalid config\\n')\n"
                "    sys.exit(1)\n"
            )
            fake_bin.chmod(0o755)
            env = {
                **os.environ,
                "RUNNER_TEMP": str(runner_temp),
                "EVENT_NAME": event_name,
                "BASE_SHA": base_sha,
                "HEAD_SHA": head_sha,
                "BEFORE_SHA": before_sha,
                "CONFIG_PATH": config_path,
                "CALL_LOG": str(log_file),
                "FAIL_CONFIG_SUBSTRING": fail_config_substring,
            }
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                cwd=repo,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            calls = (
                [json.loads(line) for line in log_file.read_text().splitlines()]
                if log_file.exists()
                else []
            )
            return result, calls

    def test_pr_reads_scan_config_from_base_and_checks_head_syntax(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            init_repo(repo)
            (repo / ".betterleaks.toml").write_text("# base-config-marker\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "base config")
            base_sha = git(repo, "rev-parse", "HEAD")

            (repo / ".betterleaks.toml").write_text("# head-config-marker\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "pr edits config")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo, event_name="pull_request", base_sha=base_sha, head_sha=head_sha
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            check_calls = [c for c in calls if c["args"][:2] == ["config", "check"]]
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(check_calls), 2, calls)
            self.assertEqual(
                {c["config"] for c in check_calls},
                {"# base-config-marker\n", "# head-config-marker\n"},
            )
            self.assertEqual(len(scan_calls), 1, calls)
            self.assertEqual(scan_calls[0]["config"], "# base-config-marker\n")
            args = scan_calls[0]["args"]
            self.assertIn(f"--revision={base_sha}..{head_sha}", args)
            self.assertIn("--include=merges,commit-messages", args)
            self.assertIn("--redact", args)
            self.assertIn("--no-banner", args)
            self.assertEqual(scan_calls[0]["ignore"], "")

    def test_pr_with_invalid_head_config_fails_even_when_base_config_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            init_repo(repo)
            (repo / ".betterleaks.toml").write_text("# base-ok\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "base config")
            base_sha = git(repo, "rev-parse", "HEAD")

            (repo / ".betterleaks.toml").write_text("# broken-head\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "break config")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_sha,
                head_sha=head_sha,
                fail_config_substring="broken-head",
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse([c for c in calls if c["args"][:1] == ["git"]])

    def test_pr_introducing_new_config_checks_head_but_scans_with_default_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            base_sha = init_repo(repo)
            (repo / ".betterleaks.toml").write_text("# new-head-config\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "introduce config")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo, event_name="pull_request", base_sha=base_sha, head_sha=head_sha
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            check_calls = [c for c in calls if c["args"][:2] == ["config", "check"]]
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(check_calls), 1)
            self.assertEqual(check_calls[0]["config"], "# new-head-config\n")
            self.assertEqual(len(scan_calls), 1)
            self.assertIsNone(scan_calls[0]["config"])
            self.assertNotIn("--config", scan_calls[0]["args"])

    def test_symlink_config_on_base_or_head_is_refused(self):
        for where in ("base", "head"):
            with self.subTest(where=where), tempfile.TemporaryDirectory() as directory:
                repo = Path(directory) / "repo"
                init_repo(repo)
                (repo / "target.toml").write_text("# target\n")
                git(repo, "add", "target.toml")
                if where == "base":
                    (repo / ".betterleaks.toml").symlink_to("target.toml")
                    git(repo, "add", ".betterleaks.toml")
                git(repo, "commit", "-q", "-m", "base")
                base_sha = git(repo, "rev-parse", "HEAD")

                if where == "head":
                    (repo / ".betterleaks.toml").symlink_to("target.toml")
                    git(repo, "add", ".betterleaks.toml")
                else:
                    (repo / ".betterleaks.toml").unlink()
                    (repo / ".betterleaks.toml").write_text("# regular\n")
                    git(repo, "add", ".betterleaks.toml")
                git(repo, "commit", "-q", "-m", "head")
                head_sha = git(repo, "rev-parse", "HEAD")

                res, calls = self.run_scan(
                    repo, event_name="pull_request", base_sha=base_sha, head_sha=head_sha
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("::error", res.stdout)
                self.assertFalse([c for c in calls if c["args"][:1] == ["git"]])

    def test_hostile_config_path_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            sha = init_repo(repo)
            for bad in ("../escape.toml", "/etc/passwd", "-flag.toml", "a\n::warning::x"):
                with self.subTest(config_path=bad):
                    res, calls = self.run_scan(
                        repo,
                        event_name="workflow_dispatch",
                        base_sha=sha,
                        head_sha=sha,
                        config_path=bad,
                    )
                    self.assertNotEqual(res.returncode, 0)
                    self.assertIn("::error", res.stdout)
                    self.assertEqual(calls, [])

    def test_non_pr_events_scan_without_skipping(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            first_sha = init_repo(repo)
            # Single-commit repo on workflow_dispatch scans HEAD.
            res, calls = self.run_scan(repo, event_name="workflow_dispatch")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(len(calls), 1)
            self.assertIn("--revision=HEAD", calls[0]["args"])

            # Second commit with config on HEAD.
            (repo / ".betterleaks.toml").write_text("# head-config\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "add config")
            second_sha = git(repo, "rev-parse", "HEAD")

            # Push with valid BEFORE_SHA scans BEFORE..HEAD using HEAD config.
            res, calls = self.run_scan(repo, event_name="push", before_sha=first_sha)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(scan_calls), 1)
            self.assertEqual(scan_calls[0]["config"], "# head-config\n")
            self.assertIn(f"--revision={first_sha}..{second_sha}", scan_calls[0]["args"])

            # workflow_dispatch on multi-commit repo scans HEAD~1..HEAD.
            res, calls = self.run_scan(repo, event_name="workflow_dispatch")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertIn("--revision=HEAD~1..HEAD", scan_calls[0]["args"])

    def test_pull_request_target_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            sha = init_repo(repo)
            res, calls = self.run_scan(
                repo, event_name="pull_request_target", base_sha=sha, head_sha=sha
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("::error", res.stdout)
            self.assertEqual(calls, [])

    def test_pr_malformed_or_missing_commits_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            sha = init_repo(repo)
            missing = "b" * 40
            for base, head in (("not-a-sha", sha), (sha, "short"), (missing, sha), (sha, missing)):
                with self.subTest(base=base, head=head):
                    res, calls = self.run_scan(
                        repo, event_name="pull_request", base_sha=base, head_sha=head
                    )
                    self.assertNotEqual(res.returncode, 0)
                    self.assertIn("::error", res.stdout)
                    self.assertEqual(calls, [])

    def test_directory_config_path_is_refused_and_nested_file_works(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            init_repo(repo)
            (repo / ".github").mkdir()
            (repo / ".github" / "betterleaks.toml").write_text("# nested-config\n")
            git(repo, "add", ".github/betterleaks.toml")
            git(repo, "commit", "-q", "-m", "add nested config")
            base_sha = git(repo, "rev-parse", "HEAD")

            (repo / "README.md").write_text("updated\n")
            git(repo, "add", "README.md")
            git(repo, "commit", "-q", "-m", "change readme")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_sha,
                head_sha=head_sha,
                config_path=".github/betterleaks.toml",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(scan_calls), 1)
            self.assertEqual(scan_calls[0]["config"], "# nested-config\n")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_sha,
                head_sha=head_sha,
                config_path=".github",
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("::error", res.stdout)
            self.assertEqual(calls, [])

    def test_empty_config_path_uses_embedded_default(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            init_repo(repo)
            (repo / ".betterleaks.toml").write_text("# ignored\n")
            git(repo, "add", ".betterleaks.toml")
            git(repo, "commit", "-q", "-m", "add config")
            base_sha = git(repo, "rev-parse", "HEAD")

            (repo / "README.md").write_text("updated\n")
            git(repo, "add", "README.md")
            git(repo, "commit", "-q", "-m", "update")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_sha,
                head_sha=head_sha,
                config_path="",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["args"][:1], ["git"])
            self.assertIsNone(calls[0]["config"])
            self.assertEqual(calls[0]["ignore"], "")

    def test_pr_reads_ignore_file_from_base_and_uses_empty_when_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            base_no_ignore = init_repo(repo)
            (repo / ".betterleaksignore").write_text("head-fingerprint-1\n")
            git(repo, "add", ".betterleaksignore")
            git(repo, "commit", "-q", "-m", "pr adds ignore file")
            head_adds_ignore = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_no_ignore,
                head_sha=head_adds_ignore,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(scan_calls), 1)
            self.assertEqual(scan_calls[0]["ignore"], "")

            # Now base has an ignore file and PR edits it to add another fingerprint.
            (repo / ".betterleaksignore").write_text("base-fingerprint\n")
            git(repo, "add", ".betterleaksignore")
            git(repo, "commit", "-q", "-m", "base ignore file")
            base_with_ignore = git(repo, "rev-parse", "HEAD")

            (repo / ".betterleaksignore").write_text("base-fingerprint\nhead-sneak\n")
            git(repo, "add", ".betterleaksignore")
            git(repo, "commit", "-q", "-m", "pr loosens ignore file")
            head_edits_ignore = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo,
                event_name="pull_request",
                base_sha=base_with_ignore,
                head_sha=head_edits_ignore,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(scan_calls), 1)
            self.assertEqual(scan_calls[0]["ignore"], "base-fingerprint\n")

            # On push, HEAD's ignore file is used explicitly.
            res, calls = self.run_scan(repo, event_name="push", before_sha=base_with_ignore)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(scan_calls[0]["ignore"], "base-fingerprint\nhead-sneak\n")

    def test_symlink_ignore_file_on_base_or_head_is_refused(self):
        for where in ("base", "head"):
            with self.subTest(where=where), tempfile.TemporaryDirectory() as directory:
                repo = Path(directory) / "repo"
                init_repo(repo)
                (repo / "target.txt").write_text("fp\n")
                git(repo, "add", "target.txt")
                if where == "base":
                    (repo / ".betterleaksignore").symlink_to("target.txt")
                    git(repo, "add", ".betterleaksignore")
                git(repo, "commit", "-q", "-m", "base")
                base_sha = git(repo, "rev-parse", "HEAD")

                if where == "head":
                    (repo / ".betterleaksignore").symlink_to("target.txt")
                    git(repo, "add", ".betterleaksignore")
                else:
                    (repo / ".betterleaksignore").unlink()
                    (repo / ".betterleaksignore").write_text("fp\n")
                    git(repo, "add", ".betterleaksignore")
                git(repo, "commit", "-q", "-m", "head")
                head_sha = git(repo, "rev-parse", "HEAD")

                res, calls = self.run_scan(
                    repo, event_name="pull_request", base_sha=base_sha, head_sha=head_sha
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("::error", res.stdout)
                self.assertFalse([c for c in calls if c["args"][:1] == ["git"]])

    def test_pr_merge_resolution_scans_merges(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            init_repo(repo)
            (repo / "conflict.txt").write_text("base\n")
            git(repo, "add", "conflict.txt")
            git(repo, "commit", "-q", "-m", "base conflict file")

            git(repo, "checkout", "-q", "-b", "pr")
            (repo / "conflict.txt").write_text("pr-side\n")
            git(repo, "add", "conflict.txt")
            git(repo, "commit", "-q", "-m", "pr edit")

            git(repo, "checkout", "-q", "main")
            (repo / "conflict.txt").write_text("main-side\n")
            git(repo, "add", "conflict.txt")
            git(repo, "commit", "-q", "-m", "main edit")
            base_sha = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "-q", "pr")
            subprocess.run(
                ["git", "merge", "-q", "--no-commit", "main"],
                cwd=repo,
                capture_output=True,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            (repo / "conflict.txt").write_text("resolved-in-merge\n")
            git(repo, "add", "conflict.txt")
            git(repo, "commit", "-q", "-m", "resolve conflict")
            head_sha = git(repo, "rev-parse", "HEAD")

            res, calls = self.run_scan(
                repo, event_name="pull_request", base_sha=base_sha, head_sha=head_sha
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            scan_calls = [c for c in calls if c["args"][:1] == ["git"]]
            self.assertEqual(len(scan_calls), 1)
            args = scan_calls[0]["args"]
            self.assertIn("--include=merges,commit-messages", args)
            self.assertIn(f"--revision={base_sha}..{head_sha}", args)


class TruffleHogScanExecutionTest(unittest.TestCase):
    def run_scan(
        self, *, event_name: str, verify: str, exclude_detectors: str = ""
    ) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        script = run_block(step_by_name("secret-scan", "Run TruffleHog scan"))
        with tempfile.TemporaryDirectory() as tmp:
            runner_temp = Path(tmp)
            bin_dir = runner_temp / "trufflehog-bin"
            bin_dir.mkdir()
            log_file = runner_temp / "calls.jsonl"
            fake_bin = bin_dir / "trufflehog"
            fake_bin.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "with open(os.environ['CALL_LOG'], 'a') as fh:\n"
                "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            )
            fake_bin.chmod(0o755)
            env = {
                **os.environ,
                "RUNNER_TEMP": str(runner_temp),
                "EVENT_NAME": event_name,
                "TRUFFLEHOG_VERIFY": verify,
                "TRUFFLEHOG_EXCLUDE_DETECTORS": exclude_detectors,
                "CALL_LOG": str(log_file),
            }
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                cwd=runner_temp,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                stdin=subprocess.DEVNULL,
            )
            calls = (
                [json.loads(line) for line in log_file.read_text().splitlines()]
                if log_file.exists()
                else []
            )
            return result, calls

    def test_verify_true_scans_full_history_with_verified_and_unknown_results(self):
        res, calls = self.run_scan(event_name="pull_request", verify="true")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(
            calls,
            [
                [
                    "git",
                    "file://.",
                    "--results=verified,unknown",
                    "--fail",
                    "--fail-on-scan-errors",
                    "--no-update",
                ]
            ],
        )

    def test_verify_false_disables_verification_and_includes_unverified_results(self):
        res, calls = self.run_scan(event_name="push", verify="false")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(
            calls,
            [
                [
                    "git",
                    "file://.",
                    "--no-verification",
                    "--results=verified,unknown,unverified",
                    "--fail",
                    "--fail-on-scan-errors",
                    "--no-update",
                ]
            ],
        )

    def test_exclude_detectors_valid_values_append_flag(self):
        for verify, exclude_detectors, expected_prefix in (
            (
                "true",
                "URI",
                [
                    "git",
                    "file://.",
                    "--results=verified,unknown",
                    "--fail",
                    "--fail-on-scan-errors",
                    "--no-update",
                ],
            ),
            (
                "false",
                "URI,Box",
                [
                    "git",
                    "file://.",
                    "--no-verification",
                    "--results=verified,unknown,unverified",
                    "--fail",
                    "--fail-on-scan-errors",
                    "--no-update",
                ],
            ),
        ):
            with self.subTest(verify=verify, exclude_detectors=exclude_detectors):
                res, calls = self.run_scan(
                    event_name="pull_request",
                    verify=verify,
                    exclude_detectors=exclude_detectors,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(
                    calls,
                    [[*expected_prefix, f"--exclude-detectors={exclude_detectors}"]],
                )

    def test_exclude_detectors_malformed_values_are_rejected(self):
        for bad in (
            "URI;id",
            "URI --no-fail",
            ",URI",
            "URI,",
            "URI,,Box",
            "URI Box",
            "-URI",
            "URI\n::warning::x",
        ):
            with self.subTest(exclude_detectors=bad):
                res, calls = self.run_scan(
                    event_name="pull_request",
                    verify="true",
                    exclude_detectors=bad,
                )
                self.assertEqual(res.returncode, 1)
                self.assertIn("::error", res.stdout)
                self.assertEqual(calls, [])

    def test_pull_request_target_is_refused(self):
        res, calls = self.run_scan(event_name="pull_request_target", verify="true")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("::error", res.stdout)
        self.assertEqual(calls, [])

    def test_push_runs_do_not_share_a_concurrency_group(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        match = re.search(
            r"^concurrency:\n(?P<body>(?:  .+\n)+)",
            text,
            flags=re.MULTILINE,
        )
        assert match is not None, "missing top-level concurrency block"
        body = match.group("body")
        self.assertRegex(
            body,
            re.compile(
                r"^\s+group:\s+secret-scan-\$\{\{\s*github\.workflow\s*\}\}-"
                r"\$\{\{.*github\.event_name == 'push'.*github\.run_id.*github\.ref.*\}\}$",
                re.MULTILINE,
            ),
        )
        self.assertRegex(
            body,
            re.compile(
                r"^\s+cancel-in-progress:\s+\$\{\{\s*github\.event_name != 'push'\s*\}\}$",
                re.MULTILINE,
            ),
        )


if __name__ == "__main__":
    unittest.main()
