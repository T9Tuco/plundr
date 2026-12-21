import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hosters
import movie


def pack(text, keys):
    words = sorted(set(keys))
    index = {w: hosters.number_word(i, 36) for i, w in enumerate(words)}
    body = text
    for w in sorted(words, key=len, reverse=True):
        body = body.replace(w, "\0" + index[w] + "\0")
    body = body.replace("\0", "")
    return "eval(function(p,a,c,k,e,d){}('%s',36,%d,'%s'.split('|'),0,{}))" % (body.replace("'", "\\'"), len(words), "|".join(words))


class IdentifyTest(unittest.TestCase):
    def test_known_hosts(self):
        cases = {
            "dood.wf": "Doodstream",
            "d000d.com": "Doodstream",
            "ds2play.com": "Doodstream",
            "filemoon.sx": "Filemoon",
            "byse.sx": "Filemoon",
            "bysebuho.com": "Filemoon",
            "moonplayer.top": "Filemoon",
            "luluvdo.com": "Luluvdo",
            "lulustream.com": "Luluvdo",
            "vidmoly.to": "Vidmoly",
            "vidmoly.net": "Vidmoly",
            "vidoza.net": "Vidoza",
            "voe.sx": "VOE",
            "cdn.voe.sx": "VOE",
        }
        for host, name in cases.items():
            self.assertEqual(hosters.identify(host), name, host)

    def test_unknown_hosts(self):
        for host in ("example.com", "notvoe.example", "voe-fake.com", "", None):
            self.assertIsNone(hosters.identify(host), host)


class UnpackTest(unittest.TestCase):
    def test_plain_words(self):
        script = "eval(function(p,a,c,k,e,d){}('0 1',10,2,'hello|world'.split('|'),0,{}))"
        self.assertEqual(hosters.unpack(script), "hello world")

    def test_base_36_words(self):
        keys = ["sources", "file", "https", "cdn", "example", "m3u8"]
        script = pack('sources:[{file:"https://cdn.example/v.m3u8"}]', keys)
        self.assertIn('file:"https://cdn.example/v.m3u8"', hosters.unpack(script))

    def test_escaped_quote_survives(self):
        script = "eval(function(p,a,c,k,e,d){}('0 \\'1\\'',10,2,'say|me'.split('|'),0,{}))"
        self.assertEqual(hosters.unpack(script), "say 'me'")

    def test_no_packer_returns_none(self):
        self.assertIsNone(hosters.unpack("var a = 1;"))

    def test_absurd_base_is_ignored(self):
        self.assertIsNone(hosters.unpack("eval(function(p,a,c,k,e,d){}('0',200,1,'x'.split('|'),0,{}))"))


