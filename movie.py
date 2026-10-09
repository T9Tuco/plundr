#!/root/voedl/.venv/bin/python
import base64
import codecs
import html as htmllib
import http.cookiejar
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
JUNK = ("@$", "^^", "~@", "%?", "*~", "!!", "#&")


class ResolveError(Exception):
    pass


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


def resolve(url, opener=None):
    if opener is None:
        opener, _ = new_opener()
    referer = None
