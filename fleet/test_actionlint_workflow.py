"""Exercise the shared workflow's real arbitre invocation and verified installer."""

import hashlib
import io
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/actionlint.yml"
PR_SCRIPT = ROOT / "scripts/pr-metadata/actionlint.sh"
POLICY_TEMPLATE = ROOT / "docs/workflow-policy/workflow-policy.yml"

ARBITRE_VERSION = "3.2.0"
EXPECTED_ENV = {
    "ARBITRE_VERSION": ARBITRE_VERSION,
    "ARBITRE_LINUX_AMD64_SHA256": (
        "6773f6aa86ec80d1a613f2b5e27e93ba54100581e36499bdffa4df9325d055f3"
    ),
    "ARBITRE_LINUX_ARM64_SHA256": (
        "3e2674a588bcec47047b0a722b144e0712b04f93f629ad6ee4b0234356c37894"
    ),
    "ARBITRE_LINUX_AMD64_BIN_SHA256": (
        "8426d63c5c2cb69fbe6409685f76f45595321d6850953b9fdd15175c10517065"
    ),
    "ARBITRE_LINUX_ARM64_BIN_SHA256": (
        "b29687d486680c60fbd9157bacdbd12ceef3e4d36011541faefd18908561b64a"
    ),
}


def host_runner_arch():
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "X64"
    if machine in ("aarch64", "arm64"):
        return "ARM64"
    raise unittest.SkipTest(f"unsupported test architecture: {machine}")


def step_block(path, step_name):
    text = path.read_text(encoding="utf-8")
    after = text.split(f"      - name: {step_name}\n", 1)[1]
    return after.split("\n      - name: ", 1)[0]


def step_script(path, step_name):
    return textwrap.dedent(step_block(path, step_name).split("        run: |\n", 1)[1])


def step_env(path, step_name):
    env_section = (
        step_block(path, step_name).split("        env:\n", 1)[1].split("        run:", 1)[0]
    )
    parsed = {}
    for line in env_section.splitlines():
        match = re.match(r"^          ([A-Z0-9_]+):\s*'?(.*?)'?\s*$", line)
        if match:
            parsed[match.group(1)] = match.group(2)
    return parsed


def make_archive(binary_bytes):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("arbitre")
        info.size = len(binary_bytes)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(binary_bytes))
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest(), hashlib.sha256(binary_bytes).hexdigest()


