"""Execute the composite Cloudflare credential minter against isolated fixtures."""

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ACTION = Path(__file__).with_name("action.yml")
ERROR_MARKER = "sensitive_error_fixture_marker"
SESSION_MARKER = "token_fixture_marker"
CF_TOKEN_MARKER = "cfat_fixture_secret_value"
R2_SECRET_MARKER = "r2_fixture_secret_value"


def minter_script():
    section = ACTION.read_text().split("    - name: Mint Cloudflare credentials\n", 1)[1]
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
out = pathlib.Path(args[args.index('-o') + 1])
url = next(arg for arg in args if arg.startswith('https://'))
stage = {
    'https://identity.invalid/token?test=1&audience=https://secret.invalid': 'oidc',
    'https://secret.invalid/v1/auth/gha/login': 'auth',
    'https://secret.invalid/v1/cloudflare-tofu/creds/cf-fixture': 'creds',
}.get(url, 'unexpected')
root = pathlib.Path(os.environ['FIXTURE_ROOT'])
work = root / 'work'
event = {'stage': stage, 'out': str(out), 'unsafe_path': not out.is_relative_to(work)}
if stage == 'creds':
    header = args[args.index('-H') + 1] if '-H' in args else ''
    event['protected_config'] = False
    if '--config' in args:
        config = pathlib.Path(args[args.index('--config') + 1])
        if (config.is_relative_to(work) and config.parent == out.parent
                and not config.is_symlink() and config.is_file()
                and stat.S_IMODE(config.stat().st_mode) == 0o600
                and stat.S_IMODE(config.parent.stat().st_mode) == 0o700):
            event['protected_config'] = True
            option, _, value = config.read_text().partition('=')
            if option.strip() == 'header':
                header = json.loads(value)
    event['authenticated'] = header == 'X-Vault-Token: token_fixture_marker'
    event['token_in_argv'] = any('token_fixture_marker' in arg for arg in args)
    event['token_in_env'] = any('token_fixture_marker' in val for val in os.environ.values())
if event['unsafe_path']:
    with open(root / 'calls', 'a') as log:
        log.write(json.dumps(event) + '\n')
    raise SystemExit(7)
if stage == 'unexpected' or (stage == 'creds' and not event['authenticated']):
    body = json.dumps({'errors': ['permission denied']})
    code = '403'
elif stage == os.environ.get('FAIL_STAGE'):
    body = 'sensitive_error_fixture_marker'
    code = '500'
elif stage == os.environ.get('BAD_STAGE'):
    body = 'malformed_secret_fixture_marker'
    code = '200'
else:
    payload = {
        'oidc': {'value': 'jwt_fixture_marker'},
        'auth': {'auth': {'client_token': 'token_fixture_marker'}},
        'creds': {'data': json.loads(os.environ['FIXTURE_CREDS'])},
    }[stage]
    body = json.dumps(payload)
    code = '200'
out.write_text(body)
event['file_mode'] = stat.S_IMODE(out.stat().st_mode)
event['directory_mode'] = stat.S_IMODE(out.parent.stat().st_mode)
with open(root / 'calls', 'a') as log:
    log.write(json.dumps(event) + '\n')
