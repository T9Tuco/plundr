import base64
import codecs
import html
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHUNK = 65536
LANGS = (("Deutsch", "de"), ("English", "en"))
HOSTERS = (("VOE", "HD"), ("Vidoza", "SD"))
SERIES_TITLE = "Little Show"
SERIES_SLUG = "little-show"
SERIES_YEAR = "2020"
SEASONS = {1: ["Pilot", "Second Day", "Third Wave"], 2: ["Return", "Finale"]}
MOVIES = {"test-film": "Test Film"}


def encode_payload(data):
    raw = base64.b64encode(json.dumps(data).encode()).decode()
    shifted = "".join(chr(ord(c) + 3) for c in raw[::-1])
    blob = base64.b64encode(shifted.encode("latin1")).decode()
    return codecs.encode(blob, "rot13")


def make_media(path, seconds=2):
    cmd = [
        shutil.which("ffmpeg") or "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=160x120:rate=25",
        "-f", "lavfi", "-i", f"sine=duration={seconds}",
        "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "1500k", "-minrate", "1500k", "-maxrate", "1500k",
        "-bufsize", "1500k", "-x264-params", "nal-hrd=cbr", "-c:a", "aac", "-shortest",
        "-movflags", "+faststart", str(path),
    ]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip())


def b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode()


