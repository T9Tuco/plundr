import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze

BASE = "https://tv.example/show/little-show"
SHELL = '<html><head><title>Little Show</title></head><body><div id="app"></div><script src="/static/app.js"></script></body></html>'


def stub(pages):
    calls = []

    def fetch(url, referer=None):
        calls.append(url)
        if url not in pages:
            raise OSError("404")
        return url, pages[url]

    fetch.calls = calls
    return fetch


def feed(seasons):
    return json.dumps({"seasons": {str(s): [{"n": e, "title": f"T{e}", "href": f"/show/little-show/s{s}/e{e}"} for e in range(1, n + 1)] for s, n in seasons.items()}})


class ApiTest(unittest.TestCase):
    def counts(self, show):
        return {n: len(v) for n, v in show["seasons"].items()}

    def test_feed_named_in_a_bundle(self):
        pages = {BASE: SHELL, "https://tv.example/static/app.js": 'const load = () => fetch("/api/v2/shows/42/episodes").then(r => r.json());', "https://tv.example/api/v2/shows/42/episodes": feed({1: 4, 2: 3})}
        show = analyze.discover(stub(pages), BASE)
        self.assertEqual(self.counts(show), {1: 4, 2: 3})
        self.assertIn("data feed", " ".join(show["warnings"]))

    def test_feed_named_in_the_page(self):
        page = SHELL.replace("</body>", '<script>var url = "/data/little-show.json";</script></body>')
        pages = {BASE: page, "https://tv.example/data/little-show.json": feed({1: 5})}
        self.assertEqual(self.counts(analyze.discover(stub(pages), BASE)), {1: 5})

    def test_other_hosts_are_not_called(self):
        pages = {BASE: SHELL, "https://tv.example/static/app.js": 'fetch("https://tracker.example/api/episodes")'}
        fetch = stub(pages)
        self.assertIsNone(analyze.discover(fetch, BASE))
        self.assertFalse([u for u in fetch.calls if "tracker" in u])

    def test_templated_paths_are_skipped(self):
        pages = {BASE: SHELL, "https://tv.example/static/app.js": 'fetch(`/api/shows/${id}/episodes`)'}
        fetch = stub(pages)
        analyze.discover(fetch, BASE)
        self.assertEqual([u for u in fetch.calls if "/api/" in u], [])

    def test_unrelated_feeds_give_nothing(self):
        news = json.dumps([{"id": i, "title": f"News {i}", "url": f"/news/{i}"} for i in range(1, 9)])
        pages = {BASE: SHELL, "https://tv.example/static/app.js": 'fetch("/api/news")', "https://tv.example/api/news": news}
        self.assertIsNone(analyze.discover(stub(pages), BASE))

    def test_budget(self):
        calls = ";".join(f'fetch("/api/feed{i}")' for i in range(40))
        fetch = stub({BASE: SHELL, "https://tv.example/static/app.js": calls})
        analyze.discover(fetch, BASE)
        self.assertLessEqual(len(fetch.calls), 1 + analyze.MAX_BUNDLES + analyze.MAX_ENDPOINTS + 2)

    def test_html_response_is_ignored(self):
        pages = {BASE: SHELL, "https://tv.example/static/app.js": 'fetch("/api/episodes")', "https://tv.example/api/episodes": "<html>login</html>"}
        self.assertIsNone(analyze.discover(stub(pages), BASE))


if __name__ == "__main__":
    unittest.main()
