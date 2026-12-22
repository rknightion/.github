import unittest
from unittest.mock import MagicMock


class ProofTests(unittest.TestCase):
    def test_proof(self):
        double = MagicMock()
        double.call()
        double.call.assert_called_once()
