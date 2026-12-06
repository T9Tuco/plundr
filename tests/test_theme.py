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


class KeysTest(unittest.TestCase):
    def test_arrow_keys(self):
        self.assertEqual(theme.keys_of(b"\x1b[A"), ["up"])
        self.assertEqual(theme.keys_of(b"\x1b[B"), ["down"])
        self.assertEqual(theme.keys_of(b"\x1bOA\x1bOB"), ["up", "down"])

    def test_vim_keys_and_tab(self):
        self.assertEqual(theme.keys_of(b"kjk\t"), ["up", "down", "up", "down"])

    def test_repeated_keys_arrive_in_one_chunk(self):
        self.assertEqual(theme.keys_of(b"\x1b[B\x1b[B\x1b[B"), ["down", "down", "down"])
        self.assertEqual(theme.keys_of(b"jj"), ["down", "down"])

    def test_enter_and_escape(self):
        self.assertEqual(theme.keys_of(b"\r"), ["enter"])
        self.assertEqual(theme.keys_of(b"\n"), ["enter"])
        self.assertEqual(theme.keys_of(b"\x1b"), ["esc"])
        self.assertEqual(theme.keys_of(b"q"), ["esc"])

    def test_control_keys(self):
        self.assertEqual(theme.keys_of(b"\x03\x04"), ["ctrl-c", "ctrl-d"])

    def test_digits(self):
        self.assertEqual(theme.keys_of(b"12"), ["1", "2"])

    def test_unknown_input_is_ignored_but_counted(self):
        self.assertEqual(theme.keys_of("é".encode()), ["other"])
        self.assertEqual(theme.keys_of(b"\x1b[C"), ["other"])
        self.assertEqual(theme.keys_of(b"\x1b[1;5D"), ["other"])

    def test_escape_followed_by_an_arrow_is_two_keys(self):
        self.assertEqual(theme.keys_of(b"\x1b\x1b[A"), ["esc", "up"])


class VisibleOptionsTest(unittest.TestCase):
    def setUp(self):
        self.size = theme.size

    def tearDown(self):
        theme.size = self.size

    def test_short_lists_show_everything(self):
        theme.size = lambda: (100, 32)
        self.assertEqual(theme.visible_options(4, 17), 4)

    def test_long_lists_are_limited_to_the_window(self):
        theme.size = lambda: (88, 26)
        self.assertEqual(theme.visible_options(13, 17), 6)

    def test_hint_and_heading_always_fit(self):
        theme.size = lambda: (88, 26)
        top = 17
        self.assertLessEqual(top + theme.visible_options(50, top) + 2, 26)

    def test_never_less_than_one_option(self):
        theme.size = lambda: (88, 26)
        self.assertEqual(theme.visible_options(5, 30), 1)


class OptionLineTest(unittest.TestCase):
    def setUp(self):
        self.enabled = theme.enabled
        theme.enabled = False

    def tearDown(self):
        theme.enabled = self.enabled

    def test_numbers_are_right_aligned(self):
        self.assertEqual(theme._option_line(8, "x", False, 2), "     9  x")
        self.assertEqual(theme._option_line(9, "x", False, 2), "    10  x")

    def test_selected_line_has_a_marker(self):
        self.assertTrue(theme._option_line(0, "x", True).lstrip().startswith("▸"))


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
