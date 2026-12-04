import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skull

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def visible(line):
    return len(ANSI.sub("", line))


class RenderTest(unittest.TestCase):
    def test_every_row_has_full_width(self):
        for jaw in (False, True):
            for line in skull.render((200, 20, 20), jaw):
                self.assertEqual(visible(line), skull.W)

    def test_row_count(self):
        self.assertEqual(len(skull.render((200, 20, 20), False)), skull.ROWS)

    def test_reveal_hides_lower_rows(self):
        lines = skull.render((200, 20, 20), False, reveal=3)
        self.assertTrue(all(line == " " * skull.W for line in lines[3:]))

    def test_reveal_zero_is_blank(self):
        self.assertTrue(all(line == " " * skull.W for line in skull.render((200, 20, 20), False, reveal=0)))

    def test_open_jaw_keeps_height(self):
        self.assertEqual(len(skull.grid(True)), skull.H + skull.OPEN)

    def test_jaw_moves_down_when_open(self):
        closed = sum(1 for row in skull.grid(False)[-2:] for p in row if p)
        opened = sum(1 for row in skull.grid(True)[-2:] for p in row if p)
        self.assertGreater(opened, closed)