def parse_range(header, size):
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        n = int(m.group(2))
        if n == 0:
            return None
        return max(size - n, 0), size - 1
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else size - 1
    end = min(end, size - 1)
    if start >= size or start > end:
        return None
    return start, end


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, code, body=b"", ctype="text/html; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_any(self):
        site = self.server.site
        path = self.path.split("?", 1)[0]
        site.record(self.command, path)
        if site.flaky_take(path):
            self.reply(500, "flaky")
            return
        try:
            self.route(site, path)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    do_GET = do_HEAD = do_POST = handle_any

    def route(self, site, path):
        if self.command == "POST":
            if path == "/n":
                return self.mint(site)
            return self.reply(404, "not found")
        m = re.fullmatch(r"/movie/([a-z0-9-]+)", path)
        if m and m.group(1) in MOVIES:
            return self.page(site, MOVIES[m.group(1)], f"movie-{m.group(1)}", MOVIES[m.group(1)])
        if path == f"/serie/{SERIES_SLUG}":
            return self.reply(200, site.series_html(), headers=site.cookie_header())
        if path == f"/anime/{SERIES_SLUG}":
            return self.reply(200, site.overview_html(), headers=site.cookie_header())
        m = re.fullmatch(rf"/anime/{SERIES_SLUG}/staffel-(\d+)", path)
        if m and int(m.group(1)) in SEASONS and not site.dead_season_pages.intersection({int(m.group(1))}):
            return self.reply(200, site.season_html(int(m.group(1))), headers=site.cookie_header())
        m = re.fullmatch(rf"/(?:serie|anime)/{SERIES_SLUG}/staffel-(\d+)/episode-(\d+)", path)
        if m:
            s, e = int(m.group(1)), int(m.group(2))
            if s in SEASONS and 1 <= e <= len(SEASONS[s]):
                return self.page(site, f"{SERIES_TITLE} S{s}E{e}", f"ep-{s}-{e}", f"{SERIES_TITLE} S{s}E{e}")
            return self.reply(404, "not found")
        m = re.fullmatch(r"/n/([A-Za-z0-9_-]+)", path)
        if m:
            return self.redirect(site, m.group(1))
        m = re.fullmatch(r"/e/([A-Za-z0-9_.-]+)", path)
        if m:
            return self.embed(site, m.group(1))
        m = re.fullmatch(r"/media/([A-Za-z0-9_.-]+)\.mp4", path)
        if m:
            return self.media(site, m.group(1))
        self.reply(404, "not found")

    def page(self, site, name, key, title):
        rows = []
        for lang, _ in LANGS:
            chips = []
            for host, tag in HOSTERS:
                token = b64(f"{key}|{host}|{lang}")
                chips.append(f'<button class="provider-chip" data-p="{token}" aria-label="{host}"><span class="provider-chip__metadata-tag">{tag}</span></button>')
            rows.append(f'<div class="provider-row"><span class="provider-row__lang">{lang}</span>{"".join(chips)}</div>')
        mint = json.dumps(site.base_url + "/n").replace("/", "\\/")
        body = (
            f'<html><head><title>{html.escape(name)} jetzt kostenlos streamen - FakeSite</title>'
            f'<meta name="csrf-token" content="{site.csrf}"></head><body>'
            f'<script>window.cfg={{"openMint":{mint}}};</script>{"".join(rows)}</body></html>'
        )
        self.reply(200, body, headers=site.cookie_header())

    def mint(self, site):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        cookies = self.headers.get("Cookie", "")
        xsrf = ""
        for part in cookies.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "XSRF-TOKEN":
                xsrf = urllib.parse.unquote(v)
        if self.headers.get("X-CSRF-TOKEN") != site.csrf or not xsrf or self.headers.get("X-XSRF-TOKEN") != xsrf or xsrf != site.xsrf:
            return self.reply(419, "csrf mismatch")
        try:
            token = json.loads(raw)["p"]
            key, host, lang = unb64(token).split("|")
        except (ValueError, KeyError, TypeError):
            return self.reply(400, "bad request")
        if host in site.broken_hosters_snapshot():
            return self.reply(500, "hoster broken")
        self.reply(200, json.dumps({"x": b64(f"{key}|{host}|{lang}")}), ctype="application/json")

    def redirect(self, site, token):
        try:
            key, host, lang = unb64(token).split("|")
        except ValueError:
            return self.reply(404, "not found")
        self.reply(302, "", headers={"Location": f"/e/{key}--{lang}"})

    def embed(self, site, eid):
        key, _, lang = eid.partition("--")
        if not lang:
            return self.reply(404, "not found")
        title = site.title_for(key)
        if title is None:
            return self.reply(404, "not found")
        code = dict((l, c) for l, c in LANGS).get(lang, lang)
        data = {"source": f"{site.base_url}/media/{eid}.mp4", "title": title, "audio_languages": [code]}
        self.reply(200, '<html><script type="application/json">["' + encode_payload(data) + '"]</script></html>')

    def media(self, site, eid):
        key = eid.partition("--")[0]
        if site.title_for(key) is None or site.is_dead(key):
            return self.reply(404, "gone")
        size = len(site.media_bytes)
        rng = self.headers.get("Range")
        start, end, code = 0, size - 1, 200
        headers = {"Accept-Ranges": "bytes"}
        if rng:
            parsed = parse_range(rng, size)
            if parsed is None:
                return self.reply(416, "", headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"})
            start, end = parsed
            code = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(length))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        pos = start
        while pos <= end:
            stop = min(pos + CHUNK, end + 1)
            self.wfile.write(site.media_bytes[pos:stop])
            self.wfile.flush()
            pos = stop
            delay = site.slow
            if delay and pos <= end:
                time.sleep(delay)


