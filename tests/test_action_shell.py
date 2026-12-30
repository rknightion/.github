"""Execute composite-action shell extracted from the YAML with synthetic inputs.

Covers the OpenBao address pinning step of broker-token and bao-secret (a stubbed
`getent`) and the version check of setup-just (a hostile `just-version`). The shell
under test is the real text of each action.yml, so an edit to the action is what
these tests observe.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = ROOT / ".github/actions"

PIN_STEP = "    - name: Work out how to reach OpenBao"
VERSION_STEP = "    - name: Check the just version is an exact pin"
HOST = "openbao.example.test"
VIA = "openbao.internal.example.test"


def step_script(action, step_name):
    """Return the `run:` block of one step, dedented from its YAML indentation."""
    lines = (ACTIONS / action / "action.yml").read_text().splitlines()
    start = lines.index(step_name)
    # The header may carry a trailing zizmor ignore comment, so match the key alone.
    run = next(i for i in range(start, len(lines)) if lines[i].startswith("      run: |"))
    block = []
    for line in lines[run + 1 :]:
        if line and not line.startswith("        "):
            break
        block.append(line[8:])
    return "\n".join(block) + "\n"


def run_script(script, env, stub_getent=None, *, env_file_writable=True):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        if stub_getent is not None:
            stub = bin_dir / "getent"
            stub.write_text("#!/bin/bash\n" + stub_getent + "\n")
            stub.chmod(0o755)
        github_env = root / "github_env"
        if env_file_writable:
            github_env.write_text("")
        else:
            github_env.mkdir()  # every append fails, as on a full or broken runner disk
        full = dict(
            env,
            HOME=str(root),
            GITHUB_ENV=str(github_env),
            PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
        )
        # The runner starts a `shell: bash` step as `bash --noprofile --norc -eo pipefail {0}`.
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            env=full,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        return result, github_env.read_text() if env_file_writable else ""


def split_masks(result):
    """Return the values registered as masks, and the output the runner would still show."""
    prefix = "::add-mask::"
    lines = result.stdout.splitlines()
    masks = [line.removeprefix(prefix) for line in lines if line.startswith(prefix)]
    shown = [line for line in lines if not line.startswith(prefix)]
    return masks, "\n".join(shown) + result.stderr


class PinningTest(unittest.TestCase):
    ACTIONS = ("broker-token", "bao-secret", "bao-cloudflare", "bao-grafana")

    def pin(self, action, stub, via=VIA, *, addr=f"https://{HOST}", env_file_writable=True):
        script = step_script(action, PIN_STEP)
        env = {
            "BAO_ADDR": addr,
            "JOIN_TAILNET": "false",
            "RESOLVE_VIA": via,
            "GITHUB_ACTION_PATH": str(ACTIONS / action),
        }
        return run_script(script, env, stub, env_file_writable=env_file_writable)

    def assert_private_route_not_logged(self, result, pinned_address=""):
        _, log = split_masks(result)
        self.assertFalse(
            any(value and value in log for value in (HOST, VIA, pinned_address)),
            "resolver exposed private route details",
        )

    def test_unresolvable_host_fails_with_the_explanation(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                # getent exits 2 when the host is absent.
                result, exported = self.pin(action, "exit 2")
                self.assertNotEqual(result.returncode, 0)
                self.assert_private_route_not_logged(result)
                self.assertIn("::error::could not resolve the OpenBao route", result.stdout)
                self.assertEqual(exported, "")

    def test_secret_resolver_suppresses_private_lookup_diagnostics(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, exported = self.pin(action, 'printf "%s\\n" "$2" >&2; exit 2')
                self.assertNotEqual(result.returncode, 0)
                self.assert_private_route_not_logged(result)
                self.assertEqual(exported, "")

    def test_broker_prefers_tailnet_and_preserves_lookup_status(self):
        script = 'tailscale() { echo "$RESOLVE_VIA" >&2; return 7; }\n' + step_script(
            "broker-token", PIN_STEP
        )
        env = {"BAO_ADDR": f"https://{HOST}", "JOIN_TAILNET": "true", "RESOLVE_VIA": VIA}
        result, exported = run_script(script, env, "exit 99")
        self.assertEqual(result.returncode, 7)
        self.assert_private_route_not_logged(result)
        self.assertIn("::error::could not resolve the OpenBao route", result.stdout)
        self.assertEqual(exported, "")

    def test_secret_resolver_does_not_log_ambient_dns_target(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, exported = self.pin(action, "exit 99", via="")
                self.assertEqual(result.returncode, 0)
                self.assert_private_route_not_logged(result)
                self.assertEqual(exported, "BAO_RESOLVE=\n")

    def test_ipv4_result_is_written_unchanged(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, exported = self.pin(
                    action, 'echo "192.0.2.10     STREAM openbao.internal.example.test"'
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(exported, f"BAO_RESOLVE=--resolve {HOST}:443:192.0.2.10\n")
                self.assert_private_route_not_logged(result, exported.split(":443:", 1)[1].strip())

    def test_ipv6_result_is_written_in_brackets(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, exported = self.pin(
                    action, 'echo "2001:db8::10     STREAM openbao.internal.example.test"'
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(exported, f"BAO_RESOLVE=--resolve {HOST}:443:[2001:db8::10]\n")
                address = exported.split(":443:", 1)[1].strip().strip("[]")
                self.assert_private_route_not_logged(result, address)

    def test_route_is_masked_before_the_job_environment_is_written(self):
        # The runner prints the job environment in the header of every later step, so a pinned route
        # is private only if both of its parts are masks by then. The write is made to fail, which
        # shows that the masks do not wait for it.
        for action in self.ACTIONS:
            for address in ("192.0.2.10", "2001:db8::10"):
                with self.subTest(action=action, address=address):
                    result, _ = self.pin(
                        action, f'echo "{address}     STREAM x"', env_file_writable=False
                    )
                    self.assertNotEqual(result.returncode, 0)
                    masks, _ = split_masks(result)
                    self.assertEqual(masks, [HOST, address], "route is not masked")

    def test_host_is_masked_when_the_route_uses_ambient_dns(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, _ = self.pin(action, "exit 99", via="")
                self.assertEqual(result.returncode, 0)
                masks, _ = split_masks(result)
                self.assertEqual(masks, [HOST], "host is not masked")

    def test_refused_host_or_address_is_never_a_mask_command(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, _ = self.pin(action, 'echo "not-an-address STREAM x"')
                self.assertEqual(split_masks(result)[0], [HOST])
                result, exported = self.pin(
                    action, 'echo "192.0.2.10 STREAM x"', addr=f"https://{HOST}/%0A::error::x"
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(split_masks(result)[0], [])
                self.assertEqual(exported, "")

    def test_non_address_result_is_still_refused(self):
        for action in self.ACTIONS:
            with self.subTest(action=action):
                result, exported = self.pin(action, 'echo "not-an-address STREAM x"')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("::error::resolved address is not an IP literal", result.stdout)
                self.assertEqual(exported, "")


class JustVersionTest(unittest.TestCase):
    def check(self, value):
        return run_script(step_script("setup-just", VERSION_STEP), {"JUST_VERSION": value})[0]

    def test_exact_version_passes(self):
        result = self.check("1.59.0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")

    def test_plain_rejected_value_is_named(self):
        result = self.check("latest")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout, "::error::just-version must be an exact X.Y.Z version, got 'latest'\n"
        )

    def test_hostile_value_cannot_start_a_new_line(self):
        for value, shown in (
            ("1.0.0\n::add-mask::hostile", "1.0.0%0A::add-mask::hostile"),
            ("1.0.0\r::warning::hostile", "1.0.0%0D::warning::hostile"),
            ("1.0.0%0A::warning::hostile", "1.0.0%250A::warning::hostile"),
        ):
            with self.subTest(value=value):
                result = self.check(value)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(
                    result.stdout,
                    f"::error::just-version must be an exact X.Y.Z version, got '{shown}'\n",
                )
                # One line, and the runner reads a workflow command only at a line start.
                self.assertEqual(len(result.stdout.splitlines()), 1)
                self.assertNotIn("\r", result.stdout)


if __name__ == "__main__":
    unittest.main()
