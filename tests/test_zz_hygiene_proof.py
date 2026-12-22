import unittest
from unittest.mock import MagicMock


class ProofTests(unittest.TestCase):
    def test_proof(self):
        # hygiene-allow: unspecced-mock proof that the marker works, never merged
        double = MagicMock()
        double.call()
        double.call.assert_called_once()
