import base64
import codecs
import http.server
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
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
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(movie, "LOG_DIR", tmp):
            with self.assertRaises(movie.ResolveError):
                movie.parse_site("https://site.example/film/1")
            self.assertEqual(len(list(Path(tmp).glob("analysis-*.log"))), 1)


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

    def test_existing_files_are_not_overwritten_by_default(self):
        self.assertNotIn("--force-overwrites", self.command())

    def test_overwrite_forces_a_fresh_download(self):
        cmd = movie.ytdlp_command("yt-dlp", Path("/tmp/x.mp4"), "s", "r", None, True)
        self.assertIn("--force-overwrites", cmd)

    def test_partial_files_are_used_and_continued(self):
        cmd = self.command()
        self.assertIn("--continue", cmd)
        self.assertNotIn("--no-part", cmd)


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

    def test_child_is_stopped_on_any_exception(self):
        stopped = []

        class Broken:
            def __iter__(self):
                raise RuntimeError("boom")

        class P:
            stdout = Broken()

            def terminate(self):
                stopped.append("terminate")

            def wait(self):
                stopped.append("wait")
                return 0

        old = movie.subprocess.Popen
        movie.subprocess.Popen = lambda *a, **k: P()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(RuntimeError):
                    movie.download({"source": "x"}, "r", "n", None, 1, tmp)
        finally:
            movie.subprocess.Popen = old
        self.assertEqual(stopped, ["terminate", "wait"])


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


class AudioLanguageTest(unittest.TestCase):
    def fmt(self, lang):
        cmd = movie.ytdlp_command("yt-dlp", Path("/tmp/x.mp4"), "https://a/b", "https://a/", lang)
        return cmd[cmd.index("-f") + 1]

    def test_normal_codes_select_the_track(self):
        self.assertEqual(self.fmt("de"), "bv*+ba[language=de]/bv*+ba/b")

    def test_hostile_codes_are_ignored(self):
        for lang in ("de]/best[", "x y", "a" * 40, "", None, 5, "de;rm"):
            self.assertEqual(self.fmt(lang), "bv*+ba/b", lang)


class ShellCharacterTest(unittest.TestCase):
    def test_command_substitution_characters_are_removed(self):
        name = movie.safe_name("T$(touch x) `id` \"q\"")
        self.assertNotIn("$", name)
        self.assertNotIn("`", name)

    def test_series_names_lose_them_too(self):
        import series

        name = series.episode_name("Show$(x)", 2020, 1, 2, "Ti`tle`")
        self.assertNotIn("$", name)
        self.assertNotIn("`", name)
        self.assertIn("S01E02", name)


class JobEntryTest(unittest.TestCase):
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

    def test_unresolvable_item_fails_but_the_rest_runs(self):
        spec = {"items": [{"name": "a", "url": "http://127.0.0.1:9/x", "kind": "page", "lang": None, "mode": 1, "local_dir": "@@", "test": True}, self.entry("b")]}
        p, files, _ = self.run_job(spec)
        self.assertEqual(p.returncode, 1)
        self.assertIn("ERROR:", p.stdout)
        self.assertEqual(files, ["b.mp4"])

    def test_single_spec_still_works(self):
        p, files, kept = self.run_job(self.entry("Heat (1995)"))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(files, ["Heat (1995).mp4"])
        self.assertNotIn("QUEUE", p.stdout)
        self.assertTrue(kept)


class RangeServer:
    def __init__(self, size=3 * 1024 * 1024, cut_at=1000000, cuts=1):
        self.data = os.urandom(size)
        self.cut_at = cut_at
        self.cuts = cuts
        self.block_resume = cuts > 0
        self.requests = []
        self.full_requests = 0
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                start = int(rng.split("=")[1].split("-")[0]) if rng else 0
                outer.requests.append(start)
                if start > 0 and outer.block_resume:
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if start == 0:
                    outer.full_requests += 1
                body = outer.data[start:]
                self.send_response(206 if rng else 200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(body)))
                if rng:
                    self.send_header("Content-Range", f"bytes {start}-{len(outer.data) - 1}/{len(outer.data)}")
                self.end_headers()
                try:
                    if outer.cuts > 0 and start == 0 and outer.full_requests >= 2:
                        outer.cuts -= 1
                        self.wfile.write(body[:outer.cut_at])
                        self.wfile.flush()
                        self.connection.close()
                        return
                    self.wfile.write(body)
                except OSError:
                    pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/clip.mp4"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


