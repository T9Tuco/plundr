import html as _html
import json
import re
from collections import namedtuple
from html.parser import HTMLParser
from urllib.parse import urljoin

MAX_PAGE = 3 * 1024 * 1024
MAX_DEPTH = 30
MAX_RECORDS = 20000
MAX_NODES = 400000
MAX_MATCHES = 300

EP_STRONG = ("episode", "episodenumber", "episodenum", "episodeno", "ep", "epnumber", "epnum", "episodeindex", "episodeorder")
EP_GENERIC = ("number", "num", "index", "position", "no", "order", "sort", "e")
TITLE_KEYS = ("title", "name", "label", "headline")
URL_KEYS = ("url", "link", "href", "permalink", "path", "slug", "id")
PATH_ONLY = ("path", "slug", "id")
SEASON_KEYS = ("season", "seasonnumber", "seasonno", "seasonnum", "seasonid", "seasonindex", "s")
SEASON_GENERIC = ("seasonnumber", "season", "seasonno", "seasonnum", "seasonindex", "seasonid", "number", "num", "index", "position", "order", "no", "sort", "s")
STRICT_EP = frozenset(("episodes", "episode", "episodelist", "folgen", "eps", "episodeitems", "episodedata", "episodeslist"))
EPLIKE = STRICT_EP | frozenset(("items", "children", "list", "videos", "entries", "data", "itemlistelement", "haspart"))
SEASON_LIST = frozenset(("seasons", "season", "containsseason", "seasonlist", "staffeln", "seasonitems", "seasonslist"))
CONTAINER = EPLIKE | SEASON_LIST | frozenset(("item", "mainentity"))
SERIES_KEYS = frozenset(("partofseries", "partoftvseries", "series", "show", "tvseries"))
EP_TYPES = frozenset(("tvepisode", "episode"))
SEASON_TYPES = frozenset(("tvseason", "season"))
SERIES_TYPES = frozenset(("tvseries", "tvshow", "series", "creativeworkseries"))
HINT_TYPES = EP_TYPES | SEASON_TYPES | SERIES_TYPES
NAME_KEYS = ("seriesname", "showname", "seriestitle", "showtitle") + TITLE_KEYS
YEAR_KEYS = ("datepublished", "startdate", "datecreated", "year", "releaseyear", "startyear", "firstairdate")

_C = namedtuple("_C", "key season hint sobj epnum")
_FAIL = object()

_YEAR_RE = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d|21\d\d)(?!\d)")
_NUM_RE = re.compile(r"^\s*(\d{1,5})(?:\.(\d+))?\s*$")
_NUMKEY_RE = re.compile(r"^\d{1,5}$")
_EPISODIC = re.compile(
    r"(?<!\w)(?:episod\w*|folge|aflevering|odcinek|ep\.?|e)[\s_\-/.]*\d+|s\d{1,2}[\s_.\-]*e\d{1,3}",
    re.I,
)
_SEASON_WORD = (
    r"seasons?|staffel|saison|temporadas?|stagione|seizoen|sezon|сезон|series"
)
_SEASON_A = re.compile(r"(?<!\w)(?:%s)\s*\.?\s*#?\s*(\d{1,4})(?!\d)" % _SEASON_WORD, re.I)
_SEASON_B = re.compile(
    r"(?<!\w)(\d{1,4})\s*\.?\s*(?:staffel|season|saison|temporada|stagione|seizoen|sezon|сезон)(?!\w)", re.I
)
_SEASON_C = re.compile(r"シーズン\s*(\d{1,4})|第\s*(\d{1,4})\s*(?:期|シーズン|季)|(?<!\d)(\d{1,4})\s*期")
_SEASON_D = re.compile(r"^\s*s\s*(\d{1,3})\s*$", re.I)
_SEASON_URL = re.compile(
    r"(?:season|staffel|saison|temporada|stagione|seizoen|sezon)[-_/ ]*(\d{1,4})(?!\d)|/s(\d{1,3})(?:/|$|\?)",
    re.I,
)
_EP_URL = re.compile(
    r"(?:episode|episodio|folge|aflevering|odcinek|ep)[-_/ ]*(\d{1,4})(?!\d)|/e(\d{1,4})(?:/|$|\?)", re.I
)
_SE_RE = re.compile(
    r"(?<!\w)s\s*(\d{1,3})\s*[ ._\-]*(?:episode|ep|e|x)\s*\.?\s*(\d{1,4})(?!\d)", re.I
)
_EPW_RE = re.compile(
    r"(?<!\w)(?:episodes?|episodio|épisode|episódio|folge|aflevering|odcinek|эпизод|серия|ep|e)\s*\.?\s*#?\s*(\d{1,4})(?!\d)",
    re.I,
)
_EPJ_RE = re.compile(r"第\s*(\d{1,4})\s*[話话集]|(?<!\d)(\d{1,4})\s*話")
_EP_LOOSE = re.compile(r"^\s*#?(\d{1,4})\s*(?:[.)\-–—:|]\s*(.*?))?\s*$", re.S)
_SEASON_HINT = re.compile(r"season|staffel|saison|temporada|stagione|seizoen|sezon|сезон", re.I)
_EP_HINT = re.compile(r"episod|folge|aflevering|odcinek|эпизод|серия|(?<![a-z])ep(?![a-z])", re.I)
_EPWORD = re.compile(
    r"episod|folge|aflevering|odcinek|staffel|season|saison|temporada|stagione|seizoen|sezon|сезон|эпизод|серия",
    re.I,
)
_SURR = re.compile("[\ud800-\udfff]")
_WS = re.compile(r"\s+")
_SEP_TRIM = " \t\r\n-–—:.|)(][#"

