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

    def test_progress_bar_is_ascii(self):
        bar = theme.progress_bar("50.0%", "1.0 GB", "2MiB/s", "01:00")
        self.assertTrue(bar.startswith("[" + "#" * 15 + "-" * 15 + "]"))

    def test_progress_bar_full(self):
        self.assertTrue(theme.progress_bar("100%", "1 GB", "1MiB/s", "00:00").startswith("[" + "#" * 30 + "]"))

    def test_progress_bar_unknown_percent(self):
        self.assertTrue(theme.progress_bar("N/A", "?", "?", "?").startswith("[" + "-" * 30 + "]"))

    def test_progress_bar_is_clamped(self):
        self.assertTrue(theme.progress_bar("250%", "1 GB", "1MiB/s", "00:00").startswith("[" + "#" * 30 + "]"))


class ColourOutputTest(unittest.TestCase):
    def setUp(self):
        self.enabled = theme.enabled
        theme.enabled = True

    def tearDown(self):
        theme.enabled = self.enabled

    def test_colour_wraps_text(self):
        self.assertEqual(theme.c(theme.GOLD, "x"), "\x1b[38;5;220mx\x1b[0m")

    def test_bold_colour(self):
        self.assertEqual(theme.c(theme.RED, "x", True), "\x1b[1;38;5;160mx\x1b[0m")

    def test_errors_are_highlighted(self):
        self.assertIn("\x1b[1;38;5;160m", theme.log_line("ERROR: boom"))

    def test_done_is_highlighted(self):
        self.assertIn("\x1b[1;38;5;220m", theme.log_line("DONE: x"))

    def test_fit_keeps_short_text(self):
        self.assertEqual(theme.fit("short"), "short")

    def test_fit_shortens_long_text(self):
        cols, _ = theme.size()
        self.assertLessEqual(len(theme.fit("x" * 500)), cols)


class LayoutTest(unittest.TestCase):
    def test_rows_do_not_overlap(self):
        self.assertLess(theme.LOGO_TOP + theme.LOGO_H - 1, theme.STATUS_ROW)
        self.assertLess(theme.STATUS_ROW, theme.CONTENT_ROW)

    def test_title_rows_fit_into_logo(self):
        self.assertLess(max(theme.TITLE_ROWS), theme.LOGO_H)

    def test_eye_rows_fit_into_logo(self):
        self.assertLess(max(theme.EYE_ROWS), theme.LOGO_H)

    def test_skull_pad_leaves_a_gap(self):
        self.assertGreater(theme.SKULL_PAD, theme.skull.W + 2)


if __name__ == "__main__":
    unittest.main()
