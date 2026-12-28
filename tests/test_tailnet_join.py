"""Every tailnet join must keep the runner's own DNS and network routes."""

import re
import unittest
from pathlib import Path

GITHUB = Path(__file__).resolve().parents[1] / ".github"
JOIN = "uses: tailscale/github-action@"
STEP = re.compile(r"^ +- (?=\w[\w-]*:)", re.MULTILINE)


def joins():
    """Yield the path, join step and following step of every tailnet join in the hub."""
    for path in sorted(GITHUB.rglob("*.yml")):
        steps = STEP.split(path.read_text(encoding="utf-8"))
        for step, following in zip(steps, [*steps[1:], ""], strict=True):
            if JOIN in step:
                yield path.relative_to(GITHUB).as_posix(), step, following


class TailnetJoinTest(unittest.TestCase):
    def test_every_join_keeps_the_runner_dns_and_routes(self):
        found = list(joins())
        self.assertTrue(found)
        for path, step, following in found:
            with self.subTest(path=path):
                args = re.search(r"^ +args: (.+)$", step, re.MULTILINE)
                self.assertIsNotNone(args)
                # The action already passes --accept-routes, and tailscale rejects a repeated flag.
                self.assertEqual(args.group(1).split(), ["--accept-dns=false"])
                self.assertIn("run: sudo tailscale set --accept-routes=false\n", following)
                condition = re.search(r"^ +if: (.+)$", step, re.MULTILINE).group(1)
                self.assertIn(f"if: {condition} && runner.os != 'Windows'\n", following)


if __name__ == "__main__":
    unittest.main()
