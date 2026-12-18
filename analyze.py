import html as htmllib
import re
import urllib.parse

import series
import structure

try:
    import embedded
    import valued
except ImportError:
    embedded = None
    valued = None

MAX_PAGES = 40
MAX_PAGINATION = 15
MIN_EPISODES = 3

YEAR = re.compile(r"\((19\d{2}|20\d{2})\)")
YEAR_TAG = re.compile(r"""(?:series-year|release-year|production-year)["'][^>]*>\s*((?:19|20)\d{2})\s*<""", re.I)
TITLE_NOISE = re.compile(r"\s*[-–|:]\s*(stream|anschauen|online|ansehen|watch|kostenlos|jetzt|alle staffeln|alle folgen|serie|series).*$", re.I)
TAG = re.compile(r"<(h1|title)[^>]*>(.*?)</\1>", re.I | re.S)
OG = re.compile(r"""<meta[^>]+property=["']og:title["'][^>]+content=["']([^"']+)["']""", re.I)
HOSTER_ROW = re.compile(r"""class\s*=\s*["'][^"']*\bprovider-row\b""", re.I)
NEXT_LINK = re.compile(r"""<a\b[^>]*\brel\s*=\s*["'][^"']*\bnext\b[^"']*["'][^>]*>""", re.I)
HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)


def classify_href(href):
    return structure.classify_href(href)


def has_hosters(page):
    return bool(HOSTER_ROW.search(page or ""))


def name_and_year(page):
    texts = {}
    for tag, body in TAG.findall(page or ""):
        texts.setdefault(tag.lower(), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip())
    og = OG.search(page or "")
    raw = htmllib.unescape(texts.get("h1") or (og.group(1) if og else "") or texts.get("title") or "")
    title = htmllib.unescape(texts.get("title", ""))
    year = None
    m = YEAR.search(raw) or YEAR.search(title) or YEAR_TAG.search(page or "")
    if m:
        year = int(m.group(1))
    name = YEAR.sub("", raw)
    name = TITLE_NOISE.sub("", name)
    name = re.sub(r"\s+", " ", name).strip(" -–|:")
    return name or "Unknown Series", year


class Found:
    def __init__(self, episodes, season_links, method, score, notes=None, name=None, year=None):
        self.notes = notes or []
        self.name = name
        self.year = year
        self.episodes = episodes
        self.season_links = season_links
        self.method = method
        self.score = score


def accept(group):
    if len(group.episodes) < 2:
        return False
    if group.noise >= 0.6:
        return False
    if group.evidence >= 0.5:
        return True
    return group.cover >= 0.8 and group.continuity >= 0.8 and group.evidence >= 0.3


def strong_but_noisy(group):
    return len(group.episodes) >= 8 and group.evidence >= 0.9 and group.continuity >= 0.9 and group.noise >= 0.6


def from_group(group, season_links, season_default):
    eps = []
    for e in group.episodes:
        season = e["season"] if e["season"] is not None else season_default
        eps.append({"season": season, "episode": e["episode"], "title": e["title"], "url": e["url"], "assumed": e["season"] is None})
    notes = ["the episode links are outside the series folder, check the list carefully"] if group.near < 0.3 else []
    return Found(eps, season_links, "season and episode numbers in the links", group.score, notes)


FORM = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.I | re.S)
SELECT = re.compile(r"<select\b([^>]*)>(.*?)</select>", re.I | re.S)
OPTION = re.compile(r"<option\b([^>]*)>", re.I)
ATTR_NAME = re.compile(r"""\bname\s*=\s*["']([^"']+)["']""", re.I)
ATTR_ACTION = re.compile(r"""\baction\s*=\s*["']([^"']*)["']""", re.I)
ATTR_VALUE = re.compile(r"""\bvalue\s*=\s*["']?(\d{1,3})["']?""", re.I)
SEASON_FIELD = re.compile(r"^(?:season|staffel|saison|temporada|stagione|seizoen|sezon|s|se)$", re.I)
JSON_ATTR = re.compile(r"""\bdata-[\w-]+\s*=\s*"([\[{][^"]{20,})\"""", re.I)


