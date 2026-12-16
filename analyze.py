import html as htmllib
import re
import urllib.parse
from html.parser import HTMLParser

import series

MAX_PAGES = 40
MAX_SEASON = 99
MAX_EPISODE = 9999

SEASON_WORD = r"(?:staffel|season|saison|temporada|stagione)"
EPISODE_WORD = r"(?:episode|folge|episodio|episodi|ep)"
SPECIAL_WORD = r"(?:film|movie|special|ova)"

URL_SXE = re.compile(r"(?<![a-z0-9])s(\d{1,2})[-_ ]?e(\d{1,4})(?![0-9])")
URL_NXN = re.compile(r"(?<![0-9])(\d{1,2})x(\d{2,4})(?![0-9])")
URL_SEASON = re.compile(SEASON_WORD + r"[-_/=. ]?(\d{1,3})(?![0-9])")
URL_EPISODE = re.compile(EPISODE_WORD + r"[-_/=. ]?(\d{1,4})(?![0-9])")
URL_SPECIAL = re.compile(r"(?:^|[/=?&-])" + SPECIAL_WORD + r"s?[-_/=. ]?(\d{1,3})(?![0-9])")
URL_SPECIAL_DIR = re.compile(r"/(?:filme|movies|specials|ovas?)/?$")

TEXT_SEASON = re.compile(r"^\s*" + SEASON_WORD + r"\s*(\d{1,3})\b.{0,24}$", re.I)
TEXT_EPISODE = re.compile(r"^\s*(?:" + EPISODE_WORD + r"\.?\s*)?(\d{1,4})\b\s*[-–:.]?\s*(.*)$", re.I)
TEXT_SPECIAL = re.compile(r"^\s*(?:filme|movies|specials|ovas?)\s*$", re.I)
TITLE_NOISE = re.compile(r"\s*[-–|:]\s*(stream|anschauen|online|ansehen|watch|kostenlos|jetzt|alle staffeln).*$", re.I)
YEAR = re.compile(r"\((19\d{2}|20\d{2})\)")


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors = []
        self.headings = []
        self.h1 = ""
        self.og_title = ""
        self.title = ""
        self.hoster_rows = 0
        self._anchor = None
        self._tag = None
        self._text = []
        self._heading_depth = 0
        self.season_now = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "meta" and a.get("property") == "og:title":
            self.og_title = a.get("content", "")
        if "provider-row" in a.get("class", "").split():
            self.hoster_rows += 1
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "title", "button", "strong", "b", "span", "li", "div", "p", "td", "th", "summary", "label"):
            self._flush_text(tag)
            self._tag = tag
        if tag == "a" and a.get("href"):
            self._anchor = {"href": a["href"], "attrs": a, "text": [], "season": self.season_now}
            self.anchors.append(self._anchor)

    def handle_endtag(self, tag):
        if tag == "a":
            self._anchor = None
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "title", "button", "strong", "b", "span", "li", "div", "p", "td", "th", "summary", "label"):
            self._flush_text(tag)

    def handle_data(self, data):
        if self._anchor is not None:
            self._anchor["text"].append(data)
        self._text.append(data)

    def _flush_text(self, tag):
        text = re.sub(r"\s+", " ", "".join(self._text)).strip()
        self._text = []
        if not text:
            return
        if self._tag == "h1" and not self.h1:
            self.h1 = text
        if self._tag == "title" and not self.title:
            self.title = text
        if len(text) <= 40:
            m = TEXT_SEASON.match(text)
            if m and self._anchor is None:
                self.season_now = int(m.group(1))
                self.headings.append((self.season_now, text))
            elif TEXT_SPECIAL.match(text) and self._anchor is None:
                self.season_now = 0


def _clean_text(parts):
    return re.sub(r"\s+", " ", htmllib.unescape("".join(parts))).strip()


def _path_key(url):
    parts = urllib.parse.urlparse(url)
    return (parts.path + ("?" + parts.query if parts.query else "")).lower()


def classify_href(href):
    key = _path_key(href) if "://" in href or href.startswith("/") else href.lower()
    key = urllib.parse.unquote(key)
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
    special = URL_SPECIAL.search(key)
    if special:
        return 0, int(special.group(1))
    if season:
        return int(season.group(1)), None
    if URL_SPECIAL_DIR.search(key):
        return 0, None
    if episode:
        return None, int(episode.group(1))
    return None, None


def _same_scope(url, base):
    a = urllib.parse.urlparse(url)
    b = urllib.parse.urlparse(base)
    if a.scheme not in ("http", "https") or a.netloc.lower() != b.netloc.lower():
        return False
    root = b.path.rstrip("/").lower()
    return a.path.lower().startswith(root) if root else True