class FakeSite:
    def __init__(self, media_seconds=2):
        self.lock = threading.Lock()
        self.broken_hosters = set()
        self.dead_episodes = set()
        self.dead_season_pages = set()
        self.flaky_once = set()
        self.slow = 0.0
        self.log = []
        self.csrf = "csrf-" + base64.urlsafe_b64encode(b"fakesite-csrf").decode().rstrip("=")
        self.xsrf = "xsrf-fakesite"
        self.media_seconds = media_seconds
        self.tmp = None
        self.media_bytes = b""
        self.server = None
        self.thread = None
        self.port = 0

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def series_url(self):
        return f"{self.base_url}/serie/{SERIES_SLUG}"

    @property
    def overview_url(self):
        return f"{self.base_url}/anime/{SERIES_SLUG}"

    def season_episode_url(self, s, e):
        return f"{self.base_url}/anime/{SERIES_SLUG}/staffel-{s}/episode-{e}"

    def overview_html(self):
        links = "".join(f'<li><a href="/anime/{SERIES_SLUG}/staffel-{s}">Staffel {s}</a></li>' for s in SEASONS)
        return f"<html><head><title>{SERIES_TITLE} - Stream anschauen</title></head><body><h1>{SERIES_TITLE}</h1><nav><a href=\"/about\">About</a></nav><ul>{links}</ul></body></html>"

    def season_html(self, s):
        items = "".join(
            f'<tr><td><a href="/anime/{SERIES_SLUG}/staffel-{s}/episode-{i}">Episode {i} - {t}</a></td></tr>'
            for i, t in enumerate(SEASONS[s], 1)
        )
        return f"<html><head><title>{SERIES_TITLE} Staffel {s}</title></head><body><h1>{SERIES_TITLE}</h1><h2>Staffel {s}</h2><table>{items}</table></body></html>"

    def movie_url(self, slug="test-film"):
        return f"{self.base_url}/movie/{slug}"

    def episode_url(self, s, e):
        return f"{self.base_url}/serie/{SERIES_SLUG}/staffel-{s}/episode-{e}"

    def embed_url(self, eid):
        return f"{self.base_url}/e/{eid}"

    def media_url(self, eid):
        return f"{self.base_url}/media/{eid}.mp4"

    def record(self, method, path):
        with self.lock:
            self.log.append((method, path))

    def requests(self, path=None):
        with self.lock:
            return [r for r in self.log if path is None or r[1] == path]

    def broken_hosters_snapshot(self):
        with self.lock:
            return set(self.broken_hosters)

    def flaky_take(self, path):
        with self.lock:
            if path in self.flaky_once:
                self.flaky_once.discard(path)
                return True
            return False

    def is_dead(self, key):
        m = re.fullmatch(r"ep-(\d+)-(\d+)", key)
        if not m:
            return False
        with self.lock:
            return (int(m.group(1)), int(m.group(2))) in self.dead_episodes

    def title_for(self, key):
        m = re.fullmatch(r"movie-([a-z0-9-]+)", key)
        if m:
            return MOVIES.get(m.group(1))
        m = re.fullmatch(r"ep-(\d+)-(\d+)", key)
        if m:
            s, e = int(m.group(1)), int(m.group(2))
            if s in SEASONS and 1 <= e <= len(SEASONS[s]):
                return f"{SERIES_TITLE} S{s}E{e}"
        return None

    def cookie_header(self):
        return {"Set-Cookie": f"XSRF-TOKEN={urllib.parse.quote(self.xsrf)}; Path=/"}

    def series_html(self):
        out = [f'<html><head><title>{SERIES_TITLE} ({SERIES_YEAR}) - Stream</title></head><body><h1 class="series-title">{SERIES_TITLE}</h1><span class="series-year">{SERIES_YEAR}</span>']
        for s, titles in SEASONS.items():
            items = "".join(
                f'<li><a class="episode" data-ep="{i}" href="/serie/{SERIES_SLUG}/staffel-{s}/episode-{i}">{t}</a></li>'
                for i, t in enumerate(titles, 1)
            )
            out.append(f'<div class="season" data-season="{s}"><h2>Season {s}</h2><ul>{items}</ul></div>')
        out.append("</body></html>")
        return "".join(out)

    def start(self):
        self.tmp = tempfile.mkdtemp(prefix="fakesite-")
        path = f"{self.tmp}/tiny.mp4"
        make_media(path, self.media_seconds)
        with open(path, "rb") as f:
            self.media_bytes = f.read()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.site = self
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(5)
            self.server = None
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)
            self.tmp = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