def form_season_links(page, final):
    found = {}
    for attrs, body in FORM.findall(page or ""):
        action = ATTR_ACTION.search(attrs)
        target = urllib.parse.urljoin(final, htmllib.unescape(action.group(1))) if action and action.group(1) else final
        for sattrs, sbody in SELECT.findall(body):
            name = ATTR_NAME.search(sattrs)
            if not name or not SEASON_FIELD.match(name.group(1)):
                continue
            for option in OPTION.findall(sbody):
                value = ATTR_VALUE.search(option)
                if not value:
                    continue
                parts = urllib.parse.urlparse(target)
                query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                query = [(k, v) for k, v in query if k != name.group(1)] + [(name.group(1), value.group(1))]
                found.setdefault(int(value.group(1)), urllib.parse.urlunparse(parts._replace(query=urllib.parse.urlencode(query))))
    return found


def attribute_blobs(page):
    blobs = []
    for raw in JSON_ATTR.findall(page or ""):
        text = htmllib.unescape(raw)
        if "</script" not in text.lower() and re.search(r"episode|season|folge|staffel|number|url", text, re.I):
            blobs.append(text)
    return blobs[:20]


def page_season(url):
    season, episode = structure.classify_href(url)
    return season if episode is None else None


def analyse_page(page, final, forced_season=None, scope_base=None):
    results = []
    try:
        strict = series.parse_series(page, final)
    except ValueError:
        strict = None
    if strict:
        eps = [{"season": n, "episode": e["episode"], "title": e["title"], "url": e["url"], "assumed": False} for n, lst in strict["seasons"].items() for e in lst]
        results.append(Found(eps, {}, "season and episode markup on the page", 100.0, [], strict["name"], strict["year"]))
    if embedded is not None:
        try:
            data = embedded.extract(page, final)
            blobs = attribute_blobs(page)
            if blobs and not (data and data.get("episodes")):
                data = embedded.extract("".join(f'<script type="application/json">{b}</script>' for b in blobs), final) or data
            if not (data and len(data.get("episodes", [])) >= 3) and valued is not None:
                shaped = valued.extract(page, final)
                if len(shaped) >= 3:
                    data = {"episodes": shaped, "season_links": dict((data or {}).get("season_links") or {}), "sources": ["value shape"], "name": (data or {}).get("name"), "year": (data or {}).get("year")}
        except Exception:
            data = None
        if data:
            eps = [
                {"season": e.get("season"), "episode": e["episode"], "title": e.get("title") or "", "url": e["url"], "assumed": e.get("season") is None}
                for e in data.get("episodes", [])
                if e.get("url") and e.get("episode") is not None
            ]
            if len(eps) >= 2 or data.get("season_links"):
                results.append(Found(eps, dict(data.get("season_links") or {}), "structured data in the page (" + ", ".join(data.get("sources") or []) + ")", 50.0 + len(eps) * 0.01 if len(eps) >= 3 else 1.0, [], data.get("name"), data.get("year")))
    groups, season_links, tree = structure.find_groups(page, final, forced_season)
    for n, u in form_season_links(page, final).items():
        season_links.setdefault(n, u)
    group = next((g for g in groups if accept(g)), None)
    last_resort = False
    noisy = next((g for g in groups if strong_but_noisy(g)), None)
    if noisy is not None and (group is None and not any(len(r.episodes) >= 3 for r in results) or group is not None and len(group.episodes) < min(8, len(noisy.episodes))):
        group = noisy
        last_resort = True
    if group:
        found = from_group(group, season_links, forced_season)
        if last_resort:
            found.notes = list(found.notes) + ["the list sits in an area that looks like a menu or sidebar, check it carefully"]
        results.append(found)
    elif season_links:
        results.append(Found([], season_links, "season links on the page", 0.5))
    if not results:
        return None
    results.sort(key=lambda r: -r.score)
    best = results[0]
    for other in results[1:]:
        for n, u in other.season_links.items():
            best.season_links.setdefault(n, u)
    return best


PAGE_PARAM = re.compile(r"^(?:page|p|paged|seite|pg|pagina|pageno|pagenum)$", re.I)
PAGE_PATH = re.compile(r"/(?:page|p|seite|pagina|pages)/\d+/?$", re.I)


