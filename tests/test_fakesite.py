import http.cookiejar
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fakesite
import movie


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url, headers=None, method="GET", data=None, opener=None):
    req = urllib.request.Request(url, headers=headers or {}, method=method, data=data)
    op = opener or urllib.request.build_opener()
    try:
        with op.open(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class SiteCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = fakesite.FakeSite().start()

    @classmethod
    def tearDownClass(cls):
        cls.site.stop()

    def setUp(self):
        s = self.site
        s.broken_hosters = set()
        s.dead_episodes = set()
        s.flaky_once = set()
        s.slow = 0.0


class PagesTest(SiteCase):
    def test_movie_page_parses(self):
        site = movie.parse_site(self.site.movie_url())
        self.assertEqual(site["name"], "Test Film")
        self.assertEqual(len(site["entries"]), 4)
        self.assertEqual({e["lang"] for e in site["entries"]}, {"Deutsch", "English"})
        self.assertEqual({e["host"] for e in site["entries"]}, {"VOE", "Vidoza"})

    def test_mint_url_comes_from_open_mint(self):
        site = movie.parse_site(self.site.movie_url())
        self.assertEqual(site["mint"], self.site.base_url + "/n")

    def test_csrf_present(self):
        site = movie.parse_site(self.site.movie_url())
        self.assertEqual(site["csrf"], self.site.csrf)

    def test_xsrf_cookie_set(self):
        site = movie.parse_site(self.site.movie_url())
        self.assertIn("XSRF-TOKEN", [c.name for c in site["jar"]])

    def test_unknown_movie_404(self):
        self.assertEqual(get(self.site.movie_url("nope"))[0], 404)

    def test_series_page_format(self):
        _, _, body = get(self.site.series_url)
        text = body.decode()
        self.assertIn('<h1 class="series-title">Little Show</h1>', text)
        self.assertIn('<span class="series-year">2020</span>', text)
        self.assertIn("<title>Little Show (2020) - Stream</title>", text)

    def test_series_seasons_and_episodes(self):
        text = get(self.site.series_url)[2].decode()
        seasons = re.findall(r'<div class="season" data-season="(\d+)">', text)
        self.assertEqual(seasons, ["1", "2"])
        titles = re.findall(r'<a class="episode" data-ep="(\d+)" href="([^"]+)">([^<]+)</a>', text)
        self.assertEqual([t[2] for t in titles], ["Pilot", "Second Day", "Third Wave", "Return", "Finale"])
        self.assertEqual(titles[3][1], "/serie/little-show/staffel-2/episode-1")

    def test_episode_pages_parse(self):
        for s, e in ((1, 1), (1, 3), (2, 1), (2, 2)):
            site = movie.parse_site(self.site.episode_url(s, e))
            self.assertEqual(len(site["entries"]), 4)
            self.assertEqual(site["name"], f"Little Show S{s}E{e}")

    def test_missing_episode_404(self):
        self.assertEqual(get(self.site.episode_url(2, 3))[0], 404)
        self.assertEqual(get(self.site.episode_url(3, 1))[0], 404)

    def test_unknown_route_404(self):
        self.assertEqual(get(self.site.base_url + "/nothing")[0], 404)

    def test_tokens_differ_per_episode(self):
        a = movie.parse_site(self.site.episode_url(1, 1))["entries"][0]["p"]
        b = movie.parse_site(self.site.episode_url(1, 2))["entries"][0]["p"]
        self.assertNotEqual(a, b)


class MintTest(SiteCase):
    def mint_raw(self, headers=None, body=None, cookies=True):
        site = movie.parse_site(self.site.movie_url())
        entry = site["entries"][0]
        xsrf = [c.value for c in site["jar"] if c.name == "XSRF-TOKEN"][0]
        h = {"Content-Type": "application/json", "X-CSRF-TOKEN": site["csrf"], "X-XSRF-TOKEN": urllib.parse.unquote(xsrf)}
        if cookies:
            h["Cookie"] = "XSRF-TOKEN=" + xsrf
        h.update(headers or {})
        data = body if body is not None else json.dumps({"p": entry["p"]}).encode()
        return get(self.site.base_url + "/n", headers=h, method="POST", data=data)

    def test_mint_ok(self):
        code, _, body = self.mint_raw()
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["x"])

    def test_wrong_csrf_header(self):
        self.assertEqual(self.mint_raw({"X-CSRF-TOKEN": "bad"})[0], 419)

    def test_wrong_xsrf_header(self):
        self.assertEqual(self.mint_raw({"X-XSRF-TOKEN": "bad"})[0], 419)

    def test_missing_cookie(self):
        self.assertEqual(self.mint_raw(cookies=False)[0], 419)

    def test_bad_body(self):
        self.assertEqual(self.mint_raw(body=b"nonsense")[0], 400)
        self.assertEqual(self.mint_raw(body=b'{"p":"zzz"}')[0], 400)

    def test_get_on_mint_is_404(self):
        self.assertEqual(get(self.site.base_url + "/n")[0], 404)

    def test_broken_hoster_returns_500(self):
        self.site.broken_hosters = {"Vidoza"}
        site = movie.parse_site(self.site.movie_url())
        vid = [e for e in site["entries"] if e["host"] == "Vidoza"][0]
        voe = [e for e in site["entries"] if e["host"] == "VOE"][0]
        with self.assertRaises(urllib.error.HTTPError) as cm:
            movie.mint_link(site, vid)
        self.assertEqual(cm.exception.code, 500)
        self.assertTrue(movie.mint_link(site, voe))

    def test_redirect_goes_to_embed(self):
        site = movie.parse_site(self.site.movie_url())
        link = movie.mint_link(site, site["entries"][0])
        op = urllib.request.build_opener(NoRedirect)
        code, headers, _ = get(link, opener=op)
        self.assertEqual(code, 302)
        self.assertTrue(headers["Location"].startswith("/e/movie-test-film"))

    def test_bad_redirect_token_404(self):
        self.assertEqual(get(self.site.base_url + "/n/!!")[0], 404)
        self.assertEqual(get(self.site.base_url + "/n/AAAA")[0], 404)


