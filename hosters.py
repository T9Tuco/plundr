import html as htmllib
import random
import re
import string
import time
import urllib.parse

DIGITS = string.digits + string.ascii_lowercase + string.ascii_uppercase

HOSTS = {
    "Doodstream": re.compile(r"(^|\.)(dood\w*|d0+o*d|d000d|ds2play|ds2video|dooood|vide0|playmogo|all3do)\.[a-z]+$"),
    "Filemoon": re.compile(r"(^|\.)(byse\w*|filemoon|moonplayer|kerapoxy)\.[a-z]+$"),
    "Luluvdo": re.compile(r"(^|\.)(luluvdo|lulustream|lulu)\.[a-z]+$"),
    "Vidmoly": re.compile(r"(^|\.)vidmoly\.[a-z]+$"),
    "Vidoza": re.compile(r"(^|\.)vidoza\.[a-z]+$"),
    "VOE": re.compile(r"(^|\.)voe\.[a-z]+$"),
    "Vimeo": re.compile(r"(^|\.)vimeo\.com$"),
}

NATIVE = ("Vimeo",)

PACKED = re.compile(r"\}\s*\(\s*'((?:[^'\\]|\\.)*)'\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*'((?:[^'\\]|\\.)*)'\s*\.split\('\|'\)", re.S)
STREAM = re.compile(r"""(?:file|src|source)["']?\s*[:=]\s*["']((?:https?:)?//[^"'\s]+?\.(?:m3u8|mp4)(?:\?[^"'\s]*)?)["']""", re.I)
IFRAME = re.compile(r"""<iframe\b[^>]*?\ssrc=["']([^"']+)["']""", re.I)
TITLE = re.compile(r"<title>([^<]+)</title>", re.I)
TITLE_NOISE = re.compile(r"\s*[-|–]\s*(dood\w*|byse\w*|filemoon|luluvdo|lulustream|vidmoly|vidoza|voe)\b.*$", re.I)


def identify(host):
    host = (host or "").lower().rstrip(".")
    for name, pattern in HOSTS.items():
        if pattern.search(host):
            return name
    return None


def number_word(n, base):
    if n < base:
        return DIGITS[n]
    return number_word(n // base, base) + DIGITS[n % base]


def unpack(script):
    m = PACKED.search(script)
    if not m:
        return None
    payload, base, count, keys = m.groups()
    base = int(base)
    if not 2 <= base <= 62:
        return None
    words = keys.split("|")
    table = {}
    for i in range(min(int(count), len(words))):
        table[number_word(i, base)] = words[i] or number_word(i, base)
    payload = payload.replace("\\'", "'").replace("\\\\", "\\")
    return re.sub(r"\b\w+\b", lambda w: table.get(w.group(0), w.group(0)), payload)


def unpack_all(page):
    parts = [page]
    for m in PACKED.finditer(page):
        out = unpack(m.group(0))
        if out:
            parts.append(out)
    return "\n".join(parts)


def page_title(page):
    m = TITLE.search(page)
    if not m:
        return None
    title = TITLE_NOISE.sub("", htmllib.unescape(m.group(1))).strip()
    return title or None


def absolute(link, base):
    link = htmllib.unescape(link).replace("\\/", "/")
    return urllib.parse.urljoin(base, link)


def origin(url):
    parts = urllib.parse.urlparse(url)
    return f"{parts.scheme}://{parts.netloc}"


def doodstream(page, url, get):
    m = re.search(r"/pass_md5/[\w\-/]+", page)
    if not m:
        return None
    path = m.group(0)
    token = re.search(r"token=(\w+)", page)
    token = token.group(1) if token else path.rstrip("/").rsplit("/", 1)[-1]
    base = origin(url)
    _, prefix = get(base + path, url)
    prefix = prefix.strip()
    if not prefix.startswith("http"):
        return None
    tail = "".join(random.choices(string.ascii_letters + string.digits, k=10))
    return {
        "source": f"{prefix}{tail}?token={token}&expiry={int(time.time() * 1000)}",
        "title": page_title(page),
        "referer": base + "/",
        "hoster": "Doodstream",
    }


def player(page, url, get):
    text = unpack_all(page).replace("\\/", "/")
    found = [absolute(m.group(1), url) for m in STREAM.finditer(text)]
    found = [s for s in found if s.startswith(("http://", "https://"))]
    if not found:
        return None
    found.sort(key=lambda s: 0 if ".m3u8" in s else 1)
    return {
        "source": found[0],
        "title": page_title(page),
        "referer": origin(url) + "/",
        "hoster": identify(urllib.parse.urlparse(url).hostname) or "player",
    }


EXTRACTORS = (doodstream, player)


def extract(page, url, get):
    for extractor in EXTRACTORS:
        data = extractor(page, url, get)
        if data:
            return data
    return None


def iframe_of(page, url):
    for m in IFRAME.finditer(page):
        target = absolute(m.group(1), url)
        if target.startswith(("http://", "https://")):
            return target
    return None


def native(url):
    return identify(urllib.parse.urlparse(url).hostname) in NATIVE