def yt_dlp_available():
    return bool(shutil.which("yt-dlp") or (Path(sys.executable).parent / "yt-dlp").exists())


@unittest.skipUnless(yt_dlp_available(), "yt-dlp is not installed")
class ResumeTest(unittest.TestCase):
    def setUp(self):
        sleep = mock.patch.object(movie, "RETRY_SLEEP", "0")
        sleep.start()
        self.addCleanup(sleep.stop)
        self.server = RangeServer()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def run_download(self, **kw):
        return movie.download({"source": self.server.url}, "http://127.0.0.1/", "Clip (2020)", None, 1, str(self.dir), **kw)

    def names(self):
        return sorted(p.name for p in self.dir.iterdir())

    def test_interrupted_download_keeps_the_part_file(self):
        self.assertFalse(self.run_download())
        self.assertEqual(self.names(), ["Clip (2020).mp4.part"])
        self.assertEqual((self.dir / "Clip (2020).mp4.part").stat().st_size, self.server.cut_at)

    def test_retry_resumes_with_a_range_request_and_yields_identical_bytes(self):
        self.assertFalse(self.run_download())
        self.server.block_resume = False
        self.assertTrue(self.run_download())
        self.assertIn(self.server.cut_at, self.server.requests)
        self.assertEqual((self.dir / "Clip (2020).mp4").read_bytes(), self.server.data)

    def test_success_leaves_no_partials(self):
        self.run_download()
        self.server.block_resume = False
        self.run_download()
        self.assertEqual(self.names(), ["Clip (2020).mp4"])

    def test_uninterrupted_download_leaves_only_the_file(self):
        self.server.cuts = 0
        self.server.block_resume = False
        self.assertTrue(self.run_download())
        self.assertEqual(self.names(), ["Clip (2020).mp4"])
        self.assertEqual(self.server.requests, [0, 0])

    def test_discard_partials_starts_from_zero(self):
        self.assertFalse(self.run_download())
        self.server.block_resume = False
        before = len(self.server.requests)
        self.assertTrue(self.run_download(discard_partials=True))
        self.assertEqual(set(self.server.requests[before:]), {0})
        self.assertEqual((self.dir / "Clip (2020).mp4").read_bytes(), self.server.data)

    def test_overwrite_restarts_instead_of_resuming(self):
        self.assertFalse(self.run_download())
        self.server.block_resume = False
        before = len(self.server.requests)
        self.assertTrue(self.run_download(overwrite=True))
        self.assertEqual(set(self.server.requests[before:]), {0})

    def test_finished_file_is_not_downloaded_again(self):
        self.server.cuts = 0
        self.server.block_resume = False
        self.assertTrue(self.run_download())
        before = list(self.server.requests)
        self.assertTrue(self.run_download())
        self.assertEqual(self.server.requests, before)

    def test_finished_file_is_not_replaced_silently(self):
        final = self.dir / "Clip (2020).mp4"
        final.write_bytes(b"mine")
        self.assertTrue(self.run_download())
        self.assertEqual(final.read_bytes(), b"mine")
        self.assertEqual(self.server.requests, [])

    def test_overwrite_replaces_a_finished_file(self):
        self.server.cuts = 0
        self.server.block_resume = False
        final = self.dir / "Clip (2020).mp4"
        final.write_bytes(b"old")
        self.assertTrue(self.run_download(overwrite=True))
        self.assertEqual(final.read_bytes(), self.server.data)


class AlreadyDownloadedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.calls = []
        self.run_cmd = movie.run_cmd
        self.popen = movie.subprocess.Popen
        movie.run_cmd = lambda cmd: self.calls.append(cmd) or self.rc
        movie.subprocess.Popen = lambda *a, **k: self.fail("no transfer expected")
        self.rc = 0
        (self.dir / "a.mp4").write_text("done")

    def tearDown(self):
        movie.run_cmd = self.run_cmd
        movie.subprocess.Popen = self.popen
        self.tmp.cleanup()

    def test_existing_file_skips_the_transfer_but_copies(self):
        self.assertTrue(movie.download({"source": "x"}, "r", "a", None, 2, str(self.dir), test=True))
        self.assertEqual(len(self.calls), 2)
        self.assertTrue((self.dir / "a.mp4").exists())

    def test_retry_after_failed_scp_only_copies(self):
        self.rc = 1
        self.assertFalse(movie.download({"source": "x"}, "r", "a", None, 0, str(self.dir), test=True))
        self.assertTrue((self.dir / "a.mp4").exists())
        self.rc = 0
        self.calls.clear()
        self.assertTrue(movie.download({"source": "x"}, "r", "a", None, 0, str(self.dir), test=True))
        self.assertEqual(len(self.calls), 2)
        self.assertFalse((self.dir / "a.mp4").exists())

    def test_local_only_mode_just_succeeds(self):
        self.assertTrue(movie.download({"source": "x"}, "r", "a", None, 1, str(self.dir)))
        self.assertEqual(self.calls, [])

    def test_log_says_already_downloaded(self):
        lines = []
        old = movie.log
        movie.log = lines.append
        try:
            movie.download({"source": "x"}, "r", "a", None, 1, str(self.dir))
        finally:
            movie.log = old
        self.assertTrue(any(l.startswith("already downloaded") for l in lines))
        self.assertIn("DONE: a", lines)

    def test_discard_partials_removes_fragments_but_not_the_finished_file(self):
        for n in ("a.f137.mp4.part", "a.mp4.part", "a.mp4.ytdl", "other.mp4.part"):
            (self.dir / n).write_text("x")
        movie.download({"source": "x"}, "r", "a", None, 1, str(self.dir), discard_partials=True)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["a.mp4", "other.mp4.part"])

    def test_partials_stay_without_the_discard_flag(self):
        (self.dir / "a.mp4.part").write_text("x")
        movie.download({"source": "x"}, "r", "a", None, 1, str(self.dir))
        self.assertTrue((self.dir / "a.mp4.part").exists())


class RemovePartialsKeepTest(unittest.TestCase):
    def test_keep_protects_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "M.mp4").write_text("x")
            (d / "M.mp4.part").write_text("x")
            movie.remove_partials(d, "M", 0, keep=d / "M.mp4")
            self.assertEqual(sorted(p.name for p in d.iterdir()), ["M.mp4"])


if __name__ == "__main__":
    unittest.main()


class VimeoResolveTest(unittest.TestCase):
    def test_resolve_hands_the_page_to_ytdlp(self):
        with mock.patch.object(movie, "ytdlp_title", return_value="A Title") as t:
            data = movie.resolve("https://vimeo.com/148996039")
        t.assert_called_once_with("https://vimeo.com/148996039")
        self.assertEqual(data["source"], "https://vimeo.com/148996039")
        self.assertEqual(data["title"], "A Title")
        self.assertEqual(data["hoster"], "Vimeo")
        self.assertEqual(data["referer"], "https://vimeo.com/")

    def test_link_counts_as_embed(self):
        self.assertEqual(movie.classify_link("https://vimeo.com/148996039"), "embed")
        self.assertEqual(movie.classify_link("https://player.vimeo.com/video/148996039"), "embed")

    def test_ytdlp_failure_becomes_a_resolve_error(self):
        done = mock.Mock(returncode=1, stdout="", stderr="ERROR: [vimeo] 1: This video is private\n")
        with mock.patch("subprocess.run", return_value=done):
            with self.assertRaises(movie.ResolveError) as cm:
                movie.ytdlp_title("https://vimeo.com/1")
        self.assertIn("private", str(cm.exception))

    def test_title_is_the_first_line(self):
        done = mock.Mock(returncode=0, stdout="My Film\n", stderr="")
        with mock.patch("subprocess.run", return_value=done):
            self.assertEqual(movie.ytdlp_title("https://vimeo.com/1"), "My Film")


class CookieFileTest(unittest.TestCase):
    def test_cookie_file_is_passed_when_it_exists(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
            with mock.patch.dict(os.environ, {"PLUNDR_COOKIES": f.name}):
                self.assertEqual(movie.cookie_args(), ["--cookies", f.name])
                cmd = movie.ytdlp_command("yt-dlp", "/tmp/x.mp4", "https://vimeo.com/1", "https://vimeo.com/", None)
        self.assertIn("--cookies", cmd)

    def test_missing_cookie_file_is_ignored(self):
        with mock.patch.dict(os.environ, {"PLUNDR_COOKIES": "/nonexistent/cookies.txt"}):
            self.assertEqual(movie.cookie_args(), [])
        with mock.patch.dict(os.environ, {"PLUNDR_COOKIES": ""}):
            self.assertEqual(movie.cookie_args(), [])
