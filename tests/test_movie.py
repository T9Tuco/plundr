import base64
import codecs
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import movie


def encode_payload(data, junk=False):
    raw = base64.b64encode(json.dumps(data).encode()).decode()
    shifted = "".join(chr(ord(c) + 3) for c in raw[::-1])
    blob = base64.b64encode(shifted.encode("latin1")).decode()
    if junk:
        blob = blob[:6] + "@$" + blob[6:12] + "^^" + blob[12:]
    return codecs.encode(blob, "rot13")


def player_page(data):
    return '<html><script type="application/json">["' + encode_payload(data) + '"]</script></html>'


SITE_PAGE = (
    '<html><head><title>Test Film jetzt kostenlos - Site</title>'
    '<meta name="csrf-token" content="tok"></head><body>'
    '<div class="provider-row"><span class="provider-row__lang">Deutsch</span>'
    '<button data-p="abc" aria-label="VOE"><span class="provider-chip__metadata-tag">HD</span></button>'
    '<button data-p="def" aria-label="Streamtape"><span class="provider-chip__metadata-tag">SD</span></button></div>'
    '<div class="provider-row"><span class="provider-row__lang">English</span>'
    '<button data-p="ghi" aria-label="VOE"><span class="provider-chip__metadata-tag">HD</span></button></div>'
    '</body></html>'
)


