import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import queue_runner


class ValidateSubdirTest(unittest.TestCase):
    def test_none_stays_none(self):
        self.assertIsNone(queue_runner.validate_subdir(None))

    def test_nested_relative_path_is_accepted(self):
        self.assertEqual(queue_runner.validate_subdir("Little Show (2020)/Season 01"), "Little Show (2020)/Season 01")

    def test_single_part_is_accepted(self):
        self.assertEqual(queue_runner.validate_subdir("Show"), "Show")

    def test_absolute_path_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir("/etc")

    def test_parent_reference_is_rejected(self):
        for bad in ("..", "a/..", "../a", "a/../b"):
            with self.assertRaises(ValueError, msg=bad):
                queue_runner.validate_subdir(bad)

    def test_dot_part_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir("a/./b")

    def test_empty_parts_are_rejected(self):
        for bad in ("", "a//b", "a/", " /a"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                queue_runner.validate_subdir(bad)

    def test_backslash_and_nul_are_rejected(self):
        for bad in ("a\\b", "a\x00b"):
            with self.assertRaises(ValueError):
                queue_runner.validate_subdir(bad)

    def test_non_string_is_rejected(self):
        with self.assertRaises(ValueError):
            queue_runner.validate_subdir(5)


def item(name, **extra):
    base = {"data": {"source": f"https://cdn/{name}.m3u8"}, "referer": "https://v/", "name": name, "lang": "de", "mode": 1, "local_dir": "/tmp/x", "host": "h", "test": True}
    base.update(extra)
    return base


class Recorder:
    def __init__(self, results=None):
        self.calls = []
        self.results = results or {}
        self.lines = []

    def runner(self, **kw):
        self.calls.append(kw)
        r = self.results.get(kw["name"], True)
        if isinstance(r, BaseException):
            raise r
        return r

    def log(self, msg):
        self.lines.append(msg)


def no_resolver(it):
    raise AssertionError("resolver must not be called")


class RunQueueTest(unittest.TestCase):
    def test_items_run_in_order(self):
        rec = Recorder()
        queue_runner.run_queue([item("a"), item("b"), item("c")], no_resolver, rec.runner, rec.log)
        self.assertEqual([c["name"] for c in rec.calls], ["a", "b", "c"])

    def test_header_line_per_item(self):
        rec = Recorder()
        queue_runner.run_queue([item("Little Show (2020) S01E01"), item("Little Show (2020) S01E02")], no_resolver, rec.runner, rec.log)
        self.assertIn("[1/2] Little Show (2020) S01E01", rec.lines)
        self.assertIn("[2/2] Little Show (2020) S01E02", rec.lines)

    def test_header_comes_before_the_item_runs(self):
        order = []
        queue_runner.run_queue([item("a")], no_resolver, lambda **kw: order.append("run") or True, lambda m: order.append(m))
        self.assertEqual(order[:2], ["[1/1] a", "run"])

    def test_summary_counts(self):
        rec = Recorder({"b": False})
        result = queue_runner.run_queue([item("a"), item("b"), item("c")], no_resolver, rec.runner, rec.log)
        self.assertEqual(result, (2, 1))
        self.assertEqual(rec.lines[-1], "QUEUE DONE: 2 ok, 1 failed")

    def test_failure_does_not_stop_the_next_item(self):
        rec = Recorder({"a": False})
        queue_runner.run_queue([item("a"), item("b")], no_resolver, rec.runner, rec.log)
        self.assertEqual([c["name"] for c in rec.calls], ["a", "b"])

    def test_exception_in_runner_is_a_failure_and_logged(self):
        rec = Recorder({"a": OSError("disk full")})
        result = queue_runner.run_queue([item("a"), item("b")], no_resolver, rec.runner, rec.log)
        self.assertEqual(result, (1, 1))
        self.assertIn("ERROR: disk full", rec.lines)

    def test_cancel_stops_the_whole_queue(self):
        rec = Recorder({"b": KeyboardInterrupt()})
        with self.assertRaises(queue_runner.Cancelled):
            queue_runner.run_queue([item("a"), item("b"), item("c")], no_resolver, rec.runner, rec.log)
        self.assertEqual([c["name"] for c in rec.calls], ["a", "b"])
        self.assertTrue(any(l.startswith("QUEUE CANCELLED: 1 ok, 0 failed, 1 not started") for l in rec.lines))
        self.assertFalse(any(l.startswith("QUEUE DONE") for l in rec.lines))

    def test_cancel_during_resolve_stops_the_queue(self):
        rec = Recorder()

        def resolver(it):
            raise KeyboardInterrupt

        with self.assertRaises(queue_runner.Cancelled):
            queue_runner.run_queue([{"name": "a", "url": "https://x/1", "kind": "page"}, item("b")], resolver, rec.runner, rec.log)
        self.assertEqual(rec.calls, [])

    def test_empty_queue(self):
        rec = Recorder()
        self.assertEqual(queue_runner.run_queue([], no_resolver, rec.runner, rec.log), (0, 0))
        self.assertEqual(rec.lines, ["QUEUE DONE: 0 ok, 0 failed"])


class ResolveAtRunTimeTest(unittest.TestCase):
    def test_url_items_are_resolved_with_the_item(self):
        seen = []

        def resolver(it):
            seen.append(it)
            return {"source": "https://cdn/x"}, "https://player/"

        rec = Recorder()
        queue_runner.run_queue([{"name": "a", "url": "https://x/1", "kind": "embed", "lang": "de", "mode": 1, "local_dir": "/t"}], resolver, rec.runner, rec.log)
        self.assertEqual(seen[0]["url"], "https://x/1")
        self.assertEqual(rec.calls[0]["data"], {"source": "https://cdn/x"})
        self.assertEqual(rec.calls[0]["referer"], "https://player/")

    def test_url_and_kind_are_not_passed_to_the_runner(self):
        rec = Recorder()
        queue_runner.run_queue([{"name": "a", "url": "u", "kind": "page"}], lambda it: ({"source": "s"}, "r"), rec.runner, rec.log)
        self.assertNotIn("url", rec.calls[0])
        self.assertNotIn("kind", rec.calls[0])

    def test_resolved_items_are_resolved_lazily_one_by_one(self):
        events = []

        def resolver(it):
            events.append("resolve " + it["name"])
            return {"source": "s"}, "r"

        queue_runner.run_queue([{"name": "a", "url": "u", "kind": "page"}, {"name": "b", "url": "u", "kind": "embed"}], resolver, lambda **kw: events.append("run " + kw["name"]) or True, lambda m: None)
        self.assertEqual(events, ["resolve a", "run a", "resolve b", "run b"])

    def test_resolver_only_keys_never_reach_the_runner(self):
        seen = []
        item = {"name": "a", "url": "u", "kind": "page", "lang_label": "Deutsch", "lang": None}
        queue_runner.run_queue([item], lambda it: ({"source": "s"}, "r"), lambda **kw: seen.append(kw) or True, lambda m: None)
        self.assertEqual(sorted(seen[0]), ["data", "lang", "name", "referer"])

    def test_resolve_error_fails_only_that_item(self):
        def resolver(it):
            if it["name"] == "a":
                raise RuntimeError("no hoster")
            return {"source": "s"}, "r"

        rec = Recorder()
        result = queue_runner.run_queue([{"name": "a", "url": "u", "kind": "page"}, {"name": "b", "url": "u", "kind": "page"}], resolver, rec.runner, rec.log)
        self.assertEqual(result, (1, 1))
        self.assertIn("ERROR: no hoster", rec.lines)

    def test_items_with_data_skip_the_resolver(self):
        rec = Recorder()
        queue_runner.run_queue([item("a", url="u", kind="page")], no_resolver, rec.runner, rec.log)
        self.assertEqual(len(rec.calls), 1)

    def test_unknown_kind_is_a_failure(self):
        rec = Recorder()
        result = queue_runner.run_queue([{"name": "a", "url": "u", "kind": "magic"}], no_resolver, rec.runner, rec.log)
        self.assertEqual(result, (0, 1))
        self.assertEqual(rec.calls, [])

    def test_item_without_data_and_url_is_a_failure(self):
        rec = Recorder()
        self.assertEqual(queue_runner.run_queue([{"name": "a"}], no_resolver, rec.runner, rec.log), (0, 1))

    def test_item_without_name_is_a_failure_and_queue_goes_on(self):
        rec = Recorder()
        self.assertEqual(queue_runner.run_queue([{"data": {}, "referer": "r"}, item("b")], no_resolver, rec.runner, rec.log), (1, 1))

    def test_non_object_item_is_a_failure(self):
        rec = Recorder()
        self.assertEqual(queue_runner.run_queue(["junk", item("b")], no_resolver, rec.runner, rec.log), (1, 1))

    def test_data_without_referer_is_a_failure(self):
        rec = Recorder()
        self.assertEqual(queue_runner.run_queue([{"name": "a", "data": {"source": "s"}}], no_resolver, rec.runner, rec.log), (0, 1))


class RunSpecTest(unittest.TestCase):
    def test_single_spec_is_passed_through_unchanged(self):
        rec = Recorder()
        spec = item("Heat (1995)")
        self.assertTrue(queue_runner.run_spec(spec, no_resolver, rec.runner, rec.log))
        self.assertEqual(rec.calls, [spec])
        self.assertEqual(rec.lines, [])

    def test_single_spec_failure(self):
        rec = Recorder({"a": False})
        self.assertFalse(queue_runner.run_spec(item("a"), no_resolver, rec.runner, rec.log))

    def test_single_spec_cancel_is_a_failure(self):
        rec = Recorder({"a": KeyboardInterrupt()})
        self.assertFalse(queue_runner.run_spec(item("a"), no_resolver, rec.runner, rec.log))

    def test_queue_all_ok(self):
        rec = Recorder()
        self.assertTrue(queue_runner.run_spec({"items": [item("a"), item("b")]}, no_resolver, rec.runner, rec.log))

    def test_queue_with_a_failure_is_not_ok(self):
        rec = Recorder({"b": False})
        self.assertFalse(queue_runner.run_spec({"items": [item("a"), item("b")]}, no_resolver, rec.runner, rec.log))

    def test_cancelled_queue_is_not_ok(self):
        rec = Recorder({"a": KeyboardInterrupt()})
        self.assertFalse(queue_runner.run_spec({"items": [item("a"), item("b")]}, no_resolver, rec.runner, rec.log))
        self.assertEqual(len(rec.calls), 1)

    def test_is_queue(self):
        self.assertTrue(queue_runner.is_queue({"items": []}))
        self.assertFalse(queue_runner.is_queue({"name": "x"}))
        self.assertFalse(queue_runner.is_queue({"items": "x"}))


class RetrySpecTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, spec, log_lines=None):
        spec_path = self.dir / "movie-1.json"
        spec_path.write_text(json.dumps(spec))
        if log_lines is not None:
            (self.dir / "movie-1.log").write_text("\n".join(log_lines) + "\n")
        return spec_path

    def test_only_items_without_done_remain(self):
        path = self.write({"items": [item("a"), item("b"), item("c")]}, ["[10:00:00] DONE: a", "[10:00:05] ERROR: x", "[10:00:09] DONE: c"])
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path)["items"]], ["b"])

    def test_missing_log_retries_everything(self):
        path = self.write({"items": [item("a"), item("b")]})
        self.assertEqual(len(queue_runner.retry_spec(path)["items"]), 2)

    def test_all_done_gives_an_empty_queue(self):
        path = self.write({"items": [item("a")]}, ["[10:00:00] DONE: a"])
        self.assertEqual(queue_runner.retry_spec(path), {"items": []})

    def test_only_failed_false_returns_everything(self):
        path = self.write({"items": [item("a"), item("b")]}, ["[10:00:00] DONE: a"])
        self.assertEqual(len(queue_runner.retry_spec(path, only_failed=False)["items"]), 2)

    def test_single_spec_without_done_is_returned_as_is(self):
        spec = item("Heat (1995)")
        path = self.write(spec, ["[10:00:00] ERROR: yt-dlp exited with code 1"])
        self.assertEqual(queue_runner.retry_spec(path), spec)

    def test_single_spec_with_done_has_nothing_left(self):
        path = self.write(item("Heat (1995)"), ["[10:00:00] DONE: Heat (1995)"])
        self.assertEqual(queue_runner.retry_spec(path), {"items": []})

    def test_single_spec_only_failed_false(self):
        spec = item("Heat (1995)")
        path = self.write(spec, ["[10:00:00] DONE: Heat (1995)"])
        self.assertEqual(queue_runner.retry_spec(path, only_failed=False), spec)

    def test_ansi_colored_log_lines_are_understood(self):
        path = self.write({"items": [item("a"), item("b")]}, ["\x1b[2m[10:00:00]\x1b[0m \x1b[33mDONE: a\x1b[0m"])
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path)["items"]], ["b"])

    def test_names_with_parentheses_match_exactly(self):
        path = self.write({"items": [item("Show (2020) S01E01"), item("Show (2020) S01E02")]}, ["[10:00:00] DONE: Show (2020) S01E01"])
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path)["items"]], ["Show (2020) S01E02"])

    def test_prefix_names_do_not_match(self):
        path = self.write({"items": [item("a"), item("ab")]}, ["[10:00:00] DONE: ab"])
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path)["items"]], ["a"])

    def test_duplicate_names_consume_one_done_each(self):
        path = self.write({"items": [item("a"), item("a")]}, ["[10:00:00] DONE: a"])
        self.assertEqual(len(queue_runner.retry_spec(path)["items"]), 1)

    def test_items_keep_all_their_keys(self):
        it = {"name": "a", "url": "https://x/1", "kind": "page", "subdir": "S/Season 01", "series": True}
        path = self.write({"items": [it]})
        self.assertEqual(queue_runner.retry_spec(path)["items"], [it])

    def test_other_top_level_keys_are_kept(self):
        path = self.write({"items": [item("a")], "title": "Show"})
        self.assertEqual(queue_runner.retry_spec(path)["title"], "Show")

    def test_explicit_log_path(self):
        path = self.write({"items": [item("a"), item("b")]})
        other = self.dir / "other.log"
        other.write_text("[10:00:00] DONE: a\n")
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path, log_path=other)["items"]], ["b"])

    def test_original_spec_file_is_untouched(self):
        path = self.write({"items": [item("a")]}, ["[10:00:00] DONE: a"])
        before = path.read_text()
        queue_runner.retry_spec(path)
        self.assertEqual(path.read_text(), before)

    def test_retried_spec_runs_through_the_queue(self):
        path = self.write({"items": [item("a"), item("b")]}, ["[10:00:00] DONE: a"])
        rec = Recorder()
        self.assertTrue(queue_runner.run_spec(queue_runner.retry_spec(path), no_resolver, rec.runner, rec.log))
        self.assertEqual([c["name"] for c in rec.calls], ["b"])

    def test_log_written_by_the_queue_is_parsed(self):
        rec = Recorder({"b": False})
        path = self.write({"items": [item("a"), item("b"), item("c")]})

        def runner(**kw):
            ok = rec.runner(**kw)
            if ok:
                rec.log(f"[10:00:00] DONE: {kw['name']}")
            return ok

        queue_runner.run_queue([item("a"), item("b"), item("c")], no_resolver, runner, rec.log)
        (self.dir / "movie-1.log").write_text("\n".join(rec.lines) + "\n")
        self.assertEqual([i["name"] for i in queue_runner.retry_spec(path)["items"]], ["b"])


if __name__ == "__main__":
    unittest.main()
