import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import series

BASE = "https://example.test/serie/little-show"

PAGE = (
    '<html><head><title>Little Show (2020) - Stream</title></head><body>'
    '<h1 class="series-title">Little Show</h1><span class="series-year">2020</span>'
    '<div class="season" data-season="1"><h2>Season 1</h2><ul>'
    '<li><a class="episode" data-ep="1" href="/serie/little-show/staffel-1/episode-1">Pilot</a></li>'
    '<li><a class="episode" data-ep="2" href="/serie/little-show/staffel-1/episode-2">Second Day</a></li>'
    '<li><a class="episode" data-ep="3" href="/serie/little-show/staffel-1/episode-3">Third</a></li></ul></div>'
    '<div class="season" data-season="2"><h2>Season 2</h2><ul>'
    '<li><a class="episode" data-ep="1" href="/serie/little-show/staffel-2/episode-1">Back</a></li>'
    '<li><a class="episode" data-ep="2" href="/serie/little-show/staffel-2/episode-2">Again</a></li></ul></div>'
    '</body></html>'
)


def avail(**seasons):
    return {
        int(k[1:]): [{"episode": e, "title": f"t{e}", "url": f"https://x/{k}/{e}"} for e in v]
        for k, v in seasons.items()
    }


def one(page_body, title="<title>X</title>"):
    return f"<html><head>{title}</head><body>{page_body}</body></html>"


class LooksLike(unittest.TestCase):
    def test_true(self):
        self.assertTrue(series.looks_like_series(PAGE))

    def test_no_season(self):
        self.assertFalse(series.looks_like_series("<html><body><h1>Movie</h1></body></html>"))

    def test_season_without_episode(self):
        self.assertFalse(series.looks_like_series('<div class="season" data-season="1"></div>'))

    def test_empty_and_none(self):
        self.assertFalse(series.looks_like_series(""))
        self.assertFalse(series.looks_like_series(None))

    def test_episode_outside_season(self):
        self.assertFalse(series.looks_like_series('<a class="episode" data-ep="1" href="/a">x</a>'))


