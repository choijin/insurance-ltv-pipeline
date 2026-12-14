import unittest

from insurance_ltv.ltv import projected_value as value


class TestValue(unittest.TestCase):
    def test_partial(self):
        self.assertAlmostEqual(value([(0.8, 0.75, 2000, 1200, 300)], 0), 300)

    def test_lapse(self):
        self.assertEqual(value([(0, 1, 2000, 1200, 300), (1, 1, 2000, 1200, 300)]), 0)

    def test_two_terms(self):
        self.assertAlmostEqual(value([(0.8, 1, 2000, 1200, 300)] * 2, 0), 720)

    def test_discount(self):
        self.assertAlmostEqual(value([(1, 1, 1000, 900, 0)], 0.1), 100 / 1.1)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            value([(2, 1, 1, 1, 1)])
