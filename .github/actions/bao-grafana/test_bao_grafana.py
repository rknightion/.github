"""Execute the composite Grafana token minter against isolated fixtures."""

import base64
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ACTION = Path(__file__).with_name("action.yml")
ERROR_MARKER = "sensitive_error_fixture_marker"
SESSION_MARKER = "token_fixture_marker"
GRAFANA_TOKEN_MARKER = "grafana_fixture_secret_value"


def minter_script():
    section = ACTION.read_text().split("    - name: Mint a Grafana token\n", 1)[1]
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
    'https://secret.invalid/v1/grafana/creds/ci-fixture': 'creds',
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


class GrafanaMinterTests(unittest.TestCase):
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
                "token": GRAFANA_TOKEN_MARKER,
                "token_name": "obao-ci-fixture-1734610000-deadbeef",
            }
            token_file = root / "runner-temp" / "bao-grafana-token"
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
                "BAO_ROLE": "grafana-fixture",
                "GRAFANA_MOUNT": "grafana",
                "GRAFANA_ROLE": "ci-fixture",
                "BAO_EXPORT_NAME": "GRAFANA_TOKEN",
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

    def test_leases_a_token_and_writes_private_token_file(self):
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
        self.assertEqual(exported, {"GRAFANA_TOKEN": GRAFANA_TOKEN_MARKER})
        self.assertIn(f"::add-mask::{GRAFANA_TOKEN_MARKER}", result.stdout)
        self.assertEqual(outputs, "token-name=obao-ci-fixture-1734610000-deadbeef\n")
        for line in result.stdout.splitlines():
            self.assertTrue(
                line.startswith(("::add-mask::", "leased a Grafana token")),
                line,
            )

    def test_env_name_selects_the_variable(self):
        result, _calls, _remaining, content, _outputs, _td, _mode = self.execute(
            BAO_EXPORT_NAME="GRAFANA_CANARY_TOKEN"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(exports(content), {"GRAFANA_CANARY_TOKEN": GRAFANA_TOKEN_MARKER})

    def test_telemetry_exports_the_endpoint_and_a_masked_header(self):
        creds = {
            "token": GRAFANA_TOKEN_MARKER,
            "otlp_url": "https://otlp.invalid/otlp",
            "otlp_username": "1001",
            "loki_username": "1002",
        }
        result, _calls, _remaining, content, _outputs, _td, _mode = self.execute(
            creds, BAO_GRAFANA_TELEMETRY="true"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        basic = base64.b64encode(f"1001:{GRAFANA_TOKEN_MARKER}".encode()).decode()
        self.assertEqual(
            exports(content),
            {
                "GRAFANA_TOKEN": GRAFANA_TOKEN_MARKER,
                "GRAFANA_OTLP_ENDPOINT": "https://otlp.invalid/otlp",
                "GRAFANA_OTLP_HEADERS": f"Authorization=Basic {basic}",
                "GRAFANA_OTLP_USER": "1001",
                "GRAFANA_LOKI_USER": "1002",
            },
        )
        self.assertIn(f"::add-mask::Authorization=Basic {basic}\n", result.stdout)
        self.assertIn(f"::add-mask::{basic}\n", result.stdout)

        for missing in ("otlp_url", "otlp_username", "loki_username"):
            with self.subTest(missing=missing):
                partial = {k: v for k, v in creds.items() if k != missing}
                result, _calls, _remaining, content, _outputs, _td, _mode = self.execute(
                    partial, BAO_GRAFANA_TELEMETRY="true"
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(content, "")
                self.assertNotIn(GRAFANA_TOKEN_MARKER, result.stdout + result.stderr)

    def test_rejects_unsafe_env_names_and_responses_without_a_token(self):
        names = ("", "lower", "A=B", "A\nB", "NODE_OPTIONS", "GITHUB_TOKEN", "RUNNER_TEMP")
        cases: list[dict[str, Any]] = [{"BAO_EXPORT_NAME": name} for name in names]
        cases += [{"creds": creds} for creds in ({}, {"token": ""}, {"token": "a\nb"})]
        cases += [{"BAD_STAGE": "creds"}]
        for case in cases:
            with self.subTest(case=case):
                result, _calls, remaining, content, _outputs, _td, _mode = self.execute(**case)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(remaining)
                self.assertEqual(content, "")
                self.assertNotIn(GRAFANA_TOKEN_MARKER, result.stdout + result.stderr)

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
                {"GRAFANA_ROLE": "../other"},
                {"GRAFANA_MOUNT": "bad/mount"},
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