def page_key(url):
    parts = urllib.parse.urlparse(url)
    query = tuple(sorted((k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if not PAGE_PARAM.match(k)))
    path = PAGE_PATH.sub("", parts.path).rstrip("/")
    return parts.netloc.lower(), path, query


def page_number(url):
    parts = urllib.parse.urlparse(url)
    for k, v in urllib.parse.parse_qsl(parts.query):
        if PAGE_PARAM.match(k) and v.isdigit():
            return int(v)
    m = re.search(r"/(\d+)/?$", PAGE_PATH.search(parts.path).group(0)) if PAGE_PATH.search(parts.path) else None
    return int(m.group(1)) if m else 1


def next_pages(page, final):
    found = []
    for tag in NEXT_LINK.findall(page or ""):
        m = HREF.search(tag)
        if m:
            found.append(urllib.parse.urljoin(final, htmllib.unescape(m.group(1))))
    mine = page_key(final)
    for m in HREF.finditer(page or ""):
        url = urllib.parse.urljoin(final, htmllib.unescape(m.group(1))).split("#")[0]
        if url != final and urllib.parse.urlparse(url).scheme in ("http", "https") and page_key(url) == mine and page_number(url) != page_number(final):
            found.append(url)
    seen = []
    for u in found:
        if u not in seen:
            seen.append(u)
    return sorted(seen, key=page_number)


def merge(into, episodes):
    have = {e["url"] for e in into}
    keys = {(e["season"], e["episode"]) for e in into}
    for e in episodes:
        if e["url"] in have or (e["season"], e["episode"]) in keys:
            continue
        into.append(e)
        have.add(e["url"])
        keys.add((e["season"], e["episode"]))


def looks_scripted(page):
    text = re.sub(r"<(script|style)\b.*?</\1>", "", page or "", flags=re.I | re.S)
    visible = re.sub(r"<[^>]+>", " ", text)
    scripts = len(re.findall(r"<script\b", page or "", re.I))
    return scripts >= 1 and len(visible.split()) < 80 and len(re.findall(r"<a\b", page or "", re.I)) < 15


def discover(fetch, url, prefetched=None, allow_hosters=False):
    if prefetched:
        final, page = prefetched
    else:
        final, page = fetch(url, None)
    if has_hosters(page) and not allow_hosters:
        return None
    name, year = name_and_year(page)
    first = analyse_page(page, final, forced_season=page_season(final))
    if first is None and re.search(r"<script\b", page or "", re.I):
        first = from_api(fetch, page, final)
    if first is None:
        return None
    episodes = list(first.episodes)
    method = first.method
    notes = list(first.notes)
    if name == "Unknown Series" and first.name:
        name = first.name
    if year is None:
        year = first.year
    pages = 1
    failed = []
    truncated = False
    seen_urls = {final}
    queue = [u for u in next_pages(page, final) if u not in seen_urls][:MAX_PAGINATION]
    while queue and pages < MAX_PAGES and episodes:
        nxt = queue.pop(0)
        if nxt in seen_urls:
            continue
        seen_urls.add(nxt)
        try:
            sub_final, sub_page = fetch(nxt, final)
        except (OSError, ValueError):
            continue
        pages += 1
        sub = analyse_page(sub_page, sub_final, forced_season=page_season(final))
        if sub:
            merge(episodes, sub.episodes)
        for more in next_pages(sub_page, sub_final):
            if more not in seen_urls and len(seen_urls) < MAX_PAGINATION:
                queue.append(more)
    have_seasons = {e["season"] for e in episodes if e["season"] is not None and not e.get("assumed")}
    todo = [(n, u) for n, u in sorted(first.season_links.items()) if n not in have_seasons and u not in seen_urls]
    if episodes and any(e.get("assumed") for e in episodes) and first.season_links:
        known = set(first.season_links)
        guess = next((n for n in range(1, max(known) + 2) if n not in known), 1)
        for e in episodes:
            if e.get("assumed"):
                e["season"] = guess
                e["assumed"] = False
        have_seasons.add(guess)
        todo = [(n, u) for n, u in todo if n != guess]
    for n, u in todo:
        if pages >= MAX_PAGES:
            truncated = True
            break
        try:
            sub_final, sub_page = fetch(u, final)
        except (OSError, ValueError):
            failed.append(n)
            continue
        seen_urls.add(sub_final)
        pages += 1
        if has_hosters(sub_page):
            continue
        sub = analyse_page(sub_page, sub_final, forced_season=n, scope_base=final)
        if not sub:
            continue
        mine = [dict(e, season=n if (e["season"] is None or e.get("assumed")) else e["season"]) for e in sub.episodes if e["season"] in (None, n) or e.get("assumed")]
        if mine:
            merge(episodes, mine)
            method = "season pages linked from the overview"
        for more in next_pages(sub_page, sub_final)[:MAX_PAGINATION]:
            if more in seen_urls or pages >= MAX_PAGES:
                continue
            seen_urls.add(more)
            try:
                f2, p2 = fetch(more, sub_final)
            except (OSError, ValueError):
                continue
            pages += 1
            again = analyse_page(p2, f2, forced_season=n, scope_base=final)
            if again:
                merge(episodes, [dict(e, season=n) for e in again.episodes if e["season"] in (None, n) or e.get("assumed")])
    if len(episodes) < MIN_EPISODES:
        return None
    assumed = any(e.get("assumed") for e in episodes)
    grouped = {}
    for e in episodes:
        grouped.setdefault(1 if e["season"] is None else e["season"], []).append({"episode": e["episode"], "title": e["title"], "url": e["url"]})
    result = _result(name, year, grouped, method, pages, failed, truncated, assumed)
    result["warnings"] = notes + result["warnings"]
    return result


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
        if eps and eps[0] > 1 and n != 0:
            notes.append(f"{label} starts at episode {eps[0]}")
        present = set(eps)
        missing = [x for x in range(eps[0] if n == 0 else 1, eps[-1] + 1) if x not in present]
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


def _result(name, year, seasons, method, pages, failed, truncated, assumed):
    ordered = {}
    for n in sorted(seasons):
        seen = set()
        rows = []
        for e in sorted(seasons[n], key=lambda e: e["episode"]):
            if e["episode"] in seen:
                continue
            seen.add(e["episode"])
            rows.append(e)
        ordered[n] = rows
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


MAX_PROBES = 400
MISS_LIMIT = 2


def number_spans(url):
    parts = urllib.parse.urlparse(url)
    path = urllib.parse.unquote(parts.path)
    low = path.lower()
    season = None
    episode = None
    for m in structure.URL_SEASON.finditer(low):
        season = m
    for m in structure.URL_EPISODE.finditer(low):
        episode = m
    return parts, path, season, episode


def with_numbers(parts, path, season_span, episode_span, season=None, episode=None):
    edits = []
    if season is not None and season_span is not None:
        edits.append((season_span.start(1), season_span.end(1), season))
    if episode is not None and episode_span is not None:
        edits.append((episode_span.start(1), episode_span.end(1), episode))
    out = path
    for start, end, value in sorted(edits, reverse=True):
        width = len(path[start:end]) if path[start:start + 1] == "0" else 0
        out = out[:start] + str(value).zfill(width) + out[end:]
    return urllib.parse.urlunparse(parts._replace(path=urllib.parse.quote(out)))


def probe_page(fetch, url, referer):
    try:
        final, page = fetch(url, referer)
    except (OSError, ValueError):
        return None
    return (final, page) if has_hosters(page) else None


def probe(fetch, seed):
    parts, path, season_span, episode_span = number_spans(seed)
    if episode_span is None:
        return None
    start_season = int(season_span.group(1)) if season_span else 1
    budget = [MAX_PROBES]
    seasons = {}
    failed_pages = []

    def walk_season(n):
        found = []
        misses = 0
        e = 1
        while misses < MISS_LIMIT and budget[0] > 0 and e <= 999:
            budget[0] -= 1
            url = with_numbers(parts, path, season_span, episode_span, n if season_span else None, e)
            if probe_page(fetch, url, seed):
                found.append({"episode": e, "title": "", "url": url})
                misses = 0
            else:
                misses += 1
            e += 1
        return found

    first = walk_season(start_season)
    if not first:
        return None
    seasons[start_season] = first
    if season_span:
        for direction in (1, -1):
            n = start_season + direction
            while n >= 1 and budget[0] > 0:
                eps = walk_season(n)
                if not eps:
                    break
                seasons[n] = eps
                n += direction
    total = sum(len(v) for v in seasons.values())
    if total < MIN_EPISODES:
        return None
    name, year = name_and_year(probe_page(fetch, first[0]["url"], seed)[1])
    result = _result(name, year, seasons, "numbered links guessed from one episode link", total, failed_pages, budget[0] <= 0, False)
    result["warnings"].insert(0, "these episodes were guessed from the pattern of the link, please check the numbers")
    return result


def ancestors(url):
    parts = urllib.parse.urlparse(url)
    segments = [s for s in parts.path.split("/") if s]
    out = []
    for cut in range(1, min(len(segments), 4)):
        out.append(urllib.parse.urlunparse(parts._replace(path="/" + "/".join(segments[:-cut]), query="", fragment="")))
    return out


def from_seed(fetch, seed):
    try:
        final, page = fetch(seed, None)
    except (OSError, ValueError):
        return None
    show = discover(fetch, seed, (final, page), allow_hosters=True)
    if show:
        return show
    for up in ancestors(final):
        try:
            show = discover(fetch, up, None, allow_hosters=False)
        except (OSError, ValueError):
            continue
        if show:
            return show
    return from_sitemap(fetch, final) or probe(fetch, final)


LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
SITEMAP_LINE = re.compile(r"^\s*sitemap:\s*(\S+)", re.I | re.M)
MAX_SITEMAPS = 12
CHALLENGE = re.compile(r"checking your browser|just a moment|attention required|verify you are human|enable javascript and cookies|ddos protection by|are you a robot|captcha", re.I)


def looks_blocked(page):
    head = (page or "")[:6000]
    return bool(CHALLENGE.search(head)) and len(re.findall(r"<a\b", page or "", re.I)) < 12


def sitemap_urls(fetch, base):
    parts = urllib.parse.urlparse(base)
    root = f"{parts.scheme}://{parts.netloc}"
    todo = []
    try:
        _, robots = fetch(root + "/robots.txt", None)
        todo += [urllib.parse.urljoin(root, u) for u in SITEMAP_LINE.findall(robots)]
    except (OSError, ValueError):
        pass
    todo.append(root + "/sitemap.xml")
    seen = []
    urls = []
    while todo and len(seen) < MAX_SITEMAPS:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.append(sm)
        try:
            _, body = fetch(sm, None)
        except (OSError, ValueError):
            continue
        for loc in LOC.findall(body):
            loc = htmllib.unescape(loc)
            if re.search(r"\.xml(?:\.gz)?$", loc, re.I) or "sitemap" in loc.lower().rsplit("/", 1)[-1]:
                todo.append(loc)
            else:
                urls.append(loc)
        if len(urls) > 200000:
            break
    return urls


def from_sitemap(fetch, url):
    parts = urllib.parse.urlparse(url)
    host = parts.netloc.lower()
    segs = [s for s in parts.path.split("/") if s]
    candidates = [u for u in sitemap_urls(fetch, url) if urllib.parse.urlparse(u).netloc.lower() == host]
    if not candidates:
        return None
    best = None
    for depth in range(min(len(segs), 3), 0, -1):
        prefix = "/" + "/".join(segs[:depth]) + "/"
        mine = [u for u in candidates if urllib.parse.urlparse(u).path.startswith(prefix)]
        rows = []
        for u in mine:
            season, episode = structure.classify_href(u)
            if episode is not None:
                rows.append({"season": season if season is not None else 1, "episode": episode, "title": "", "url": u})
        if len(rows) >= MIN_EPISODES:
            best = rows
            break
    if not best:
        return None
    grouped = {}
    seen = set()
    for r in best:
        if (r["season"], r["episode"]) in seen:
            continue
        seen.add((r["season"], r["episode"]))
        grouped.setdefault(r["season"], []).append(r)
    name, year = "Unknown Series", None
    try:
        _, page = fetch(url, None)
        name, year = name_and_year(page)
    except (OSError, ValueError):
        pass
    result = _result(name, year, grouped, "the sitemap of the site", 1, [], False, False)
    result["warnings"].insert(0, "these episodes come from the sitemap of the site, please check the list")
    return result


SCRIPT_SRC = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)
API_LITERAL = re.compile(r"""["'`]((?:https?://[\w.-]+)?/[\w./-]*(?:api|json|graphql|ajax|data|feed|episodes?|seasons?|folgen|staffeln?)[\w./-]*(?:\?[\w=&%.-]*)?)["'`]""", re.I)
STATIC_ASSET = re.compile(r"\.(?:js|css|png|jpe?g|gif|svg|webp|ico|woff2?|ttf|map|mp4|m3u8|html?)(?:\?|$)", re.I)
MAX_BUNDLES = 5
MAX_ENDPOINTS = 8
MAX_BUNDLE = 2 * 1024 * 1024


