#!/root/voedl/.venv/bin/python
import base64
import codecs
import html as htmllib
import http.cookiejar
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import analyze
import fallback
import hosters
import jobs
import queue_runner
import render
import series
import theme

try:
    import readline
except ImportError:
    pass

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
LOCAL_DIR = "/mnt/pve/hdd-storage/media/downloads"
HDD_MOUNT = "/mnt/pve/hdd-storage"
LOG_DIR = "/root/voedl/logs"
REMOTE_HOST = "192.168.68.102"
REMOTE_TEST_DIR = "/mnt/hdd-storage/media/movies-test"
TEST_HOST = "movie.test"
TEST_SERIES_HOST = "series.test"
HOSTER_RANKING = fallback.DEFAULT_RANKING
DOWNLOAD_ATTEMPTS = 3
RETRY_SLEEP = "exp=1:10"
STALL_TIMEOUT = 180
MERGE_TIMEOUT = 3600
POSTPROCESSING = ("[Merger]", "[Fixup", "[VideoRemuxer]", "[VideoConvertor]", "[MoveFiles]")
REMOTE_DIR = "/mnt/hdd-storage/media/movies"
REMOTE_SERIES_DIR = "/mnt/hdd-storage/media/tv"
REMOTE_SERIES_TEST_DIR = "/mnt/hdd-storage/media/tv-test"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PRG = re.compile(r"^PRG (.*?)\|(.*?)\|(.*?)\|(\d+(?:\.\d+)?|NA|None)$")
JUNK = ("@$", "^^", "~@", "%?", "*~", "!!", "#&")


class ResolveError(Exception):
    pass


class GoBack(Exception):
    pass


def log(msg):
    theme.say(theme.stamp(msg))


def new_opener():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def fetch(opener, url, referer=None, data=None, headers=None):
    h = {"User-Agent": UA, "Referer": referer or url}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with opener.open(req, timeout=30) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def decode_payload(blob):
    t = codecs.decode(blob, "rot13")
    for j in JUNK:
        t = t.replace(j, "")
    t = base64.b64decode(t + "=" * (-len(t) % 4)).decode("latin1")
    t = "".join(chr(ord(c) - 3) for c in t)[::-1]
    return json.loads(base64.b64decode(t + "=" * (-len(t) % 4)).decode())


def ytdlp_binary():
    return shutil.which("yt-dlp") or str(Path(sys.executable).parent / "yt-dlp")


def cookie_args():
    path = os.environ.get("PLUNDR_COOKIES", "").strip()
    return ["--cookies", path] if path and Path(path).is_file() else []