_DQ = re.compile(r'"[^"\\\n]*(?:\\.[^"\\\n]*)*"', re.S)
_SQ = re.compile(r"'[^'\\\n]*(?:\\.[^'\\\n]*)*'", re.S)
_BQ = re.compile(r"`[^`\\]*(?:\\.[^`\\]*)*`", re.S)
_STR_PAT = {'"': _DQ, "'": _SQ, "`": _BQ}
_SCAN = re.compile(r"[\"'`/\[\]{}()]")
_CLOSE = {"[": "]", "{": "}", "(": ")"}
_JS_ESC = re.compile(r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(\r\n|\n|\r)|(.))", re.S)
_SIMPLE_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_TOKEN = re.compile(
    r"""(?P<ws>\s+|//[^\n]*|/\*.*?\*/)
    |(?P<str>"[^"\\\n]*(?:\\.[^"\\\n]*)*"|'[^'\\\n]*(?:\\.[^'\\\n]*)*'|`[^`\\]*(?:\\.[^`\\]*)*`)
    |(?P<id>[A-Za-z_$][\w$]*)
    |(?P<num>[-+]?(?:0[xX][0-9a-fA-F]+|\d[\d_]*\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?))
    |(?P<bang>!\d)
    |(?P<p>[\[\]{}:,()])
    |(?P<bad>.)""",
    re.S | re.X,
)
_WIN_RE = re.compile(
    r"""(?:(?:window|self|globalThis|this)\s*(?:\.\s*|\[\s*['"])|(?<![\w$.]))(__[A-Za-z0-9_$]+__)['"\]]*\s*=(?!=)\s*"""
)
_INLINE_RE = re.compile(r"""(?<![\w$.])["']?([A-Za-z_$][\w$]*)["']?\s*[:=](?![=>])\s*(?=[\[{])""")
_INLINE_NAME = re.compile(r"episod|season|staffel|folge|saison|temporada|stagione|seizoen|sezon", re.I)
_VOID = frozenset(("meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "embed", "param", "track", "wbr"))


class _Abort(Exception):
    pass


def _norm(key):
    if not isinstance(key, str):
        return ""
    return re.sub(r"[\s_\-@]", "", key.lower())


def _clean(text):
    text = _html.unescape(text)
    text = _SURR.sub("\ufffd", text)
    text = _WS.sub(" ", text).strip()
    return text[:300]


def _num(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return (value, False) if 0 <= value <= 99999 else None
    if isinstance(value, float):
        if value != value or value < 0 or value > 99999:
            return None
        whole = int(value)
        return (whole, value != whole)
    if isinstance(value, str):
        m = _NUM_RE.match(value)
        if not m:
            return None
        frac = m.group(2)
        return (int(m.group(1)), bool(frac and frac.strip("0")))
    return None


def _season_text(text):
    if not isinstance(text, str):
        return None
    for rx in (_SEASON_A, _SEASON_B, _SEASON_C, _SEASON_D):
        m = rx.search(text)
        if m:
            for g in m.groups():
                if g:
                    try:
                        return int(g)
                    except ValueError:
                        return None
    return None


def _season_of(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        r = _num(value)
        return r[0] if r and not r[1] else None
    if isinstance(value, str):
        r = _num(value)
        if r:
            return r[0] if not r[1] else None
        return _season_text(value)
    if isinstance(value, dict):
        lk = {}
        for k, v in value.items():
            lk.setdefault(_norm(k), v)
        for k in ("seasonnumber", "season", "number", "num", "index", "position", "order", "no"):
            if k in lk and not isinstance(lk[k], (dict, list)):
                s = _season_of(lk[k])
                if s is not None:
                    return s
    return None


def _types(lk):
    out = []
    for key in ("type", "itemtype"):
        v = lk.get(key)
        vals = v if isinstance(v, list) else [v]
        for t in vals:
            if isinstance(t, str) and t.strip():
                out.append(re.split(r"[/#]", t.strip().rstrip("/"))[-1])
    return out


def _title(lk):
    for k in TITLE_KEYS:
        v = lk.get(k)
        if isinstance(v, dict):
            v = next((x for x in v.values() if isinstance(x, str) and x.strip()), None)
        if isinstance(v, str) and v.strip():
            t = _clean(v)
            if t:
                return t
    return ""


def _has_tu(lk):
    for k in TITLE_KEYS + URL_KEYS:
        v = lk.get(k)
        if isinstance(v, str) and v.strip():
            return True
        if isinstance(v, (int, float)) and not isinstance(v, bool) and k == "id":
            return True
        if isinstance(v, dict) and k in TITLE_KEYS and any(isinstance(x, str) and x.strip() for x in v.values()):
            return True
    return False


def _resolve(raw, base):
    s = raw.strip()
    if not s or len(s) > 2000:
        return None
    low = s.lower()
    if s.startswith("#") or low.startswith(("javascript:", "data:", "mailto:", "tel:", "about:")):
        return None
    try:
        return urljoin(base or "", s)
    except ValueError:
        return None


def _url(lk, base):
    for k in URL_KEYS:
        v = lk.get(k)
        if not isinstance(v, str):
            continue
        s = v.strip()
        if k in PATH_ONLY and not (("/" in s) and " " not in s):
            continue
        r = _resolve(s, base)
        if r:
            return r
    return None


def _year_of(lk):
    for k in YEAR_KEYS:
        v = lk.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, int) and 1800 <= v <= 2200:
            return v
        if isinstance(v, str):
            m = _YEAR_RE.search(v)
            if m:
                return int(m.group(1))
    return None


def _numkeys(d):
    return bool(d) and all(isinstance(k, str) and _NUMKEY_RE.match(k) for k in d)


def _decode_js(body):
    def sub(m):
        if m.group(1):
            try:
                return chr(int(m.group(1), 16))
            except (ValueError, OverflowError):
                return "\ufffd"
        if m.group(2):
            return chr(int(m.group(2), 16))
        if m.group(3):
            return chr(int(m.group(3), 16))
        if m.group(4):
            return ""
        ch = m.group(5)
        return _SIMPLE_ESC.get(ch, ch)

    return _JS_ESC.sub(sub, body)


def _balanced(text, start):
    stack = []
    i = start
    n = len(text)
    while i < n:
        m = _SCAN.search(text, i)
        if not m:
            return -1
        i = m.start()
        c = text[i]
        if c in _STR_PAT:
            sm = _STR_PAT[c].match(text, i)
            if not sm:
                return -1
            i = sm.end()
            continue
        if c == "/":
            nxt = text[i + 1 : i + 2]
            if nxt == "/":
                j = text.find("\n", i)
                i = n if j < 0 else j + 1
            elif nxt == "*":
                j = text.find("*/", i + 2)
                if j < 0:
                    return -1
                i = j + 2
            else:
                i += 1
            continue
        if c in _CLOSE:
            stack.append(_CLOSE[c])
        else:
            if not stack or stack.pop() != c:
                return -1
            if not stack:
                return i + 1
        i += 1
    return -1


def _tolerant(text):
    toks = []
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind == "ws":
            continue
        if kind == "bad":
            raise ValueError("bad character")
        toks.append((kind, m.group()))
    out = []
    n = len(toks)
    for i, (kind, tok) in enumerate(toks):
        nxt = toks[i + 1][1] if i + 1 < n else ""
        if kind == "str":
            out.append(json.dumps(_decode_js(tok[1:-1])))
        elif kind == "id":
            if nxt == ":":
                out.append(json.dumps(tok))
            elif tok in ("true", "false", "null"):
                out.append(tok)
            elif nxt == "(":
                raise ValueError("call")
            else:
                out.append("null")
        elif kind == "num":
            if nxt == ":":
                out.append(json.dumps(tok))
                continue
            t = tok.replace("_", "")
            low = t.lstrip("+-").lower()
            if low.startswith("0x"):
                v = int(low, 16)
                out.append(str(-v if t.startswith("-") else v))
            elif re.fullmatch(r"[-+]?\d+", t):
                out.append(str(int(t)))
            else:
                out.append(repr(float(t)))
        elif kind == "bang":
            out.append("true" if tok == "!0" else "false")
        else:
            if tok == ",":
                if nxt in ("]", "}", ","):
                    continue
                if not out or out[-1] in ("[", "{", ","):
                    continue
            if tok in "()":
                raise ValueError("call")
            out.append(tok)
    return json.loads("".join(out))


def _load(text):
    t = text.strip()
    t = re.sub(r"^(?://\s*)?<!--|^//\s*<!\[CDATA\[|^<!\[CDATA\[", "", t).strip()
    t = re.sub(r"(?://\s*)?-->$|//\s*\]\]>$|\]\]>$", "", t).strip()
    if not t or len(t) > MAX_PAGE:
        return _FAIL
    try:
        return json.loads(t)
    except (ValueError, RecursionError):
        pass
    try:
        return _tolerant(t)
    except (ValueError, RecursionError, OverflowError):
        return _FAIL


class _Walker:
    def __init__(self, base):
        self.base = base
        self.eps = []
        self.links = {}
        self.name = None
        self.year = None
        self.nodes = 0

    def run(self, root):
        self.walk(root, 0, _C("", None, False, False, None))

    def add(self, season, episode, title, url):
        if len(self.eps) >= MAX_RECORDS:
            raise _Abort()
        self.eps.append({"season": season, "episode": episode, "title": title, "url": url})

    def walk(self, node, depth, ctx):
        if depth > MAX_DEPTH:
            return
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise _Abort()
        if isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    self.walk(item, depth + 1, ctx._replace(epnum=None))
        elif isinstance(node, dict):
            self.dict_(node, depth, ctx)

    def children(self, d, depth, season, hint):
        for k, v in d.items():
            if not isinstance(v, (dict, list)):
                continue
            nk = _norm(k)
            self.walk(
                v,
                depth + 1,
                _C(nk, season if nk in EPLIKE else None, nk in STRICT_EP or (hint and nk in CONTAINER), False, None),
            )

    @staticmethod
    def has_children(lk):
        for nk, v in lk.items():
            if nk not in CONTAINER:
                continue
            if isinstance(v, list) and v:
                return True
            if isinstance(v, dict) and v and nk in (STRICT_EP | SEASON_LIST):
                return True
        return False

    @staticmethod
    def has_struct(lk):
        for nk, v in lk.items():
            if nk in SEASON_LIST or nk in STRICT_EP:
                if (isinstance(v, list) or isinstance(v, dict)) and v:
                    return True
        return False

    @staticmethod
    def own_season(lk):
        for k in SEASON_KEYS:
            if k in lk and not isinstance(lk[k], list):
                s = _season_of(lk[k])
                if s is not None:
                    return s
        if "partofseason" in lk:
            return _season_of(lk["partofseason"])
        return None

    @staticmethod
    def ep_number(lk, ctx):
        for k in EP_STRONG:
            if k in lk:
                r = _num(lk[k])
                if r:
                    return r[0], r[1], True
        if ctx.epnum is not None:
            return ctx.epnum, False, True
        for k in EP_GENERIC:
            if k in lk:
                r = _num(lk[k])
                if r:
                    return r[0], r[1], False
        return None, False, False

    def merge_listitem(self, d, lk):
        item = lk.get("item")
        merged = dict(item) if isinstance(item, dict) else {}
        if isinstance(item, str):
            merged["url"] = item
        have = {_norm(k) for k in merged}
        for k in ("name", "url", "position", "title"):
            if k in lk and k not in have:
                merged[k] = lk[k]
        return merged

    def series_info(self, lk, depth, ctx, typed):
        keyed = ctx.key in SERIES_KEYS
        structural = (
            not typed
            and not keyed
            and depth <= 8
            and ctx.key not in EPLIKE
            and ctx.key not in SEASON_LIST
            and self.has_struct(lk)
        )
        if not (typed or keyed or structural):
            return
        if self.name is None:
            for k in NAME_KEYS:
                v = lk.get(k)
                if isinstance(v, str) and v.strip():
                    t = _clean(v)
                    if t:
                        self.name = t
                        break
        if self.year is None:
            self.year = _year_of(lk)

    def dict_(self, d, depth, ctx):
        lk = {}
        for k, v in d.items():
            lk.setdefault(_norm(k), v)
        tl = {t.lower() for t in _types(lk)}
        if "breadcrumblist" in tl:
            return
        if "listitem" in tl and "item" in lk:
            self.dict_(self.merge_listitem(d, lk), depth, ctx)
            return
        base_hint = ctx.hint or bool(tl & HINT_TYPES)
        if "itemlist" in tl and _EPWORD.search(_title(lk) + " " + str(lk.get("url", ""))):
            base_hint = True
        if ctx.key in SEASON_LIST and not tl and _numkeys(d) and all(isinstance(v, (dict, list)) for v in d.values()):
            for k, v in d.items():
                sn = int(k)
                if isinstance(v, list):
                    self.walk(v, depth + 1, _C("episodes", sn, True, False, None))
                else:
                    self.walk(v, depth + 1, _C("seasons", sn, True, True, None))
            return
        if ctx.key in STRICT_EP and not tl and _numkeys(d) and all(isinstance(v, dict) for v in d.values()):
            for k, v in d.items():
                self.walk(v, depth + 1, _C(ctx.key, ctx.season, True, False, int(k)))
            return
        is_ep_t = bool(tl & EP_TYPES)
        is_series_t = bool(tl & SERIES_TYPES)
        seas = self.own_season(lk)
        ch_ep = self.has_children(lk)
        title = _title(lk)
        sobj = ctx.sobj or bool(tl & SEASON_TYPES) or (ctx.key in SEASON_LIST and not is_ep_t and not is_series_t)
        epn, frac, strong = self.ep_number(lk, ctx)
        if not sobj and seas is not None and ch_ep and not strong and not is_series_t:
            sobj = True
        if sobj:
            if ctx.sobj:
                sn = ctx.season
            else:
                sn = seas
                if sn is None:
                    for k in SEASON_GENERIC:
                        if k in lk and not isinstance(lk[k], (dict, list)):
                            sn = _season_of(lk[k])
                            if sn is not None:
                                break
                if sn is None:
                    sn = _season_text(title)
            url = _url(lk, self.base)
            if sn is not None and url:
                self.links.setdefault(sn, url)
            self.children(d, depth, sn, base_hint)
            return
        url = _url(lk, self.base)
        record = False
        if not is_series_t:
            if is_ep_t and (title or url):
                record = True
            elif epn is not None and _has_tu(lk):
                ok = (
                    strong
                    or base_hint
                    or seas is not None
                    or ctx.season is not None
                    or bool(_EPISODIC.search(title))
                    or bool(url and _EPISODIC.search(url))
                )
                if ok and not (ch_ep and not strong):
                    record = True
        if record and epn is not None and frac and not title:
            record = False
        if record:
            self.add(seas if seas is not None else ctx.season, epn, title, url)
        else:
            self.series_info(lk, depth, ctx, is_series_t)
        self.children(d, depth, None, base_hint)


class _State:
    def __init__(self):
        self.eps = []
        self.by_key = {}
        self.by_url = {}
        self.links = {}
        self.name = None
        self.year = None
        self.sources = []

    def merge_ep(self, rec):
        season, ep, url = rec["season"], rec["episode"], rec["url"]
        if ep is None:
            key = ("t", rec["title"], url)
            if key in self.by_key:
                return False
            self.by_key[key] = rec
            self.eps.append(rec)
            return True
        key = (season, ep)
        cur = self.by_key.get(key)
        if cur is not None:
            if cur["url"] is None and url:
                cur["url"] = url
                self.by_url[(ep, url)] = cur
            if not cur["title"] and rec["title"]:
                cur["title"] = rec["title"]
            return False
        if url:
            other = self.by_url.get((ep, url))
            if other is not None:
                if other["season"] is None and season is not None:
                    del self.by_key[(None, ep)]
                    other["season"] = season
                    self.by_key[key] = other
                    if not other["title"] and rec["title"]:
                        other["title"] = rec["title"]
                    return True
                return False
        self.by_key[key] = rec
        if url:
            self.by_url[(ep, url)] = rec
        self.eps.append(rec)
        return True

    def merge(self, w, source):
        produced = False
        for rec in w.eps:
            rec = dict(rec)
            rec["source"] = source
            self.merge_ep(rec)
            produced = True
        for s, u in w.links.items():
            self.links.setdefault(s, u)
            produced = True
        if w.name and self.name is None:
            self.name = w.name
            produced = True
        elif w.name:
            produced = True
        if w.year and self.year is None:
            self.year = w.year
            produced = True
        elif w.year:
            produced = True
        if produced and source not in self.sources:
            self.sources.append(source)

    def result(self):
        return {
            "episodes": self.eps,
            "season_links": self.links,
            "name": self.name,
            "year": self.year,
            "sources": self.sources,
        }


def _run_blob(state, value, source, base):
    w = _Walker(base)
    try:
        w.run(value)
    except (_Abort, RecursionError):
        return
    state.merge(w, source)


def _read_js_string(text, pos):
    if pos >= len(text) or text[pos] not in _STR_PAT or text[pos] == "`":
        return None
    m = _STR_PAT[text[pos]].match(text, pos)
    if not m:
        return None
    return _decode_js(m.group()[1:-1])


def _js_value_at(text, pos):
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    if pos >= n:
        return _FAIL
    if text.startswith("JSON.parse(", pos):
        p = pos + len("JSON.parse(")
        while p < n and text[p] in " \t\r\n":
            p += 1
        s = _read_js_string(text, p)
        if s is None:
            return _FAIL
        return _load(s)
    if text[pos] in "[{":
        end = _balanced(text, pos)
        if end < 0:
            return _FAIL
        return _load(text[pos:end])
    return _FAIL


def _script_js(state, text, base):
    count = 0
    spans = []
    for m in _WIN_RE.finditer(text):
        count += 1
        if count > MAX_MATCHES:
            break
        value = _js_value_at(text, m.end())
        if value is not _FAIL:
            _run_blob(state, value, "window_state", base)
        start = m.end()
        while start < len(text) and text[start] in " \t\r\n":
            start += 1
        if start < len(text) and text[start] in "[{":
            end = _balanced(text, start)
            if end > 0:
                spans.append((start, end))
    pos = 0
    count = 0
    while count < MAX_MATCHES:
        m = _INLINE_RE.search(text, pos)
        if not m:
            break
        count += 1
        covered = next((e for a, e in spans if a <= m.start() < e), None)
        if covered is not None:
            pos = covered
            continue
        name = m.group(1)
        start = m.end()
        if not _INLINE_NAME.search(name):
            pos = m.end()
            continue
        end = _balanced(text, start)
        if end < 0:
            pos = m.end()
            continue
        value = _load(text[start:end])
        pos = end
        if value is _FAIL:
            continue
        low = name.lower()
        key = "seasons" if re.search(r"season|staffel|saison|temporada|stagione|seizoen|sezon", low) else "episodes"
        _run_blob(state, {key: value}, "inline_js", base)


def _script_blob(state, attrs, text, base):
    stype = attrs.get("type", "").strip().lower()
    sid = attrs.get("id", "")
    if "ld+json" in stype:
        value = _load(text)
        if value is not _FAIL:
            _run_blob(state, value, "jsonld", base)
    elif sid == "__NEXT_DATA__":
        value = _load(text)
        if value is not _FAIL:
            _run_blob(state, value, "next_data", base)
    elif stype in ("application/json", "text/json") or (stype.endswith("+json") and "ld+json" not in stype):
        value = _load(text)
        if value is not _FAIL:
            _run_blob(state, value, "json_script", base)
    elif stype in ("", "text/javascript", "application/javascript", "module", "text/babel", "application/x-javascript"):
        _script_js(state, text, base)


class _Scope:
    def __init__(self, types, parent):
        self.types = types
        self.parent = parent
        self.props = {}


def _scope_dict(scope, depth=0):
    if depth > MAX_DEPTH:
        return {}
    out = {}
    if scope.types:
        out["@type"] = scope.types[0] if len(scope.types) == 1 else list(scope.types)
    for name, vals in scope.props.items():
        conv = [_scope_dict(v, depth + 1) if isinstance(v, _Scope) else v for v in vals]
        out[name] = conv[0] if len(conv) == 1 else conv
    return out


def _prop_attr_value(tag, ad, names):
    if tag == "meta":
        return ad.get("content", "")
    if tag in ("a", "area"):
        if any("url" in n.lower() or n.lower() in ("sameas", "mainentityofpage") for n in names):
            return ad.get("href", "")
        return None
    if tag == "link":
        return ad.get("href", "")
    if tag in ("img", "source", "audio", "video", "embed", "iframe", "track"):
        return ad.get("src", "")
    if tag == "time":
        return ad.get("datetime") or None
    if tag in ("data", "meter"):
        return ad.get("value") or None
    if "content" in ad:
        return ad["content"]
    return None


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts = []
        self.cur_script = None
        self.buf = []
        self.stack = []
        self.scope_stack = []
        self.cap = []
        self.scopes = []
        self.selects = []
        self.cur_select = None
        self.cur_opt = None

    def current_scope(self):
        return self.scope_stack[-1]["scope"] if self.scope_stack else None

    def add_prop(self, scope, names, value):
        if scope is None:
            return
        for n in names:
            scope.props.setdefault(n, []).append(value)

    def handle_starttag(self, tag, attrs):
        ad = {}
        for k, v in attrs:
            ad.setdefault(k.lower(), v or "")
        if self.cur_script is not None:
            return
        if tag == "script":
            self.cur_script = ad
            self.buf = []
            return
        if tag == "select":
            self.close_option()
            self.cur_select = {"attrs": ad, "opts": []}
        elif tag == "option" and self.cur_select is not None:
            self.close_option()
            self.cur_opt = {"attrs": ad, "text": []}
        names = ad.get("itemprop", "").split() if "itemprop" in ad else []
        has_scope = "itemscope" in ad
        if not names and not has_scope and tag not in _VOID and not self.stack:
            return
        parent = self.current_scope()
        scope = None
        if has_scope:
            types = [re.split(r"[/#]", t.rstrip("/"))[-1] for t in ad.get("itemtype", "").split() if t]
            scope = _Scope(types, parent)
            if names and parent is not None:
                self.add_prop(parent, names, scope)
        if tag in _VOID:
            if names and not has_scope:
                v = _prop_attr_value(tag, ad, names)
                if v is not None:
                    self.add_prop(parent, names, _clean(v))
            if scope is not None and parent is None:
                self.scopes.append(scope)
            return
        entry = {
            "tag": tag,
            "scope": scope,
            "names": names if not has_scope else [],
            "attr": _prop_attr_value(tag, ad, names) if names and not has_scope else None,
            "text": [],
            "parent": parent,
        }
        self.stack.append(entry)
        if scope is not None:
            self.scope_stack.append(entry)
        if entry["names"]:
            self.cap.append(entry)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.cur_script is not None:
            self.buf.append(data)
            return
        if self.cur_opt is not None:
            self.cur_opt["text"].append(data)
        for e in self.cap:
            e["text"].append(data)

    def close_option(self):
        if self.cur_opt is not None and self.cur_select is not None:
            o = self.cur_opt
            self.cur_select["opts"].append(
                {"attrs": o["attrs"], "text": _WS.sub(" ", "".join(o["text"])).strip()}
            )
        self.cur_opt = None

    def finish_entry(self, e):
        if e["scope"] is not None and self.scope_stack and self.scope_stack[-1] is e:
            self.scope_stack.pop()
        if e["names"] and self.cap and self.cap[-1] is e:
            self.cap.pop()
        if e["names"]:
            v = e["attr"] if e["attr"] is not None else "".join(e["text"])
            self.add_prop(e["parent"], e["names"], _clean(v))
        if e["scope"] is not None and e["scope"].parent is None:
            self.scopes.append(e["scope"])

    def handle_endtag(self, tag):
        if self.cur_script is not None:
            if tag == "script":
                self.scripts.append((self.cur_script, "".join(self.buf)))
                self.cur_script = None
                self.buf = []
            return
        if tag == "option":
            self.close_option()
        elif tag == "select" and self.cur_select is not None:
            self.close_option()
            self.selects.append(self.cur_select)
            self.cur_select = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                while len(self.stack) > i:
                    self.finish_entry(self.stack.pop())
                break

    def finish(self):
        try:
            self.close()
        except Exception:
            pass
        if self.cur_script is not None:
            self.scripts.append((self.cur_script, "".join(self.buf)))
            self.cur_script = None
        self.close_option()
        if self.cur_select is not None:
            self.selects.append(self.cur_select)
            self.cur_select = None
        while self.stack:
            self.finish_entry(self.stack.pop())


def _opt_url(opt, base):
    ad = opt["attrs"]
    for cand in (ad.get("value", ""), ad.get("data-url", ""), ad.get("data-href", ""), ad.get("data-link", ""), ad.get("data-value", "")):
        c = cand.strip()
        if not c:
            continue
        looks = (
            c.startswith(("http://", "https://", "//", "/", "./", "../", "?"))
            or "/" in c
            or re.search(r"\.(?:html?|php|aspx?)(?:$|\?)", c, re.I)
        )
        if looks and " " not in c:
            return _resolve(c, base)
    return None


def _ep_parse(text, loose):
    m = _SE_RE.search(text)
    if m:
        rest = text[m.end():].strip(_SEP_TRIM) or text[: m.start()].strip(_SEP_TRIM)
        return int(m.group(1)), int(m.group(2)), _clean(rest)
    for rx in (_EPW_RE, _EPJ_RE):
        m = rx.search(text)
        if m:
            g = next(x for x in m.groups() if x)
            rest = text[m.end():].strip(_SEP_TRIM) or text[: m.start()].strip(_SEP_TRIM)
            return None, int(g), _clean(rest)
    if loose:
        m = _EP_LOOSE.match(text)
        if m:
            return None, int(m.group(1)), _clean(m.group(2) or "")
    return None


def _season_from_url(url):
    if not url:
        return None
    m = _SEASON_URL.search(url)
    if m:
        return int(next(g for g in m.groups() if g))
    return None


def _ep_from_url(url):
    if not url:
        return None
    m = _EP_URL.search(url)
    if m:
        return int(next(g for g in m.groups() if g))
    return None


def _select_hint(attrs):
    text = " ".join(attrs.get(k, "") for k in ("id", "name", "class", "aria-label", "title", "data-name", "data-type", "data-target", "placeholder"))
    s = bool(_SEASON_HINT.search(text))
    e = bool(_EP_HINT.search(text))
    if s and not e:
        return "season"
    if e and not s:
        return "episode"
    return None


def _season_option_number(opt, text, url, loose):
    n = _season_text(text)
    if n is not None:
        return n
    if loose:
        m = _NUM_RE.match(text)
        if m and not m.group(2):
            return int(m.group(1))
        v = opt["attrs"].get("value", "").strip()
        m = _NUM_RE.match(v)
        if m and not m.group(2):
            return int(m.group(1))
    return _season_from_url(url)


def _selects(state, selects, base):
    for sel in selects[:200]:
        opts = []
        for o in sel["opts"][:5000]:
            text = o["text"]
            value = o["attrs"].get("value", "")
            if not (re.search(r"\d", text) or re.search(r"\d", value)):
                continue
            opts.append((o, text, _opt_url(o, base)))
        if not opts:
            continue
        total = len(opts)
        ep_explicit = [(_SE_RE.search(t) or _EPW_RE.search(t) or _EPJ_RE.search(t)) is not None for _, t, _ in opts]
        season_explicit = [_season_text(t) is not None and not ep_explicit[i] for i, (_, t, _) in enumerate(opts)]
        n_ep = sum(ep_explicit)
        n_season = sum(season_explicit)
        hint = _select_hint(sel["attrs"])
        mode = None
        loose = False
        if n_season and n_season * 2 >= total:
            mode = "season"
        elif n_ep and n_ep * 2 >= total:
            mode = "episode"
        elif hint:
            mode = hint
            loose = True
        else:
            urls = [u for _, _, u in opts if u]
            if urls and len(urls) * 2 >= total:
                if sum(1 for u in urls if _season_from_url(u) is not None and _ep_from_url(u) is None) * 2 >= len(urls):
                    mode = "season"
                    loose = True
                elif sum(1 for u in urls if _ep_from_url(u) is not None) * 2 >= len(urls):
                    mode = "episode"
                    loose = True
        if mode is None:
            continue
        w = _Walker(base)
        for o, text, url in opts:
            if mode == "season":
                n = _season_option_number(o, text, url, loose)
                if n is not None and url:
                    w.links.setdefault(n, url)
            else:
                parsed = _ep_parse(text, loose)
                season = None
                if parsed is None:
                    num = _ep_from_url(url)
                    if num is None and loose:
                        m = _NUM_RE.match(o["attrs"].get("value", ""))
                        num = int(m.group(1)) if m and not m.group(2) else None
                    if num is None:
                        continue
                    parsed = (None, num, "")
                season, ep, title = parsed
                if season is None:
                    season = _season_from_url(url)
                w.add(season, ep, title, url)
        state.merge(w, "select")


def extract(page, base_url=""):
    state = _State()
    try:
        if isinstance(page, (bytes, bytearray)):
            if len(page) > MAX_PAGE:
                return _State().result()
            page = bytes(page).decode("utf-8", "replace")
        if not isinstance(page, str) or len(page) > MAX_PAGE or not page:
            return _State().result()
        base = base_url if isinstance(base_url, str) else ""
        parsed = _Page()
        try:
            parsed.feed(page)
        except Exception:
            pass
        parsed.finish()
        for attrs, text in parsed.scripts:
            try:
                _script_blob(state, attrs, text, base)
            except Exception:
                continue
        for scope in parsed.scopes:
            try:
                _run_blob(state, _scope_dict(scope), "microdata", base)
            except Exception:
                continue
        try:
            _selects(state, parsed.selects, base)
        except Exception:
            pass
        return state.result()
    except Exception:
        return _State().result()
