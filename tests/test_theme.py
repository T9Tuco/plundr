import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import theme


class PlainOutputTest(unittest.TestCase):
    def setUp(self):
        self.enabled = theme.enabled
        theme.enabled = False

    def tearDown(self):
        theme.enabled = self.enabled

    def test_colour_is_skipped(self):
        self.assertEqual(theme.c(theme.GOLD, "text"), "text")

    def test_stamp_has_time_prefix(self):
        self.assertRegex(theme.stamp("hello"), r"^\[\d\d:\d\d:\d\d\] hello$")

    def test_log_line_is_unchanged(self):
        self.assertEqual(theme.log_line("[08:00:00] DONE: x"), "[08:00:00] DONE: x")