class HumanTest(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(movie.human(0), "0 B")

    def test_whole_bytes_have_no_decimals(self):
        self.assertEqual(movie.human(132), "132 B")

    def test_kilobytes(self):
        self.assertEqual(movie.human(1536), "1.5 KB")

    def test_gigabytes(self):
        self.assertEqual(movie.human(5 * 1024 ** 3), "5.0 GB")

    def test_terabytes(self):
        self.assertEqual(movie.human(5 * 1024 ** 4), "5.0 TB")


class ProgressLineTest(unittest.TestCase):
    def test_matches_download_progress(self):
        m = movie.PRG.match("PRG  45.4%|1.48MiB/s|08:29|619000000")
        self.assertEqual([g.strip() for g in m.groups()], ["45.4%", "1.48MiB/s", "08:29", "619000000"])

    def test_matches_unknown_size(self):
        self.assertIsNotNone(movie.PRG.match("PRG 1.0%|Unknown B/s|Unknown|NA"))

    def test_matches_fractional_bytes(self):
        self.assertIsNotNone(movie.PRG.match("PRG 5.0%|1MiB/s|00:10|123.0"))

    def test_matches_none_as_size(self):
        self.assertIsNotNone(movie.PRG.match("PRG 5.0%|1MiB/s|00:10|None"))

    def test_ignores_other_output(self):
        self.assertIsNone(movie.PRG.match("[download] Destination: x.mp4"))


class SafeNameTest(unittest.TestCase):
    def test_removes_path_characters(self):
        self.assertEqual(movie.safe_name('a/b:c*d?"e<f>g|h'), "abcdefgh")

    def test_keeps_year_and_parentheses(self):
        self.assertEqual(movie.safe_name("Movie (2004)"), "Movie (2004)")

    def test_empty_falls_back(self):
        self.assertEqual(movie.safe_name("  "), "video")

    def test_dot_names_cannot_leave_the_folder(self):
        for name in ("..", ".", "  ..  ", "...", "./.."):
            self.assertEqual(movie.safe_name(name), "video")

    def test_control_characters_are_removed(self):
        self.assertEqual(movie.safe_name("a\nb\tc\x1b[2Jd"), "abc[2Jd")

    def test_long_names_are_shortened(self):
        self.assertLessEqual(len(movie.safe_name("x" * 400).encode()), 200)

    def test_long_umlaut_names_fit_the_file_system(self):
        self.assertLess(len(movie.safe_name("ä" * 400).encode()), 255)


class DecodePayloadTest(unittest.TestCase):
    def test_roundtrip(self):
        data = {"source": "https://cdn.example/x.m3u8", "title": "Film.mp4"}
        self.assertEqual(movie.decode_payload(encode_payload(data)), data)

    def test_junk_fragments_are_ignored(self):
        data = {"source": "https://cdn.example/y.m3u8"}
        self.assertEqual(movie.decode_payload(encode_payload(data, junk=True)), data)


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.original = movie.fetch
        self.pages = {}
        movie.fetch = lambda opener, url, referer=None, data=None, headers=None: (url, self.pages[url])

    def tearDown(self):
        movie.fetch = self.original

    def test_direct_payload(self):
        self.pages["https://v.example/e/abc"] = player_page({"source": "https://cdn/x.m3u8", "title": "T"})
        self.assertEqual(movie.resolve("https://v.example/e/abc")["source"], "https://cdn/x.m3u8")

    def test_follows_meta_refresh(self):
        self.pages["https://v.example/e/abc"] = '<meta http-equiv="refresh" content="0; url=https://w.example/e/abc">'
        self.pages["https://w.example/e/abc"] = player_page({"source": "https://cdn/z.m3u8"})
        self.assertEqual(movie.resolve("https://v.example/e/abc")["source"], "https://cdn/z.m3u8")

    def test_follows_location_redirect(self):
        self.pages["https://v.example/e/abc"] = '<script>window.location.href = "https://w.example/p";</script>'
        self.pages["https://w.example/p"] = player_page({"source": "https://cdn/q.m3u8"})
        self.assertEqual(movie.resolve("https://v.example/e/abc")["source"], "https://cdn/q.m3u8")

    def test_relative_redirects_are_resolved(self):
        self.pages["https://v.example/e/abc"] = '<meta http-equiv="refresh" content="0; url=/player/abc">'
        self.pages["https://v.example/player/abc"] = player_page({"source": "https://cdn/r.m3u8"})
        self.assertEqual(movie.resolve("https://v.example/e/abc")["source"], "https://cdn/r.m3u8")

    def test_page_without_source_fails(self):
        self.pages["https://v.example/e/abc"] = "<html>nothing here</html>"
        with self.assertRaises(movie.ResolveError):
            movie.resolve("https://v.example/e/abc")

    def test_payload_without_source_fails(self):
        self.pages["https://v.example/e/abc"] = player_page({"title": "T"})
        with self.assertRaises(movie.ResolveError):
            movie.resolve("https://v.example/e/abc")

    def test_source_that_looks_like_an_option_is_rejected(self):
        for source in ("--exec=touch /tmp/x", "-o/etc/passwd", "file:///etc/passwd"):
            self.pages["https://v.example/e/abc"] = player_page({"source": source})
            with self.assertRaises(movie.ResolveError):
                movie.resolve("https://v.example/e/abc")

    def test_source_of_the_wrong_type_is_rejected(self):
        for source in (5, ["https://x"], None, {"a": 1}):
            self.pages["https://v.example/e/abc"] = player_page({"source": source})
            with self.assertRaises(movie.ResolveError):
                movie.resolve("https://v.example/e/abc")

    def test_redirect_loop_gives_up(self):
        self.pages["https://v.example/e/abc"] = '<meta http-equiv="refresh" content="0; url=https://v.example/e/abc">'
        with self.assertRaises(movie.ResolveError):
            movie.resolve("https://v.example/e/abc")


class ParseSiteTest(unittest.TestCase):
    def setUp(self):
        self.original = movie.fetch
        movie.fetch = lambda opener, url, referer=None, data=None, headers=None: ("https://site.example/film/1", SITE_PAGE)

    def tearDown(self):
        movie.fetch = self.original

    def test_reads_title_and_csrf(self):
        site = movie.parse_site("https://site.example/film/1")
        self.assertEqual(site["name"], "Test Film")
        self.assertEqual(site["csrf"], "tok")

    def test_default_mint_endpoint(self):
        self.assertEqual(movie.parse_site("https://site.example/film/1")["mint"], "https://site.example/n")

    def test_lists_every_hoster(self):
        entries = movie.parse_site("https://site.example/film/1")["entries"]
        self.assertEqual([(e["lang"], e["host"], e["tag"], e["p"]) for e in entries], [("Deutsch", "VOE", "HD", "abc"), ("Deutsch", "Streamtape", "SD", "def"), ("English", "VOE", "HD", "ghi")])

    def test_html_entities_are_decoded(self):
        page = SITE_PAGE.replace("Test Film jetzt", "Tom &amp; Jerry jetzt").replace("Deutsch", "Deutsch &amp; Co")
        movie.fetch = lambda opener, url, referer=None, data=None, headers=None: ("https://site.example/film/1", page)
        site = movie.parse_site("https://site.example/film/1")
        self.assertEqual(site["name"], "Tom & Jerry")
        self.assertEqual(site["entries"][0]["lang"], "Deutsch & Co")

    def test_page_without_hosters_fails(self):
        movie.fetch = lambda opener, url, referer=None, data=None, headers=None: (url, "<html></html>")
        with self.assertRaises(movie.ResolveError):
            movie.parse_site("https://site.example/film/1")


class YtdlpCommandTest(unittest.TestCase):
    def command(self, out="/tmp/x.mp4", source="https://cdn/x.m3u8", lang="de"):
        return movie.ytdlp_command("yt-dlp", Path(out), source, "https://v/", lang)

    def test_source_comes_last_after_a_separator(self):
        cmd = self.command(source="https://cdn/x.m3u8")
        self.assertEqual(cmd[-2:], ["--", "https://cdn/x.m3u8"])

    def test_percent_in_the_name_is_not_expanded(self):
        cmd = self.command(out="/tmp/100% Wolf (2020).mp4")
        self.assertEqual(cmd[cmd.index("-o") + 1], "/tmp/100%% Wolf (2020).mp4")

    def test_audio_language_is_preferred(self):
        cmd = self.command(lang="de")
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*+ba[language=de]/bv*+ba/b")

    def test_default_audio_without_language(self):
        cmd = self.command(lang=None)
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*+ba/b")

    def test_existing_files_are_overwritten(self):
        self.assertIn("--force-overwrites", self.command())


class CleanInputTest(unittest.TestCase):
    def test_arrow_keys_are_dropped(self):
        self.assertEqual(movie.clean_input("/tmp/x\x1b[A\x1b[D"), "/tmp/x")

    def test_ss3_sequences_are_dropped(self):
        self.assertEqual(movie.clean_input("a\x1bOHb"), "ab")

    def test_control_characters_are_dropped(self):
        self.assertEqual(movie.clean_input("a\tb\x7fc"), "abc")

    def test_plain_text_is_only_stripped(self):
        self.assertEqual(movie.clean_input("  Film (2004)  "), "Film (2004)")


class ValidFolderTest(unittest.TestCase):
    def test_absolute_path_is_normalised(self):
        self.assertEqual(movie.valid_folder("/mnt/a/../b/", "/x"), "/mnt/b")

    def test_home_is_expanded(self):
        self.assertTrue(movie.valid_folder("~/films", "/x").endswith("/films"))

    def test_relative_path_is_rejected(self):
        for text in ("films", "./films", "../x"):
            with self.assertRaises(movie.ResolveError):
                movie.valid_folder(text, "/x")


class ClassifyLinkTest(unittest.TestCase):
    def test_test_host_with_and_without_scheme(self):
        for url in ("movie.test", "http://movie.test", "https://movie.test/film/1"):
            self.assertEqual(movie.classify_link(url), "test")

    def test_embed_links(self):
        self.assertEqual(movie.classify_link("https://voe.example/e/abc123"), "embed")
        self.assertEqual(movie.classify_link("https://other.example/e/abc123"), "embed")

    def test_movie_pages(self):
        self.assertEqual(movie.classify_link("https://site.example/film/1"), "page")

    def test_garbage_is_rejected(self):
        for url in ("", "httpfoo", "http:x", "https://", "ftp://site.example/x", "just some words", "javascript:alert(1)"):
            self.assertIsNone(movie.classify_link(url), url)


class TitleToNameTest(unittest.TestCase):
    def test_removes_video_extensions(self):
        self.assertEqual(movie.title_to_name("Film.mp4"), "Film")
        self.assertEqual(movie.title_to_name("Film.MKV"), "Film")

    def test_keeps_dots_inside_titles(self):
        self.assertEqual(movie.title_to_name("Mr. Robot"), "Mr. Robot")
        self.assertEqual(movie.title_to_name("Movie 2.0"), "Movie 2.0")
        self.assertEqual(movie.title_to_name("AC/DC Live"), "AC/DC Live")

    def test_missing_title_falls_back(self):
        for title in (None, "", "   ", 5):
            self.assertEqual(movie.title_to_name(title), "video")


class LogLabelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = subprocess.run
        subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 3)

    def tearDown(self):
        subprocess.run = self.run
        self.tmp.cleanup()

    def label(self, text):
        f = Path(self.tmp.name) / "movie-1.log"
        f.write_text(text)
        return movie.log_label(f)

    def test_finished_job(self):
        self.assertIn("done", self.label("[08:00:00] DONE: x\n"))

    def test_failed_job(self):
        self.assertIn("failed", self.label("[08:00:00] ERROR: boom\n"))

    def test_missing_file_does_not_raise(self):
        self.assertIn("unreadable", movie.log_label(Path(self.tmp.name) / "gone.log"))