def ytdlp_title(url):
    cmd = [ytdlp_binary(), "--no-playlist", "--no-warnings"] + cookie_args() + ["--simulate", "--print", "%(title)s", "--", url]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ResolveError("the video page did not answer in time")
    if done.returncode != 0:
        reason = (done.stderr.strip().splitlines() or ["yt-dlp failed"])[-1]
        raise ResolveError(re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?", "", reason)[:140])
    lines = [l for l in done.stdout.strip().splitlines() if l.strip()]
    return lines[0] if lines else None


def resolve_native(url):
    log(f"asking yt-dlp about {url[:100]}")
    title = ytdlp_title(url)
    return {"source": url, "title": title, "referer": "https://vimeo.com/", "hoster": hosters.identify(urllib.parse.urlparse(url).hostname)}


def resolve(url, opener=None):
    if hosters.native(url):
        return resolve_native(url)
    if opener is None:
        opener, _ = new_opener()
    referer = None
    for step in range(1, 9):
        log(f"GET {url[:100]}")
        final, page = fetch(opener, url, referer)
        if final != url:
            log(f"  redirected to {final[:100]}")
        m = re.search(r'<script type="application/json">\["([^"]+)"\]', page)
        if m:
            data = decode_payload(m.group(1))
            source = data.get("source") if isinstance(data, dict) else None
            if not isinstance(source, str) or not source.startswith(("http://", "https://")):
                raise ResolveError("payload has no usable source")
            return data
        found = hosters.extract(page, final, lambda u, ref=None: fetch(opener, u, ref))
        if found:
            log(f"stream found on {found['hoster']}")
            return found
        frame = hosters.iframe_of(page, final)
        if frame:
            log(f"  player frame {frame[:100]}")
            referer = final
            url = frame
            continue
        meta = re.search(r"http-equiv=[\"']refresh[\"'][^>]*url=['\"]?([^'\">]+)", page, re.I)
        nxt = meta.group(1) if meta else None
        if not nxt:
            found = re.findall(r"location\.href\s*=\s*['\"]([^'\"]+)['\"]", page)
            nxt = found[0] if found else None
        if not nxt:
            if hosters.identify(urllib.parse.urlparse(final).hostname) == "Filemoon":
                raise ResolveError("Byse/Filemoon only hands out this video after a browser check, plundr cannot download it")
            raise ResolveError("no source and no redirect found")
        referer = final
        url = urllib.parse.urljoin(final, htmllib.unescape(nxt))
    raise ResolveError("too many redirects")


def parse_site(url, prefetched=None):
    if prefetched:
        opener, jar, final, page = prefetched
    else:
        opener, jar = new_opener()
        log(f"loading page {url}")
        final, page = fetch(opener, url)
    base = re.match(r"https?://[^/]+", final).group(0)
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', page)
    title = re.search(r"<title>([^<]+)</title>", page)
    name = ""
    if title:
        name = re.split(r"\s+jetzt\s+|\s+[-–]\s+", htmllib.unescape(title.group(1)))[0].strip()
    mint = re.search(r'"openMint":"([^"]+)"', page)
    mint_url = mint.group(1).replace("\\/", "/") if mint else base + "/n"
    entries = []
    for row in re.split(r'<div class="provider-row">', page)[1:]:
        lang = re.search(r'provider-row__lang">([^<]+)<', row)
        for chip in re.finditer(r'data-p="([^"]+)"[^>]*?aria-label="([^"]+)"(.*?)provider-chip__metadata-tag">([^<]*)<', row, re.S):
            entries.append({"lang": htmllib.unescape(lang.group(1)).strip() if lang else "?", "host": htmllib.unescape(chip.group(2)), "tag": htmllib.unescape(chip.group(4)), "p": chip.group(1)})
    if not entries:
        details = hoster_diagnosis(page, final)
        save_analysis(details + [f"page: {final}"])
        raise ResolveError("no hosters found on the page in a format plundr knows (" + "; ".join(details[:2]) + "), details are in the log folder")
    return {"opener": opener, "jar": jar, "csrf": csrf.group(1) if csrf else "", "mint": mint_url, "page": final, "entries": entries, "name": name}


def hoster_diagnosis(page, final):
    lines = [f"hoster page: {len(page)} bytes, {len(re.findall(r'<a\b', page, re.I))} links, {len(re.findall(r'<script\b', page, re.I))} scripts"]
    lines.append(f"{len(re.findall(r'<iframe\b', page, re.I))} iframes, {page.count('provider-row')} provider rows, {len(re.findall(r'data-p=', page))} data-p attributes")
    names = sorted({n for n in re.findall(r"(voe|doodstream|dood|byse|filemoon|luluvdo|lulustream|vidmoly|vidoza|streamtape|mixdrop|supervideo)[\w.-]*\.(?:com|to|sx|net|org|cc|pm|top|co)", page, re.I)}, key=str.lower)
    lines.append("known hoster names mentioned: " + (", ".join(names) if names else "none"))
    if analyze.looks_blocked(page):
        lines.append("looks like a browser check page")
    elif analyze.looks_scripted(page):
        lines.append("the page is built by scripts, the hoster list may only exist after they run")
    return lines


def mint_link(site, entry):
    xsrf = ""
    for c in site["jar"]:
        if c.name == "XSRF-TOKEN":
            xsrf = urllib.parse.unquote(c.value)
    body = json.dumps({"p": entry["p"]}).encode()
    headers = {"X-CSRF-TOKEN": site["csrf"], "X-XSRF-TOKEN": xsrf, "X-Requested-With": "XMLHttpRequest", "Content-Type": "application/json", "Accept": "application/json"}
    _, out = fetch(site["opener"], site["mint"], referer=site["page"], data=body, headers=headers)
    token = json.loads(out).get("x")
    if not token:
        raise ResolveError("site returned no token")
    log("got embed token")
    return site["mint"].rstrip("/") + "/" + urllib.parse.quote(token)


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|$`\x00-\x1f\x7f]', "", s)
    s = s.strip().strip(".").strip()
    s = s.encode()[:200].decode(errors="ignore").rstrip(". ")
    return s or "video"


def human(n):
    n = float(n)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{int(n)} B" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def clean_input(text):
    return re.sub(r"\x1b(\[[0-9;?]*[A-Za-z~]|O[A-Za-z]|.)|[\x00-\x1f\x7f]", "", text).strip()


def valid_folder(text, current):
    folder = os.path.expanduser(text)
    if not os.path.isabs(folder):
        raise ResolveError("the folder must be an absolute path")
    return os.path.normpath(folder)


def ask(prompt, default="", note=""):
    suffix = f" [{default}]" if default else ""
    if theme.enabled:
        theme.out(theme.c(theme.GOLD, prompt + suffix, True))
        if note:
            theme.info([note])
        try:
            text = clean_input(input("  › "))
        finally:
            theme._row += 1
        return text or default
    text = clean_input(input(f"{prompt}{suffix}: "))
    return text or default


def choose(title, options, default=None, esc="back"):
    if theme.interactive():
        idx = theme.pick(title, options, (default or 1) - 1, f"Esc {esc}")
        if idx is None:
            raise GoBack
        return idx
    theme.title(title)
    for i, o in enumerate(options, 1):
        theme.option(i, o)
    while True:
        text = ask("Number", str(default) if default else "")
        if text.isdigit() and 1 <= int(text) <= len(options):
            return int(text) - 1
        print(f"Enter a number from 1 to {len(options)}")


def start_background(job):
    logs = Path(LOG_DIR)
    logs.mkdir(parents=True, exist_ok=True)
    unit = f"movie-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
    spec = logs / f"{unit}.json"
    spec.write_text(json.dumps(job))
    logfile = logs / f"{unit}.log"
    cmd = [
        "systemd-run", "--quiet", "--collect", f"--unit={unit}",
        f"--property=StandardOutput=append:{logfile}", f"--property=StandardError=append:{logfile}",
        f"--setenv=PATH={os.environ.get('PATH', os.defpath)}", "--setenv=HOME=/root",
        sys.executable, str(Path(__file__).resolve()), "--job", str(spec),
    ]
    if run_cmd(cmd) != 0:
        spec.unlink(missing_ok=True)
        log("ERROR: could not start the background job")
        return None
    return logfile


def progress_line(pct, size, speed, eta):
    sys.stdout.write("\r" + theme.progress_bar(pct, size, speed, eta) + "\x1b[K")
    sys.stdout.flush()


def run_cmd(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    if out:
        print(out)
    return p.returncode


def remote_target(name, test=False, subdir=None, series=False):
    if series:
        base = REMOTE_SERIES_TEST_DIR if test else REMOTE_SERIES_DIR
        return f"{base}/{subdir}" if subdir else base
    base = REMOTE_TEST_DIR if test else REMOTE_DIR
    return f"{base}/{subdir or name}"


def copy_remote(out, name, host, test=False, subdir=None, series=False):
    target = remote_target(name, test, subdir, series)
    log(f"copying to {host}:{target}/")
    if run_cmd(["ssh", "-o", "BatchMode=yes", host, "mkdir", "-p", shlex.quote(target)]) != 0:
        log("ERROR: could not create the target folder")
        return False
    if run_cmd(["scp", "-o", "BatchMode=yes", str(out), f"{host}:{target}/{name}{out.suffix}"]) != 0:
        log("ERROR: scp failed")
        return False
    log("copied; rescan the Jellyfin library if it does not show up")
    return True


def ytdlp_command(ytdlp, out, source, referer, lang, overwrite=False):
    lang = lang if isinstance(lang, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,16}", lang) else None
    fmt = f"bv*+ba[language={lang}]/bv*+ba/b" if lang else "bv*+ba/b"
    template = "download:PRG %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress.downloaded_bytes)s"
    cmd = [ytdlp, "--newline", "--no-colors", "--continue"] + cookie_args()
    if overwrite:
        cmd.append("--force-overwrites")
    return cmd + [
        "--referer", referer, "--progress-template", template,
        "--socket-timeout", "30", "--retries", "10", "--fragment-retries", "10",
        "--retry-sleep", RETRY_SLEEP, "--abort-on-unavailable-fragments",
        "-f", fmt, "--merge-output-format", "mp4", "-o", str(out).replace("%", "%%"), "--", source,
    ]


def run_download(cmd):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    last = 0.0
    inline = False
    stalled = threading.Event()

    def give_up():
        stalled.set()
        proc.terminate()

    def watch(seconds):
        timer = threading.Timer(seconds, give_up)
        timer.daemon = True
        timer.start()
        return timer

    timer = watch(STALL_TIMEOUT)
    try:
        for raw in proc.stdout:
            timer.cancel()
            line = ANSI.sub("", raw).strip()
            timer = watch(MERGE_TIMEOUT if line.startswith(POSTPROCESSING) else STALL_TIMEOUT)
            if not line:
                continue
            m = PRG.match(line)
            if not m:
                if inline:
                    print()
                    inline = False
                log(line)
                continue
            pct, speed, eta, got = (g.strip() for g in m.groups())
            size = human(got) if re.fullmatch(r"\d+(\.\d+)?", got) else "?"
            if sys.stdout.isatty():
                progress_line(pct, size, speed, eta)
                inline = True
            if time.time() - last > 30:
                last = time.time()
                if inline:
                    print()
                    inline = False
                log(f"progress {pct}  {size}  {speed}  ETA {eta}")
        rc = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        proc.wait()
        print()
        log("cancelled, partial files stay in the download folder")
        raise
    except BaseException:
        proc.terminate()
        proc.wait()
        raise
    finally:
        timer.cancel()
    if inline:
        print()
    return rc, stalled.is_set()


def download(data, referer, name, lang, mode, local_dir, host=REMOTE_HOST, test=False, subdir=None, series=False, overwrite=False, discard_partials=False):
    try:
        subdir = queue_runner.validate_subdir(subdir)
    except ValueError as e:
        log(f"ERROR: {e}")
        return False
    local = Path(local_dir) / subdir if subdir else Path(local_dir)
    if local.is_relative_to(HDD_MOUNT) and not os.path.ismount(HDD_MOUNT):
        log("ERROR: the HDD is not mounted, nothing downloaded")
        return False
    local.mkdir(parents=True, exist_ok=True)
    out = local / f"{name}.mp4"
    t0 = time.time()
    if discard_partials:
        remove_partials(local, name, 0, keep=out)
    if out.exists() and not overwrite:
        log(f"already downloaded: {out}")
        return finish(out, name, mode, host, test, t0, subdir, series)
    if test:
        log("TEST MODE: generating a small clip instead of downloading")
        gen = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=8:size=320x240:rate=15", "-f", "lavfi", "-i", "sine=duration=8", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(out)], capture_output=True, text=True)
        if gen.returncode != 0 or not out.exists():
            log(f"ERROR: ffmpeg failed: {gen.stderr.strip()}")
            return False
        return finish(out, name, mode, host, test, t0, subdir, series)
    ytdlp = ytdlp_binary()
    cmd = ytdlp_command(ytdlp, out, data["source"], referer, lang, overwrite)
    log(f"audio: {lang or 'default'}  ->  {out}")
    log("starting yt-dlp (Ctrl+C to cancel)")
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        rc, stalled = run_download(cmd)
        if not stalled or attempt == DOWNLOAD_ATTEMPTS:
            break
        log(f"no output for {STALL_TIMEOUT} s, restarting the download ({attempt + 1}/{DOWNLOAD_ATTEMPTS})")
        cmd = [c for c in cmd if c != "--force-overwrites"]
    if rc != 0 or not out.exists():
        log(f"ERROR: yt-dlp exited with code {rc}, partial files stay in the download folder")
        return False
    return finish(out, name, mode, host, test, t0, subdir, series)


def resolve_item(item):
    url = item["url"]
    if item["kind"] == "embed":
        data = resolve(url)
        return data, player_referer(data, re.match(r"https?://[^/]+", url).group(0) + "/")
    return auto_resolve(parse_site(url), item.get("lang_label"))


def auto_resolve(site, lang):
    entries = fallback.order_entries(site["entries"], lang, HOSTER_RANKING)

    def attempt(entry):
        link = mint_link(site, entry)
        return resolve(link, site["opener"])

    def failed(entry, error):
        log(f"  {entry['host']} did not work: {str(error)[:80]}, trying the next one")

    entry, data = fallback.first_working(entries, attempt, failed, catch=(ResolveError, OSError, ValueError))
    log(f"using {entry['host']} ({entry['lang']})")
    return data, player_referer(data, site["page"])


def remove_partials(local, name, since, keep=None):
    pattern = re.compile(re.escape(name) + r"(\.f(?=[\w-]*\d)[\w-]+)?\.(mp4|m4a|webm|part|ytdl)(\.part|\.ytdl)?")
    for f in local.iterdir():
        if f.is_file() and f != keep and pattern.fullmatch(f.name) and f.stat().st_mtime >= since - 5:
            f.unlink()


def finish(out, name, mode, host, test, t0, subdir=None, series=False):
    log(f"download finished in {int(time.time() - t0)} s ({human(out.stat().st_size)})")
    ok = True
    if mode in (0, 2):
        ok = copy_remote(out, name, host, test, subdir, series)
    if mode == 0 and ok:
        out.unlink()
        log("local copy removed")
        if subdir:
            try:
                out.parent.rmdir()
            except OSError:
                pass
    if ok:
        log(f"DONE: {name}")
    else:
        log(f"download ok but copy failed, file is still at {out}")
    return ok


def test_site():
    entries = [
        {"lang": "Deutsch", "host": "VOE", "tag": "HD", "p": "test"},
        {"lang": "English", "host": "VOE", "tag": "HD", "p": "test"},
    ]
    data = {"title": "Test Movie", "source": "test://clip", "audio_languages": [{"language": "German", "countryCode": "de"}, {"language": "English", "countryCode": "en"}]}
    return entries, data


def classify_link(url):
    parsed = urllib.parse.urlparse(url if "//" in url else "//" + url)
    host = parsed.hostname or ""
    if host == TEST_HOST:
        return "test"
    if host == TEST_SERIES_HOST:
        return "test-series"
    if parsed.scheme not in ("http", "https") or not host:
        return None
    if re.search(r"/(e|embed|embed-[a-z0-9]+)(/|\.|$)", parsed.path) or hosters.identify(host):
        return "embed"
    return "page"


def player_referer(data, default):
    ref = data.get("referer")
    return ref if isinstance(ref, str) and ref.startswith(("http://", "https://")) else default


def title_to_name(title):
    title = title.strip() if isinstance(title, str) and title.strip() else "video"
    return re.sub(r"\.(mp4|mkv|webm|avi|mov|m4v)$", "", title, flags=re.I)


def test_series_page():
    rows = {1: ["Pilot", "Second Day", "Third Wave"], 2: ["Return", "Finale"]}
    seasons = "".join(
        f'<div class="season" data-season="{n}"><h2>Season {n}</h2><ul>'
        + "".join(f'<li><a class="episode" data-ep="{i}" href="/serie/little-show/staffel-{n}/episode-{i}">{t}</a></li>' for i, t in enumerate(titles, 1))
        + "</ul></div>"
        for n, titles in rows.items()
    )
    return f'<html><head><title>Little Show (2020) - Stream</title></head><body><h1 class="series-title">Little Show</h1><span class="series-year">2020</span>{seasons}</body></html>'


def ask_selection(show):
    for _ in range(3):
        text = ask("Which episodes?", "all", "all, s1, s1-2, s1e3, s1e2-4 or a mix like s1e1-2, s2")
        try:
            return series.parse_selection(text, show["seasons"])
        except ValueError as e:
            theme.out("  " + theme.c(theme.RED, str(e), True))
    raise ResolveError("no valid episode selection")


def series_items(show, selection, show_name, label, mode, local_dir, host, test):
    items = []
    for ep in series.plan(show, selection):
        title = next(e["title"] for e in show["seasons"][ep["season"]] if e["episode"] == ep["episode"])
        name = series.episode_name(show_name, show["year"], ep["season"], ep["episode"], title)
        item = {"name": name, "subdir": series.episode_subdir(show_name, show["year"], ep["season"]), "series": True, "lang": None, "mode": mode, "local_dir": str(Path(local_dir).resolve()), "host": host, "test": test}
        if test:
            item.update({"data": {"source": "test://clip"}, "referer": f"https://{TEST_SERIES_HOST}/"})
        else:
            item.update({"kind": "page", "url": ep["url"], "lang_label": label})
        items.append(item)
    return items


def all_episodes(show):
    return sorted((n, e["episode"]) for n, eps in show["seasons"].items() for e in eps)


def show_overview(show, selection, settings):
    theme.screen("Series")
    room = max(1, theme.size()[1] - theme.CONTENT_ROW - 8) if theme.interactive() else 10 ** 6
    for text, kind in analyze.overview(show, selection, room):
        theme.out("  " + (theme.c(theme.GOLD, "! " + text) if kind == "warn" else text))
    theme.out("  " + theme.c(theme.GREY, settings))


def series_download(local_dir, host, show, test):
    selection = all_episodes(show)
    name = safe_name(show["name"])
    langs = []
    label = None
    mode = 0
    if not test:
        with theme.Spinner("Checking languages"):
            probe = parse_site(series.plan(show, selection)[0]["url"])
        langs = fallback.available_langs(probe["entries"])
        label = langs[0] if langs else None
    while True:
        where = ["Test folder" if test else "TV folder", "Local only", "Both"][mode]
        extra = f" (+{len(langs) - 1} more)" if len(langs) > 1 else ""
        show_overview(show, selection, f"{label or 'default language'}{extra}, {where}, name {name}")
        count = len(selection)
        pick = choose("Does this look right?", [f"Yes, download {count} episode{'s' if count != 1 else ''}", "Choose episodes", "Change name, language or destination", "Cancel"])
        if pick == 0:
            break
        if pick == 1:
            theme.screen("Series")
            selection = ask_selection(show)
        elif pick == 2:
            theme.screen("Series")
            name = safe_name(ask("Show name", name, "used for the folder and the file names"))
            if len(langs) > 1:
                theme.screen("Language")
                label = langs[choose("Which language?", langs, langs.index(label) + 1 if label in langs else None)]
            theme.screen("Destination")
            mode = choose("Where should it go?", [f"{'Test folder' if test else 'TV folder'} ({host})", f"Local only ({local_dir})", "Both"], mode + 1)
        else:
            return
    start_queue(series_items(show, selection, name, label, mode, local_dir, host, test))


def start_queue(items):
    logfile = start_background({"items": items})
    if not logfile:
        raise ResolveError("could not start the background job")
    theme.screen("New download")
    theme.success("Plundering started", [f"{len(items)} item{'s' if len(items) != 1 else ''} in one queue", f"log: {logfile.name}", "the crew keeps going if you close this shell"])
    if not theme.enabled:
        log("running in the background, you can close this shell")
        log(f"watch it with: tail -f {logfile}")


def read_page(url):
    opener, jar = new_opener()
    log(f"loading page {url}")
    final, page = fetch(opener, url)
    return opener, jar, final, page


def links_download(local_dir, host, urls):
    kinds = [classify_link(u) for u in urls]
    if any(k is None for k in kinds):
        raise ResolveError("one of the links is not a link")
    if any(k in ("test", "test-series") for k in kinds):
        raise ResolveError("the dry run hosts work with a single link only")
    items = []
    names = []
    sites = []
    for n, (u, k) in enumerate(zip(urls, kinds), 1):
        with theme.Spinner(f"Reading link {n} of {len(urls)}"):
            if k == "embed":
                name = title_to_name(resolve(u).get("title"))
                sites.append(None)
            else:
                prefetched = read_page(u)
                if not analyze.has_hosters(prefetched[3]):
                    raise ResolveError("no hosters found on one of the pages, a series overview has to be pasted on its own")
                site = parse_site(u, prefetched)
                name = site["name"] or "video"
                sites.append(site)
        name = safe_name(name)
        base, count = name, 2
        while name in names:
            name = f"{base} {count}"
            count += 1
        names.append(name)
        items.append({"name": name, "kind": k, "url": u, "lang": None})
    label = None
    pages = [s for s in sites if s]
    if pages:
        langs = fallback.available_langs(pages[0]["entries"])
        if len(langs) > 1:
            theme.screen("Language")
            label = langs[choose("Which language for the page links?", langs)]
        elif langs:
            label = langs[0]
    theme.screen("Queue")
    theme.info([f"{len(items)} links"] + [f"{i}. {it['name']}" for i, it in enumerate(items, 1)][:8])
    theme.out()
    theme.screen("Destination")
    mode = choose("Where should they go?", [f"Jellyfin movies folder ({host})", f"Local only ({local_dir})", "Both"])
    base_dir = str(Path(local_dir).resolve())
    for it in items:
        it.update({"mode": mode, "local_dir": base_dir, "host": host, "test": False, "lang_label": label if it["kind"] == "page" else None})
    start_queue(items)


def new_download(local_dir, host):
    theme.screen("New download")
    pick = choose("What do you want to download?", ["Movie", "Series"], esc="back")
    if pick == 0:
        return movie_download(local_dir, host)
    return series_page_download(local_dir, host)


def series_page_download(local_dir, host):
    theme.screen("Series")
    url = ask("Paste the link of the series page", note=f"the page that lists the seasons and episodes, or {TEST_SERIES_HOST} for a dry run").split()
    if len(url) != 1:
        raise ResolveError("paste exactly one series page link")
    url = url[0]
    kind = classify_link(url)
    if kind is None:
        raise ResolveError("that is not a link")
    if kind == "test-series":
        page = test_series_page()
        base = f"https://{TEST_SERIES_HOST}/"
        show = analyze.discover(lambda u, ref=None: (u, page), base, (base, page))
        return series_download(local_dir + "/test", host, show, True)
    if kind != "page":
        raise ResolveError("that is not a series page, use Movie for video links and the dry run host " + TEST_HOST)
    with theme.Spinner("Analysing page"):
        prefetched = read_page(url)
        show = analyze.discover(lambda u, ref=None: fetch(prefetched[0], u, ref), url, (prefetched[2], prefetched[3]))
    if not show and not analyze.has_hosters(prefetched[3]) and render.available():
        with theme.Spinner("Rendering page in a browser"):
            try:
                show = analyze.discover(render.fetcher(), url)
            except OSError as e:
                log(f"rendering failed: {e}")
    if not show and not analyze.has_hosters(prefetched[3]):
        if analyze.looks_blocked(prefetched[3]):
            raise ResolveError("the site shows a browser check instead of the page, plundr does not work around that")
        with theme.Spinner("Looking at the sitemap"):
            try:
                show = analyze.from_sitemap(lambda u, ref=None: fetch(prefetched[0], u, ref), url)
            except OSError:
                show = None
    if not show and not analyze.has_hosters(prefetched[3]):
        show = seed_fallback(prefetched[0])
    if not show:
        if analyze.has_hosters(prefetched[3]):
            raise ResolveError("this page plays a video directly, use Movie for it")
        if not render.available() and analyze.looks_scripted(prefetched[3]):
            raise ResolveError("this page builds its content with scripts, install the script engine with: cd jsrender && npm install")
        details = analyze.diagnose(prefetched[3], prefetched[2])
        for line in details:
            log("analysis: " + line)
        save_analysis(details)
        reason = "; ".join(details[:3])
        raise ResolveError("no seasons and episodes found on this page (" + reason + "), details are in the log folder")
    return series_download(local_dir, host, show, False)


def save_analysis(lines):
    try:
        Path(LOG_DIR).mkdir(parents=True, exist_ok=True)
        path = Path(LOG_DIR) / time.strftime("analysis-%Y%m%d-%H%M%S.log")
        path.write_text("\n".join(lines) + "\n")
    except OSError:
        pass


def seed_fallback(opener):
    theme.screen("Series")
    theme.info(["I could not recognise the structure of this page."])
    text = ask("Paste the link of one episode", note="plundr looks for the other episodes from there, leave empty to give up")
    seed = text.strip()
    if not seed:
        return None
    if classify_link(seed) != "page":
        raise ResolveError("that is not a page link")
    with theme.Spinner("Looking for the other episodes"):
        return analyze.from_seed(lambda u, ref=None: fetch(opener, u, ref), seed)


def movie_download(local_dir, host):
    theme.screen("Movie")
    text = ask("Paste a link", note=f"embed link or movie page, several links separated by spaces, or {TEST_HOST} for a dry run")
    urls = [u for u in re.split(r"[\s,]+", text) if u]
    if not urls:
        raise ResolveError("no link given")
    if len(urls) > 1:
        return links_download(local_dir, host, urls)
    url = urls[0]
    kind = classify_link(url)
    if kind is None:
        raise ResolveError("that is not a link")
    if kind == "test-series":
        raise ResolveError(f"{TEST_SERIES_HOST} belongs to Series, choose Series first")
    prefetched = None
    test = kind == "test"
    site = None
    if test:
        entries, data = test_site()
        log(f"TEST MODE: fake site {TEST_HOST}, found {len(entries)} hosters")
        labels = [f"{e['lang']:<8} {e['host']:<8} {e['tag']}" for e in entries]
        theme.screen("Hoster")
        choose("Which hoster?", labels)
        referer = f"https://{TEST_HOST}/"
        name = "Test Movie (2000)"
        local_dir = str(Path(local_dir) / "test")
    elif kind == "embed":
        with theme.Spinner("Loading link"):
            data = resolve(url)
        referer = player_referer(data, re.match(r"https?://[^/]+", url).group(0) + "/")
        name = title_to_name(data.get("title"))
    else:
        with theme.Spinner("Loading page"):
            site = parse_site(url, prefetched)
        log(f"found {len(site['entries'])} hosters")
        labels = [f"{e['lang']:<8} {e['host']:<8} {e['tag']}" for e in site["entries"]]
        langs = fallback.available_langs(site["entries"])
        theme.screen("Hoster")
        picked = choose("Which hoster?", [f"Automatic, {lang}" for lang in langs] + labels)
        with theme.Spinner("Resolving link"):
            if picked < len(langs):
                data, referer = auto_resolve(site, langs[picked])
            else:
                entry = site["entries"][picked - len(langs)]
                link = mint_link(site, entry)
                data = resolve(link, site["opener"])
                referer = player_referer(data, site["page"])
        name = site["name"] or title_to_name(data.get("title"))
    langs = data.get("audio_languages") or []
    log(f"title: {data.get('title')}")
    log("audio tracks: " + (", ".join(f"{l['language']}/{l['countryCode']}" for l in langs) or "single"))
    theme.screen("File name")
    theme.info([f"title: {data.get('title')}", "audio: " + (", ".join(f"{l['language']}" for l in langs) or "single")])
    theme.out()
    name = safe_name(ask("File name", name, "add the year for Jellyfin, e.g. Movie (2004)"))
    lang = None
    if len(langs) > 1:
        theme.screen("Audio track")
        lang = langs[choose("Which audio track?", [f"{l['language']} ({l['countryCode']})" for l in langs])]["countryCode"]
    elif langs:
        lang = langs[0]["countryCode"]
    theme.screen("Destination")
    mode = choose("Where should it go?", [f"{'Test folder' if test else 'Jellyfin movies folder'} ({host})", f"Local only ({local_dir})", "Both"])
    job = {"data": {"source": data["source"]}, "referer": referer, "name": name, "lang": lang, "mode": mode, "local_dir": str(Path(local_dir).resolve()), "host": host, "test": test}
    logfile = start_background(job)
    if not logfile:
        raise ResolveError("could not start the background job")
    theme.screen("New download")
    theme.success("Plundering started", [name, f"log: {logfile.name}", "the crew keeps going if you close this shell"])
    if not theme.enabled:
        log("running in the background, you can close this shell")
        log(f"watch it with: tail -f {logfile}")


def mtime(f):
    try:
        return f.stat().st_mtime
    except OSError:
        return 0.0


def list_logs():
    return sorted(Path(LOG_DIR).glob("movie-*.log"), key=mtime, reverse=True)


def log_label(f):
    unit = f.stem
    try:
        st = f.stat()
        text = f.read_text(errors="replace")
    except OSError:
        return f"{unit}  unreadable"
    active = subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
    when = time.strftime("%d.%m. %H:%M", time.localtime(st.st_mtime))
    lines = text.strip().splitlines()
    last = ANSI.sub("", lines[-1])[:60] if lines else ""
    state = jobs.job_state(text, active)
    if state == "running":
        state = "RUNNING"
    return f"{unit}  {when}  {human(st.st_size):>9}  {state:<9}  {last}"


def open_log(f):
    if sys.stdout.isatty() and shutil.which("less"):
        subprocess.run(["less", "-R", "+G", str(f)])
        return
    lines = f.read_text(errors="replace").splitlines()
    theme.screen("Log")
    theme.out(theme.c(theme.GOLD, f.name, True) + theme.c(theme.GREY, f"   last {min(40, len(lines))} of {len(lines)} lines"))
    theme.out()
    for line in lines[-40:]:
        theme.out("  " + theme.log_line(ANSI.sub("", line.split("\r")[-1])))
    theme.out()


def follow_log(f):
    theme.screen("Log (live)")
    theme.info([f"following {f.name}, Ctrl+C to go back"])
    try:
        subprocess.run(["tail", "-n", "20", "-f", str(f)])
    except KeyboardInterrupt:
        pass


def view_logs():
    while True:
        files = list_logs()
        theme.screen("Logs")
        if not files:
            theme.info(["no logs yet"])
            theme.pause()
            return
        shown = files[:30]
        try:
            idx = choose("Select a log (newest first)", [log_label(f) for f in shown] + ["Back"])
        except GoBack:
            return
        if idx == len(shown):
            return
        f = shown[idx]
        while True:
            theme.screen("Log")
            theme.info([f.name])
            try:
                act = choose("What now?", ["Open the log", "Follow live", "Back to the log list"])
            except GoBack:
                break
            if act == 0:
                open_log(f)
            elif act == 1:
                follow_log(f)
            else:
                break


def running_jobs_text():
    units = sorted(jobs.active_units())
    if not units:
        return "" if shutil.which("ffmpeg") else "WARNING: ffmpeg is missing"
    last = ""
    text = jobs.read_tail(Path(LOG_DIR) / f"{units[-1]}.log", 4096)
    for line in (text or "").splitlines():
        if "progress" in line:
            last = line.split("progress", 1)[1].strip()
    count = f"{len(units)} download{'s' if len(units) > 1 else ''} running"
    return f"{count}   {last}" if last else count


def retry_job(unit):
    if jobs.spec_for_retry(LOG_DIR, unit) is None:
        return None
    spec = queue_runner.retry_spec(Path(LOG_DIR) / f"{unit}.json")
    if not spec or ("items" in spec and not spec["items"]):
        return None
    if "items" in spec:
        spec = {**spec, "items": [{**item, "discard_partials": True} if isinstance(item, dict) else item for item in spec["items"]]}
    else:
        spec = {**spec, "discard_partials": True}
    return start_background(spec)


def job_row(j):
    pct = f"{j['percent']:5.1f}%" if j["percent"] is not None else "     -"
    when = time.strftime("%d.%m. %H:%M", time.localtime(j["mtime"])) if j["mtime"] else "-"
    return f"{j['state'].upper():<9} {pct}  {when}  {j['label'][:48]}"


def job_actions(j):
    acts = ["View log"]
    if j["state"] == "running":
        acts += ["Follow live", "Cancel"]
    else:
        if j["state"] in ("failed", "partial", "cancelled"):
            acts.append("Retry")
        acts.append("Remove")
    return acts + ["Back"]


def job_menu(unit):
    while True:
        found = [j for j in jobs.list_jobs(LOG_DIR, jobs.active_checker()) if j["unit"] == unit]
        if not found:
            theme.screen("Job")
            theme.info(["this job no longer exists"])
            theme.pause()
            return
        j = found[0]
        theme.screen("Job")
        theme.info([unit, f"{j['state']}  {j['label']}"])
        acts = job_actions(j)
        try:
            act = acts[choose("What now?", acts)]
        except GoBack:
            return
        if act == "View log":
            open_log(j["log"])
        elif act == "Follow live":
            follow_log(j["log"])
        elif act == "Cancel":
            ok = jobs.cancel_job(unit, jobs.run_systemctl)
            theme.info(["cancelled the job" if ok else "could not cancel the job"])
            theme.pause()
        elif act == "Retry":
            new = retry_job(unit)
            theme.info([f"started {new.name}" if new else "could not retry this job"])
            theme.pause()
        elif act == "Remove":
            ok = jobs.remove_job(unit, LOG_DIR)
            theme.info(["removed the job" if ok else "could not remove the job"])
            theme.pause()
            if ok:
                return
        else:
            return


def view_jobs():
    while True:
        found = jobs.list_jobs(LOG_DIR, jobs.active_checker())
        theme.screen("Jobs")
        if not found:
            theme.info(["no jobs yet"])
            theme.pause()
            return
        try:
            idx = choose("Select a job (newest first)", [job_row(j) for j in found] + ["Clear finished (keep newest 10)", "Back"])
        except GoBack:
            return
        if idx == len(found):
            n = jobs.clear_finished(LOG_DIR, jobs.active_checker(), 10)
            theme.info([f"removed {n} finished job{'s' if n != 1 else ''}"])
            theme.pause()
        elif idx == len(found) + 1:
            return
        else:
            job_menu(found[idx]["unit"])


def stop_job(signum, frame):
    raise KeyboardInterrupt


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--job":
        spec = Path(sys.argv[2])
        job = json.loads(spec.read_text())
        signal.signal(signal.SIGTERM, stop_job)
        sys.exit(0 if queue_runner.run_spec(job, resolve_item, download, log) else 1)
    if len(sys.argv) > 2 and sys.argv[1] == "--resolve":
        try:
            data = resolve(sys.argv[2])
        except Exception as e:
            print(f"ERROR: {e}")
            sys.exit(1)
        print(json.dumps({k: data.get(k) for k in ("title", "audio_languages")}, indent=2))
        return
    local_dir = LOCAL_DIR
    host = REMOTE_HOST
    if not shutil.which("ffmpeg"):
        log("WARNING: ffmpeg is missing")
    theme.status_provider = running_jobs_text
    if theme.enabled:
        theme.enter_app()
    try:
        theme.banner()
    except KeyboardInterrupt:
        pass
    while True:
        try:
            theme.screen("Main menu")
            try:
                pick = choose("What would you like to do?", ["New download", "Jobs", "Logs", "Change local folder", "Quit"], esc="quit")
            except (GoBack, KeyboardInterrupt):
                return
            if pick == 0:
                new_download(local_dir, host)
            elif pick == 1:
                view_jobs()
            elif pick == 2:
                view_logs()
            elif pick == 3:
                theme.screen("Local folder")
                local_dir = valid_folder(ask("Local folder", local_dir), local_dir)
            else:
                return
        except EOFError:
            print()
            return
        except (GoBack, theme.Resized):
            pass
        except KeyboardInterrupt:
            if not theme.enabled:
                print()
                log("back to menu (Ctrl+D or choose 5 to quit)")
        except Exception as e:
            if theme.enabled:
                theme.screen("Error")
                theme.out("  " + theme.c(theme.RED, f"ERROR: {e}", True))
                try:
                    theme.pause()
                except (EOFError, KeyboardInterrupt):
                    pass
            else:
                log(f"ERROR: {e}")


if __name__ == "__main__":
    main()