class ParseSeries(unittest.TestCase):
    def setUp(self):
        self.s = series.parse_series(PAGE, BASE)

    def test_name_year(self):
        self.assertEqual(self.s["name"], "Little Show")
        self.assertEqual(self.s["year"], 2020)

    def test_counts(self):
        self.assertEqual(sorted(self.s["seasons"]), [1, 2])
        self.assertEqual([e["episode"] for e in self.s["seasons"][1]], [1, 2, 3])

    def test_absolute_urls(self):
        self.assertEqual(
            self.s["seasons"][1][0]["url"],
            "https://example.test/serie/little-show/staffel-1/episode-1",
        )

    def test_titles(self):
        self.assertEqual(self.s["seasons"][1][1]["title"], "Second Day")

    def test_year_from_title(self):
        page = one('<div class="season" data-season="1"><a class="episode" data-ep="1" href="/a">A</a></div>',
                   "<title>Foo Bar (1999) - Stream</title>")
        r = series.parse_series(page, "https://h/")
        self.assertEqual(r["year"], 1999)
        self.assertEqual(r["name"], "Foo Bar")

    def test_no_year(self):
        page = one('<h1 class="series-title">Foo</h1><div class="season" data-season="1"><a class="episode" data-ep="1" href="/a">A</a></div>')
        self.assertIsNone(series.parse_series(page, "https://h/")["year"])

    def test_attribute_order_quotes_whitespace(self):
        page = one(
            "<h1   id=t class='series-title' >  Odd   Show </h1>"
            "<div data-season='3'   class='x season y'>"
            "<a href='/e/1'  data-ep = '7' class='episode'>\n  Hello\n  World </a></div>"
        )
        r = series.parse_series(page, "https://h/base/")
        self.assertEqual(r["name"], "Odd Show")
        self.assertEqual(r["seasons"][3][0], {"episode": 7, "title": "Hello World", "url": "https://h/e/1"})

    def test_entities(self):
        page = one(
            '<h1 class="series-title">Tom &amp; Jerry&#39;s</h1>'
            '<div class="season" data-season="1"><a class="episode" data-ep="1" href="/a?x=1&amp;y=2">It&#39;s &lt;b&gt; &quot;ok&quot;</a></div>'
        )
        r = series.parse_series(page, "https://h/")
        self.assertEqual(r["name"], "Tom & Jerry's")
        self.assertEqual(r["seasons"][1][0]["title"], "It's <b> \"ok\"")
        self.assertEqual(r["seasons"][1][0]["url"], "https://h/a?x=1&y=2")

    def test_specials(self):
        page = one('<div class="season" data-season="0"><a class="episode" data-ep="1" href="/s">Sp</a></div>')
        self.assertEqual(list(series.parse_series(page, "https://h/")["seasons"]), [0])

    def test_sorting(self):
        page = one(
            '<div class="season" data-season="10"><a class="episode" data-ep="10" href="/a">a</a><a class="episode" data-ep="9" href="/b">b</a></div>'
            '<div class="season" data-season="2"><a class="episode" data-ep="1" href="/c">c</a></div>'
        )
        r = series.parse_series(page, "https://h/")
        self.assertEqual(list(r["seasons"]), [2, 10])
        self.assertEqual([e["episode"] for e in r["seasons"][10]], [9, 10])

    def test_duplicates_first_wins(self):
        page = one('<div class="season" data-season="1"><a class="episode" data-ep="1" href="/a">first</a><a class="episode" data-ep="1" href="/b">second</a></div>')
        eps = series.parse_series(page, "https://h/")["seasons"][1]
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]["title"], "first")

    def test_bad_links_skipped(self):
        page = one(
            '<div class="season" data-season="1">'
            '<a class="episode" data-ep="1" href="javascript:void(0)">js</a>'
            '<a class="episode" data-ep="2" href="">empty</a>'
            '<a class="episode" data-ep="3">nohref</a>'
            '<a class="episode" data-ep="4" href="mailto:a@b.c">mail</a>'
            '<a class="episode" data-ep="5" href="/ok">ok</a></div>'
        )
        eps = series.parse_series(page, "https://h/")["seasons"][1]
        self.assertEqual([e["episode"] for e in eps], [5])

    def test_absolute_href_kept(self):
        page = one('<div class="season" data-season="1"><a class="episode" data-ep="1" href="http://other.test/x">a</a></div>')
        self.assertEqual(series.parse_series(page, "https://h/")["seasons"][1][0]["url"], "http://other.test/x")

    def test_missing_ep_falls_back_to_href(self):
        page = one('<div class="season" data-season="1"><a class="episode" href="/s/episode-12">a</a></div>')
        self.assertEqual(series.parse_series(page, "https://h/")["seasons"][1][0]["episode"], 12)

    def test_missing_ep_and_no_pattern_skipped(self):
        page = one('<div class="season" data-season="1"><a class="episode" href="/x">a</a><a class="episode" data-ep="2" href="/y">b</a></div>')
        self.assertEqual([e["episode"] for e in series.parse_series(page, "https://h/")["seasons"][1]], [2])

    def test_empty_raises(self):
        with self.assertRaisesRegex(ValueError, "no episodes found"):
            series.parse_series("<html></html>", "https://h/")
        with self.assertRaisesRegex(ValueError, "no episodes found"):
            series.parse_series("", "https://h/")

    def test_bad_season_attr_ignored(self):
        page = one('<div class="season" data-season="x"><a class="episode" data-ep="1" href="/a">a</a></div>')
        with self.assertRaises(ValueError):
            series.parse_series(page, "https://h/")

    def test_nested_div_inside_season(self):
        page = one(
            '<div class="season" data-season="1"><div class="wrap"><a class="episode" data-ep="1" href="/a">a</a></div>'
            '<a class="episode" data-ep="2" href="/b">b</a></div>'
            '<a class="episode" data-ep="9" href="/z">stray</a>'
        )
        self.assertEqual([e["episode"] for e in series.parse_series(page, "https://h/")["seasons"][1]], [1, 2])

    def test_unicode_title(self):
        page = one('<div class="season" data-season="1"><a class="episode" data-ep="1" href="/a">Größe 日本語</a></div>')
        self.assertEqual(series.parse_series(page, "https://h/")["seasons"][1][0]["title"], "Größe 日本語")

    def test_huge_numbers_do_not_crash(self):
        page = one('<div class="season" data-season="%s"><a class="episode" data-ep="1" href="/a">a</a></div>' % ("9" * 5000))
        with self.assertRaises(ValueError):
            series.parse_series(page, "https://h/")

    def test_missing_name_fallback(self):
        page = one('<div class="season" data-season="1"><a class="episode" data-ep="1" href="/a">a</a></div>', "")
        self.assertEqual(series.parse_series(page, "https://h/")["name"], "Unknown Series")