def _episode_title(text, number):
    text = _clean_text([text]) if isinstance(text, str) else text
    m = TEXT_EPISODE.match(text)
    if m and int(m.group(1)) == number:
        text = m.group(2).strip()
    elif re.fullmatch(r"(?i)" + EPISODE_WORD + r"\.?\s*\d{1,4}", text):
        text = ""
    return text[:120]


def _read(page, base_url):
    collector = _Collector()
    collector.feed(page)
    collector.close()
    return collector


def _same_host(url, base):
    a = urllib.parse.urlparse(url)
    return a.scheme in ("http", "https") and a.netloc.lower() == urllib.parse.urlparse(base).netloc.lower()


def _scan(collector, base_url, forced_season=None, scoped=True, scope_base=None):
    found = {}
    season_links = {}
    inside = _same_scope if scoped else _same_host
    pool = [a for a in collector.anchors if inside(urllib.parse.urljoin(base_url, htmllib.unescape(a["href"])), scope_base or base_url)]
    for a in pool:
        url = urllib.parse.urljoin(base_url, htmllib.unescape(a["href"]).split("#")[0])
        text = _clean_text(a["text"])
        season, episode = classify_href(url)
        attrs = a["attrs"]
        if attrs.get("data-season", "").isdigit():
            season = int(attrs["data-season"])
        if attrs.get("data-ep", "").isdigit():
            episode = int(attrs["data-ep"])
        if episode is None and season is None and a["season"] is not None:
            m = TEXT_EPISODE.match(text)
            if m and urllib.parse.urlparse(url).path.rstrip("/") != urllib.parse.urlparse(base_url).path.rstrip("/"):
                episode = int(m.group(1))
        if episode is not None and season is None:
            season = forced_season if forced_season is not None else a["season"]
        if episode is None:
            if season is not None and 0 <= season <= MAX_SEASON and url.split("?")[0].rstrip("/") != base_url.split("?")[0].rstrip("/"):
                season_links.setdefault(season, url)
            continue
        if not 0 <= episode <= MAX_EPISODE or episode == 0 and season != 0:
            continue
        if season is not None and not 0 <= season <= MAX_SEASON:
            continue
        found.setdefault((season, episode), {"episode": episode, "title": _episode_title(text, episode), "url": url})
    return found, season_links


def _name_and_year(collector, page):
    raw = collector.h1 or collector.og_title or collector.title or ""
    raw = htmllib.unescape(raw)
    year = None
    m = YEAR.search(raw) or YEAR.search(htmllib.unescape(collector.title or ""))
    if m:
        year = int(m.group(1))
    name = YEAR.sub("", raw)
    name = TITLE_NOISE.sub("", name)
    name = re.sub(r"\s+", " ", name).strip(" -–|:")
    return name or "Unknown Series", year


def _merge(into, found):
    for key, entry in found.items():
        into.setdefault(key, entry)


def _warnings(seasons, assumed_season, failed, truncated):
    notes = []
    if assumed_season:
        notes.append("the page does not say which season the episodes belong to, season 1 was assumed")
    numbers = sorted(n for n in seasons if n > 0)
    if numbers and numbers[0] != 1:
        notes.append(f"the first season is {numbers[0]}, not 1")
    for a, b in zip(numbers, numbers[1:]):
        if b != a + 1:
            notes.append(f"seasons {a + 1} to {b - 1} are missing between season {a} and {b}")
    for n in sorted(seasons):
        eps = sorted(e["episode"] for e in seasons[n])
        label = "Specials" if n == 0 else f"Season {n}"
        start = 0 if n == 0 else 1
        if eps and eps[0] > start and n != 0:
            notes.append(f"{label} starts at episode {eps[0]}")
        missing = [x for x in range(eps[0] if n == 0 else start, eps[-1] + 1) if x not in set(eps)]
        if missing:
            shown = ", ".join(f"E{x}" for x in missing[:6]) + (" and more" if len(missing) > 6 else "")
            notes.append(f"{label} has gaps: {shown} missing")
        if len(eps) == 1 and n > 0:
            notes.append(f"{label} has only one episode")
    for n in failed:
        notes.append(f"the page of season {n} could not be loaded")
    if truncated:
        notes.append(f"stopped after {MAX_PAGES} pages")
    return notes


def has_hosters(page):
    try:
        return _read(page, "http://x/").hoster_rows > 0
    except Exception:
        return False