class EmbedTest(SiteCase):
    def test_embed_payload(self):
        code, _, body = get(self.site.embed_url("movie-test-film--Deutsch"))
        self.assertEqual(code, 200)
        blob = re.search(r'<script type="application/json">\["([^"]+)"\]', body.decode()).group(1)
        data = movie.decode_payload(blob)
        self.assertEqual(data["source"], self.site.media_url("movie-test-film--Deutsch"))
        self.assertEqual(data["title"], "Test Film")
        self.assertEqual(data["audio_languages"], ["de"])

    def test_english_audio(self):
        body = get(self.site.embed_url("ep-2-1--English"))[2].decode()
        blob = re.search(r'\["([^"]+)"\]', body).group(1)
        self.assertEqual(movie.decode_payload(blob)["audio_languages"], ["en"])

    def test_unknown_embed_404(self):
        self.assertEqual(get(self.site.embed_url("ep-9-9--Deutsch"))[0], 404)
        self.assertEqual(get(self.site.embed_url("movie-test-film"))[0], 404)


class MediaTest(SiteCase):
    def url(self):
        return self.site.media_url("movie-test-film--Deutsch")

    def test_full_download_is_mp4(self):
        code, headers, body = get(self.url())
        self.assertEqual(code, 200)
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        self.assertEqual(body[4:8], b"ftyp")
        self.assertEqual(len(body), len(self.site.media_bytes))

    def test_media_is_larger_than_a_chunk(self):
        self.assertGreater(len(self.site.media_bytes), fakesite.CHUNK * 2)

    def test_range_start_end(self):
        code, headers, body = get(self.url(), {"Range": "bytes=10-19"})
        self.assertEqual(code, 206)
        size = len(self.site.media_bytes)
        self.assertEqual(headers["Content-Range"], f"bytes 10-19/{size}")
        self.assertEqual(body, self.site.media_bytes[10:20])

    def test_range_open_end(self):
        code, headers, body = get(self.url(), {"Range": "bytes=100-"})
        self.assertEqual(code, 206)
        self.assertEqual(body, self.site.media_bytes[100:])

    def test_range_suffix(self):
        code, _, body = get(self.url(), {"Range": "bytes=-50"})
        self.assertEqual(code, 206)
        self.assertEqual(body, self.site.media_bytes[-50:])

    def test_range_end_clamped(self):
        size = len(self.site.media_bytes)
        code, headers, body = get(self.url(), {"Range": f"bytes={size - 5}-{size + 1000}"})
        self.assertEqual(code, 206)
        self.assertEqual(len(body), 5)
        self.assertEqual(headers["Content-Range"], f"bytes {size - 5}-{size - 1}/{size}")

    def test_range_unsatisfiable(self):
        size = len(self.site.media_bytes)
        code, headers, _ = get(self.url(), {"Range": f"bytes={size}-"})
        self.assertEqual(code, 416)
        self.assertEqual(headers["Content-Range"], f"bytes */{size}")

    def test_range_garbage(self):
        self.assertEqual(get(self.url(), {"Range": "items=1-2"})[0], 416)

    def test_head(self):
        code, headers, body = get(self.url(), method="HEAD")
        self.assertEqual(code, 200)
        self.assertEqual(int(headers["Content-Length"]), len(self.site.media_bytes))
        self.assertEqual(body, b"")

    def test_unknown_media_404(self):
        self.assertEqual(get(self.site.media_url("nope--Deutsch"))[0], 404)

    def test_dead_episode_404(self):
        self.site.dead_episodes = {(1, 2)}
        self.assertEqual(get(self.site.media_url("ep-1-2--Deutsch"))[0], 404)
        self.assertEqual(get(self.site.media_url("ep-1-2--English"))[0], 404)
        self.assertEqual(get(self.site.media_url("ep-1-1--Deutsch"))[0], 200)


