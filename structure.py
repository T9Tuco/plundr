import html as htmllib
import re
import urllib.parse
from html.parser import HTMLParser

MAX_NODES = 120000
MAX_DEPTH = 90
MAX_SEASON = 99
MAX_EPISODE = 9999

VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "col", "base", "embed", "param", "track"}
SKIP_TEXT = {"script", "style", "noscript", "template"}
BLOCK = {"li", "tr", "article", "dd", "dt", "section", "div", "p", "td", "figure", "a"}

SEASON_WORDS = (
    "staffel|season|saison|temporada|stagione|seizoen|sezon|sezona|sezonul|säsong|sasong|sæson|saeson|sesong|kausi|évad|evad|sezóna|temporadă|"
    "сезон|сезона|시즌|シーズン|季|期|tymczasem|série|serie|series|stagione|temp"
)
EPISODE_WORDS = (
    "episode|episodes|folge|folgen|épisode|episodio|episódio|capitulo|capítulo|cap|aflevering|afl|odcinek|odc|bölüm|bolum|avsnitt|afsnit|jakso|"
    "серия|серія|эпизод|seriya|serija|seria|ep|eps|épis|epizoda|epizód|díl|dil|rész|resz|话|話|集|화|ova|oad|special|spezial"
)
EPISODE_STRONG = (
    "episode|episodes|folge|folgen|épisode|episodio|episódio|capitulo|capítulo|aflevering|odcinek|bölüm|avsnitt|afsnit|jakso|серия|серія|эпизод|seriya|serija|ep|eps|epizoda|díl|rész|話|话|集|화"
)

SEASON_PREFIX = re.compile(r"^\W*(?:" + SEASON_WORDS + r")\.?\s*[#:.\-]?\s*(\d{1,3})(?!\d)", re.I)
SEASON_JP = re.compile(r"第\s*(\d{1,3})\s*(?:期|季|シーズン)|(\d{1,3})\s*(?:期|季|シーズン)")
SEASON_CODE = re.compile(r"^\W*s\s*0*(\d{1,2})(?![a-z\d])", re.I)
SEASON_ORDINAL = re.compile(r"^\W*(\d{1,2})\s*(?:st|nd|rd|th|\.|e|ª|º|°)?\s*(?:" + SEASON_WORDS + r")\b", re.I)

EPISODE_PREFIX = re.compile(r"^\W*(?:" + EPISODE_WORDS + r")\.?\s*[#:.\-]?\s*(\d{1,4})(?:[.,]\d)?(?!\d)\s*[-–—:.)|]*\s*(.*)$", re.I | re.S)
EPISODE_CODE = re.compile(r"^\W*(?:s\s*\d{1,2}\s*)?e\s*0*(\d{1,4})(?![a-z\d])\s*[-–—:.)|]*\s*(.*)$", re.I | re.S)
EPISODE_JP = re.compile(r"第\s*(\d{1,4})\s*(?:話|话|集|回|화)\s*[-–—:.)|]*\s*(.*)$")
EPISODE_LEAD = re.compile(r"^\W*#?\s*0*(\d{1,4})(?:[.,]\d)?\s*(?:[.)\]|:\-–—]\s*|\s+[-–—|:]\s*|\s+)(.*)$", re.S)
EPISODE_BARE = re.compile(r"^\W*#?\s*0*(\d{1,4})(?:[.,]\d)?\W*$")
EPISODE_TAIL = re.compile(r"^(.*?)\s*[-–—|(\[]\s*(?:" + EPISODE_STRONG + r")\.?\s*0*(\d{1,4})\W*$", re.I | re.S)
SXE_TEXT = re.compile(r"s\s*0*(\d{1,2})\s*[-_. ]?\s*e\s*0*(\d{1,4})(?!\d)", re.I)

