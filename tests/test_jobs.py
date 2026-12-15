import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jobs
import movie
import theme

PROG = "[08:00:01] progress 42.0%  120.0 MB  3.1MB/s  ETA 00:30\n"


class StateTest(unittest.TestCase):
    def test_active_wins(self):
        self.assertEqual(jobs.job_state("DONE: x\n", True), "running")

    def test_done(self):
        self.assertEqual(jobs.job_state(PROG + "[08:01:00] DONE: Movie\n", False), "done")

    def test_failed_error(self):
        self.assertEqual(jobs.job_state("[08:00:00] ERROR: boom\n", False), "failed")

    def test_failed_empty(self):
        self.assertEqual(jobs.job_state("", False), "failed")

    def test_failed_none(self):
        self.assertEqual(jobs.job_state(None, False), "failed")

    def test_failed_truncated(self):
        self.assertEqual(jobs.job_state(PROG, False), "failed")

    def test_cancelled(self):
        self.assertEqual(jobs.job_state(PROG + "[10:00:09] cancelled, partial files kept so a retry can resume\n", False), "cancelled")

    def test_queue_all_ok(self):
        text = "[1/2] a\nDONE: a\n[2/2] b\nDONE: b\nQUEUE DONE: 2 ok, 0 failed\n"
        self.assertEqual(jobs.job_state(text, False), "done")

    def test_queue_partial(self):
        self.assertEqual(jobs.job_state("[1/5] a\nQUEUE DONE: 4 ok, 1 failed\n", False), "partial")

    def test_queue_all_failed(self):
        self.assertEqual(jobs.job_state("[1/2] a\nQUEUE DONE: 0 ok, 2 failed\n", False), "failed")

    def test_queue_interrupted_not_done(self):
        self.assertEqual(jobs.job_state("[1/3] a\nDONE: a\n[2/3] b\n", False), "failed")

    def test_queue_cancelled(self):
        self.assertEqual(jobs.job_state("[1/3] a\nDONE: a\ncancelled\n", False), "cancelled")

    def test_binary_junk(self):
        text = bytes(range(256)).decode("utf-8", "replace") * 10
        self.assertEqual(jobs.job_state(text, False), "failed")

    def test_unicode(self):
        self.assertEqual(jobs.job_state("DONE: Amélie ☃ 日本\n", False), "done")

    def test_half_written_done(self):
        self.assertEqual(jobs.job_state("DON", False), "failed")

    def test_half_written_queue_done(self):
        self.assertEqual(jobs.job_state("[1/2] a\nQUEUE DONE: 1 ok, ", False), "failed")

    def test_huge_log(self):
        text = PROG * 200000 + "DONE: big\n"
        self.assertEqual(jobs.job_state(text, False), "done")

    def test_done_with_timestamp(self):
        self.assertEqual(jobs.job_state("[08:00:00] DONE: x\n", False), "done")

    def test_done_word_in_middle_not_done(self):
        self.assertEqual(jobs.job_state("ERROR: not DONE: yet\n", False), "failed")


class ProgressTest(unittest.TestCase):
    def test_last_percent(self):
        p, m = jobs.job_progress(PROG + "[08:00:05] progress 50.5%  1 MB  1MB/s  ETA 00:10\n")
        self.assertEqual(p, 50.5)
        self.assertIn("50.5%", m)

    def test_none_without_progress(self):
        p, m = jobs.job_progress("starting\n")
        self.assertIsNone(p)
        self.assertEqual(m, "starting")

    def test_empty(self):
        self.assertEqual(jobs.job_progress(""), (None, ""))

    def test_none_input(self):
        self.assertEqual(jobs.job_progress(None), (None, ""))

    def test_carriage_return_segments(self):
        p, m = jobs.job_progress("a\rb\rprogress 7.0%  1 MB\n")
        self.assertEqual(p, 7.0)

    def test_ansi_stripped(self):
        _, m = jobs.job_progress("\x1b[31mERROR: x\x1b[0m\n")
        self.assertEqual(m, "ERROR: x")

    def test_trailing_blank_lines(self):
        _, m = jobs.job_progress("hello\n\n\n")
        self.assertEqual(m, "hello")

    def test_half_written_progress(self):
        p, _ = jobs.job_progress("progress 10.0%  1 MB\nprogress 1")
        self.assertEqual(p, 10.0)

    def test_hundred(self):
        p, _ = jobs.job_progress("progress 100.0%  1 MB\n")
        self.assertEqual(p, 100.0)

    def test_queue_position(self):
        self.assertEqual(jobs.queue_position("[1/5] a\n[2/5] b\n"), (2, 5))

    def test_queue_position_timestamp(self):
        self.assertEqual(jobs.queue_position("[08:00:00] [3/7] name\n"), (3, 7))

    def test_queue_position_none(self):
        self.assertIsNone(jobs.queue_position("[08:00:00] progress 1.0%\n"))

    def test_queue_position_not_confused_by_time(self):
        self.assertIsNone(jobs.queue_position("[08:00:01] hello\n"))


class DirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.n = 0
        self.addCleanup(self.tmp.cleanup)

    def make(self, text, spec=None, age=0, unit=None):
        self.n += 1
        unit = unit or f"movie-20261201-0000{self.n:02d}-aaaa"
        log = self.dir / f"{unit}.log"
        log.write_text(text)
        t = time.time() - age
        os.utime(log, (t, t))
        if spec is not None:
            (self.dir / f"{unit}.json").write_text(json.dumps(spec))
        return unit


class ListTest(DirCase):
    def test_empty_dir(self):
        self.assertEqual(jobs.list_jobs(self.dir, lambda u: False), [])

    def test_missing_dir(self):
        self.assertEqual(jobs.list_jobs(self.dir / "nope", lambda u: False), [])

    def test_newest_first(self):
        old = self.make("DONE: a\n", age=100)
        new = self.make("DONE: b\n", age=1)
        self.assertEqual([j["unit"] for j in jobs.list_jobs(self.dir, lambda u: False)], [new, old])

    def test_fields(self):
        u = self.make("[08:00:00] DONE: x\n", {"name": "Film"})
        j = jobs.list_jobs(self.dir, lambda x: False)[0]
        self.assertEqual((j["unit"], j["state"], j["label"], j["percent"]), (u, "done", "Film", 100.0))
        self.assertEqual(j["spec"], {"name": "Film"})
        self.assertEqual(j["log"], self.dir / f"{u}.log")

    def test_running_percent(self):
        u = self.make(PROG, {"name": "Film"})
        j = jobs.list_jobs(self.dir, lambda x: x == u)[0]
        self.assertEqual((j["state"], j["percent"]), ("running", 42.0))

    def test_queue_label(self):
        self.make("[1/2] a\n", {"items": [{}, {}]})
        self.assertEqual(jobs.list_jobs(self.dir, lambda x: False)[0]["label"], "queue of 2")

    def test_label_from_log_header(self):
        self.make("[2/3] Episode\n")
        self.assertEqual(jobs.list_jobs(self.dir, lambda x: False)[0]["label"], "Episode")

    def test_label_falls_back_to_unit(self):
        u = self.make("hi\n")
        self.assertEqual(jobs.list_jobs(self.dir, lambda x: False)[0]["label"], u)

    def test_corrupt_spec(self):
        u = self.make("DONE: x\n")
        (self.dir / f"{u}.json").write_text("{not json")
        j = jobs.list_jobs(self.dir, lambda x: False)[0]
        self.assertIsNone(j["spec"])

    def test_spec_not_dict(self):
        u = self.make("DONE: x\n")
        (self.dir / f"{u}.json").write_text("[1]")
        self.assertIsNone(jobs.list_jobs(self.dir, lambda x: False)[0]["spec"])

    def test_binary_spec(self):
        u = self.make("DONE: x\n")
        (self.dir / f"{u}.json").write_bytes(b"\xff\xfe\x00")
        self.assertIsNone(jobs.list_jobs(self.dir, lambda x: False)[0]["spec"])

    def test_ignores_other_files(self):
        self.make("x\n")
        (self.dir / "other.log").write_text("x")
        self.assertEqual(len(jobs.list_jobs(self.dir, lambda x: False)), 1)

    def test_vanishing_file_race(self):
        self.make("x\n")
        self.make("y\n")
        real = jobs.read_tail
        calls = []

        def flaky(path, limit=jobs.TAIL_BYTES):
            calls.append(path)
            if len(calls) == 1:
                os.unlink(path)
            return real(path, limit)

        with mock.patch.object(jobs, "read_tail", flaky):
            self.assertEqual(len(jobs.list_jobs(self.dir, lambda x: False)), 1)

    def test_is_active_raises(self):
        self.make("x\n")

        def boom(u):
            raise OSError

        self.assertEqual(jobs.list_jobs(self.dir, boom)[0]["state"], "failed")

    def test_huge_log_tail_only(self):
        self.make("junk\n" * 200000 + PROG + "DONE: x\n")
        self.assertEqual(jobs.list_jobs(self.dir, lambda x: False)[0]["state"], "done")

    def test_unreadable_log_skipped(self):
        u = self.make("x\n")
        self.make("y\n")
        with mock.patch.object(jobs, "read_tail", side_effect=lambda p, l=0: None if u in str(p) else "y"):
            self.assertEqual(len(jobs.list_jobs(self.dir, lambda x: False)), 1)


