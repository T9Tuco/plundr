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


JS_PAGE = b'<html><head><title>Little Show</title></head><body><div id="app"></div><script src="/app.js"></script></body></html>'
JS_APP = b'''fetch("/api/episodes").then(r=>r.json()).then(d=>{const app=document.getElementById("app");for(const [s,eps] of Object.entries(d.seasons)){const h=document.createElement("h2");h.textContent="Season "+s;app.appendChild(h);const ul=document.createElement("ul");for(const e of eps){const li=document.createElement("li");const a=document.createElement("a");a.href="/show/little-show/season-"+s+"/episode-"+e;a.textContent="Episode "+e;li.appendChild(a);ul.appendChild(li);}app.appendChild(ul);}});'''
JS_API = b'{"seasons": {"1": [1, 2, 3, 4], "2": [1, 2, 3]}}'


class JsEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import http.server
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                table = {"/": (JS_PAGE, "text/html"), "/app.js": (JS_APP, "application/javascript"), "/api/episodes": (JS_API, "application/json")}
                body, ctype = table.get(self.path, (b"", None))
                if ctype is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        if not render.js_ready():
            self.skipTest("script engine not installed")
        patcher = mock.patch.dict(os.environ, {"PLUNDR_JS_SANDBOX": "off"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_script_built_page_is_analysed(self):
        self.assertIsNone(analyze.discover(lambda u, r=None: (u, JS_PAGE.decode()), self.url))
        show = analyze.discover(lambda u, r=None: (u, render.render_js(u, 20)), self.url)
        self.assertEqual({n: len(v) for n, v in show["seasons"].items()}, {1: 4, 2: 3})

    def test_only_web_pages(self):
        with self.assertRaises(ValueError):
            render.render_js("file:///etc/passwd")

    def test_sandbox_is_required_by_default(self):
        with mock.patch.dict(os.environ, {"PLUNDR_JS_SANDBOX": ""}), mock.patch("shutil.which", side_effect=lambda n: None if n == "systemd-run" else "/usr/bin/node"):
            with self.assertRaises(OSError):
                render.sandbox_prefix(30)

    def test_sandbox_command_hides_private_networks_and_home(self):
        with mock.patch.dict(os.environ, {"PLUNDR_JS_SANDBOX": ""}), mock.patch("os.geteuid", return_value=0):
            cmd = " ".join(render.sandbox_prefix(30))
        self.assertIn("IPAddressDeny=10.0.0.0/8", cmd)
        self.assertIn("192.168.0.0/16", cmd)
        self.assertIn("ProtectHome=tmpfs", cmd)
        self.assertIn("CapabilityBoundingSet=", cmd)
