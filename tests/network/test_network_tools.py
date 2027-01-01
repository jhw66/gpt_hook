import unittest

from codex_monitor.network.connections import endpoint


class NetworkToolTests(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(endpoint(('::1', 443)), '[::1]:443')
        self.assertEqual(endpoint(('127.0.0.1', 80)), '127.0.0.1:80')
        self.assertFalse(endpoint(()))