class ActionTest(DirCase):
    def test_cancel_ok(self):
        seen = []
        self.assertTrue(jobs.cancel_job("movie-1", lambda a: seen.append(a) or 0))
        self.assertEqual(seen, [["stop", "movie-1"]])

    def test_cancel_fail_code(self):
        self.assertFalse(jobs.cancel_job("movie-1", lambda a: 5))

    def test_cancel_result_object(self):
        self.assertTrue(jobs.cancel_job("movie-1", lambda a: mock.Mock(returncode=0)))

    def test_cancel_raises(self):
        def boom(a):
            raise OSError

        self.assertFalse(jobs.cancel_job("movie-1", boom))

    def test_cancel_rejects_bad_unit(self):
        called = []
        self.assertFalse(jobs.cancel_job("--now", lambda a: called.append(a) or 0))
        self.assertEqual(called, [])

    def test_remove(self):
        u = self.make("x\n", {"name": "a"})
        self.assertTrue(jobs.remove_job(u, self.dir, lambda x: False))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_remove_without_spec(self):
        u = self.make("x\n")
        self.assertTrue(jobs.remove_job(u, self.dir, lambda x: False))

    def test_remove_refuses_active(self):
        u = self.make("x\n", {"name": "a"})
        self.assertFalse(jobs.remove_job(u, self.dir, lambda x: True))
        self.assertEqual(len(list(self.dir.iterdir())), 2)

    def test_remove_refuses_when_check_fails(self):
        u = self.make("x\n")

        def boom(x):
            raise OSError

        self.assertFalse(jobs.remove_job(u, self.dir, boom))
        self.assertTrue((self.dir / f"{u}.log").exists())

    def test_remove_default_checks_systemctl(self):
        u = self.make("x\n")
        with mock.patch.object(jobs, "list_running_text", return_value=f"{u}.service loaded active running x\n"):
            self.assertFalse(jobs.remove_job(u, self.dir))
        with mock.patch.object(jobs, "list_running_text", return_value=""):
            self.assertTrue(jobs.remove_job(u, self.dir))

    def test_remove_missing(self):
        self.assertFalse(jobs.remove_job("movie-gone", self.dir, lambda x: False))

    def test_remove_rejects_traversal(self):
        outside = self.dir.parent / "movie-evil.log"
        self.assertFalse(jobs.remove_job("../movie-evil", self.dir / "sub", lambda x: False))
        self.assertFalse(outside.exists())

    def test_clear_keeps_newest(self):
        units = [self.make("DONE: x\n", age=100 - i) for i in range(15)]
        self.assertEqual(jobs.clear_finished(self.dir, lambda x: False, keep=10), 5)
        left = {p.stem for p in self.dir.glob("*.log")}
        self.assertEqual(left, set(units[5:]))

    def test_clear_fewer_than_keep(self):
        for i in range(3):
            self.make("DONE: x\n")
        self.assertEqual(jobs.clear_finished(self.dir, lambda x: False), 0)

    def test_clear_keep_zero(self):
        for i in range(3):
            self.make("DONE: x\n")
        self.assertEqual(jobs.clear_finished(self.dir, lambda x: False, keep=0), 3)

    def test_clear_never_removes_running(self):
        running = [self.make(PROG, age=500 + i) for i in range(3)]
        for i in range(12):
            self.make("DONE: x\n", age=10 - i * 0.1)
        n = jobs.clear_finished(self.dir, lambda u: u in running, keep=10)
        self.assertEqual(n, 2)
        for u in running:
            self.assertTrue((self.dir / f"{u}.log").exists())

    def test_clear_removes_specs(self):
        for i in range(3):
            self.make("DONE: x\n", {"name": "a"}, age=100 - i)
        jobs.clear_finished(self.dir, lambda x: False, keep=1)
        self.assertEqual(len(list(self.dir.glob("*.json"))), 1)

    def test_retry_spec(self):
        u = self.make("x\n", {"name": "Film", "url": "u"})
        self.assertEqual(jobs.spec_for_retry(self.dir, u), {"name": "Film", "url": "u"})

    def test_retry_spec_missing(self):
        u = self.make("x\n")
        self.assertIsNone(jobs.spec_for_retry(self.dir, u))

    def test_retry_spec_corrupt(self):
        u = self.make("x\n")
        (self.dir / f"{u}.json").write_text("nope")
        self.assertIsNone(jobs.spec_for_retry(self.dir, u))

    def test_retry_spec_bad_unit(self):
        self.assertIsNone(jobs.spec_for_retry(self.dir, "../x"))

    def test_active_units_parse(self):
        text = "movie-a.service loaded active running x\nmovie-b.service loaded active running y\n\n"
        self.assertEqual(jobs.active_units(lambda: text), {"movie-a", "movie-b"})

    def test_active_units_error(self):
        def boom():
            raise OSError

        self.assertEqual(jobs.active_units(boom), set())


