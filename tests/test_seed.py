import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze
from fakesite import FakeSite

BASE = "https://tv.example/w/little-show"
HOSTER = '<div class="provider-row" data-p="x">VOE</div>'


def episode_page(title="Little Show"):
    return f"<html><head><title>{title} - Watch</title></head><body><h1>{title}</h1>{HOSTER}</body></html>"


def stub(pages):
    calls = []

    def fetch(url, referer=None):
        calls.append(url)
        if url not in pages:
            raise OSError("404")
        return url, pages[url]

    fetch.calls = calls
    return fetch


def numbered(seasons, pattern="{b}/season-{s}/episode-{e}"):
    return {pattern.format(b=BASE, s=s, e=e): episode_page() for s, n in seasons.items() for e in range(1, n + 1)}


class ProbeTest(unittest.TestCase):
    def test_guesses_the_other_episodes_and_seasons(self):
        pages = numbered({1: 4, 2: 3})
        show = analyze.from_seed(stub(pages), BASE + "/season-1/episode-2")
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 4, 2: 3})
        self.assertIn("guessed", show["warnings"][0])

    def test_seed_in_the_middle_of_a_later_season(self):
        pages = numbered({1: 3, 2: 3, 3: 5})
        show = analyze.from_seed(stub(pages), BASE + "/season-3/episode-4")
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 3, 2: 3, 3: 5})

    def test_padded_numbers(self):
        pages = {f"{BASE}/season-01/episode-{e:02d}": episode_page() for e in range(1, 6)}
        show = analyze.from_seed(stub(pages), BASE + "/season-01/episode-03")
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 5})

    def test_pages_without_hosters_do_not_count(self):
        pages = {f"{BASE}/season-1/episode-{e}": "<html><body>soft not found</body></html>" for e in range(1, 20)}
        pages[BASE + "/season-1/episode-2"] = episode_page()
        self.assertIsNone(analyze.from_seed(stub(pages), BASE + "/season-1/episode-2"))

    def test_seed_without_numbers(self):
        self.assertIsNone(analyze.from_seed(stub({BASE + "/pilot": episode_page()}), BASE + "/pilot"))

    def test_budget_is_respected(self):
        pages = {f"{BASE}/season-1/episode-{e}": episode_page() for e in range(1, 1000)}
        fetch = stub(pages)
        analyze.from_seed(fetch, BASE + "/season-1/episode-1")
        self.assertLessEqual(len(fetch.calls), analyze.MAX_PROBES + 20)

    def test_unreachable_seed(self):
        self.assertIsNone(analyze.from_seed(stub({}), BASE + "/season-1/episode-1"))


class AncestorTest(unittest.TestCase):
    def test_overview_above_the_episode_is_found(self):
        with FakeSite() as site:
            import movie
            opener, _ = movie.new_opener()
            show = analyze.from_seed(lambda u, r=None: movie.fetch(opener, u, r), site.episode_url(1, 2))
        self.assertIsNotNone(show)
        self.assertGreaterEqual(len(show["seasons"]), 2)


if __name__ == "__main__":
    unittest.main()
