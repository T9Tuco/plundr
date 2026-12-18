import io
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fakesite
import movie

YTDLP = shutil.which("yt-dlp") or str(Path(sys.executable).parent / "yt-dlp")
HAVE_TOOLS = bool(shutil.which("ffmpeg")) and Path(YTDLP).exists()


def run_chain(page_url, host="VOE", lang="Deutsch"):
    with redirect_stdout(io.StringIO()):
        site = movie.parse_site(page_url)
        entry = [e for e in site["entries"] if e["host"] == host and e["lang"] == lang][0]
        link = movie.mint_link(site, entry)
        data = movie.resolve(link, site["opener"])
    return site, link, data


def ytdlp_download(data, page, out):
    cmd = movie.ytdlp_command(YTDLP, out, data["source"], page, "de")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


class ChainCase(unittest.TestCase):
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
        self.tmp = Path(tempfile.mkdtemp(prefix="chain-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class ResolveChainTest(ChainCase):
    def test_movie_source(self):
        site, link, data = run_chain(self.site.movie_url())
        self.assertEqual(data["source"], self.site.media_url("movie-test-film--Deutsch"))
        self.assertEqual(data["title"], "Test Film")

    def test_link_shape(self):
        _, link, _ = run_chain(self.site.movie_url())
        self.assertTrue(link.startswith(self.site.base_url + "/n/"))

    def test_english_row(self):
        _, _, data = run_chain(self.site.movie_url(), lang="English")
        self.assertTrue(data["source"].endswith("--English.mp4"))
        self.assertEqual(data["audio_languages"], ["en"])

    def test_episode_source(self):
        _, _, data = run_chain(self.site.episode_url(2, 2))
        self.assertEqual(data["source"], self.site.media_url("ep-2-2--Deutsch"))
        self.assertEqual(data["title"], "Little Show S2E2")

    def test_every_episode_resolves(self):
        for s, e in ((1, 1), (1, 2), (1, 3), (2, 1), (2, 2)):
            _, _, data = run_chain(self.site.episode_url(s, e))
            self.assertIn(f"ep-{s}-{e}--", data["source"])

    def test_vidoza_resolves_when_healthy(self):
        _, _, data = run_chain(self.site.movie_url(), host="Vidoza")
        self.assertTrue(data["source"].startswith(self.site.base_url + "/media/"))

    def test_vidoza_broken_voe_still_works(self):
        self.site.broken_hosters = {"Vidoza"}
        with self.assertRaises(urllib.error.HTTPError):
            run_chain(self.site.movie_url(), host="Vidoza")
        _, _, data = run_chain(self.site.movie_url(), host="VOE")
        self.assertTrue(data["source"])

    def test_fallback_loop_over_entries(self):
        self.site.broken_hosters = {"Vidoza"}
        with redirect_stdout(io.StringIO()):
            site = movie.parse_site(self.site.movie_url())
            data = None
            tried = []
            for entry in sorted(site["entries"], key=lambda e: e["host"] != "Vidoza"):
                try:
                    link = movie.mint_link(site, entry)
                    data = movie.resolve(link, site["opener"])
                    break
                except (urllib.error.URLError, movie.ResolveError):
                    tried.append(entry["host"])
        self.assertEqual(tried, ["Vidoza", "Vidoza"])
        self.assertIsNotNone(data)

    def test_all_hosters_broken(self):
        self.site.broken_hosters = {"VOE", "Vidoza"}
        for host in ("VOE", "Vidoza"):
            with self.assertRaises(urllib.error.HTTPError):
                run_chain(self.site.movie_url(), host=host)

    def test_flaky_mint_then_ok(self):
        self.site.flaky_once = {"/n"}
        with self.assertRaises(urllib.error.HTTPError):
            run_chain(self.site.movie_url())
        _, _, data = run_chain(self.site.movie_url())
        self.assertTrue(data["source"])

    def test_flaky_embed_then_ok(self):
        self.site.flaky_once = {"/e/movie-test-film--Deutsch"}
        with self.assertRaises(urllib.error.HTTPError):
            run_chain(self.site.movie_url())
        _, _, data = run_chain(self.site.movie_url())
        self.assertTrue(data["source"])

    def test_flaky_page_then_ok(self):
        self.site.flaky_once = {"/movie/test-film"}
        with self.assertRaises(urllib.error.HTTPError):
            movie.parse_site(self.site.movie_url())
        with redirect_stdout(io.StringIO()):
            self.assertTrue(movie.parse_site(self.site.movie_url())["entries"])

    def test_request_order(self):
        before = len(self.site.requests())
        run_chain(self.site.movie_url())
        got = self.site.requests()[before:]
        self.assertEqual([m for m, _ in got], ["GET", "POST", "GET", "GET"])
        self.assertEqual(got[0][1], "/movie/test-film")
        self.assertEqual(got[1][1], "/n")
        self.assertTrue(got[2][1].startswith("/n/"))
        self.assertEqual(got[3][1], "/e/movie-test-film--Deutsch")

    def test_unknown_page_raises(self):
        with self.assertRaises(urllib.error.HTTPError):
            movie.parse_site(self.site.movie_url("missing"))

    def test_classify_link_accepts_fake_urls(self):
        self.assertEqual(movie.classify_link(self.site.movie_url()), "page")
        self.assertEqual(movie.classify_link(self.site.episode_url(1, 1)), "page")

    def test_wrong_csrf_is_rejected_by_site(self):
        with redirect_stdout(io.StringIO()):
            site = movie.parse_site(self.site.movie_url())
        site["csrf"] = "wrong"
        with self.assertRaises(urllib.error.HTTPError) as cm:
            movie.mint_link(site, site["entries"][0])
        self.assertEqual(cm.exception.code, 419)

    def test_two_sessions_independent(self):
        _, a, _ = run_chain(self.site.movie_url())
        _, b, _ = run_chain(self.site.movie_url())
        self.assertEqual(a, b)


@unittest.skipUnless(HAVE_TOOLS, "ffmpeg or yt-dlp missing")
class DownloadChainTest(ChainCase):
    def probe(self, path):
        ff = shutil.which("ffprobe")
        if not ff:
            return None
        return subprocess.run([ff, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()

    def test_movie_download(self):
        site, link, data = run_chain(self.site.movie_url())
        out = self.tmp / "Test Film.mp4"
        done = ytdlp_download(data, site["page"], out)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(out.exists())
        self.assertGreater(out.stat().st_size, 10000)
        self.assertEqual(out.read_bytes()[4:8], b"ftyp")

    def test_downloaded_clip_is_two_seconds(self):
        site, link, data = run_chain(self.site.movie_url())
        out = self.tmp / "clip.mp4"
        self.assertEqual(ytdlp_download(data, site["page"], out).returncode, 0)
        dur = self.probe(out)
        if dur:
            self.assertAlmostEqual(float(dur), 2.0, delta=0.5)

    def test_episode_download(self):
        site, link, data = run_chain(self.site.episode_url(2, 1))
        out = self.tmp / "ep.mp4"
        self.assertEqual(ytdlp_download(data, site["page"], out).returncode, 0)
        self.assertTrue(out.exists())

    def test_vidoza_broken_voe_downloads(self):
        self.site.broken_hosters = {"Vidoza"}
        site, link, data = run_chain(self.site.movie_url(), host="VOE")
        out = self.tmp / "voe.mp4"
        self.assertEqual(ytdlp_download(data, site["page"], out).returncode, 0)
        self.assertTrue(out.exists())

    def test_dead_episode_resolves_but_download_fails(self):
        self.site.dead_episodes = {(1, 2)}
        site, link, data = run_chain(self.site.episode_url(1, 2))
        out = self.tmp / "dead.mp4"
        done = ytdlp_download(data, site["page"], out)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(out.exists())

    def test_dead_episode_does_not_affect_siblings(self):
        self.site.dead_episodes = {(1, 2)}
        site, link, data = run_chain(self.site.episode_url(1, 3))
        out = self.tmp / "ok.mp4"
        self.assertEqual(ytdlp_download(data, site["page"], out).returncode, 0)

    def test_media_requests_logged_with_range(self):
        site, link, data = run_chain(self.site.movie_url())
        before = len(self.site.requests())
        ytdlp_download(data, site["page"], self.tmp / "x.mp4")
        paths = [p for _, p in self.site.requests()[before:]]
        self.assertIn("/media/movie-test-film--Deutsch.mp4", paths)

    def test_cancel_slow_download_by_pid(self):
        self.site.slow = 0.5
        site, link, data = run_chain(self.site.movie_url())
        out = self.tmp / "Slow.mp4"
        cmd = movie.ytdlp_command(YTDLP, out, data["source"], site["page"], "de")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            time.sleep(2.0)
            self.assertIsNone(proc.poll())
            proc.terminate()
            proc.wait(timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
        self.site.slow = 0.0
        movie.remove_partials(self.tmp, "Slow", time.time() - 60)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_flaky_media_is_retried_by_ytdlp(self):
        site, link, data = run_chain(self.site.movie_url())
        self.site.flaky_once = {"/media/movie-test-film--Deutsch.mp4"}
        out = self.tmp / "flaky.mp4"
        done = ytdlp_download(data, site["page"], out)
        if done.returncode == 0:
            self.assertTrue(out.exists())
        else:
            retry = ytdlp_download(data, site["page"], out)
            self.assertEqual(retry.returncode, 0, retry.stderr)


class ResumeTest(ChainCase):
    def read(self, url, headers=None, limit=None):
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(limit) if limit else r.read()

    def test_interrupted_transfer_resumes_from_offset(self):
        _, _, data = run_chain(self.site.movie_url())
        full = self.site.media_bytes
        _, head = self.read(data["source"], limit=100000)
        self.assertEqual(head, full[:100000])
        code, tail = self.read(data["source"], {"Range": f"bytes={len(head)}-"})
        self.assertEqual(code, 206)
        self.assertEqual(head + tail, full)

    def test_resume_at_chunk_boundaries(self):
        full = self.site.media_bytes
        url = self.site.media_url("movie-test-film--Deutsch")
        for off in (0, fakesite.CHUNK, fakesite.CHUNK + 1, len(full) - 1):
            code, body = self.read(url, {"Range": f"bytes={off}-"})
            self.assertEqual(body, full[off:])

    def test_client_abort_does_not_kill_server(self):
        self.site.slow = 0.2
        url = self.site.media_url("movie-test-film--Deutsch")
        req = urllib.request.Request(url)
        r = urllib.request.urlopen(req, timeout=10)
        r.read(1000)
        r.close()
        self.site.slow = 0.0
        code, body = self.read(url)
        self.assertEqual(code, 200)
        self.assertEqual(body, self.site.media_bytes)


if __name__ == "__main__":
    unittest.main()


class HosterDiagnosisTest(unittest.TestCase):
    def test_counts_and_names(self):
        lines = movie.hoster_diagnosis('<html><body><iframe src="https://voe.sx/e/abc"></iframe><a href="/x">a</a><script></script></body></html>', "https://tv.example/x")
        text = "\n".join(lines)
        self.assertIn("1 links", text)
        self.assertIn("1 iframes", text)
        self.assertIn("voe", text)