class CancelledDetectionTest(unittest.TestCase):
    def test_a_title_with_the_word_is_not_a_cancel(self):
        text = "[10:00:00] [1/2] Cancelled (2020)\n[10:00:01] DONE: Cancelled (2020)\n[10:00:02] [2/2] B\n[10:00:03] ERROR: x\n[10:00:04] QUEUE DONE: 1 ok, 1 failed\n"
        self.assertEqual(jobs.job_state(text, False), "partial")

    def test_an_error_message_with_the_word_is_not_a_cancel(self):
        self.assertEqual(jobs.job_state("[10:00:00] ERROR: request cancelled by peer\n", False), "failed")

    def test_real_cancel_lines_still_count(self):
        self.assertEqual(jobs.job_state("[10:00:00] cancelled\n", False), "cancelled")
        self.assertEqual(jobs.job_state("[10:00:00] QUEUE CANCELLED: 1 ok, 0 failed, 3 not started\n", False), "cancelled")


class ActiveCheckerTest(unittest.TestCase):
    def test_one_listing_serves_every_unit(self):
        calls = []

        def lister():
            calls.append(1)
            return "movie-a.service loaded active running x\n"

        check = jobs.active_checker(lister)
        self.assertTrue(check("movie-a"))
        self.assertFalse(check("movie-b"))
        self.assertEqual(len(calls), 1)

    def test_a_failing_systemctl_means_everything_counts_as_running(self):
        def lister():
            raise OSError("systemctl failed")

        check = jobs.active_checker(lister)
        self.assertTrue(check("movie-a"))