def api_endpoints(fetch, page, final):
    host = urllib.parse.urlparse(final).netloc.lower()
    sources = [page]
    bundles = []
    for src in SCRIPT_SRC.findall(page or ""):
        url = urllib.parse.urljoin(final, htmllib.unescape(src))
        parts = urllib.parse.urlparse(url)
        if parts.netloc.lower() == host and parts.scheme in ("http", "https") and url not in bundles:
            bundles.append(url)
    for url in bundles[:MAX_BUNDLES]:
        try:
            _, body = fetch(url, final)
        except (OSError, ValueError):
            continue
        sources.append(body[:MAX_BUNDLE])
    found = []
    for text in sources:
        for m in API_LITERAL.findall(text):
            if "${" in m or "{" in m or "<" in m or STATIC_ASSET.search(m) or m.count("/") < 2:
                continue
            url = urllib.parse.urljoin(final, m)
            parts = urllib.parse.urlparse(url)
            if parts.netloc.lower() != host or url in found:
                continue
            found.append(url)
    found.sort(key=lambda u: (0 if re.search(r"episod|folgen", u, re.I) else 1 if re.search(r"season|staffel|series|show", u, re.I) else 2))
    return found[:MAX_ENDPOINTS]


def from_api(fetch, page, final):
    best = None
    for url in api_endpoints(fetch, page, final):
        try:
            _, body = fetch(url, final)
        except (OSError, ValueError):
            continue
        body = body.strip()
        if not body or body[0] not in "[{" or len(body) > MAX_BUNDLE:
            continue
        synthetic = '<html><script>window.__api = ' + body.replace("</", "<\\/") + ";</script></html>"
        found = analyse_page(synthetic, final, None)
        if found and len(found.episodes) >= MIN_EPISODES and (best is None or len(found.episodes) > len(best[0].episodes)):
            best = (found, url)
    if not best:
        return None
    found, url = best
    found.notes = list(found.notes) + [f"the episodes come from a data feed the page loads ({urllib.parse.urlparse(url).path})"]
    return found


