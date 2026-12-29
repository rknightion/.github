"""Exercise the real broker request helper without contacting a live broker."""

import json
import os
import subprocess
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event, Thread

from test_action_shell import ACTIONS, step_script


class ActionRequestsTest(unittest.TestCase):
    def shared_request(self, status):
        received = []
        done = Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.path)
                if status is None and done.wait(3):
                    return
                self.send_response_only(status or 200)
                self.end_headers()

        with HTTPServer(("localhost", 0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
            thread = Thread(target=server.serve_forever, args=(0.05,))
            thread.start()
            try:
                # Scale down the production deadline for the loopback fixture.
                script = """
source "$1"
curl() {
  if [[ " $* " == *" --connect-timeout 10 "* && " $* " == *" --max-time 30 "* ]]; then
    command curl "$@" --max-time 0.5
  else
    command curl "$@"
  fi
}
bao_req body mint -X POST "$2"
"""
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        script,
                        "bash",
                        ACTIONS / "_bao-common/bao-lib.sh",
                        f"http://localhost:{server.server_port}/mint",
                    ],
                    cwd=tmp,
                    env={"PATH": os.environ["PATH"], "HOME": tmp},
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                self.assertEqual(received, ["/mint"])
                self.assertEqual(result.returncode, 1)
                return result.stdout
            finally:
                done.set()
                server.shutdown()
                thread.join()

    def test_shared_redirect(self):
        self.assertIn("mint returned HTTP 302", self.shared_request(302))

    def test_shared_deadline(self):
        self.assertIn("mint did not complete", self.shared_request(None))

    def test_mint_session_config(self):
        script = step_script("broker-token", "    - name: Mint a scoped installation token")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stub = root / "curl"
            stub.write_text("""#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
out = pathlib.Path(args[args.index('-o') + 1])
with open('calls', 'a') as calls:
    print(json.dumps(args), file=calls)
if '--config' in args:
    config = pathlib.Path(args[args.index('--config') + 1])
    assert config.stat().st_mode & 0o777 == 0o600
    assert config.read_text().strip() == 'header = "X-Vault-Token: synthetic-session"'
out.write_text(json.dumps({
    'jwt.json': {'value': 'jwt'},
    'auth.json': {'auth': {'client_token': 'synthetic-session'}},
    'token.json': {'data': {'token': 'installation'}},
}[out.name]))
print('200 100')
""")
            stub.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", script],
                cwd=root,
                env={
                    "PATH": directory + os.pathsep + os.environ["PATH"],
                    "GITHUB_ACTION_PATH": str(ACTIONS / "broker-token"),
                    "GITHUB_OUTPUT": "output",
                    "BAO_ROLE": "example",
                    "BAO_ADDR": "https://broker.example.test",
                    "PERMISSION_SET": "example",
                    "ACTIONS_ID_TOKEN_REQUEST_URL": "https://oidc.example.test/?a=b",
                    "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "fixture",
                },
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [json.loads(line) for line in (root / "calls").read_text().splitlines()]
            self.assertEqual(len(calls), 3)
            self.assertNotIn("synthetic-session", " ".join(calls[-1]))
            self.assertIn("--config", calls[-1])
            self.assertTrue(all(args[0] == "-q" for args in calls))
            self.assertEqual((root / "output").read_text(), "token=installation\n")


class BrokerRequestsTest(unittest.TestCase):
    def request(self, responses):
        script = step_script("broker-token", "    - name: Mint a scoped installation token")
        helper = script[script.index("req() {") : script.index("\n# ::add-mask::")]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "responses").write_text(json.dumps(responses))
            stub = root / "curl"
            stub.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(os.environ['STUB_ROOT'])
count = root / 'count'
n = int(count.read_text()) if count.exists() else 0
count.write_text(str(n + 1))
args = sys.argv[1:]
assert args[args.index('--connect-timeout') + 1] == '10'
assert args[args.index('--max-time') + 1] == '30'
assert args[args.index('-w') + 1] == '%{http_code} %{size_request}'
rc, status, sent = json.loads((root / 'responses').read_text())[n]
pathlib.Path(args[args.index('-o') + 1]).write_text('synthetic-secret-body')
print(f'{status} {sent}', end='')
sys.exit(rc)
""")
            stub.chmod(0o755)
            sleeper = root / "sleep"
            sleeper.write_text('#!/bin/sh\n[ "$1" = 2 ]\n')
            sleeper.chmod(0o755)
            env = dict(
                os.environ, STUB_ROOT=directory, PATH=directory + os.pathsep + os.environ["PATH"]
            )
            result = subprocess.run(
                [
                    "bash",
                    "-euo",
                    "pipefail",
                    "-c",
                    helper
                    + '\nreq "$STUB_ROOT/body" "auth/gha/login" https://broker.example.test/login',
                ],
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            count = int((root / "count").read_text())
            self.assertNotIn("synthetic-secret-body", result.stdout + result.stderr)
            return result, count

    def test_success(self):
        result, count = self.request([(0, 200, 100)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(count, 1)

    def test_pre_request_failures_recover(self):
        for rc in (6, 7, 28):
            with self.subTest(rc=rc):
                result, count = self.request([(rc, "000", 0), (0, 200, 100)])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(count, 2)
                self.assertIn("auth/gha/login failed before sending", result.stdout)

    def test_outage_is_bounded_and_names_stage(self):
        result, count = self.request([(28, "000", 0)] * 3)
        self.assertEqual(result.returncode, 28)
        self.assertEqual(count, 3)
        self.assertIn("::error::auth/gha/login failed (curl 28, attempt 3/3)", result.stdout)

    def test_no_replay_after_request_or_tls_failure(self):
        for rc, sent in ((28, 100), (52, 100), (56, 100), (60, 0)):
            with self.subTest(rc=rc):
                result, count = self.request([(rc, "000", sent)])
                self.assertEqual(result.returncode, rc)
                self.assertEqual(count, 1)

    def test_http_errors_and_redirects_are_not_retried(self):
        for code in (302, 400, 401, 403, 429, 500, 503):
            with self.subTest(code=code):
                result, count = self.request([(0, code, 100)])
                self.assertEqual(result.returncode, 1)
                self.assertEqual(count, 1)
                self.assertIn(f"auth/gha/login returned HTTP {code}", result.stdout)


if __name__ == "__main__":
    unittest.main()