URL_SXE = re.compile(r"(?<![a-z0-9])s(\d{1,2})[-_ .]?e(\d{1,4})(?![0-9])")
URL_NXN = re.compile(r"(?<![0-9a-z])(\d{1,2})x(\d{2,4})(?![0-9])")
URL_SEASON = re.compile(r"(?<![a-zà-ÿ])(?:" + SEASON_WORDS + r")[-_/=. ]?(\d{1,3})(?![0-9])")
URL_EPISODE = re.compile(r"(?<![a-zà-ÿ])(?:" + EPISODE_WORDS + r")[-_/=. ]?(\d{1,4})(?![0-9])")
URL_E_ONLY = re.compile(r"(?<![a-z0-9])e(\d{1,4})(?![0-9a-z])")
URL_S_SEG = re.compile(r"/s(\d{1,2})/(?:episode-?|ep-?|e-?)?(\d{1,4})(?![0-9])")
URL_SPECIAL = re.compile(r"(?:^|[/=?&-])(?:film|movie|special|ova|oad)s?[-_/=. ]?(\d{1,3})(?![0-9])")
URL_SPECIAL_DIR = re.compile(r"/(?:filme|movies|specials|ovas?)/?$")
URL_SEASON_SEG = re.compile(r"^(?:" + SEASON_WORDS + r")[-_.]?(\d{1,3})$")

NOISE_WORDS = {
    "nav", "navbar", "navigation", "menu", "header", "footer", "sidebar", "aside", "related", "recommend", "recommended", "recommendations",
    "similar", "trending", "popular", "latest", "newest", "carousel", "slider", "breadcrumb", "breadcrumbs", "share", "social", "comments",
    "comment", "ad", "ads", "advert", "banner", "promo", "widget", "widgets", "suggest", "suggestions", "topbar", "toolbar", "cookie",
}
NOISE_TAGS = {"nav", "header", "footer", "aside"}
SEASON_CLASS = re.compile(r"(?:^|[-_ ])(?:season|staffel|saison|temporada|stagione|seizoen|sezon|s)[-_]?0*(\d{1,3})(?:$|[-_ ])", re.I)
SEASON_ATTRS = ("data-season", "data-season-number", "data-s", "season", "data-staffel", "data-saison")
STATE_CLASSES = {"active", "show", "in", "current", "selected", "open", "opened", "first", "last", "odd", "even", "hidden", "collapsed", "collapse", "expanded", "fade", "visible", "on", "is-active", "is-open", "first-child", "last-child"}
NUM_CLASS = {"num", "number", "ep", "epnum", "episode-number", "episode_number", "index", "no", "position", "nr", "order", "e", "count"}
TITLE_CLASS = {"title", "name", "label", "caption", "episode-title", "ep-title", "episode_title", "text", "heading"}
PAGINATION = re.compile(r"(?:[?&/](?:page|p|paged|seite|pg|pagina)[=/-]?\d+|/page/\d+)", re.I)
MEDIA_EXT = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|pdf|zip|mp3|css|js)(?:\?|$)", re.I)
PAGE_WORDS = re.compile(r"(?:^|[/_-])(?:page|p|paged|seite|pagina|archive|tag|category|cat|author|search|photo|photos|image|images|gallery|product|products|item|items|post|posts|article|articles|news|blog|forum|thread|topic)(?:[/_-]|$)", re.I)


STOP_GROW = {"body", "html", "#root", "ul", "ol", "dl", "table", "tbody", "thead", "tfoot", "main", "select", "nav", "menu"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "idx", "depth", "_text")

    def __init__(self, tag, attrs, parent, idx, depth):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent
        self.idx = idx
        self.depth = depth
        self._text = None

    def classes(self):
        return set(re.split(r"[^a-z0-9_-]+", self.attrs.get("class", "").lower())) - {""}

    def tokens(self):
        raw = (self.attrs.get("class", "") + " " + self.attrs.get("id", "")).lower()
        return set(re.split(r"[^a-z0-9]+", raw)) - {""}


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None, 0, 0)
        self.stack = [self.root]
        self.count = 1
        self.nodes = [self.root]
        self.by_id = {}
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if self.count >= MAX_NODES:
            return
        top = self.stack[-1]
        a = {k.lower(): (v or "") for k, v in attrs}
        node = Node(tag, a, top, self.count, min(top.depth + 1, MAX_DEPTH))
        self.count += 1
        top.children.append(node)
        self.nodes.append(node)
        if a.get("id") and a["id"] not in self.by_id:
            self.by_id[a["id"]] = node
        if tag in VOID:
            return
        if tag in SKIP_TEXT:
            self.skip += 1
        if len(self.stack) < MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack[-1].tag == tag and self.stack[-1].attrs == {k.lower(): (v or "") for k, v in attrs}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                for node in self.stack[i:]:
                    if node.tag in SKIP_TEXT:
                        self.skip = max(0, self.skip - 1)
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.skip or not data.strip():
            return
        self.stack[-1].children.append(data)


