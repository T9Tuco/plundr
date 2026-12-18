import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze

BASE = "https://tv.example/show/little-show"


def eps(season, n):
    return "".join(f'<li><a href="{BASE}/season-{season}/episode-{e}">Episode {e}</a></li>' for e in range(1, n + 1))


def menu(n=25):
    return "".join(f'<li><a href="/genre/g{i}">Genre {i}</a></li>' for i in range(n))


class WrapperNoiseTest(unittest.TestCase):
    def counts(self, html):
        show = analyze.discover(lambda u, r=None: (u, html), BASE)
        return show and {n: len(v) for n, v in show["seasons"].items()}

    def test_wrapper_with_a_menu_class_around_everything(self):
        html = f'<html><body class="menu-open sidebar-collapse"><div class="page-wrapper has-sidebar"><ul>{menu()}</ul><h2>Season 1</h2><ul>{eps(1, 12)}</ul></div></body></html>'
        self.assertEqual(self.counts(html), {1: 12})

    def test_real_sidebar_is_still_ignored(self):
        side = "".join(f'<li><a href="/show/other{i}/season-1/episode-{i}">Episode {i}</a></li>' for i in range(1, 8))
        html = f'<html><body><ul>{menu(30)}</ul><h2>Season 1</h2><ul>{eps(1, 10)}</ul><aside class="sidebar related"><ul>{side}</ul></aside></body></html>'
        self.assertEqual(self.counts(html), {1: 10})

    def test_episodes_inside_a_small_sidebar_only_are_rejected(self):
        html = f'<html><body><p>hello</p><aside class="sidebar related"><ul>{eps(1, 6)}</ul></aside></body></html>'
        self.assertIsNone(self.counts(html))


if __name__ == "__main__":
    unittest.main()


class LastResortTest(unittest.TestCase):
    def test_strong_list_in_a_menu_named_box_is_accepted_with_a_note(self):
        html = f'<html><body><p>hi</p><div class="menu"><ul>{eps(1, 12)}</ul></div></body></html>'
        show = analyze.discover(lambda u, r=None: (u, html), BASE)
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 12})
        self.assertTrue(any("menu or sidebar" in w for w in show["warnings"]))

    def test_short_list_in_a_menu_is_still_rejected(self):
        html = f'<html><body><p>hi</p><div class="menu"><ul>{eps(1, 5)}</ul></div></body></html>'
        self.assertIsNone(analyze.discover(lambda u, r=None: (u, html), BASE))

    def test_diagnosis_names_the_cause(self):
        html = f'<html><body><p>hi</p><div class="menu"><ul>{eps(1, 5)}</ul></div></body></html>'
        self.assertTrue(any("word menu" in l for l in analyze.diagnose(html, BASE)))


class BootstrapNavTest(unittest.TestCase):
    def test_episode_list_with_a_nav_class_and_season_links(self):
        select = f'<select name="season"><option value="{BASE}/season-1">Season 1</option><option value="{BASE}/season-2">Season 2</option></select>'
        html = (f'<html><body><nav class="navbar"><a href="/">Home</a><a href="/series">Series</a></nav>{select}<ul class="nav nav-pills">{eps(1, 12)}</ul>'
                f'<a href="{BASE}/season-1">Season 1</a><a href="{BASE}/season-2">Season 2</a></body></html>')
        pages = {BASE: html}

        def fetch(u, r=None):
            if u in pages:
                return u, pages[u]
            raise OSError("404")

        show = analyze.discover(fetch, BASE)
        self.assertIsNotNone(show)
        self.assertEqual(len(show["seasons"][1]), 12)


class SmallGroupTest(unittest.TestCase):
    def test_tiny_accepted_group_does_not_hide_the_real_list(self):
        side = "".join(f'<li><a href="{BASE}/season-1/episode-{e}">Episode {e}</a></li>' for e in (1, 2))
        html = (f'<html><body><div class="box"><ul>{side}</ul></div><ul class="nav nav-pills">'
                + "".join(f'<li class="nav-item"><a href="{BASE}/staffel-2/folge-{e}">{e}</a></li>' for e in range(1, 31))
                + "</ul></body></html>")
        show = analyze.discover(lambda u, r=None: (u, html), BASE)
        self.assertIsNotNone(show)
        self.assertEqual(len(show["seasons"][2]), 30)
