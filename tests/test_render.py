import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze
import render

EPISODES = "".join(f'<li><a href="https://tv.example/show/little-show/season-1/episode-{i}">Episode {i}</a></li>' for i in range(1, 5))
DOM = f"<html><body><h1>Little Show</h1><h2>Season 1</h2><ul>{EPISODES}</ul></body></html>"
SHELL = '<html><body><div id="app"></div><script src="/app.js"></script></body></html>'


def stub(directory, body, code=0):
    path = Path(directory) / "fakebrowser"
    path.write_text(f"#!/bin/sh\ncat <<'EOT'\n{body}\nEOT\nexit {code}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


class RenderTest(unittest.TestCase):
    def test_no_browser(self):
        with mock.patch.dict(os.environ, {"PLUNDR_BROWSER": ""}), mock.patch("shutil.which", return_value=None):
            self.assertIsNone(render.find_browser())
            with self.assertRaises(OSError):
                render.render("https://tv.example/x")

    def test_override_is_used(self):
        with tempfile.TemporaryDirectory() as d:
            path = stub(d, DOM)
            with mock.patch.dict(os.environ, {"PLUNDR_BROWSER": path}):
                self.assertEqual(render.find_browser(), path)

    def test_dom_is_returned(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIn("episode-3", render.render("https://tv.example/x", browser=stub(d, DOM)))

    def test_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):
                render.render("https://tv.example/x", browser=stub(d, "", 1))

    def test_other_schemes_are_refused(self):
        with self.assertRaises(ValueError):
            render.render("file:///etc/passwd", browser="/bin/true")

    def test_rendered_page_gets_analysed(self):
        self.assertTrue(analyze.looks_scripted(SHELL))
        self.assertIsNone(analyze.discover(lambda u, r=None: (u, SHELL), "https://tv.example/show/little-show"))
        with tempfile.TemporaryDirectory() as d:
            show = analyze.discover(render.fetcher(stub(d, DOM)), "https://tv.example/show/little-show")
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 4})

    def test_real_pages_are_not_called_scripted(self):
        self.assertFalse(analyze.looks_scripted(DOM))


if __name__ == "__main__":
    unittest.main()