class TestSiteTest(unittest.TestCase):
    def test_offers_two_hosters(self):
        entries, data = movie.test_site()
        self.assertEqual(len(entries), 2)

    def test_uses_offline_source(self):
        entries, data = movie.test_site()
        self.assertEqual(data["source"], "test://clip")

    def test_offers_two_audio_tracks(self):
        entries, data = movie.test_site()
        self.assertEqual([l["countryCode"] for l in data["audio_languages"]], ["de", "en"])


class StartBackgroundTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_dir = movie.LOG_DIR
        self.run_cmd = movie.run_cmd
        movie.LOG_DIR = self.tmp.name
        self.commands = []
        self.result = 0

        def fake(cmd):
            self.commands.append(cmd)
            return self.result

        movie.run_cmd = fake

    def tearDown(self):
        movie.LOG_DIR = self.log_dir
        movie.run_cmd = self.run_cmd
        self.tmp.cleanup()

    def unit(self, index):
        return next(a for a in self.commands[index] if a.startswith("--unit=")).split("=", 1)[1]

    def test_jobs_started_in_the_same_second_get_different_units(self):
        movie.start_background({"name": "a"})
        movie.start_background({"name": "b"})
        self.assertNotEqual(self.unit(0), self.unit(1))

    def test_each_job_keeps_its_own_spec(self):
        movie.start_background({"name": "a"})
        movie.start_background({"name": "b"})
        specs = sorted(Path(self.tmp.name).glob("movie-*.json"))
        self.assertEqual(sorted(json.loads(p.read_text())["name"] for p in specs), ["a", "b"])

    def test_returns_the_log_file(self):
        log = movie.start_background({"name": "a"})
        self.assertEqual(log.name, self.unit(0) + ".log")

    def test_failed_start_removes_the_spec(self):
        self.result = 1
        self.assertIsNone(movie.start_background({"name": "a"}))
        self.assertEqual(list(Path(self.tmp.name).glob("*.json")), [])


class RemovePartialsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def touch(self, name, age=0):
        f = self.dir / name
        f.write_text("x")
        os.utime(f, (self.now - age, self.now - age))

    def names(self):
        return sorted(p.name for p in self.dir.iterdir())

    def test_removes_the_partial_output_and_fragments(self):
        for n in ("Movie.mp4", "Movie.f137.mp4", "Movie.faudio0-English.mp4", "Movie.f137.mp4.part", "Movie.ytdl"):
            self.touch(n)
        movie.remove_partials(self.dir, "Movie", self.now - 10)
        self.assertEqual(self.names(), [])

    def test_brackets_in_the_name_are_literal(self):
        self.touch("Movie [2004].mp4")
        self.touch("Movie [2004].f137.mp4")
        movie.remove_partials(self.dir, "Movie [2004]", self.now - 10)
        self.assertEqual(self.names(), [])

    def test_other_files_stay(self):
        for n in ("Movie.final.mp4", "Movie 2.mp4", "Other.mp4", "Movie.srt"):
            self.touch(n)
        movie.remove_partials(self.dir, "Movie", self.now - 10)
        self.assertEqual(self.names(), ["Movie 2.mp4", "Movie.final.mp4", "Movie.srt", "Other.mp4"])

    def test_files_from_before_the_job_stay(self):
        self.touch("Movie.mp4", age=3600)
        movie.remove_partials(self.dir, "Movie", self.now - 10)
        self.assertEqual(self.names(), ["Movie.mp4"])


