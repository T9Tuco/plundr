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


class SitemapTest(unittest.TestCase):
    def sitemap(self, urls):
        return '<?xml version="1.0"?><urlset>' + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"

    def test_episodes_come_from_the_sitemap(self):
        urls = [f"{BASE}/season-{s}/episode-{e}" for s, n in ((1, 4), (2, 3)) for e in range(1, n + 1)]
        urls += ["https://tv.example/w/other-show/season-1/episode-1", "https://tv.example/about"]
        pages = {"https://tv.example/sitemap.xml": self.sitemap(urls), BASE: "<html><head><title>Little Show</title></head><body><h1>Little Show</h1></body></html>"}
        show = analyze.from_sitemap(stub(pages), BASE)
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 4, 2: 3})
        self.assertIn("sitemap", show["warnings"][0])

    def test_sitemap_index_and_robots(self):
        urls = [f"{BASE}/season-1/episode-{e}" for e in range(1, 6)]
        pages = {
            "https://tv.example/robots.txt": "User-agent: *\nSitemap: https://tv.example/maps/index.xml\n",
            "https://tv.example/maps/index.xml": self.sitemap(["https://tv.example/maps/shows-1.xml"]),
            "https://tv.example/maps/shows-1.xml": self.sitemap(urls),
        }
        show = analyze.from_sitemap(stub(pages), BASE)
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 5})

    def test_no_sitemap(self):
        self.assertIsNone(analyze.from_sitemap(stub({}), BASE))

    def test_other_hosts_are_ignored(self):
        urls = [f"https://other.example/w/little-show/season-1/episode-{e}" for e in range(1, 6)]
        self.assertIsNone(analyze.from_sitemap(stub({"https://tv.example/sitemap.xml": self.sitemap(urls)}), BASE))


class BlockedTest(unittest.TestCase):
    def test_challenge_page(self):
        self.assertTrue(analyze.looks_blocked("<html><title>Just a moment...</title><body>Checking your browser</body></html>"))

    def test_normal_page_with_the_word(self):
        links = "".join(f'<a href="/x{i}">x</a>' for i in range(20))
        self.assertFalse(analyze.looks_blocked("<html><body>captcha help" + links + "</body></html>"))


class DiagnoseTest(unittest.TestCase):
    def test_blocked_scripted_and_plain_pages(self):
        blocked = "<html><title>Just a moment...</title><body>Checking your browser</body></html>"
        self.assertTrue(any("browser check" in l for l in analyze.diagnose(blocked, BASE)))
        shell = '<html><body><div id="app"></div><script src="/a.js"></script></body></html>'
        self.assertTrue(any("built by scripts" in l for l in analyze.diagnose(shell, BASE)))
        plain = "<html><body><p>hello</p></body></html>"
        self.assertTrue(any("no group" in l for l in analyze.diagnose(plain, BASE)))

    def test_lists_the_best_group(self):
        body = "".join(f'<li><a href="{BASE}/x/{i}">Clip {i}</a></li>' for i in range(1, 6))
        lines = analyze.diagnose(f"<html><body><ul>{body}</ul></body></html>", BASE)
        self.assertTrue(any("best link group" in l for l in lines))
