"""container-publish reruns every RUN layer at least once a day.

The registry build cache replays a RUN layer whose command never changes, so an OS package upgrade
would stay at the packages of the day it was first built. BUILDKIT_SANDBOX_HOSTNAME is part of
BuildKit's cache key for every RUN step and needs no ARG in the Dockerfile, so a value that changes
each UTC day bounds that age. These tests run the workflow's own shell with a fake `date` and read
the build arguments the build step would then receive.
"""

import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/container-publish.yml").read_text()
STEPS = re.split(r"^(?=      - name: )", WORKFLOW.split("\n  merge:\n", 1)[0], flags=re.MULTILINE)
BUILD_INDEX = next(
    i for i, s in enumerate(STEPS) if s.startswith("      - name: Build OCI layout\n")
)


def day_env(day):
    """GITHUB_ENV after the steps before the build that read the clock, on the given UTC day."""
    env = {}
    for text in STEPS[:BUILD_INDEX]:
        if "date -u" not in text:
            continue
        script = textwrap.dedent(re.split(r"^        run: \|\n", text, flags=re.MULTILINE)[1])
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "date"
            fake.write_text(f'#!/bin/sh\n[ "$*" = "-u +%F" ] || exit 64\necho {day}\n')
            fake.chmod(0o755)
            output = Path(tmp) / "github-env"
            subprocess.run(
                ["bash", "-euo", "pipefail", "-c", script],
                env={"PATH": f"{tmp}:{os.environ['PATH']}", "GITHUB_ENV": str(output)},
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            env.update(re.findall(r"^(\w+)=(.*)$", output.read_text(), re.MULTILINE))
    return env


def build_args(day):
    """The build arguments in order, as buildx reads them: the last value of a name wins."""
    block = re.search(
        r"^          build-args: \|\n((?:^            .*\n)+)", STEPS[BUILD_INDEX], re.MULTILINE
    )
    if block is None:
        raise AssertionError("the build step passes no build-args")
    env = day_env(day)
    text = re.sub(r"\$\{\{ env\.(\w+) \}\}", lambda m: env.get(m[1], ""), block[1])
    # A caller that sets the same argument must not be able to freeze the key.
    text = text.replace("${{ inputs.build-args }}", "BUILDKIT_SANDBOX_HOSTNAME=caller")
    return dict(re.findall(r"^\s*(\w+)=(.*)$", text, re.MULTILINE))


class RunLayerRefresh(unittest.TestCase):
    def test_a_new_day_changes_the_cache_key_of_every_run_step(self):
        first = build_args("2026-01-01")["BUILDKIT_SANDBOX_HOSTNAME"]
        second = build_args("2026-01-02")["BUILDKIT_SANDBOX_HOSTNAME"]
        self.assertNotEqual(first, second, "a RUN layer would be replayed on a later day")

    def test_builds_on_one_day_share_the_cache(self):
        self.assertEqual(build_args("2026-01-01"), build_args("2026-01-01"))

    def test_the_value_is_a_valid_hostname(self):
        value = build_args("2026-01-01")["BUILDKIT_SANDBOX_HOSTNAME"]
        self.assertRegex(value, r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


if __name__ == "__main__":
    unittest.main()
