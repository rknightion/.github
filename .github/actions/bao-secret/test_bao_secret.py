"""Execute the composite secret reader against isolated process-edge fixtures."""

import concurrent.futures
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ACTION = Path(__file__).with_name("action.yml")
ERROR_MARKER = "sensitive_error_fixture_marker"
SESSION_MARKER = "token_fixture_marker"
DENIAL_MARKER = "denial_body_fixture_marker"


def reader_script():
    section = ACTION.read_text().split("    - name: Read the secret\n", 1)[1]
    # The run: header may carry a trailing zizmor ignore comment, so split on the key alone.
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
    'https://secret.invalid/v1/secret/data/consumer-fixture': 'kv',
    'https://secret.invalid/v1/secret/data/fixtures/canary': 'kv',
    'https://secret.invalid/v1/secret/data/fixtures/_bao-denial-fixture': 'denial',
}.get(url, 'unexpected')
root = pathlib.Path(os.environ['FIXTURE_ROOT'])
work = root / 'work'
event = {'stage': stage, 'out': str(out), 'unsafe_path': not out.is_relative_to(work)}
if stage in ('denial', 'kv'):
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
    event['get'] = ('--data-binary' not in args and
                    ('-X' not in args or args[args.index('-X') + 1] == 'GET'))
if event['unsafe_path']:
    # Observe the real action's unsafe destination without touching a shared file.
    with open(root / 'calls', 'a') as log:
        log.write(json.dumps(event) + '\n')
    raise SystemExit(7)
if stage == 'unexpected' or (stage in ('denial', 'kv') and not event['authenticated']):
    body = json.dumps({'errors': ['permission denied']})
    code = '403'
elif stage == 'denial':
    body = os.environ.get('DENIAL_BODY', json.dumps({'errors': ['permission denied']}))
    code = os.environ.get('DENIAL_STATUS', '403')
elif stage == 'kv' and os.environ.get('EXPIRE_AFTER_DENIAL'):
    # OpenBao can return precisely the same denial for an expired token.
    body = json.dumps({'errors': ['permission denied']})
    code = '403'
elif stage == os.environ.get('FAIL_STAGE'):
    body = 'sensitive_error_fixture_marker'
    code = '500'
elif stage == os.environ.get('BAD_STAGE'):
    body = 'malformed_secret_fixture_marker'
    code = '200'
elif stage == os.environ.get('BAD_TOKEN_STAGE'):
    token = 'sensitive_token_fixture_marker\nsecond_sensitive_line'
    body = json.dumps({'value': token} if stage == 'oidc' else {'auth': {'client_token': token}})
    code = '200'
else:
    payload = {'oidc': {'value': 'jwt_fixture_marker'},
               'auth': {'auth': {'client_token': 'token_fixture_marker'}},
               'kv': {'data': {'data': json.loads(os.environ['FIXTURE_VALUES'])}}}[stage]
    body = json.dumps(payload)
    code = '200'
out.write_text(body)
if stage == 'auth' and os.environ.get('BLOCK_SESSION_CONFIG'):
    # Make the config destination unwritable as a file even at higher uid.
    out.with_name('session.curl').mkdir()
event['file_mode'] = stat.S_IMODE(out.stat().st_mode)
event['directory_mode'] = stat.S_IMODE(out.parent.stat().st_mode)
with open(root / 'calls', 'a') as log:
    log.write(json.dumps(event) + '\n')
print(code, end='')
if stage == 'denial' and os.environ.get('DENIAL_TRANSPORT_FAILURE'):
    print('denial_body_fixture_marker', file=sys.stderr)
    raise SystemExit(28)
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


