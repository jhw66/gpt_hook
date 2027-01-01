import unittest

from codex_monitor.intervals import union


class Intervals(unittest.TestCase):
    def test_parallel(self):
        self.assertEqual(union([(0, 10), (0, 10)]), 10)

    def test_nested(self):
        self.assertEqual(union([(0, 10), (2, 5), (4, 8)]), 10)

    def test_sequential(self):
        reasoning = union([(2, 4), (14, 16)])
        body = union([(16, 19)])
        known = union([(2, 4), (4, 14), (14, 16), (16, 19)])
        self.assertEqual(19 - known, 2)
        self.assertEqual(80 / reasoning, 20)
        self.assertEqual(120 / body, 40)

    def test_clip(self):
        self.assertEqual(union([(-5, 5), (8, 20)], (0, 10)), 7)

    def test_missing(self):
        self.assertEqual(union([(None, 4), (3, None), (4, 2)]), 0)


if __name__ == '__main__':
    unittest.main()