def parse_tree(page):
    tree = Tree()
    try:
        tree.feed(page)
        tree.close()
    except Exception:
        pass
    return tree


def node_text(node):
    if node._text is not None:
        return node._text
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag not in SKIP_TEXT:
            if child.tag == "img" and child.attrs.get("alt"):
                parts.append(child.attrs["alt"])
            else:
                parts.append(node_text(child))
    text = re.sub(r"\s+", " ", " ".join(parts)).strip()
    node._text = text
    return text


def own_text(node):
    return re.sub(r"\s+", " ", " ".join(c for c in node.children if isinstance(c, str))).strip()


def ancestors(node):
    cur = node.parent
    while cur is not None:
        yield cur
        cur = cur.parent


def descendants(node):
    stack = [node]
    while stack:
        cur = stack.pop()
        for child in reversed(cur.children):
            if not isinstance(child, str):
                stack.append(child)
                yield child


def season_of_label(text):
    text = (text or "").strip()
    if not text or len(text) > 48:
        return None
    m = SEASON_PREFIX.match(text) or SEASON_ORDINAL.match(text)
    if m:
        return int(m.group(1))
    m = SEASON_JP.search(text)
    if m and len(text) <= 12:
        return int(m.group(1) or m.group(2))
    m = SEASON_CODE.match(text)
    if m and len(text) <= 6:
        return int(m.group(1))
    return None


def season_from_special_label(text):
    return bool(re.fullmatch(r"\W*(?:filme|movies|specials?|spezial|ovas?|oads?|extras|bonus|sonderfolgen|especiales|especial|speciali|spéciaux|speciaux|spécial|スペシャル|特別編|特典|映画|劇場版|特别篇|스페셜|спешл|спецвыпуски|specjalne|özel)\W*", text or "", re.I))


def episode_of_label(text):
    text = (text or "").strip()
    if not text:
        return None
    m = SXE_TEXT.match(text)
    if m:
        return int(m.group(2)), text[m.end():].strip(" -–—:.|"), int(m.group(1))
    for rx in (EPISODE_PREFIX, EPISODE_JP, EPISODE_CODE):
        m = rx.match(text)
        if m:
            return int(m.group(1)), m.group(2).strip(" -–—:.|"), None
    m = EPISODE_TAIL.match(text)
    if m:
        return int(m.group(2)), m.group(1).strip(" -–—:.|"), None
    m = EPISODE_BARE.match(text)
    if m:
        return int(m.group(1)), "", None
    m = EPISODE_LEAD.match(text)
    if m and len(m.group(2)) > 0:
        return int(m.group(1)), m.group(2).strip(" -–—:.|"), None
    return None


def has_episode_word(text):
    return bool(re.search(r"(?<![a-zà-ÿ])(?:" + EPISODE_WORDS + r")(?![a-zà-ÿ])", text or "", re.I))


def labelled(text):
    text = (text or "").strip()
    if not text or len(text) > 160:
        return False
    if SXE_TEXT.match(text):
        return True
    for rx in (EPISODE_PREFIX, EPISODE_JP, EPISODE_CODE):
        if rx.match(text):
            return True
    return bool(EPISODE_TAIL.match(text))


