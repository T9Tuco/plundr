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


class GridTest(unittest.TestCase):
    def test_skull_pixels_are_not_covered_by_bones(self):
        pix = skull._pix()
        for y in range(skull.H):
            for x in range(skull.OX + 4, skull.OX + skull.SW - 4):
                if skull.OX + 8 <= x < skull.OX + 20 and 6 <= y <= 12:
                    self.assertIsNotNone(pix[y][x])

    def test_bones_reach_the_corners(self):
        pix = skull._pix()
        self.assertIsNotNone(pix[3][2])
        self.assertIsNotNone(pix[23][2])

    def test_mouth_is_dark_when_open(self):
        grid = skull.grid(True)
        self.assertEqual(grid[22][skull.OX + 10][2], "m")


class ColorTest(unittest.TestCase):
    def test_gray_ramp(self):
        self.assertEqual(skull.rgb_of(232), (8, 8, 8))

    def test_cube_corner(self):
        self.assertEqual(skull.rgb_of(231), (255, 255, 255))

    def test_index_stays_in_palette(self):
        for rgb in ((236, 224, 196), (0, 0, 0), (255, 215, 0), (58, 18, 20)):
            self.assertTrue(16 <= skull._index(rgb) <= 255)


class PaletteTest(unittest.TestCase):
    def test_shadow_keeps_its_red_tint_in_256_colours(self):
        r, g, b = skull.rgb_of(skull._index(skull._SHADOW))
        self.assertGreater(r, g * 2)

    def test_bone_stays_warm_and_light(self):
        r, g, b = skull.rgb_of(skull._index(skull.BONE))
        self.assertGreater(r, 180)

    def test_eye_red_is_not_turned_grey(self):
        r, g, b = skull.rgb_of(skull._index((200, 20, 20)))
        self.assertGreater(r - max(g, b), 100)


class TitleTest(unittest.TestCase):
    def test_every_row_has_full_width(self):
        for line in skull.title_lines():
            self.assertEqual(visible(line), skull.TW)

    def test_row_count(self):
        self.assertEqual(len(skull.title_lines()), skull.TH // 2)

    def test_reveal_zero_is_blank(self):
        self.assertTrue(all(line == " " * skull.TW for line in skull.title_lines(0)))

    def test_shine_keeps_width(self):
        for line in skull.title_lines(skull.TW, 20.0):
            self.assertEqual(visible(line), skull.TW)

    def test_nan_shine_does_not_raise(self):
        for line in skull.title_lines(skull.TW, float("nan")):
            self.assertEqual(visible(line), skull.TW)

    def test_all_letters_have_pixels(self):
        pix = skull._title_pix()
        for i in range(len(skull.NAME)):
            x0 = i * (skull._LETTER_W + skull._GAP)
            lit = sum(1 for y in range(skull.TH) for x in range(x0, x0 + skull._LETTER_W) if pix[y][x])
            self.assertGreater(lit, 10)


if __name__ == "__main__":
    unittest.main()