class ReaderTests(unittest.TestCase):
    def execute(self, values=None, **options):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "work").mkdir()
            (root / "bin").mkdir()
            curl = root / "bin/curl"
            curl.write_text(FAKE_CURL)
            curl.chmod(0o700)
            # Keep the allocator process edge inside the fixture on both BSD
            # and GNU systems; the actual reader still owns file creation/mode.
            allocator = root / "bin/mktemp"
            allocator.write_text(
                "#!/usr/bin/env python3\nimport os, sys, tempfile\n"
                "assert sys.argv[1:] == ['-d']\n"
                "print(tempfile.mkdtemp(dir=os.environ['TMPDIR']))\n"
            )
            allocator.chmod(0o700)
            env = {
                "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"],
                "HOME": str(root),
                "TMPDIR": str(root / "work"),
                "FIXTURE_ROOT": str(root),
                "FIXTURE_VALUES": json.dumps(values or {"sample_key": "value_fixture"}),
                "GITHUB_ACTION_PATH": str(ACTION.parent),
                "GITHUB_ENV": str(root / "environment"),
                "GITHUB_OUTPUT": str(root / "outputs"),
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request_fixture",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://identity.invalid/token?test=1",
                "BAO_ADDR": "https://secret.invalid",
                "BAO_ROLE": "consumer-fixture",
                "KV_MOUNT": "secret",
                "KV_PATH": "consumer-fixture",
                "BAO_RESOLVE": "",
            }
            env.update(options)
            if options.get("EXPORT_FAILURE"):
                env["GITHUB_ENV"] = str(root / "missing/environment")
            # A deliberately permissive caller must not control secret-file modes.
            result = subprocess.run(
                ["bash", "-c", "umask 022\n" + reader_script()],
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
            keys = (root / "outputs").read_text() if (root / "outputs").is_file() else ""
            return result, calls, remaining, content, keys

    def assert_contained(self, calls, remaining):
        self.assertTrue(calls, "fixture never exercised the actual reader")
        self.assertFalse(remaining, "sensitive temporary directory survived exit")
        for call in calls:
            self.assertFalse(call["unsafe_path"], call)
            self.assertEqual(call["file_mode"], 0o600, call)
            self.assertEqual(call["directory_mode"], 0o700, call)

    def assert_session_not_published(self, result, content, keys):
        self.assertFalse(
            SESSION_MARKER in result.stdout + result.stderr + content + keys,
            "session leaked to runner logs or exports",
        )

    def assert_contained_session_request(self, call):
        self.assertTrue(
            call["authenticated"] and call["get"], "request was not an authenticated GET"
        )
        self.assertTrue(call["protected_config"], "request lacked a private session config")
        self.assertFalse(
            call["token_in_argv"] or call["token_in_env"],
            "session leaked into command arguments or process environment",
        )

    def test_success_private_files_and_multiline_export(self):
        value = "first_line\n__BAO_EOF__\nINJECTED=yes\nlast%line"
        result, calls, remaining, content, keys = self.execute({"sample_key": value})
        self.assert_session_not_published(result, content, keys)
        self.assertEqual(result.returncode, 0, "default read failed")
        self.assert_contained(calls, remaining)
        self.assertEqual([call["stage"] for call in calls], ["oidc", "auth", "kv"])
        self.assert_contained_session_request(calls[-1])
        self.assertTrue(exports(content) == {"SAMPLE_KEY": value}, "unexpected environment export")
        self.assertEqual(keys, "keys=SAMPLE_KEY\n")
        # Secret lines may appear only as runner-consumed mask commands.
        self.assertTrue(
            all(
                line.startswith(("::add-mask::", "read 1 key(s):"))
                for line in result.stdout.splitlines()
            )
        )
        self.assertTrue("last%25line" in result.stdout, "expected escaped mask command")
        self.assertFalse(result.stderr, "unexpected reader diagnostics")

    def test_config_creation_failure_stops_before_any_kv_request(self):
        for setting in ("false", "true"):
            with self.subTest(assert_denial=setting):
                result, calls, remaining, content, keys = self.execute(
                    ASSERT_DENIAL=setting,
                    KV_PATH="fixtures/canary",
                    BLOCK_SESSION_CONFIG="1",
                )
                self.assert_session_not_published(result, content, keys)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual([call["stage"] for call in calls], ["oidc", "auth"])
                self.assert_contained(calls, remaining)
                self.assertEqual((content, keys), ("", ""))

    def test_opt_in_requires_authenticated_denial_of_only_the_synthetic_fixture(self):
        for denial in ("permission denied", "1 error occurred:\n\t* permission denied\n\n"):
            with self.subTest(denial=denial):
                result, calls, remaining, content, keys = self.execute(
                    ASSERT_DENIAL="true",
                    KV_PATH="fixtures/canary",
                    DENIAL_BODY=json.dumps({"errors": [denial]}),
                )
                self.assert_session_not_published(result, content, keys)
                self.assertEqual(
                    [call["stage"] for call in calls], ["oidc", "auth", "denial", "kv"]
                )
                for call in calls[2:]:
                    self.assert_contained_session_request(call)
                self.assertEqual(result.returncode, 0, "opt-in read failed")
                self.assert_contained(calls, remaining)
                self.assertTrue(
                    exports(content) == {"SAMPLE_KEY": "value_fixture"},
                    "unexpected environment export",
                )
                self.assertEqual(keys, "keys=SAMPLE_KEY\n")
                self.assertTrue(
                    "authenticated OpenBao policy denial confirmed" in result.stdout,
                    "expected denial confirmation",
                )

    def test_non_policy_denial_never_passes_or_exposes_bodies(self):
        failure_cases = (
            {"DENIAL_STATUS": "200", "DENIAL_BODY": DENIAL_MARKER},
            {"DENIAL_STATUS": "404", "DENIAL_BODY": DENIAL_MARKER},
            {"DENIAL_STATUS": "307", "DENIAL_BODY": DENIAL_MARKER},
            {"DENIAL_STATUS": "401", "DENIAL_BODY": DENIAL_MARKER},
            {"DENIAL_STATUS": "500", "DENIAL_BODY": DENIAL_MARKER},
            {"DENIAL_BODY": f"<html>{DENIAL_MARKER}</html>"},
            {"DENIAL_BODY": json.dumps({"errors": ["permission denied", "invalid token"]})},
            {"DENIAL_TRANSPORT_FAILURE": "1"},
            {"EXPIRE_AFTER_DENIAL": "1"},
        )
        for options in failure_cases:
            with self.subTest(options=options):
                result, calls, remaining, content, keys = self.execute(
                    ASSERT_DENIAL="true", KV_PATH="fixtures/canary", **options
                )
                stages = ["oidc", "auth", "denial"]
                if "EXPIRE_AFTER_DENIAL" in options:
                    stages.append("kv")
                self.assert_session_not_published(result, content, keys)
                self.assertEqual([call["stage"] for call in calls], stages)
                for call in calls[2:]:
                    self.assert_contained_session_request(call)
                self.assertNotEqual(result.returncode, 0)
                self.assert_contained(calls, remaining)
                self.assertEqual((content, keys), ("", ""))
                output = result.stdout + result.stderr
                self.assertFalse(DENIAL_MARKER in output, "denial response leaked to runner logs")
                self.assertFalse(
                    "authenticated OpenBao policy denial confirmed" in output,
                    "failed denial was reported as confirmed",
                )

    def test_opt_in_refuses_unsafe_or_coincident_fixture_address_before_requests(self):
        for path in (
            "fixtures/../canary",
            "fixtures/canary?version=1",
            "fixtures/_bao-denial-fixture",
        ):
            with self.subTest(path=path):
                result, calls, remaining, content, keys = self.execute(
                    ASSERT_DENIAL="true", KV_PATH=path
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((calls, remaining, content, keys), ([], [], "", ""))

    def test_failed_responses_never_print_bodies_and_always_clean(self):
        for stage in ("oidc", "auth", "kv"):
            with self.subTest(stage=stage):
                result, calls, remaining, content, keys = self.execute(FAIL_STAGE=stage)
                self.assert_session_not_published(result, content, keys)
                self.assertNotEqual(result.returncode, 0)
                self.assert_contained(calls, remaining)
                output = result.stdout + result.stderr
                self.assertFalse(ERROR_MARKER in output, "error response leaked to runner logs")
                self.assertTrue("HTTP 500" in output, "expected HTTP error status")

    def test_malformed_responses_and_tokens_always_clean(self):
        for option, stages in (
            ("BAD_STAGE", ("oidc", "auth", "kv")),
            ("BAD_TOKEN_STAGE", ("oidc", "auth")),
        ):
            for stage in stages:
                with self.subTest(option=option, stage=stage):
                    result, calls, remaining, content, keys = self.execute(**{option: stage})
                    self.assert_session_not_published(result, content, keys)
                    self.assertNotEqual(result.returncode, 0)
                    self.assert_contained(calls, remaining)
                    output = result.stdout + result.stderr
                    for private in (
                        "malformed_secret_fixture_marker",
                        "sensitive_token_fixture_marker",
                        "Traceback",
                    ):
                        self.assertFalse(
                            private in output, "malformed response diagnostics were not redacted"
                        )

    def test_export_failure_cleans_secret_response(self):
        result, calls, remaining, content, keys = self.execute(EXPORT_FAILURE="1")
        self.assert_session_not_published(result, content, keys)
        self.assertNotEqual(result.returncode, 0)
        self.assert_contained(calls, remaining)
        self.assertFalse("value_fixture" in result.stderr, "value leaked on export failure")

    def test_reserved_and_colliding_environment_keys_are_rejected(self):
        for values in (
            {"sample-key": "first", "sample_key": "second"},
            {"NODE_OPTIONS": "unsafe"},
            {"GITHUB_ENV": "unsafe"},
            {"bad\nname": "unsafe"},
        ):
            with self.subTest(keys=list(values)):
                result, calls, remaining, content, keys = self.execute(values)
                self.assert_session_not_published(result, content, keys)
                self.assertNotEqual(result.returncode, 0)
                self.assert_contained(calls, remaining)
                self.assertEqual(content, "")

    def test_concurrent_readers_have_distinct_private_paths(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: self.execute(), range(2)))
        paths = []
        for result, calls, remaining, content, keys in results:
            self.assert_session_not_published(result, content, keys)
            self.assertEqual(result.returncode, 0, "concurrent read failed")
            self.assert_contained(calls, remaining)
            paths.append({call["out"] for call in calls})
        self.assertFalse(paths[0] & paths[1])


if __name__ == "__main__":
    unittest.main()
