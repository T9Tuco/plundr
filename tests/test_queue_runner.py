import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import queue_runner


class ValidateSubdirTest(unittest.TestCase):
    def test_none_stays_none(self):
        self.assertIsNone(queue_runner.validate_subdir(None))

    def test_nested_relative_path_is_accepted(self):
        self.assertEqual(queue_runner.validate_subdir("Little Show (2020)/Season 01"), "Little Show (2020)/Season 01")

    def test_single_part_is_accepted(self):
        self.assertEqual(queue_runner.validate_subdir("Show"), "Show")

    def test_absolute_path_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir("/etc")

    def test_parent_reference_is_rejected(self):
        for bad in ("..", "a/..", "../a", "a/../b"):
            with self.assertRaises(ValueError, msg=bad):
                queue_runner.validate_subdir(bad)

    def test_dot_part_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir("a/./b")

    def test_empty_parts_are_rejected(self):
        for bad in ("", "a//b", "a/", " /a"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                queue_runner.validate_subdir(bad)

    def test_backslash_and_nul_are_rejected(self):
        for bad in ("a\\b", "a\x00b"):
            with self.assertRaises(ValueError):
                queue_runner.validate_subdir(bad)

    def test_non_string_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir(5)


if __name__ == "__main__":
    unittest.main()