class SharedActionlintTests(unittest.TestCase):
    def isolated_bin(self, root, *, include_curl=True, curl_script=None):
        bin_dir = root / "bin"
        bin_dir.mkdir()
        for tool in (
            "bash",
            "chmod",
            "cp",
            "env",
            "gzip",
            "mktemp",
            "rm",
            "sed",
            "sha256sum",
            "tar",
        ):
            found = shutil.which(tool)
            if found:
                (bin_dir / tool).symlink_to(found)
        if include_curl:
            curl = bin_dir / "curl"
            curl.write_text(
                curl_script or '#!/usr/bin/env bash\necho "$*" >> "$FAKE_CURL_LOG"\nexit 99\n',
                encoding="utf-8",
            )
            curl.chmod(0o755)
        return bin_dir

    def run_lint_script(self, script, root, env):
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", script],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )

    def lint_caller(self, workflow_body, *, use_pr_script=False):
        arbitre = shutil.which("arbitre")
        if arbitre is None:
            self.fail("the gate requires the pinned arbitre tool")
        arch = host_runner_arch()
        script = (
            PR_SCRIPT.read_text(encoding="utf-8")
            if use_pr_script
            else step_script(WORKFLOW, "Run actionlint")
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=10)
            workflows = root / ".github/workflows"
            workflows.mkdir(parents=True)
            (workflows / "caller.yml").write_text(workflow_body, encoding="utf-8")
            curl_log = root / "curl.log"
            bin_dir = self.isolated_bin(root)
            (bin_dir / "arbitre").symlink_to(arbitre)
            env = {
                **os.environ,
                **EXPECTED_ENV,
                "PATH": str(bin_dir),
                "RUNNER_OS": "Linux",
                "RUNNER_ARCH": arch,
                "RUNNER_TEMP": str(root),
                "FAKE_CURL_LOG": str(curl_log),
            }
            result = self.run_lint_script(script, root, env)
            return result, curl_log.exists()

    def test_compatibility_names_and_pins(self):
        workflow_text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("\n  actionlint:\n", workflow_text)
        self.assertIn("\n    name: Run actionlint\n", workflow_text)
        self.assertIn("arbitre", workflow_text)
        self.assertNotIn("known_runner=", workflow_text)

        wf_env = step_env(WORKFLOW, "Run actionlint")
        policy_env = step_env(POLICY_TEMPLATE, "Prepare arbitre with the base runner policy")
        pr_text = PR_SCRIPT.read_text(encoding="utf-8")

        for key, value in EXPECTED_ENV.items():
            with self.subTest(key=key):
                self.assertEqual(wf_env[key], value)
                self.assertEqual(policy_env[key], value)
                self.assertIn(value, pr_text)
                if key.endswith("_SHA256"):
                    self.assertRegex(value, r"^[0-9a-f]{64}$")

    def test_official_ubuntu_26_04_and_parallel_steps_pass_with_prebaked_reuse(self):
        body = (
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - parallel:\n"
            "          - name: One\n"
            "            run: echo one\n"
            "          - name: Two\n"
            "            run: echo two\n"
            "      - name: Bg\n"
            "        run: echo bg\n"
            "        background: true\n"
        )
        for use_pr_script in (False, True):
            with self.subTest(use_pr_script=use_pr_script):
                result, downloaded = self.lint_caller(body, use_pr_script=use_pr_script)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(downloaded, "verified pre-baked arbitre should skip curl")
                self.assertIn("verified pre-baked arbitre", result.stdout)

    def test_unknown_runner_label_still_fails(self):
        body = (
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-26.04-typo\n"
            "    steps:\n"
            "      - run: echo typo\n"
        )
        result, downloaded = self.lint_caller(body)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(downloaded)
        output = result.stdout + result.stderr
        self.assertIn("unknown-runner-label", output)
        self.assertIn('label "ubuntu-26.04-typo" is unknown', output)

    def test_prebaked_mismatch_falls_back_to_verified_download(self):
        arch = host_runner_arch()
        sha_key = f"ARBITRE_LINUX_{'AMD64' if arch == 'X64' else 'ARM64'}_SHA256"
        bin_sha_key = f"ARBITRE_LINUX_{'AMD64' if arch == 'X64' else 'ARM64'}_BIN_SHA256"
        good_bin = b'#!/usr/bin/env bash\necho "downloaded $*"\n'
        tarball, tar_sha, bin_sha = make_archive(good_bin)

        cases = (
            ("sha-mismatch", b"#!/usr/bin/env bash\necho 3.2.0\n", bin_sha, False),
            ("version-mismatch", b"#!/usr/bin/env bash\necho 0.0.1\n", None, False),
            ("absent", None, bin_sha, False),
            ("bad-tarball", None, bin_sha, True),
        )
        for use_pr_script in (False, True):
            script = (
                PR_SCRIPT.read_text(encoding="utf-8")
                if use_pr_script
                else step_script(WORKFLOW, "Run actionlint")
            )
            for label, prebaked_bytes, env_bin_sha, tamper_tarball in cases:
                with (
                    self.subTest(use_pr_script=use_pr_script, case=label),
                    tempfile.TemporaryDirectory() as temporary,
                ):
                    root = Path(temporary)
                    payload = root / "payload.tgz"
                    payload.write_bytes(b"corrupt" if tamper_tarball else tarball)
                    curl_log = root / "curl.log"
                    curl_script = (
                        "#!/usr/bin/env bash\n"
                        'echo "$*" >> "$FAKE_CURL_LOG"\n'
                        'out=""\n'
                        "while [ $# -gt 0 ]; do\n"
                        '  if [ "$1" = "--output" ]; then out="$2"; shift 2; else shift; fi\n'
                        "done\n"
                        'cp "$FAKE_TARBALL" "$out"\n'
                    )
                    bin_dir = self.isolated_bin(root, curl_script=curl_script)
                    if prebaked_bytes is not None:
                        prebaked = bin_dir / "arbitre"
                        prebaked.write_bytes(prebaked_bytes)
                        prebaked.chmod(0o755)
                    effective_bin_sha = (
                        hashlib.sha256(prebaked_bytes).hexdigest()
                        if env_bin_sha is None and prebaked_bytes is not None
                        else env_bin_sha
                    )
                    env = {
                        **os.environ,
                        **EXPECTED_ENV,
                        sha_key: tar_sha,
                        bin_sha_key: effective_bin_sha,
                        "PATH": str(bin_dir),
                        "RUNNER_OS": "Linux",
                        "RUNNER_ARCH": arch,
                        "RUNNER_TEMP": str(root),
                        "FAKE_CURL_LOG": str(curl_log),
                        "FAKE_TARBALL": str(payload),
                    }
                    result = self.run_lint_script(script, root, env)
                    self.assertTrue(curl_log.exists(), f"{label} should download fallback")
                    if tamper_tarball:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("FAILED", result.stdout + result.stderr)
                    elif label == "version-mismatch":
                        # Downloaded binary differs from the wrong-version pre-baked binary hash.
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("FAILED", result.stdout + result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        self.assertIn(
                            "downloaded --profile correctness --color=always", result.stdout
                        )

    def test_unsupported_platform_rejected(self):
        script = step_script(WORKFLOW, "Run actionlint")
        for runner_os, runner_arch in (("macOS", "ARM64"), ("Linux", "RISCV64")):
            with (
                self.subTest(os=runner_os, arch=runner_arch),
                tempfile.TemporaryDirectory() as temporary,
            ):
                root = Path(temporary)
                bin_dir = self.isolated_bin(root)
                env = {
                    **os.environ,
                    **EXPECTED_ENV,
                    "PATH": str(bin_dir),
                    "RUNNER_OS": runner_os,
                    "RUNNER_ARCH": runner_arch,
                    "RUNNER_TEMP": str(root),
                }
                result = self.run_lint_script(script, root, env)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