def diagnose(page, final):
    lines = []
    page = page or ""
    links = len(re.findall(r"<a\b[^>]*href", page, re.I))
    scripts = len(re.findall(r"<script\b", page, re.I))
    lines.append(f"page size {len(page)} bytes, {links} links, {scripts} scripts")
    if looks_blocked(page):
        lines.append("looks like a browser check page, not the real page")
    elif looks_scripted(page):
        lines.append("almost no content without scripts, the page is built by scripts")
    if has_hosters(page):
        lines.append("the page lists video hosters, it is probably a single episode or movie")
    try:
        groups, season_links, _ = structure.find_groups(page, final)
    except Exception:
        groups, season_links = [], {}
    if groups:
        best = groups[0]
        lines.append(f"best link group: {len(best.episodes)} links, evidence {best.evidence:.2f}, continuity {best.continuity:.2f}, noise {best.noise:.2f}, accepted: {'yes' if accept(best) else 'no'}")
        causes = noise_causes(best)
        if causes:
            lines.append("noise comes from: " + ", ".join(causes))
        if len(groups) > 1:
            lines.append(f"{len(groups) - 1} other link groups were weaker")
    else:
        lines.append("no group of similar links with numbers was found")
    if season_links:
        lines.append(f"season pages seen: {', '.join(str(n) for n in sorted(season_links))}")
    if embedded is not None:
        try:
            data = embedded.extract(page, final)
            lines.append(f"embedded data: {len((data or {}).get('episodes', []))} episodes, sources {', '.join((data or {}).get('sources') or []) or 'none'}")
        except Exception:
            pass
    try:
        found = analyse_page(page, final, None)
        if found is None:
            lines.append("reading the page gave no episodes")
        else:
            lines.append(f"reading the page gave {len(found.episodes)} episodes by: {found.method}")
    except Exception as e:
        lines.append(f"reading the page failed: {type(e).__name__}: {str(e)[:100]}")
    try:
        def offline(url, referer=None):
            raise OSError("offline")

        shown = discover(offline, final, (final, page))
        lines.append("full analysis without further pages: " + (f"{sum(len(v) for v in shown['seasons'].values())} episodes" if shown else "nothing"))
    except Exception as e:
        lines.append(f"full analysis failed: {type(e).__name__}: {str(e)[:100]}")
    return lines


def noise_causes(group):
    causes = []
    for entry in group.members[:3]:
        node = entry[0].node
        for a in [node] + list(structure.ancestors(node)):
            if a.tag in structure.NOISE_TAGS:
                causes.append("tag " + a.tag)
            hit = sorted(a.tokens() & structure.NOISE_WORDS)
            if hit:
                causes.append(f"{a.tag} with word {', '.join(hit)}")
    seen = []
    for c in causes:
        if c not in seen:
            seen.append(c)
    return seen[:4]
