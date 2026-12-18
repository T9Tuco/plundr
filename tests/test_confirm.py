import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze
import fakesite
import movie
import theme


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as buf:
        result = fn(*args, **kwargs)
    return result, buf.getvalue()


def show_of(seasons, warnings=(), name="Little Show", year=2020):
    return {
        "name": name,
        "year": year,
        "seasons": {n: [{"episode": e, "title": f"T{e}", "url": f"https://x/{n}/{e}"} for e in range(1, c + 1)] for n, c in seasons.items()},
        "warnings": list(warnings),
        "method": "test",
        "pages": 1,
    }


class OverviewTextTest(unittest.TestCase):
    def test_full_overview(self):
        show = show_of({1: 12, 2: 13})
        lines = analyze.overview(show, movie.all_episodes(show), 20)
        self.assertEqual([t for t, _ in lines], ["Little Show (2020)", "2 seasons, 25 episodes", "Season 1: 12 episodes (E1-12)", "Season 2: 13 episodes (E1-13)"])

    def test_partial_selection_is_described(self):
        show = show_of({1: 12, 2: 13})
        lines = analyze.overview(show, [(1, 1), (1, 2), (2, 5)], 20)
        texts = [t for t, _ in lines]
        self.assertEqual(texts[1], "2 seasons, 25 episodes, 3 selected")
        self.assertIn("S1: E1-2 (2)", texts)
        self.assertIn("S2: E5 (1)", texts)

    def test_warnings_are_flagged(self):
        show = show_of({1: 3}, ["Season 1 has gaps: E2 missing"])
        lines = analyze.overview(show, movie.all_episodes(show), 20)
        self.assertEqual(lines[-1], ("Season 1 has gaps: E2 missing", "warn"))

    def test_small_terminals_get_a_compact_view(self):
        show = show_of({n: 10 for n in range(1, 13)}, ["a", "b", "c"])
        lines = analyze.overview(show, movie.all_episodes(show), 4)
        self.assertLessEqual(len(lines), 4)
        self.assertTrue(any(t.startswith("S1 10") for t, _ in lines))
        self.assertIn("(+2 more)", lines[-1][0])

    def test_compact_line_is_cut_cleanly(self):
        show = show_of({n: 10 for n in range(1, 60)})
        text = analyze.compact_seasons(show, 40)
        self.assertLessEqual(len(text), 45)
        self.assertTrue(text.endswith("..."))

    def test_two_rows_become_one_line_plus_a_warning(self):
        show = show_of({n: 10 for n in range(1, 13)}, ["gap in season 2", "other"])
        lines = analyze.overview(show, movie.all_episodes(show), 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0][0].startswith("Little Show (2020): 12 seasons, 120 episodes"))
        self.assertEqual(lines[1], ("gap in season 2 (+1 more)", "warn"))

    def test_one_row_counts_the_hidden_warnings(self):
        show = show_of({n: 10 for n in range(1, 13)}, ["a", "b"])
        lines = analyze.overview(show, movie.all_episodes(show), 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0][0].endswith("! 2 warnings"))

    def test_never_more_rows_than_the_room(self):
        show = show_of({n: 10 for n in range(1, 30)}, ["a", "b", "c"])
        for room in range(1, 12):
            self.assertLessEqual(len(analyze.overview(show, movie.all_episodes(show), room)), room, room)

    def test_singular_forms(self):
        show = show_of({1: 1})
        texts = [t for t, _ in analyze.overview(show, movie.all_episodes(show), 20)]
        self.assertEqual(texts[1], "1 season, 1 episode")

    def test_no_year_no_brackets(self):
        show = show_of({1: 2}, year=None)
        self.assertEqual(analyze.overview(show, movie.all_episodes(show), 20)[0][0], "Little Show")


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.started = []
        self.patches = [
            mock.patch.object(movie, "start_queue", lambda items: self.started.append(items)),
            mock.patch.object(theme, "screen", lambda *a, **k: None),
            mock.patch.object(theme, "info", lambda *a, **k: None),
            mock.patch.object(theme, "success", lambda *a, **k: None),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def run_flow(self, picks, show=None, asks=(), test=True):
        picks = list(picks)
        asks = list(asks)
        shown = []
        show = show or show_of({1: 3, 2: 2})
        with mock.patch.object(movie, "choose", lambda *a, **k: picks.pop(0)), mock.patch.object(movie, "ask", lambda *a, **k: asks.pop(0)), mock.patch.object(movie, "show_overview", lambda s, sel, text: shown.append((len(sel), text))):
            quiet(movie.series_download, "/tmp/dl", "node2", show, test)
        return shown

    def test_confirming_starts_every_episode(self):
        self.run_flow([0])
        self.assertEqual(len(self.started[0]), 5)

    def test_cancel_starts_nothing(self):
        self.run_flow([3])
        self.assertEqual(self.started, [])

    def test_choosing_episodes_narrows_the_queue(self):
        shown = self.run_flow([1, 0], asks=["s2"])
        self.assertEqual([n for n, _ in shown], [5, 2])
        self.assertEqual(len(self.started[0]), 2)
        self.assertTrue(all(i["name"].endswith(f"S02E0{n}") or "S02E0" in i["name"] for n, i in enumerate(self.started[0], 1)))

    def test_changing_the_settings(self):
        picks = [2, 1, 0]
        self.run_flow(picks, asks=["My Show"])
        items = self.started[0]
        self.assertEqual(items[0]["mode"], 1)
        self.assertTrue(items[0]["subdir"].startswith("My Show (2020)/Season 01"))

    def test_the_settings_line_names_the_defaults(self):
        shown = self.run_flow([0])
        self.assertIn("Test folder", shown[0][1])
        self.assertIn("name Little Show", shown[0][1])

    def test_items_carry_the_dry_run_data(self):
        self.run_flow([0])
        item = self.started[0][0]
        self.assertEqual(item["data"], {"source": "test://clip"})
        self.assertTrue(item["test"])
        self.assertTrue(item["series"])
        self.assertEqual(item["mode"], 0)


class RealPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = fakesite.FakeSite().start()

    @classmethod
    def tearDownClass(cls):
        cls.site.stop()

    def setUp(self):
        self.site.dead_season_pages = set()

    def analyse(self, url):
        opener, jar, final, page = movie.read_page(url)
        return analyze.discover(lambda u, ref=None: movie.fetch(opener, u, ref), url, (final, page))

    def test_overview_with_season_pages(self):
        show, _ = quiet(self.analyse, self.site.overview_url)
        self.assertEqual(analyze.totals(show), (2, 5))
        self.assertEqual([len(v) for v in show["seasons"].values()], [3, 2])
        self.assertEqual(show["name"], "Little Show")
        self.assertEqual(show["warnings"], [])
        self.assertEqual(show["seasons"][1][1]["title"], "Second Day")
        self.assertEqual(show["seasons"][2][0]["url"], self.site.season_episode_url(2, 1))

    def test_marked_up_page_is_recognised_too(self):
        show, _ = quiet(self.analyse, self.site.series_url)
        self.assertEqual(analyze.totals(show), (2, 5))
        self.assertEqual(show["year"], 2020)

    def test_episode_and_movie_pages_are_not_series(self):
        for url in (self.site.episode_url(1, 1), self.site.season_episode_url(1, 1), self.site.movie_url()):
            show, _ = quiet(self.analyse, url)
            self.assertIsNone(show, url)

    def test_dead_season_page_is_a_warning(self):
        self.site.dead_season_pages = {2}
        show, _ = quiet(self.analyse, self.site.overview_url)
        self.assertEqual(analyze.totals(show), (1, 3))
        self.assertIn("the page of season 2 could not be loaded", show["warnings"])

    def test_found_episodes_resolve_through_the_real_chain(self):
        show, _ = quiet(self.analyse, self.site.overview_url)
        item = {"url": show["seasons"][2][1]["url"], "kind": "page", "lang_label": "Deutsch"}
        (data, _), _ = quiet(movie.resolve_item, item)
        self.assertIn("/media/ep-2-2--Deutsch.mp4", data["source"])


class EntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = fakesite.FakeSite().start()

    @classmethod
    def tearDownClass(cls):
        cls.site.stop()

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(movie, "LOG_DIR", tmp.name)
        p.start()
        self.addCleanup(p.stop)
        for name in ("screen", "info"):
            p = mock.patch.object(theme, name, lambda *a, **k: None)
            p.start()
            self.addCleanup(p.stop)

    def series_page(self, text):
        calls = []
        with mock.patch.object(movie, "ask", lambda *a, **k: text), mock.patch.object(movie, "series_download", lambda *a: calls.append(a)):
            quiet(movie.series_page_download, "/tmp/dl", "node2")
        return calls

    def test_the_choice_routes_to_movie_or_series(self):
        for pick, target in ((0, "movie_download"), (1, "series_page_download")):
            called = []
            with mock.patch.object(movie, "choose", lambda *a, **k: pick), mock.patch.object(movie, target, lambda *a: called.append(target)):
                quiet(movie.new_download, "/tmp/dl", "node2")
            self.assertEqual(called, [target])

    def test_series_dry_run_host(self):
        calls = self.series_page("series.test")
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][3])
        self.assertEqual(calls[0][0], "/tmp/dl/test")
        self.assertEqual(analyze.totals(calls[0][2]), (2, 5))

    def test_series_page_is_analysed(self):
        calls = self.series_page(self.site.overview_url)
        self.assertEqual(analyze.totals(calls[0][2]), (2, 5))
        self.assertFalse(calls[0][3])

    def test_series_needs_exactly_one_link(self):
        for text in ("", "https://a/x https://b/y"):
            with self.assertRaises(movie.ResolveError):
                self.series_page(text)

    def test_series_rejects_non_links(self):
        with self.assertRaises(movie.ResolveError):
            self.series_page("notalink")

    def test_series_rejects_video_links(self):
        with self.assertRaises(movie.ResolveError) as ctx:
            self.series_page("https://voe.sx/e/abc")
        self.assertIn("not a series page", str(ctx.exception))

    def test_series_rejects_the_movie_dry_run_host(self):
        with self.assertRaises(movie.ResolveError):
            self.series_page("movie.test")

    def test_a_playable_page_is_sent_to_movie(self):
        with self.assertRaises(movie.ResolveError) as ctx:
            self.series_page(self.site.movie_url())
        self.assertIn("use Movie", str(ctx.exception))

    def test_an_episode_page_is_sent_to_movie(self):
        with self.assertRaises(movie.ResolveError) as ctx:
            self.series_page(self.site.episode_url(1, 1))
        self.assertIn("use Movie", str(ctx.exception))

    def test_a_page_without_episodes_says_so(self):
        empty = (movie.new_opener()[0], None, "https://x.example/show", "<html><body><p>hello</p></body></html>")
        with mock.patch.object(movie, "read_page", lambda url: empty):
            with self.assertRaises(movie.ResolveError) as ctx:
                self.series_page("https://x.example/show")
        self.assertIn("no seasons and episodes", str(ctx.exception))

    def test_a_missing_page_is_an_error_not_a_crash(self):
        with self.assertRaises(Exception):
            self.series_page(self.site.base_url + "/nothing-here")

    def test_movie_refuses_the_series_dry_run_host(self):
        with mock.patch.object(movie, "ask", lambda *a, **k: "series.test"):
            with self.assertRaises(movie.ResolveError) as ctx:
                quiet(movie.movie_download, "/tmp/dl", "node2")
        self.assertIn("choose Series", str(ctx.exception))

    def test_movie_never_analyses_series_pages(self):
        with mock.patch.object(movie, "ask", lambda *a, **k: self.site.overview_url), mock.patch.object(analyze, "discover", side_effect=AssertionError("analysed")):
            with self.assertRaises(movie.ResolveError) as ctx:
                quiet(movie.movie_download, "/tmp/dl", "node2")
        self.assertIn("no hosters", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