class ExtractTest(unittest.TestCase):
    def get(self, url, referer=None):
        self.calls.append((url, referer))
        return url, self.reply

    def setUp(self):
        self.calls = []
        self.reply = ""

    def test_vidoza_plain_source(self):
        page = '<title>Video Title - Vidoza</title><script>var x = { sourcesCode: [{ src: "https://str1.vidoza.net/abc/v.mp4", type: "video/mp4" }] };</script>'
        data = hosters.extract(page, "https://vidoza.net/embed-abc.html", self.get)
        self.assertEqual(data["source"], "https://str1.vidoza.net/abc/v.mp4")
        self.assertEqual(data["title"], "Video Title")
        self.assertEqual(data["referer"], "https://vidoza.net/")
        self.assertEqual(data["hoster"], "Vidoza")

    def test_vidmoly_jwplayer_prefers_hls(self):
        page = 'jwplayer("vplayer").setup({sources: [{file:"https://x.example/a.mp4"},{file:"https://x.example/master.m3u8?t=1"}]})'
        data = hosters.extract(page, "https://vidmoly.to/embed-abc.html", self.get)
        self.assertEqual(data["source"], "https://x.example/master.m3u8?t=1")

    def test_luluvdo_packed_player(self):
        keys = ["jwplayer", "setup", "sources", "file", "https", "cdn", "lulu", "m3u8"]
        script = pack('jwplayer("p").setup({sources:[{file:"https://cdn.lulu/h/index.m3u8"}]})', keys)
        data = hosters.extract("<title>Movie - Luluvdo</title><script>" + script + "</script>", "https://luluvdo.com/e/abc", self.get)
        self.assertEqual(data["source"], "https://cdn.lulu/h/index.m3u8")
        self.assertEqual(data["title"], "Movie")
        self.assertEqual(data["hoster"], "Luluvdo")

    def test_byse_title_noise_is_removed(self):
        self.assertEqual(hosters.page_title("<title>Some Film - Byse</title>"), "Some Film")

    def test_filemoon_packed_player(self):
        keys = ["sources", "file", "https", "cdn", "moon", "m3u8", "setup"]
        script = pack('setup({sources:[{file:"https://cdn.moon/s/master.m3u8"}]})', keys)
        data = hosters.extract("<script>" + script + "</script>", "https://filemoon.sx/e/abc", self.get)
        self.assertEqual(data["source"], "https://cdn.moon/s/master.m3u8")
        self.assertEqual(data["hoster"], "Filemoon")

    def test_protocol_relative_source(self):
        page = 'sources:[{file:"//cdn.example/v.m3u8"}]'
        data = hosters.extract(page, "https://vidmoly.net/embed-a.html", self.get)
        self.assertEqual(data["source"], "https://cdn.example/v.m3u8")

    def test_escaped_slashes(self):
        page = 'sources:[{file:"https:\\/\\/cdn.example\\/v.m3u8"}]'
        data = hosters.extract(page, "https://vidmoly.net/embed-a.html", self.get)
        self.assertEqual(data["source"], "https://cdn.example/v.m3u8")

    def test_doodstream_builds_the_signed_url(self):
        page = "<title>Film - DoodStream</title><script>$.get('/pass_md5/111-22-33/tok123abc', function(d){ return d + makeId() + '?token=tok123abc&expiry=' + Date.now(); });</script>"
        self.reply = "https://cdn.dood/path/video.mp4~"
        data = hosters.extract(page, "https://dood.wf/e/xyz", self.get)
        self.assertEqual(self.calls, [("https://dood.wf/pass_md5/111-22-33/tok123abc", "https://dood.wf/e/xyz")])
        self.assertTrue(data["source"].startswith("https://cdn.dood/path/video.mp4~"))
        self.assertRegex(data["source"], r"~[A-Za-z0-9]{10}\?token=tok123abc&expiry=\d{13}$")
        self.assertEqual(data["referer"], "https://dood.wf/")
        self.assertEqual(data["title"], "Film")

    def test_doodstream_with_a_bad_reply_gives_nothing(self):
        page = "$.get('/pass_md5/1-2/tok', function(d){})"
        self.reply = "<html>blocked</html>"
        self.assertIsNone(hosters.extract(page, "https://dood.wf/e/xyz", self.get))

    def test_page_without_a_stream(self):
        self.assertIsNone(hosters.extract("<html>nothing</html>", "https://vidoza.net/embed-a.html", self.get))

    def test_images_and_scripts_are_not_streams(self):
        page = '<img src="https://x.example/poster.jpg"><script src="https://x.example/app.js"></script>'
        self.assertIsNone(hosters.extract(page, "https://vidoza.net/embed-a.html", self.get))

    def test_iframe_target_is_made_absolute(self):
        page = '<div><iframe class="x" src="/player/abc?x=1&amp;y=2"></iframe></div>'
        self.assertEqual(hosters.iframe_of(page, "https://filemoon.sx/e/abc"), "https://filemoon.sx/player/abc?x=1&y=2")

    def test_iframe_with_javascript_src_is_ignored(self):
        self.assertIsNone(hosters.iframe_of('<iframe src="javascript:void(0)"></iframe>', "https://a.example/"))


