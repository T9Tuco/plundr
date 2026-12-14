import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fakesite
import fallback
import movie
import series


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as buf:
        result = fn(*args, **kwargs)
    return result, buf.getvalue()


class ResolveItemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = fakesite.FakeSite().start()

    @classmethod
    def tearDownClass(cls):
        cls.site.stop()

    def setUp(self):
        self.site.broken_hosters = set()
        self.site.dead_episodes = set()
        self.site.flaky_once = set()

    def item(self, lang="Deutsch", url=None):
        return {"url": url or self.site.episode_url(1, 1), "kind": "page", "lang_label": lang}

    def test_page_item_resolves_the_best_ranked_hoster(self):
        (data, referer), out = quiet(movie.resolve_item, self.item())
        self.assertIn("/media/ep-1-1--Deutsch.mp4", data["source"])
        self.assertIn("using VOE (Deutsch)", out)
        self.assertTrue(referer.startswith("http://127.0.0.1"))

    def test_the_other_language_is_picked_when_asked(self):
        (data, _), _ = quiet(movie.resolve_item, self.item("English"))
        self.assertIn("English", data["source"])

    def test_a_missing_language_fails_instead_of_switching(self):
        with self.assertRaises(fallback.FallbackError):
            quiet(movie.resolve_item, self.item("Japanese"))

    def test_a_broken_first_hoster_falls_back_to_the_next(self):
        self.site.broken_hosters = {"VOE"}
        (data, _), out = quiet(movie.resolve_item, self.item())
        self.assertIn("VOE did not work", out)
        self.assertIn("using Vidoza (Deutsch)", out)
        self.assertIn("/media/", data["source"])

    def test_all_hosters_broken_gives_one_clear_error(self):
        self.site.broken_hosters = {"VOE", "Vidoza"}
        with self.assertRaises(fallback.FallbackError) as ctx:
            quiet(movie.resolve_item, self.item())
        self.assertIn("all hosters failed", str(ctx.exception))

    def test_embed_item_is_resolved_directly(self):
        (data, referer), _ = quiet(movie.resolve_item, {"url": self.site.embed_url("ep-2-1--Deutsch"), "kind": "embed"})
        self.assertIn("/media/ep-2-1--Deutsch.mp4", data["source"])

    def test_parse_site_accepts_a_prefetched_page(self):
        opener, jar = movie.new_opener()
        final, page = movie.fetch(opener, self.site.episode_url(2, 2))
        before = len(self.site.requests())
        found, _ = quiet(movie.parse_site, self.site.episode_url(2, 2), (opener, jar, final, page))
        self.assertEqual(len(self.site.requests()), before)
        self.assertTrue(found["entries"])

    def test_series_page_is_detected_and_planned(self):
        opener, jar = movie.new_opener()
        final, page = movie.fetch(opener, self.site.series_url)
        self.assertTrue(series.looks_like_series(page))
        show = series.parse_series(page, final)
        chosen = series.plan(show, series.parse_selection("all", show["seasons"]))
        self.assertEqual(len(chosen), 5)
        self.assertTrue(all(ep["url"].startswith(self.site.base_url) for ep in chosen))

    def test_movie_page_is_not_a_series(self):
        opener, jar = movie.new_opener()
        _, page = movie.fetch(opener, self.site.movie_url())
        self.assertFalse(series.looks_like_series(page))


class DryRunSeriesTest(unittest.TestCase):
    def test_the_test_series_page_has_two_seasons(self):
        show = series.parse_series(movie.test_series_page(), "https://series.test/")
        self.assertEqual(sorted(show["seasons"]), [1, 2])
        self.assertEqual([len(show["seasons"][n]) for n in (1, 2)], [3, 2])
        self.assertEqual(show["year"], 2020)

    def test_the_dry_run_host_is_classified(self):
        self.assertEqual(movie.classify_link("series.test"), "test-series")
        self.assertEqual(movie.classify_link("movie.test"), "test")


if __name__ == "__main__":
    unittest.main()