def classify_href(href):
    key = urllib.parse.unquote(href).lower()
    parts = urllib.parse.urlparse(key)
    key = parts.path + ("?" + parts.query if parts.query else "")
    m = URL_SXE.search(key)
    if m:
        return int(m.group(1)), int(m.group(2))
    season = URL_SEASON.search(key)
    episode = URL_EPISODE.search(key)
    if season and episode:
        return int(season.group(1)), int(episode.group(1))
    m = URL_NXN.search(key)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = URL_S_SEG.search(key)
    if m:
        return int(m.group(1)), int(m.group(2))
    special = URL_SPECIAL.search(key)
    if special:
        return 0, int(special.group(1))
    if season:
        return int(season.group(1)), None
    if URL_SPECIAL_DIR.search(key):
        return 0, None
    if episode:
        return None, int(episode.group(1))
    only = URL_E_ONLY.search(key)
    if only:
        return None, int(only.group(1))
    return None, None


SLUG_TAIL = re.compile(r"^(.*#)[-_.]+[^#/]*$")
SLUG_ONLY = re.compile(r"^[^#/]{4,}$")


def skeleton(url):
    parts = urllib.parse.urlparse(url)
    text = urllib.parse.unquote(parts.path + ("?" + parts.query if parts.query else ""))
    sk = re.sub(r"\d+", "#", text.lower())
    if parts.fragment:
        sk += "#" + re.sub(r"\d+", "#", parts.fragment.lower())
    head, sep, last = sk.rpartition("/")
    if sep and "#" in head and SLUG_ONLY.match(last) and "?" not in last:
        last = "*"
    elif sep and "?" not in last:
        m = SLUG_TAIL.match(last)
        if m and not re.search(r"\.(?:html?|php|aspx?)$", last):
            last = m.group(1) + "*"
    return parts.netloc.lower() + head + sep + last


def is_noise_node(node):
    if node.tag in NOISE_TAGS:
        return True
    return bool(node.tokens() & NOISE_WORDS)


class Link:
    __slots__ = ("node", "url", "text", "item", "zone_noise", "sig", "season_url", "episode_url", "idx", "tab")

    def __init__(self, node, url, idx):
        self.node = node
        self.url = url
        self.idx = idx
        self.text = node_text(node)
        self.item = node
        self.zone_noise = False
        self.sig = ()
        self.season_url, self.episode_url = classify_href(url)
        self.tab = False


EPISODE_ATTRS = ("data-episode", "data-ep", "data-episode-number", "data-episode-id")
TARGET_ATTRS = ("data-src", "data-href", "data-url", "data-link", "data-target-url", "data-watch", "data-player")


def pseudo_link(node, base_url, index):
    if node.tag in ("script", "style", "html", "body", "head", "ul", "ol", "table", "tbody", "main", "section", "nav"):
        return None
    if not any(k in node.attrs for k in EPISODE_ATTRS):
        return None
    for key in TARGET_ATTRS:
        raw = htmllib.unescape(node.attrs.get(key, "")).strip()
        if raw and not raw.startswith(("javascript:", "mailto:")):
            url = urllib.parse.urljoin(base_url, raw)
            if urllib.parse.urlparse(url).scheme in ("http", "https"):
                return Link(node, url, index)
    return None


def collect_links(tree, base_url):
    base = urllib.parse.urlparse(base_url)
    links = []
    for node in tree.nodes:
        if node.tag != "a":
            pseudo = pseudo_link(node, base_url, len(links))
            if pseudo is not None:
                links.append(pseudo)
            continue
        href = htmllib.unescape(node.attrs.get("href", "")).strip()
        if not href or href.startswith("javascript:") or href.startswith("mailto:") or href.startswith("tel:"):
            continue
        url = urllib.parse.urljoin(base_url, href)
        parts = urllib.parse.urlparse(url)
        if parts.scheme not in ("http", "https"):
            continue
        episodic_hash = href.startswith("#") and any(k in node.attrs for k in EPISODE_ATTRS)
        link = Link(node, url if episodic_hash else (url.split("#")[0] if parts.fragment and parts.path else url), len(links))
        if href.startswith("#") and not episodic_hash:
            link.tab = True
        if MEDIA_EXT.search(parts.path):
            continue
        links.append(link)
    mark_noise(tree, links)
    return links, base