class Selection(unittest.TestCase):
    A = avail(s1=[1, 2, 3, 4], s2=[1, 2], s0=[1])

    def sel(self, text):
        return series.parse_selection(text, self.A)

    def test_all(self):
        self.assertEqual(len(self.sel("all")), 7)
        self.assertEqual(self.sel("ALL")[0], (0, 1))

    def test_season(self):
        self.assertEqual(self.sel("s2"), [(2, 1), (2, 2)])

    def test_season_range(self):
        self.assertEqual(len(self.sel("s1-2")), 6)

    def test_episode(self):
        self.assertEqual(self.sel("s1e3"), [(1, 3)])

    def test_episode_range(self):
        self.assertEqual(self.sel("s1e2-4"), [(1, 2), (1, 3), (1, 4)])

    def test_combination_sorted_dedup(self):
        self.assertEqual(self.sel("s2, s1e1-2, s1e2"), [(1, 1), (1, 2), (2, 1), (2, 2)])

    def test_case_and_whitespace(self):
        self.assertEqual(self.sel("  S1 E2 - 3 ,\tS2E1 "), [(1, 2), (1, 3), (2, 1)])

    def test_specials(self):
        self.assertEqual(self.sel("s0"), [(0, 1)])

    def test_missing_episodes_filtered(self):
        self.assertEqual(self.sel("s1e3-99"), [(1, 3), (1, 4)])

    def test_missing_season_in_range(self):
        self.assertEqual(len(self.sel("s2-9")), 2)

    def test_missing_season_raises(self):
        with self.assertRaisesRegex(ValueError, "nothing matches"):
            self.sel("s9")

    def test_missing_episode_raises(self):
        with self.assertRaises(ValueError):
            self.sel("s1e50")

    def test_empty(self):
        for t in ("", "   ", None):
            with self.assertRaises(ValueError):
                series.parse_selection(t, self.A)

    def test_garbage(self):
        for t in ("banana", "s", "e1", "s1e", "s1-", "s1e1-", "1", "s1,,s2", "s1;s2", "s-1", "all s1", "s1e1-2-3"):
            with self.assertRaises(ValueError, msg=t):
                self.sel(t)

    def test_reversed_range(self):
        with self.assertRaisesRegex(ValueError, "invalid range"):
            self.sel("s2-1")
        with self.assertRaisesRegex(ValueError, "invalid range"):
            self.sel("s1e4-2")

    def test_huge_number(self):
        with self.assertRaises(ValueError):
            self.sel("s" + "9" * 5000)

    def test_message_names_token(self):
        with self.assertRaisesRegex(ValueError, "banana"):
            self.sel("s1, banana")