class KnobTest(SiteCase):
    def test_flaky_once_fails_then_works(self):
        self.site.flaky_once = {"/movie/test-film"}
        self.assertEqual(get(self.site.movie_url())[0], 500)
        self.assertEqual(get(self.site.movie_url())[0], 200)
        self.assertEqual(get(self.site.movie_url())[0], 200)

    def test_flaky_once_on_media(self):
        path = "/media/movie-test-film--Deutsch.mp4"
        self.site.flaky_once = {path}
        self.assertEqual(get(self.site.base_url + path)[0], 500)
        self.assertEqual(get(self.site.base_url + path)[0], 200)

    def test_slow_delays_chunks(self):
        import time
        self.site.slow = 0.05
        t0 = time.time()
        body = get(self.site.media_url("movie-test-film--Deutsch"))[2]
        self.assertGreaterEqual(time.time() - t0, 0.05 * (len(body) // fakesite.CHUNK - 1))

    def test_request_log(self):
        before = len(self.site.requests())
        get(self.site.movie_url())
        get(self.site.base_url + "/n", method="POST", data=b"{}")
        log = self.site.requests()[before:]
        self.assertEqual(log, [("GET", "/movie/test-film"), ("POST", "/n")])

    def test_request_log_filter(self):
        get(self.site.series_url)
        self.assertTrue(all(p == "/serie/little-show" for _, p in self.site.requests("/serie/little-show")))

    def test_concurrent_requests(self):
        results = []

        def work():
            results.append(get(self.site.series_url)[0])

        threads = [threading.Thread(target=work) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [200] * 10)


class LifecycleTest(unittest.TestCase):
    def test_context_manager_and_stop(self):
        with fakesite.FakeSite() as s:
            url = s.series_url
            self.assertEqual(get(url)[0], 200)
        with self.assertRaises(Exception):
            get(url)

    def test_ports_differ(self):
        with fakesite.FakeSite() as a, fakesite.FakeSite() as b:
            self.assertNotEqual(a.port, b.port)

    def test_temp_dir_removed(self):
        s = fakesite.FakeSite().start()
        tmp = Path(s.tmp)
        self.assertTrue(tmp.exists())
        s.stop()
        self.assertFalse(tmp.exists())


if __name__ == "__main__":
    unittest.main()