def mark_noise(tree, links):
    weight = {}
    for link in links:
        for a in ancestors(link.node):
            weight[id(a)] = weight.get(id(a), 0) + 1
    total = len(links)
    for link in links:
        zone = False
        for a in [link.node] + list(ancestors(link.node)):
            if not is_noise_node(a):
                continue
            share = weight.get(id(a), 1) / total if total else 0
            if total >= 30 and share > 0.5:
                continue
            zone = True
            break
        link.zone_noise = zone


def grow_items(links):
    by_url = {}
    for link in links:
        by_url.setdefault(link.url, []).append(link)
    anchors_of = {}
    for link in links:
        anchors_of[id(link.node)] = link
    for link in links:
        cur = link.node
        limit = 0
        while cur.parent is not None and cur.parent.tag not in STOP_GROW and limit < 8:
            parent = cur.parent
            urls = set()
            for d in descendants(parent):
                if id(d) in anchors_of:
                    urls.add(anchors_of[id(d)].url)
                    if len(urls) > 1:
                        break
            if len(urls) > 1:
                break
            cur = parent
            limit += 1
        link.item = cur
        up = cur.parent
        chain = []
        for a in ([up] if up else []) + (list(ancestors(up))[:2] if up else []):
            keep = {c for c in a.classes() if not re.search(r"\d", c) and c not in STATE_CLASSES}
            chain.append((a.tag, tuple(sorted(keep))))
        link.sig = tuple(chain)


def item_number_and_title(link):
    item = link.item
    texts = []
    num = None
    title = ""
    season = None
    for d in [item] + list(descendants(item)):
        if d is not item and d.tag == "img":
            continue
        cls = d.classes()
        if d is not item and cls & NUM_CLASS:
            t = node_text(d)
            m = re.fullmatch(r"\W*(?:" + EPISODE_WORDS + r")?\.?\s*#?\s*0*(\d{1,4})(?:[.,]\d)?\W*", t, re.I)
            if m and num is None:
                num = int(m.group(1))
        if d is not item and cls & TITLE_CLASS and not title:
            t = node_text(d)
            if t and not re.fullmatch(r"[\d\W]+", t):
                title = t
    for holder in (link.node, item):
        for key in EPISODE_ATTRS:
            raw = holder.attrs.get(key)
            if raw and re.fullmatch(r"\s*\d{1,4}\s*", raw) and num is None:
                num = int(raw)
    full = node_text(item)
    lab = episode_of_label(full)
    if lab:
        if num is None:
            num = lab[0]
        if lab[2] is not None:
            season = lab[2]
        if not title:
            title = lab[1]
    if not title:
        alt = link.node.attrs.get("title") or link.node.attrs.get("aria-label") or ""
        if alt and not re.fullmatch(r"[\d\W]+", alt):
            title = alt
    if num is None and item.parent is not None:
        for sib in item.parent.children:
            if isinstance(sib, str) or sib is item:
                continue
            if sib.tag in ("td", "th", "span", "div", "i", "b", "em") and sib.idx < item.idx + 3 and abs(sib.idx - item.idx) <= 6:
                t = node_text(sib)
                m = EPISODE_BARE.match(t) or re.fullmatch(r"\W*(?:" + EPISODE_WORDS + r")\.?\s*0*(\d{1,4})\W*", t, re.I)
                if m and len(t) <= 8:
                    num = int(m.group(1))
                    break
    if title and num is not None:
        t = episode_of_label(title)
        if t and t[0] == num:
            title = t[1]
    title = re.sub(r"\s+", " ", title).strip(" -–—:.|")
    return num, title[:140], season


def tab_map(tree):
    mapping = {}
    for node in tree.nodes:
        label = season_of_label(node_text(node))
        if label is None or len(node_text(node)) > 30:
            continue
        refs = []
        for key in ("href", "data-target", "data-bs-target", "aria-controls", "data-tab", "data-toggle-target", "data-panel", "data-href"):
            v = node.attrs.get(key, "")
            if v:
                refs.append(v.lstrip("#"))
        for ref in refs:
            if ref and ref in tree.by_id:
                mapping.setdefault(ref, label)
    return mapping


