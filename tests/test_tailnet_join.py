"""Every tailnet join must keep the runner's own DNS and network routes."""

import re
import unittest
from pathlib import Path

GITHUB = Path(__file__).resolve().parents[1] / ".github"
JOIN = "uses: tailscale/github-action@"


def join_args():
    """Map each file that joins the tailnet to the argument list of each of its joins."""
    joins = {}
    for path in sorted(GITHUB.rglob("*.yml")):
        for step in path.read_text(encoding="utf-8").split(JOIN)[1:]:
            step = re.split(r"\n\s*- (?:name|id|uses|run):", step, maxsplit=1)[0]
            found = re.search(r"^\s+args: (.+)$", step, re.MULTILINE)
            args = found.group(1).split() if found else []
            joins.setdefault(path.relative_to(GITHUB).as_posix(), []).append(args)
    return joins


class TailnetJoinTest(unittest.TestCase):
    def test_every_join_refuses_tailnet_dns_and_subnet_routes(self):
        joins = join_args()
        self.assertTrue(joins)
        for path, steps in joins.items():
            for args in steps:
                with self.subTest(path=path):
                    self.assertIn("--accept-dns=false", args)
                    self.assertIn("--accept-routes=false", args)


if __name__ == "__main__":
    unittest.main()