class ResolveHostersTest(unittest.TestCase):
    def setUp(self):
        self.original = movie.fetch
        self.pages = {}
        self.seen = []

        def fake(opener, url, referer=None, data=None, headers=None):
            self.seen.append((url, referer))
            return url, self.pages[url]

        movie.fetch = fake

    def tearDown(self):
        movie.fetch = self.original

    def test_resolve_reads_a_vidoza_page(self):
        self.pages["https://vidoza.net/embed-a.html"] = '<title>Movie - Vidoza</title>sourcesCode: [{ src: "https://cdn.vidoza/v.mp4" }]'
        data = movie.resolve("https://vidoza.net/embed-a.html")
        self.assertEqual(data["source"], "https://cdn.vidoza/v.mp4")
        self.assertEqual(data["referer"], "https://vidoza.net/")

    def test_a_byse_app_page_fails_with_a_clear_reason(self):
        self.pages["https://byse.sx/e/a"] = '<div id="root"></div><script src="/assets/index.js"></script>'
        with self.assertRaisesRegex(movie.ResolveError, "browser check"):
            movie.resolve("https://byse.sx/e/a")

    def test_resolve_follows_a_player_frame(self):
        self.pages["https://filemoon.sx/e/a"] = '<iframe src="https://player.example/f/a"></iframe>'
        self.pages["https://player.example/f/a"] = 'sources:[{file:"https://cdn.example/m.m3u8"}]'
        data = movie.resolve("https://filemoon.sx/e/a")
        self.assertEqual(data["source"], "https://cdn.example/m.m3u8")
        self.assertEqual(self.seen[1], ("https://player.example/f/a", "https://filemoon.sx/e/a"))

    def test_voe_still_wins_over_the_generic_player(self):
        from test_movie import player_page

        self.pages["https://voe.sx/e/a"] = player_page({"source": "https://cdn.voe/x.m3u8"}) + 'sources:[{file:"https://ads.example/ad.mp4"}]'
        self.assertEqual(movie.resolve("https://voe.sx/e/a")["source"], "https://cdn.voe/x.m3u8")


class ClassifyTest(unittest.TestCase):
    def test_every_known_hoster_is_an_embed(self):
        urls = [
            "https://dood.wf/e/abc",
            "https://filemoon.sx/e/abc",
            "https://luluvdo.com/e/abc",
            "https://vidmoly.to/embed-abc.html",
            "https://vidoza.net/embed-abc.html",
            "https://voe.sx/e/abc",
            "https://vidoza.net/abc.html",
        ]
        for url in urls:
            self.assertEqual(movie.classify_link(url), "embed", url)

    def test_movie_pages_stay_pages(self):
        self.assertEqual(movie.classify_link("https://stream.example/film/some-title"), "page")

    def test_referer_from_the_player_wins(self):
        self.assertEqual(movie.player_referer({"referer": "https://dood.wf/"}, "https://x/"), "https://dood.wf/")

    def test_bad_referer_falls_back(self):
        for ref in (None, 5, "javascript:x", ["https://a"]):
            self.assertEqual(movie.player_referer({"referer": ref}, "https://x/"), "https://x/")


if __name__ == "__main__":
    unittest.main()


class VimeoTest(unittest.TestCase):
    def test_identified(self):
        for host in ("vimeo.com", "www.vimeo.com", "player.vimeo.com"):
            self.assertEqual(hosters.identify(host), "Vimeo")
        self.assertIsNone(hosters.identify("notvimeo.com"))
        self.assertIsNone(hosters.identify("vimeo.com.evil.example"))

    def test_native(self):
        self.assertTrue(hosters.native("https://vimeo.com/148996039"))
        self.assertTrue(hosters.native("https://player.vimeo.com/video/148996039?h=abc"))
        self.assertFalse(hosters.native("https://voe.sx/e/abc"))