print(code, end='')
"""


def exports(text):
    result = {}
    lines = iter(text.splitlines())
    for line in lines:
        name, delimiter = line.split("<<", 1)
        value = []
        for item in lines:
            if item == delimiter:
                break
            value.append(item)
        else:
            raise AssertionError("unterminated environment export")
        if name in result:
            raise AssertionError("duplicate export")
        result[name] = "\n".join(value)
    return result


class CloudflareMinterTests(unittest.TestCase):
    def execute(self, creds=None, **options):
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
            default_creds = {
                "token": CF_TOKEN_MARKER,
                "token_name": "obao-cf-fixture-1734610000-deadbeef",
                "r2_access_key_id": "r2_access_fixture",
                "r2_secret_access_key": R2_SECRET_MARKER,
                "r2_endpoint": "https://account-fixture.r2.invalid",
            }
            token_file = root / "runner-temp" / "bao-cf-token"
            env = {
                "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
                "HOME": str(root),
                "TMPDIR": str(root / "work"),
                "RUNNER_TEMP": str(root / "runner-temp"),
                "FIXTURE_ROOT": str(root),
                "FIXTURE_CREDS": json.dumps(default_creds if creds is None else creds),
                "GITHUB_ACTION_PATH": str(ACTION.parent),
                "GITHUB_ENV": str(root / "environment"),
                "GITHUB_OUTPUT": str(root / "outputs"),
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request_fixture",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://identity.invalid/token?test=1",
                "BAO_ADDR": "https://secret.invalid",
                "BAO_ROLE": "cf-gha-fixture",
                "CF_MOUNT": "cloudflare-tofu",
                "CF_ROLE": "cf-fixture",
                "TOKEN_FILE": str(token_file),
                "BAO_RESOLVE": "",
            }
            env.update(options)
            actual_token_file = Path(env["TOKEN_FILE"])
            if not actual_token_file.is_absolute():
                actual_token_file = root / "runner-temp" / actual_token_file
            result = subprocess.run(
                ["bash", "-c", "umask 022\n" + minter_script()],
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
            content = (root / "environment").read_text() if (root / "environment").is_file() else ""
            outputs = (root / "outputs").read_text() if (root / "outputs").is_file() else ""
            token_data = None
            token_mode = None
            if actual_token_file.is_file() and not actual_token_file.is_symlink():
                token_mode = stat.S_IMODE(actual_token_file.stat().st_mode)
                token_data = json.loads(actual_token_file.read_text())
            return result, calls, remaining, content, outputs, token_data, token_mode

    def test_mints_cloudflare_and_r2_credentials_and_writes_private_token_file(self):
        result, calls, remaining, content, outputs, token_data, token_mode = self.execute()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(remaining)
        self.assertEqual([c["stage"] for c in calls], ["oidc", "auth", "creds"])
        creds_call = calls[-1]
        self.assertTrue(creds_call["authenticated"] and creds_call["protected_config"])
        self.assertFalse(creds_call["token_in_argv"] or creds_call["token_in_env"])
        self.assertNotIn(SESSION_MARKER, result.stdout + result.stderr + content + outputs)
        self.assertEqual(token_mode, 0o600)
        self.assertEqual(
            token_data,
            {
                "bao_addr": "https://secret.invalid",
                "bao_resolve": "",
                "client_token": SESSION_MARKER,
            },
        )
        exported = exports(content)
        self.assertEqual(
            exported,
            {
                "CLOUDFLARE_API_TOKEN": CF_TOKEN_MARKER,
                "R2_ACCESS_KEY_ID": "r2_access_fixture",
                "R2_SECRET_ACCESS_KEY": R2_SECRET_MARKER,
                "AWS_ENDPOINT_URL_S3": "https://account-fixture.r2.invalid",
            },
        )
        self.assertEqual(outputs, "token-name=obao-cf-fixture-1734610000-deadbeef\n")
        for line in result.stdout.splitlines():
            self.assertTrue(
                line.startswith(("::add-mask::", "minted Cloudflare credentials")),
                line,
            )

    def test_optional_r2_fields_omitted_when_absent(self):
        result, _calls, remaining, content, outputs, token_data, _mode = self.execute(
            creds={"token": CF_TOKEN_MARKER, "token_name": "obao-ro-123"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(remaining)
        self.assertEqual(exports(content), {"CLOUDFLARE_API_TOKEN": CF_TOKEN_MARKER})
        self.assertEqual(outputs, "token-name=obao-ro-123\n")
        self.assertEqual(token_data["client_token"], SESSION_MARKER)

    def test_token_file_persisted_before_creds_failure_for_always_revoke(self):
        result, calls, remaining, content, _outputs, token_data, token_mode = self.execute(
            FAIL_STAGE="creds"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(remaining)
        self.assertEqual([c["stage"] for c in calls], ["oidc", "auth", "creds"])
        self.assertEqual(content, "")
        self.assertNotIn(ERROR_MARKER, result.stdout + result.stderr)
        self.assertEqual(token_mode, 0o600)
        self.assertEqual(token_data["client_token"], SESSION_MARKER)

    def test_relative_token_file_writes_inside_runner_temp(self):
        result, calls, remaining, _content, _outputs, token_data, token_mode = self.execute(
            TOKEN_FILE="bao-rel-token"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([c["stage"] for c in calls], ["oidc", "auth", "creds"])
        self.assertFalse(remaining)
        self.assertEqual(token_mode, 0o600)
        self.assertEqual(token_data["client_token"], SESSION_MARKER)

    def test_rejects_traversal_and_unsafe_inputs_before_http_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside-token"
            for bad_env in (
                {"TOKEN_FILE": str(outside)},
                {"CF_ROLE": "../other"},
                {"CF_MOUNT": "bad/mount"},
                {"BAO_ADDR": "http://insecure.invalid"},
            ):
                with self.subTest(bad_env=bad_env):
                    result, calls, remaining, content, _outputs, _td, _tm = self.execute(**bad_env)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(calls, [])
                    self.assertFalse(remaining)
                    self.assertEqual(content, "")


if __name__ == "__main__":
    unittest.main()