class Naming(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(series.episode_name("Little Show", 2020, 1, 2, "Second Day"), "Little Show (2020) S01E02 - Second Day")

    def test_no_year(self):
        self.assertEqual(series.episode_name("Little Show", None, 1, 2, "X"), "Little Show S01E02 - X")

    def test_no_title(self):
        self.assertEqual(series.episode_name("Little Show", 2020, 1, 2, ""), "Little Show (2020) S01E02")
        self.assertEqual(series.episode_name("Little Show", 2020, 1, 2, None), "Little Show (2020) S01E02")

    def test_three_digits(self):
        self.assertEqual(series.episode_name("L", None, 1, 100, "t"), "L S01E100 - t")
        self.assertEqual(series.episode_name("L", None, 100, 5, "t"), "L S100E05 - t")

    def test_path_chars_stripped(self):
        n = series.episode_name("A/B:C", 2000, 1, 1, 'x\\y*?"<>|z')
        self.assertEqual(n, "ABC (2000) S01E01 - xyz")

    def test_control_chars(self):
        self.assertEqual(series.episode_name("L", None, 1, 1, "a\x00b\nc\x7f"), "L S01E01 - abc")

    def test_dotty_title(self):
        self.assertEqual(series.episode_name("L", None, 1, 1, ".."), "L S01E01")
        self.assertEqual(series.episode_name("L", None, 1, 1, "..hidden..."), "L S01E01 - hidden")

    def test_title_only_slashes(self):
        self.assertEqual(series.episode_name("L", None, 1, 1, "///"), "L S01E01")

    def test_empty_show(self):
        n = series.episode_name("..", None, 1, 1, "t")
        self.assertTrue(n.startswith("Series S01E01"))
        self.assertNotIn("/", n)

    def test_never_empty_or_dotty(self):
        for show in ("", "/", "...", "\x00"):
            n = series.episode_name(show, None, 1, 1, "")
            self.assertTrue(n and not n.startswith("."))

    def test_unicode_kept(self):
        self.assertEqual(series.episode_name("Café", 2001, 1, 1, "日本語"), "Café (2001) S01E01 - 日本語")

    def test_long_title_cut_utf8(self):
        n = series.episode_name("Show", 2020, 1, 1, "日" * 200)
        self.assertLessEqual(len(n.encode()), 150)
        n.encode().decode()
        self.assertTrue(n.startswith("Show (2020) S01E01 - 日"))

    def test_long_show(self):
        n = series.episode_name("é" * 500, 2020, 12, 34, "t" * 500)
        self.assertLessEqual(len(n.encode()), 150)
        self.assertIn("S12E34", n)

    def test_no_trailing_dot_or_space(self):
        n = series.episode_name("Show", None, 1, 1, "a" * 140 + ". . ")
        self.assertFalse(n.endswith((" ", ".")))

    def test_subdir(self):
        self.assertEqual(series.episode_subdir("Little Show", 2020, 1), "Little Show (2020)/Season 01")
        self.assertEqual(series.episode_subdir("Little Show", None, 12), "Little Show/Season 12")
        self.assertEqual(series.episode_subdir("Little Show", 2020, 100), "Little Show (2020)/Season 100")

    def test_subdir_specials(self):
        self.assertEqual(series.episode_subdir("Little Show", 2020, 0), "Little Show (2020)/Specials")

    def test_subdir_sanitised(self):
        d = series.episode_subdir("../../etc/passwd", None, 1)
        self.assertEqual(d, "etcpasswd/Season 01")
        self.assertEqual(d.count("/"), 1)


class PlanSummary(unittest.TestCase):
    def setUp(self):
        self.s = series.parse_series(PAGE, BASE)

    def test_plan(self):
        p = series.plan(self.s, [(2, 1), (1, 2)])
        self.assertEqual([(i["season"], i["episode"]) for i in p], [(1, 2), (2, 1)])
        self.assertEqual(p[0]["name"], "Little Show (2020) S01E02 - Second Day")
        self.assertEqual(p[0]["subdir"], "Little Show (2020)/Season 01")
        self.assertEqual(p[0]["url"], "https://example.test/serie/little-show/staffel-1/episode-2")
        self.assertEqual(set(p[0]), {"season", "episode", "url", "name", "subdir"})

    def test_plan_skips_unknown_and_dups(self):
        p = series.plan(self.s, [(1, 1), (1, 1), (9, 9)])
        self.assertEqual(len(p), 1)

    def test_plan_empty(self):
        self.assertEqual(series.plan(self.s, []), [])

    def test_summary(self):
        sel = series.parse_selection("all", self.s["seasons"])
        self.assertEqual(
            series.summary_lines(self.s, sel),
            ["Little Show (2020)", "2 seasons, 5 episodes selected", "S1: E1-3 (3)", "S2: E1-2 (2)"],
        )

    def test_summary_gaps_and_singular(self):
        a = {1: [{"episode": e, "title": "", "url": "https://x"} for e in (1, 2, 3, 5, 7, 8)]}
        s = {"name": "Z", "year": None, "seasons": a}
        sel = [(1, 1), (1, 2), (1, 3), (1, 5), (1, 7), (1, 8)]
        self.assertEqual(series.summary_lines(s, sel), ["Z", "1 season, 6 episodes selected", "S1: E1-3, E5, E7-8 (6)"])
        self.assertEqual(series.summary_lines(s, [(1, 5)])[1], "1 season, 1 episode selected")

    def test_summary_unsorted_input(self):
        lines = series.summary_lines(self.s, [(2, 2), (1, 3), (1, 2)])
        self.assertEqual(lines[2:], ["S1: E2-3 (2)", "S2: E2 (1)"])


if __name__ == "__main__":
    unittest.main()
