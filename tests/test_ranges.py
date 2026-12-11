import unittest

from app.services.ranges import RangeNotSatisfiable, parse_range


class RangeTests(unittest.TestCase):
    def test_none_and_unknown_units_ignored(self):
        self.assertIsNone(parse_range(None, 100))
        self.assertIsNone(parse_range("", 100))
        self.assertIsNone(parse_range("items=0-5", 100))

    def test_valid_ranges(self):
        self.assertEqual(parse_range("bytes=0-0", 100), (0, 0))
        self.assertEqual(parse_range("bytes=10-19", 100), (10, 19))
        self.assertEqual(parse_range("bytes=90-", 100), (90, 99))
        self.assertEqual(parse_range("bytes=90-5000", 100), (90, 99))
        self.assertEqual(parse_range("bytes=-10", 100), (90, 99))
        self.assertEqual(parse_range("bytes=-500", 100), (0, 99))
        self.assertEqual(parse_range(" Bytes=5-6 ", 100), (5, 6))

    def test_invalid_ranges(self):
        for h in ["bytes=100-", "bytes=100-200", "bytes=20-10", "bytes=-0", "bytes=-", "bytes=abc",
                  "bytes=0-1,5-6", "bytes=1-2-3", "bytes=-1-2", "bytes=0-" + "9" * 30, "bytes=" + "9" * 30 + "-"]:
            with self.subTest(header=h), self.assertRaises(RangeNotSatisfiable):
                parse_range(h, 100)

    def test_empty_file(self):
        with self.assertRaises(RangeNotSatisfiable):
            parse_range("bytes=0-0", 0)
        self.assertIsNone(parse_range(None, 0))


if __name__ == "__main__":
    unittest.main()