class MovieCase(DirCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(movie, "LOG_DIR", str(self.dir))
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(jobs, "is_active", lambda u: False)
        q.start()
        self.addCleanup(q.stop)


class MovieRetryTest(MovieCase):
    def test_retry_starts_spec(self):
        u = self.make("ERROR\n", {"name": "Film"})
        with mock.patch.object(movie, "start_background", return_value=Path("/x/movie-new.log")) as sb:
            self.assertEqual(movie.retry_job(u), Path("/x/movie-new.log"))
        sb.assert_called_once_with({"name": "Film", "discard_partials": True})

    def test_retry_never_resumes_a_partial_from_another_hoster(self):
        u = self.make("ERROR\n", {"items": [{"name": "A"}, {"name": "B"}]})
        with mock.patch.object(movie, "start_background", return_value=Path("n.log")) as sb:
            movie.retry_job(u)
        spec = sb.call_args[0][0]
        self.assertTrue(all(item["discard_partials"] for item in spec["items"]))

    def test_single_retry_discards_partials_too(self):
        u = self.make("ERROR\n", {"name": "Film"})
        with mock.patch.object(movie, "start_background", return_value=Path("n.log")) as sb:
            movie.retry_job(u)
        self.assertEqual(sb.call_args[0][0], {"name": "Film", "discard_partials": True})

    def test_retry_no_spec(self):
        u = self.make("ERROR\n")
        with mock.patch.object(movie, "start_background") as sb:
            self.assertIsNone(movie.retry_job(u))
        sb.assert_not_called()

    def test_retry_keeps_only_unfinished_items(self):
        items = [{"name": "A"}, {"name": "B"}, {"name": "C"}]
        u = self.make("DONE: A\nERROR: boom\n", {"items": items})
        with mock.patch.object(movie, "start_background", return_value=Path("n.log")) as sb:
            movie.retry_job(u)
        sb.assert_called_once_with({"items": [{"name": "B", "discard_partials": True}, {"name": "C", "discard_partials": True}]})

    def test_retry_nothing_to_retry(self):
        u = self.make("DONE: A\nQUEUE DONE: 1 ok, 0 failed\n", {"items": [{"name": "A"}]})
        with mock.patch.object(movie, "start_background") as sb:
            self.assertIsNone(movie.retry_job(u))
        sb.assert_not_called()


class MovieViewTest(MovieCase):
    def test_actions_running(self):
        self.assertEqual(movie.job_actions({"state": "running"}), ["View log", "Follow live", "Cancel", "Back"])

    def test_actions_done(self):
        self.assertEqual(movie.job_actions({"state": "done"}), ["View log", "Remove", "Back"])

    def test_actions_failed(self):
        self.assertEqual(movie.job_actions({"state": "failed"}), ["View log", "Retry", "Remove", "Back"])

    def test_actions_partial_and_cancelled(self):
        for s in ("partial", "cancelled"):
            self.assertIn("Retry", movie.job_actions({"state": s}))

    def test_row(self):
        j = {"state": "running", "percent": 42.0, "mtime": 0, "label": "Film"}
        row = movie.job_row(j)
        self.assertIn("RUNNING", row)
        self.assertIn("42.0%", row)
        self.assertIn("Film", row)

    def test_row_no_percent(self):
        row = movie.job_row({"state": "failed", "percent": None, "mtime": time.time(), "label": "x"})
        self.assertIn("FAILED", row)

    def test_view_jobs_empty(self):
        with mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info") as info:
            movie.view_jobs()
        info.assert_called_with(["no jobs yet"])

    def test_view_jobs_numbered_remove(self):
        u = self.make("DONE: x\n", {"name": "Film"})
        picks = [0, 1, 1]
        with mock.patch.object(movie, "choose", lambda *a, **k: picks.pop(0)), mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info"):
            movie.view_jobs()
        self.assertFalse((self.dir / f"{u}.log").exists())

    def test_view_jobs_clear(self):
        for i in range(13):
            self.make("DONE: x\n", age=100 - i)
        picks = [13, 11]
        shown = []

        def fake_choose(title, options, default=None, esc="back"):
            shown.append(options)
            return picks.pop(0)

        with mock.patch.object(movie, "choose", fake_choose), mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info") as info:
            movie.view_jobs()
        self.assertEqual(len(list(self.dir.glob("*.log"))), 10)
        info.assert_called_with(["removed 3 finished jobs"])

    def test_job_menu_cancel(self):
        u = self.make(PROG, {"name": "Film"})
        picks = [2, 3]
        calls = []
        with mock.patch.object(jobs, "active_checker", lambda *a, **k: (lambda x: True)), mock.patch.object(jobs, "run_systemctl", lambda a: calls.append(a) or 0), mock.patch.object(movie, "choose", lambda *a, **k: picks.pop(0)), mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info") as info:
            movie.job_menu(u)
        self.assertEqual(calls, [["stop", u]])
        info.assert_any_call(["cancelled the job"])

    def test_job_menu_retry(self):
        u = self.make("ERROR: x\n", {"name": "Film"})
        picks = [1, 3]
        with mock.patch.object(movie, "choose", lambda *a, **k: picks.pop(0)), mock.patch.object(movie, "retry_job", return_value=Path("movie-new.log")), mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info") as info:
            movie.job_menu(u)
        info.assert_any_call(["started movie-new.log"])

    def test_job_menu_vanished(self):
        with mock.patch.object(theme, "pause"), mock.patch.object(theme, "screen"), mock.patch.object(theme, "info") as info:
            movie.job_menu("movie-gone")
        info.assert_called_with(["this job no longer exists"])

    def test_running_text_counts(self):
        a = self.make("[08:00:00] progress 5.0%  1 MB\n")
        b = self.make("[08:00:00] progress 9.0%  2 MB\n")
        with mock.patch.object(jobs, "active_units", return_value={a, b}):
            text = movie.running_jobs_text()
        self.assertIn("2 downloads running", text)
        self.assertIn("9.0%", text)

    def test_running_text_single(self):
        a = self.make("x\n")
        with mock.patch.object(jobs, "active_units", return_value={a}):
            self.assertTrue(movie.running_jobs_text().startswith("1 download running"))

    def test_running_text_none(self):
        with mock.patch.object(jobs, "active_units", return_value=set()), mock.patch.object(movie.shutil, "which", return_value="/x"):
            self.assertEqual(movie.running_jobs_text(), "")

    def test_log_label_states(self):
        u = self.make("[1/2] a\nQUEUE DONE: 1 ok, 1 failed\n")
        with mock.patch.object(movie.subprocess, "run", return_value=mock.Mock(returncode=3)):
            self.assertIn("partial", movie.log_label(self.dir / f"{u}.log"))


if __name__ == "__main__":
    unittest.main()