def discover(fetch, url, prefetched=None):
    if prefetched:
        final, page = prefetched
    else:
        final, page = fetch(url, None)
    if has_hosters(page):
        return None
    try:
        strict = series.parse_series(page, final)
    except ValueError:
        strict = None
    collector = _read(page, final)
    name, year = _name_and_year(collector, page)
    if strict:
        seasons = strict["seasons"]
        method = "season and episode markup on the page"
        return _result(strict["name"] or name, strict["year"] or year, seasons, method, 1, [], False, False)
    found, season_links = _scan(collector, final)
    outside = False
    if not found and not season_links:
        found, season_links = _scan(collector, final, scoped=False)
        outside = bool(found)
    pages = 1
    failed = []
    truncated = False
    method = "season and episode numbers in the links"
    todo = [(n, u) for n, u in sorted(season_links.items()) if not any(k[0] == n for k in found)]
    for n, u in todo:
        if pages >= MAX_PAGES:
            truncated = True
            break
        try:
            sub_final, sub_page = fetch(u, final)
        except (OSError, ValueError):
            failed.append(n)
            continue
        pages += 1
        if has_hosters(sub_page):
            continue
        sub, _ = _scan(_read(sub_page, sub_final), sub_final, forced_season=n, scope_base=final)
        mine = {(n if k[0] is None else k[0], k[1]): v for k, v in sub.items() if k[0] in (None, n)}
        _merge(found, mine)
        method = "season pages linked from the overview"
    if not found:
        return None
    assumed = any(k[0] is None for k in found)
    grouped = {}
    for (season, episode), entry in found.items():
        grouped.setdefault(1 if season is None else season, []).append(entry)
    if len(found) < 2 and not strict:
        return None
    result = _result(name, year, grouped, method, pages, failed, truncated, assumed)
    if outside:
        result["warnings"].insert(0, "the episode links are outside the series folder, check the list carefully")
    return result


def _result(name, year, seasons, method, pages, failed, truncated, assumed):
    ordered = {n: sorted(seasons[n], key=lambda e: e["episode"]) for n in sorted(seasons)}
    for n in ordered:
        seen = set()
        ordered[n] = [e for e in ordered[n] if not (e["episode"] in seen or seen.add(e["episode"]))]
    return {
        "name": name,
        "year": year,
        "seasons": ordered,
        "method": method,
        "pages": pages,
        "warnings": _warnings(ordered, assumed, failed, truncated),
    }


def totals(show):
    return len(show["seasons"]), sum(len(v) for v in show["seasons"].values())


def season_lines(show):
    lines = []
    for n, eps in show["seasons"].items():
        numbers = sorted(e["episode"] for e in eps)
        label = "Specials" if n == 0 else f"Season {n}"
        span = f"E{numbers[0]}-{numbers[-1]}" if len(numbers) > 1 else f"E{numbers[0]}"
        lines.append(f"{label}: {len(numbers)} episode{'s' if len(numbers) != 1 else ''} ({span})")
    return lines


def compact_seasons(show, limit=70):
    parts = [f"{'Sp' if n == 0 else 'S' + str(n)} {len(eps)}" for n, eps in show["seasons"].items()]
    text = "  ".join(parts)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit("  ", 1)[0]
    return cut + "  ..."


def overview(show, selection, room):
    seasons, total = totals(show)
    chosen = len(selection)
    head = show["name"] + (f" ({show['year']})" if show["year"] else "")
    plural = "s" if seasons != 1 else ""
    count = f"{seasons} season{plural}, {total} episode{'s' if total != 1 else ''}"
    if chosen != total:
        count += f", {chosen} selected"
    if chosen == total:
        detail = season_lines(show)
    else:
        detail = series.summary_lines(show, selection)[2:]
    warnings = list(show["warnings"])
    if len(detail) + len(warnings) + 2 <= room:
        return [(head, "line"), (count, "line")] + [(d, "line") for d in detail] + [(w, "warn") for w in warnings]
    if room >= 3:
        lines = [(head, "line"), (count, "line"), (compact_seasons(show), "line")]
        free = room - 3
    else:
        lines = [(f"{head}: {count}  {compact_seasons(show, 40)}", "line")]
        free = room - 1
    if warnings and free >= 1:
        more = f" (+{len(warnings) - 1} more)" if len(warnings) > 1 else ""
        lines.append((warnings[0] + more, "warn"))
    elif warnings:
        lines[-1] = (lines[-1][0] + f"  ! {len(warnings)} warning{'s' if len(warnings) != 1 else ''}", "line")
    return lines
