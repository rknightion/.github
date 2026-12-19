"""Execute the composite OpenBao token revoker against isolated fixtures."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ACTION = Path(__file__).with_name("action.yml")
SESSION_MARKER = "token_fixture_marker"


def revoker_script():
    section = ACTION.read_text().split("    - name: Revoke OpenBao token\n", 1)[1]
    block = section.split("      run: |", 1)[1].split("\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line[8:] if line.startswith("        ") else "")
    return "\n".join(lines) + "\n"


FAKE_CURL = r"""#!/usr/bin/env python3
import json, os, pathlib, stat, sys
args = sys.argv[1:]
url = next(arg for arg in args if arg.startswith('https://'))
root = pathlib.Path(os.environ['FIXTURE_ROOT'])
work = root / 'work'
header = ''
protected_config = False
if '--config' in args:
    config = pathlib.Path(args[args.index('--config') + 1])
    if (config.is_relative_to(work)
            and not config.is_symlink() and config.is_file()
            and stat.S_IMODE(config.stat().st_mode) == 0o600
            and stat.S_IMODE(config.parent.stat().st_mode) == 0o700):
        protected_config = True
        option, _, value = config.read_text().partition('=')
        if option.strip() == 'header':
            header = json.loads(value)
event = {
    'url': url,
    'method': args[args.index('-X') + 1] if '-X' in args else '',
    'resolve': args[args.index('--resolve') + 1] if '--resolve' in args else '',
    'protected_config': protected_config,
    'authenticated': header == 'X-Vault-Token: token_fixture_marker',
    'token_in_argv': any('token_fixture_marker' in arg for arg in args),
    'token_in_env': any('token_fixture_marker' in val for val in os.environ.values()),
}
with open(root / 'calls', 'a') as log:
    log.write(json.dumps(event) + '\n')
if os.environ.get('TRANSPORT_FAIL'):
    raise SystemExit(28)
print(os.environ.get('REVOKE_STATUS', '204'), end='')
"""


class RevokerTests(unittest.TestCase):
    def execute(self, token_payload=None, create_file=True, symlink_target=None, **options):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "work").mkdir()
            (root / "runner-temp").mkdir()
            (root / "bin").mkdir()
            curl = root / "bin/curl"
            curl.write_text(FAKE_CURL)
            curl.chmod(0o700)
            allocator = root / "bin/mktemp"
            allocator.write_text(
                "#!/usr/bin/env python3\nimport os, sys, tempfile\n"
                "assert sys.argv[1:] == ['-d']\n"
                "print(tempfile.mkdtemp(dir=os.environ['TMPDIR']))\n"
            )
            allocator.chmod(0o700)
            token_file = root / "runner-temp" / "bao-cf-token"
            if symlink_target is not None:
                token_file.symlink_to(symlink_target)
            elif create_file:
                payload = (
                    {
                        "bao_addr": "https://secret.invalid",
                        "bao_resolve": "--resolve secret.invalid:443:100.64.0.1",
                        "client_token": SESSION_MARKER,
                    }
                    if token_payload is None
                    else token_payload
                )
                token_file.write_text(json.dumps(payload))
                token_file.chmod(0o600)

            env = {
                "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
                "HOME": str(root),
                "TMPDIR": str(root / "work"),
                "RUNNER_TEMP": str(root / "runner-temp"),
                "FIXTURE_ROOT": str(root),
                "GITHUB_ACTION_PATH": str(ACTION.parent),
                "TOKEN_FILE": str(token_file),
            }
            env.update(options)
            result = subprocess.run(
                ["bash", "-c", "umask 022\n" + revoker_script()],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                timeout=20,
                check=False,
            )
            trace = root / "calls"
            calls = (
                [json.loads(line) for line in trace.read_text().splitlines()]
                if trace.exists()
                else []
            )
            remaining = list((root / "work").iterdir())
            token_exists = token_file.exists() or token_file.is_symlink()
            return result, calls, remaining, token_exists

    def test_revokes_self_and_deletes_token_file(self):
        result, calls, remaining, token_exists = self.execute()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(remaining)
        self.assertFalse(token_exists)
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["url"], "https://secret.invalid/v1/auth/token/revoke-self")
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["resolve"], "secret.invalid:443:100.64.0.1")
        self.assertTrue(call["protected_config"] and call["authenticated"])
        self.assertFalse(call["token_in_argv"] or call["token_in_env"])
        self.assertNotIn(SESSION_MARKER, result.stdout + result.stderr)
        self.assertIn("HTTP 204", result.stdout)

    def test_missing_token_file_exits_zero(self):
        result, calls, remaining, token_exists = self.execute(create_file=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(calls, [])
        self.assertFalse(remaining)
        self.assertFalse(token_exists)

    def test_http_error_still_deletes_token_file(self):
        result, calls, remaining, token_exists = self.execute(REVOKE_STATUS="403")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 1)
        self.assertFalse(remaining)
        self.assertFalse(token_exists)
        self.assertNotIn(SESSION_MARKER, result.stdout + result.stderr)
        self.assertIn("HTTP 403", result.stdout)

    def test_relative_token_file_resolves_inside_runner_temp(self):
        result, calls, remaining, token_exists = self.execute(TOKEN_FILE="bao-cf-token")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertFalse(remaining)
        self.assertFalse(token_exists)

    def test_refuses_symlink_or_outside_runner_temp_without_deleting_target(self):
        with tempfile.TemporaryDirectory() as extra:
            victim = Path(extra) / "keep-me"
            victim.write_text("precious")
            result, calls, remaining, _exists = self.execute(symlink_target=victim)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(calls, [])
            self.assertFalse(remaining)
            self.assertTrue(victim.is_file())


if __name__ == "__main__":
    unittest.main()