def season_markers(tree):
    markers = []
    for node in tree.nodes:
        if node.tag in SKIP_TEXT or node.tag in ("html", "body", "head", "#root"):
            continue
        text = node_text(node)
        if not text or len(text) > 40:
            continue
        if node.tag == "a" and not node.attrs.get("href", "").startswith("#"):
            continue
        if any(not isinstance(c, str) and c.tag == "a" and not c.attrs.get("href", "").startswith("#") for c in node.children):
            continue
        label = season_of_label(text)
        if label is None and season_from_special_label(text):
            label = 0
        if label is None:
            continue
        own = own_text(node)
        if not own and not any(not isinstance(c, str) for c in node.children):
            continue
        markers.append((node.idx, label, node))
    return markers


def season_for(link, tmap, markers, tree):
    node = link.item
    for a in [node] + list(ancestors(node)):
        i = a.attrs.get("id", "")
        if i and i in tmap:
            return tmap[i]
        for key in SEASON_ATTRS:
            v = a.attrs.get(key, "")
            if v.isdigit():
                return int(v)
        for tok in (a.attrs.get("class", "") + " " + i).lower().split():
            m = SEASON_CLASS.search(tok)
            if m and not re.fullmatch(r"s\d{1,3}e\d+", tok):
                return int(m.group(1))
        lab = a.attrs.get("aria-labelledby", "")
        if lab and lab in tree.by_id:
            v = season_of_label(node_text(tree.by_id[lab]))
            if v is not None:
                return v
        v = season_of_label(a.attrs.get("aria-label", "") or a.attrs.get("data-title", ""))
        if v is not None:
            return v
    best = None
    for idx, label, mnode in markers:
        if idx < link.node.idx and mnode.attrs.get("href", "x")[:1] != "#" and mnode.tag != "a":
            best = label
        elif idx < link.node.idx and mnode.tag != "a":
            best = label
    return best


def link_features(tree, links):
    grow_items(links)
    tmap = tab_map(tree)
    markers = season_markers(tree)
    out = []
    for link in links:
        num, title, code_season = item_number_and_title(link)
        season_ctx = season_for(link, tmap, markers, tree)
        out.append((link, num, title, code_season, season_ctx))
    return out


def under(url, base_url):
    a = urllib.parse.urlparse(url)
    b = urllib.parse.urlparse(base_url)
    if a.netloc.lower() != b.netloc.lower():
        return 0
    root = b.path.rstrip("/").lower()
    if root and a.path.lower().startswith(root + "/"):
        return 2
    segs_a = [s for s in a.path.lower().split("/") if s]
    segs_b = [s for s in b.path.lower().split("/") if s]
    shared = [s for s in segs_b if s in segs_a and not re.fullmatch(r"\d+", s) and len(s) > 3]
    return 1 if shared else 0


class Group:
    def __init__(self, key):
        self.key = key
        self.members = []
        self.score = 0.0
        self.episodes = []
        self.evidence = 0.0
        self.continuity = 0.0
        self.cover = 0.0
        self.noise = 0.0
        self.near = 0.0
        self.reasons = []