class DownloadResultTest(unittest.TestCase):
    def test_unmounted_hdd_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = movie.HDD_MOUNT
            movie.HDD_MOUNT = tmp
            try:
                self.assertFalse(movie.download({"source": "x"}, "r", "n", None, 1, tmp + "/sub"))
            finally:
                movie.HDD_MOUNT = old

    def test_failed_copy_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "a.mp4"
            out.write_text("x")
            old = movie.copy_remote
            movie.copy_remote = lambda *a: False
            try:
                self.assertFalse(movie.finish(out, "a", 2, "h", True, time.time()))
            finally:
                movie.copy_remote = old
            self.assertTrue(out.exists())


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class DryRunDownloadTest(unittest.TestCase):
    def test_generates_clip_locally(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = movie.download({"source": "test://clip"}, "https://movie.test/", "Clip (2000)", "de", 1, tmp, test=True)
            self.assertTrue(result)
            clip = Path(tmp) / "Clip (2000).mp4"
            self.assertTrue(clip.exists())
            self.assertGreater(clip.stat().st_size, 1000)


class RemoteTargetTest(unittest.TestCase):
    def test_movie_goes_to_its_own_folder(self):
        self.assertEqual(movie.remote_target("Heat (1995)"), f"{movie.REMOTE_DIR}/Heat (1995)")

    def test_movie_test_folder(self):
        self.assertEqual(movie.remote_target("Heat (1995)", test=True), f"{movie.REMOTE_TEST_DIR}/Heat (1995)")

    def test_series_goes_to_subdir(self):
        self.assertEqual(movie.remote_target("S01E01", subdir="Show (2020)/Season 01", series=True), f"{movie.REMOTE_SERIES_DIR}/Show (2020)/Season 01")

    def test_series_test_folder(self):
        self.assertEqual(movie.remote_target("S01E01", True, "Show (2020)/Season 01", True), f"{movie.REMOTE_SERIES_TEST_DIR}/Show (2020)/Season 01")

    def test_series_without_subdir_uses_the_root(self):
        self.assertEqual(movie.remote_target("x", series=True), movie.REMOTE_SERIES_DIR)

    def test_movie_with_subdir_uses_it_instead_of_the_name(self):
        self.assertEqual(movie.remote_target("x", subdir="Collection/x"), f"{movie.REMOTE_DIR}/Collection/x")

    def test_series_dirs_are_the_documented_paths(self):
        self.assertEqual(movie.REMOTE_SERIES_DIR, "/mnt/hdd-storage/media/tv")
        self.assertEqual(movie.REMOTE_SERIES_TEST_DIR, "/mnt/hdd-storage/media/tv-test")


class CopyRemoteTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.run_cmd = movie.run_cmd
        movie.run_cmd = lambda cmd: self.calls.append(cmd) or 0

    def tearDown(self):
        movie.run_cmd = self.run_cmd

    def test_names_with_spaces_and_parentheses_are_quoted_for_mkdir(self):
        movie.copy_remote(Path("/tmp/S01E02.mp4"), "S01E02", "h", False, "Little Show (2020)/Season 01", True)
        mkdir = self.calls[0]
        self.assertEqual(mkdir[-3:-1], ["mkdir", "-p"])
        self.assertEqual(shlex.split(mkdir[-1]), [f"{movie.REMOTE_SERIES_DIR}/Little Show (2020)/Season 01"])

    def test_scp_targets_the_series_folder(self):
        movie.copy_remote(Path("/tmp/S01E02.mp4"), "S01E02", "h", False, "Little Show (2020)/Season 01", True)
        self.assertEqual(self.calls[1][-1], f"h:{movie.REMOTE_SERIES_DIR}/Little Show (2020)/Season 01/S01E02.mp4")

    def test_movie_without_subdir_is_unchanged(self):
        movie.copy_remote(Path("/tmp/Heat (1995).mp4"), "Heat (1995)", "h")
        self.assertEqual(self.calls[1][-1], f"h:{movie.REMOTE_DIR}/Heat (1995)/Heat (1995).mp4")

    def test_test_mode_uses_the_test_series_folder(self):
        movie.copy_remote(Path("/tmp/a.mp4"), "a", "h", True, "Show/Season 01", True)
        self.assertIn(movie.REMOTE_SERIES_TEST_DIR, shlex.split(self.calls[0][-1])[0])

    def test_mkdir_failure_stops_before_scp(self):
        movie.run_cmd = lambda cmd: self.calls.append(cmd) or 1
        self.assertFalse(movie.copy_remote(Path("/tmp/a.mp4"), "a", "h"))
        self.assertEqual(len(self.calls), 1)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class SubdirDownloadTest(unittest.TestCase):
    def test_series_clip_lands_in_the_local_subdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = movie.download({"source": "test://clip"}, "https://movie.test/", "S01E01", None, 1, tmp, test=True, subdir="Show (2020)/Season 01", series=True)
            self.assertTrue(result)
            self.assertTrue((Path(tmp) / "Show (2020)" / "Season 01" / "S01E01.mp4").exists())

    def test_series_copy_goes_to_the_series_test_folder(self):
        calls = []
        old = movie.run_cmd
        movie.run_cmd = lambda cmd: calls.append(cmd) or 0
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self.assertTrue(movie.download({"source": "x"}, "r", "S01E01", None, 2, tmp, test=True, subdir="Show (2020)/Season 01", series=True))
        finally:
            movie.run_cmd = old
        self.assertEqual(calls[1][-1], f"192.168.68.102:{movie.REMOTE_SERIES_TEST_DIR}/Show (2020)/Season 01/S01E01.mp4")

    def test_remote_only_removes_the_empty_local_subdir(self):
        old = movie.run_cmd
        movie.run_cmd = lambda cmd: 0
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self.assertTrue(movie.download({"source": "x"}, "r", "S01E01", None, 0, tmp, test=True, subdir="Show/Season 01", series=True))
                self.assertFalse((Path(tmp) / "Show" / "Season 01").exists())
        finally:
            movie.run_cmd = old

    def test_bad_subdir_fails_without_touching_disk(self):
        for bad in ("/abs", "../x", "a/../b", "a//b", ""):
            with tempfile.TemporaryDirectory() as tmp:
                self.assertFalse(movie.download({"source": "x"}, "r", "n", None, 1, tmp, test=True, subdir=bad))
                self.assertEqual(list(Path(tmp).iterdir()), [])


class JobEntryTest(unittest.TestCase):
    def test_resolve_item_stub_raises(self):
        with self.assertRaises(movie.ResolveError):
            movie.resolve_item({"url": "u", "kind": "page"})

    def test_cancel_is_reraised_from_download(self):
        class Boom:
            def __iter__(self):
                raise KeyboardInterrupt

        class P:
            stdout = Boom()

            def terminate(self):
                pass

            def wait(self):
                return 0

        old = movie.subprocess.Popen
        movie.subprocess.Popen = lambda *a, **k: P()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(KeyboardInterrupt):
                    movie.download({"source": "x"}, "r", "n", None, 1, tmp)
        finally:
            movie.subprocess.Popen = old


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class JobProcessTest(unittest.TestCase):
    def run_job(self, spec):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out"
            spec = json.loads(json.dumps(spec).replace("@@", str(target)))
            f = Path(tmp) / "job.json"
            f.write_text(json.dumps(spec))
            p = subprocess.run([sys.executable, str(Path(movie.__file__)), "--job", str(f)], capture_output=True, text=True)
            return p, sorted(str(x.relative_to(target)) for x in target.rglob("*.mp4")) if target.exists() else [], f.exists()

    def entry(self, name, **extra):
        base = {"data": {"source": "test://x"}, "referer": "r", "name": name, "lang": None, "mode": 1, "local_dir": "@@", "test": True}
        base.update(extra)
        return base

    def test_queue_runs_all_items_and_reports(self):
        spec = {"items": [self.entry("S01E01", subdir="Show/Season 01", series=True), self.entry("S01E02", subdir="Show/Season 01", series=True)]}
        p, files, kept = self.run_job(spec)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(files, ["Show/Season 01/S01E01.mp4", "Show/Season 01/S01E02.mp4"])
        self.assertIn("[2/2] S01E02", p.stdout)
        self.assertIn("QUEUE DONE: 2 ok, 0 failed", p.stdout)
        self.assertIn("DONE: S01E01", p.stdout)
        self.assertTrue(kept)

    def test_failing_item_gives_exit_code_one_but_the_rest_runs(self):
        spec = {"items": [self.entry("a", subdir="../escape"), self.entry("b")]}
        p, files, _ = self.run_job(spec)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(files, ["b.mp4"])
        self.assertIn("QUEUE DONE: 1 ok, 1 failed", p.stdout)

    def test_unwired_resolver_fails_the_item(self):
        spec = {"items": [{"name": "a", "url": "https://x/1", "kind": "page", "lang": None, "mode": 1, "local_dir": "@@", "test": True}, self.entry("b")]}
        p, files, _ = self.run_job(spec)
        self.assertEqual(p.returncode, 1)
        self.assertIn("resolver not wired yet", p.stdout)
        self.assertEqual(files, ["b.mp4"])

    def test_single_spec_still_works(self):
        p, files, kept = self.run_job(self.entry("Heat (1995)"))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(files, ["Heat (1995).mp4"])
        self.assertNotIn("QUEUE", p.stdout)
        self.assertTrue(kept)


if __name__ == "__main__":
    unittest.main()