def build_group(group, base_url, season_default):
    seen = set()
    rows = []
    for link, num, title, code_season, ctx in group.members:
        if link.url in seen:
            continue
        seen.add(link.url)
        season = link.season_url if link.season_url is not None else (code_season if code_season is not None else ctx)
        episode = link.episode_url if link.episode_url is not None else num
        rows.append([link, season, episode, title])
    explicit = sum(1 for r in rows if r[2] is not None)
    counters = {}
    for r in rows:
        key = r[1] if r[1] is not None else season_default
        counters[key] = counters.get(key, 0) + 1
        if r[2] is None:
            r[2] = counters[key]
    n = len(rows)
    if n == 0:
        return
    group.cover = explicit / n
    word_hits = 0
    for link, season, episode, title in rows:
        if link.season_url is not None or (link.episode_url is not None and URL_EPISODE.search(urllib.parse.unquote(link.url).lower())) or labelled(link.text) or labelled(node_text(link.item)):
            word_hits += 1
    ctx_hits = sum(1 for r in rows if r[1] is not None)
    ordered_ctx = 0.6 * ctx_hits / n if n >= 6 and ctx_hits / n >= 0.8 else 0.0
    group.evidence = max(word_hits / n, 0.7 * ctx_hits / n if group.cover >= 0.5 else 0.0, ordered_ctx)
    nums = {}
    for link, season, episode, title in rows:
        nums.setdefault(season if season is not None else season_default, []).append(episode)
    total = 0
    covered = 0
    for season, values in nums.items():
        top = max(values)
        total += max(top, 1)
        covered += len({v for v in values if 1 <= v <= top})
    group.continuity = covered / total if total else 0.0
    group.noise = sum(1 for r in rows if r[0].zone_noise) / n
    near = sum(under(r[0].url, base_url) for r in rows) / (2 * n)
    group.near = near
    penalty = 0.0
    skel = group.key[0]
    if PAGINATION.search(skel) or PAGE_WORDS.search(skel):
        penalty += 1.5
    if re.fullmatch(r"[^/]*(?:/[a-z\-]*)*/#{4}(?:/#+)*/?", skel) and not group.evidence:
        penalty += 1.5
    import math
    group.score = math.log(n + 1) + 2.0 * group.cover + 2.5 * group.evidence + 1.5 * group.continuity + 1.0 * near - 2.5 * group.noise - penalty
    group.episodes = [
        {"season": season, "episode": episode, "title": title, "url": link.url, "idx": link.idx, "explicit": link.episode_url is not None or episode is not None}
        for link, season, episode, title in rows
    ]
    group.reasons = [f"{n} links", f"evidence {group.evidence:.2f}", f"continuity {group.continuity:.2f}", f"near {near:.2f}", f"noise {group.noise:.2f}"]


def find_groups(page_or_tree, base_url, season_default=None):
    tree = page_or_tree if isinstance(page_or_tree, Tree) else parse_tree(page_or_tree)
    links, base = collect_links(tree, base_url)
    host = base.netloc.lower()
    here = base_url.split("#")[0].rstrip("/")
    links = [l for l in links if urllib.parse.urlparse(l.url).netloc.lower() == host and (l.url.split("#")[0].rstrip("/") != here or "#" in l.url)]
    feats = link_features(tree, links)
    groups = {}
    for entry in feats:
        link = entry[0]
        if link.tab or is_season_link(entry):
            continue
        key = (skeleton(link.url), link.sig)
        groups.setdefault(key, Group(key)).members.append(entry)
    out = []
    for key, group in groups.items():
        distinct = {m[0].url for m in group.members}
        if len(distinct) < 2:
            continue
        build_group(group, base_url, season_default)
        if group.episodes:
            out.append(group)
    out.sort(key=lambda g: -g.score)
    season_links = find_season_links(feats, base_url, {g.key[0] for g in out})
    return out, season_links, tree


def is_season_link(entry):
    link, num, title, code_season, ctx = entry
    if link.season_url is not None and link.episode_url is None and num is None:
        return True
    if num is None and (season_of_label(link.text) is not None or season_from_special_label(link.text)):
        return True
    return False


def find_season_links(feats, base_url, episode_skeletons):
    found = {}
    for link, num, title, code_season, ctx in feats:
        if link.tab:
            continue
        sk = skeleton(link.url)
        if sk in episode_skeletons:
            continue
        season = None
        if link.season_url is not None and link.episode_url is None:
            season = link.season_url
        else:
            label = season_of_label(link.text)
            if label is not None:
                season = label
            elif season_from_special_label(link.text):
                season = 0
        if season is None or not 0 <= season <= MAX_SEASON:
            continue
        if under(link.url, base_url) == 0 and link.zone_noise:
            continue
        found.setdefault(season, link.url)
    return found
