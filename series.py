import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

NAME_BYTES = 150
SHOW_BYTES = 90
NUM = r"\d{1,6}"


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.heading = ""
        self.year_text = ""
        self.episodes = []
        self.season = None
        self.depth = 0
        self.season_depth = None
        self.capture = None
        self.buffer = []
        self.current = None

    @staticmethod
    def classes(attrs):
        return (attrs.get("class") or "").lower().split()

    def handle_starttag(self, tag, attrs):
        attrs = {k.lower(): (v or "") for k, v in attrs}
        classes = self.classes(attrs)
        if tag == "div":
            self.depth += 1
            if "season" in classes:
                value = attrs.get("data-season", "").strip()
                if re.fullmatch(NUM, value):
                    self.season = int(value)
                    self.season_depth = self.depth
                else:
                    self.season = None
                    self.season_depth = None
        elif tag == "title" and not self.title:
            self.capture = "title"
            self.buffer = []
        elif tag == "h1" and "series-title" in classes and not self.heading:
            self.capture = "heading"
            self.buffer = []
        elif tag == "span" and "series-year" in classes and not self.year_text:
            self.capture = "year"
            self.buffer = []
        elif tag == "a" and self.season is not None and "episode" in classes:
            self.current = {
                "season": self.season,
                "ep": attrs.get("data-ep", "").strip(),
                "href": attrs.get("href", "").strip(),
            }
            self.capture = "episode"
            self.buffer = []

    def handle_data(self, data):
        if self.capture:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        text = " ".join("".join(self.buffer).split())
        if tag == "div":
            if self.season_depth is not None and self.depth <= self.season_depth:
                self.season = None
                self.season_depth = None
            self.depth = max(0, self.depth - 1)
        elif tag == "title" and self.capture == "title":
            self.title = text
            self.capture = None
        elif tag == "h1" and self.capture == "heading":
            self.heading = text
            self.capture = None
        elif tag == "span" and self.capture == "year":
            self.year_text = text
            self.capture = None
        elif tag == "a" and self.capture == "episode":
            self.current["title"] = text
            self.episodes.append(self.current)
            self.current = None
            self.capture = None


def _parse(page):
    parser = _Page()
    parser.feed(page or "")
    parser.close()
    return parser


def looks_like_series(page):
    try:
        return bool(_parse(page).episodes)
    except Exception:
        return False


def _episode_number(entry):
    if re.fullmatch(NUM, entry["ep"]):
        return int(entry["ep"])
    found = re.search(r"episode-(\d{1,6})(?!\d)", entry["href"])
    return int(found.group(1)) if found else None


def parse_series(page, base_url):
    parsed = _parse(page)
    title = re.sub(r"\s*-\s*Stream\s*$", "", parsed.title, flags=re.I)
    year = None
    found = re.fullmatch(r"\d{4}", parsed.year_text)
    if found:
        year = int(parsed.year_text)
    in_title = re.search(r"\((\d{4})\)\s*$", title)
    if year is None and in_title:
        year = int(in_title.group(1))
    name = parsed.heading
    if not name:
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", title)
    name = name.strip() or "Unknown Series"
    seasons = {}
    for entry in parsed.episodes:
        number = _episode_number(entry)
        if number is None or not entry["href"]:
            continue
        url = urljoin(base_url, entry["href"])
        if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
            continue
        bucket = seasons.setdefault(entry["season"], {})
        if number not in bucket:
            bucket[number] = {"episode": number, "title": entry["title"], "url": url}
    if not seasons:
        raise ValueError("no episodes found")
    ordered = {s: [seasons[s][e] for e in sorted(seasons[s])] for s in sorted(seasons)}
    return {"name": name, "year": year, "seasons": ordered}


def parse_selection(text, available):
    raw = (text or "").lower()
    if not raw.strip():
        raise ValueError("empty selection")
    chosen = set()
    for part in raw.split(","):
        token = re.sub(r"\s+", "", part)
        if not token:
            raise ValueError("empty item in selection")
        if token == "all":
            for s, eps in available.items():
                chosen.update((s, e["episode"]) for e in eps)
            continue
        m = re.fullmatch(rf"s({NUM})(?:-({NUM}))?", token)
        if m:
            lo = int(m.group(1))
            hi = int(m.group(2)) if m.group(2) else lo
            if hi < lo:
                raise ValueError(f"invalid range: {part.strip()}")
            for s, eps in available.items():
                if lo <= s <= hi:
                    chosen.update((s, e["episode"]) for e in eps)
            continue
        m = re.fullmatch(rf"s({NUM})e({NUM})(?:-({NUM}))?", token)
        if m:
            s = int(m.group(1))
            lo = int(m.group(2))
            hi = int(m.group(3)) if m.group(3) else lo
            if hi < lo:
                raise ValueError(f"invalid range: {part.strip()}")
            for e in available.get(s, []):
                if lo <= e["episode"] <= hi:
                    chosen.add((s, e["episode"]))
            continue
        raise ValueError(f"cannot understand: {part.strip()}")
    if not chosen:
        raise ValueError("nothing matches the selection")
    return sorted(chosen)


def _clean(text, limit):
    text = re.sub(r'[\\/:*?"<>|$`\x00-\x1f\x7f]', "", str(text or ""))
    text = text.strip().strip(".").strip()
    text = text.encode()[:limit].decode(errors="ignore")
    return text.rstrip(". ")


def _show(show, year):
    base = _clean(show, SHOW_BYTES) or "Series"
    return f"{base} ({year})" if year is not None else base


def _number(n):
    return f"{int(n):02d}"


def episode_name(show, year, season, episode, title):
    head = f"{_show(show, year)} S{_number(season)}E{_number(episode)}"
    budget = NAME_BYTES - len(head.encode()) - 3
    tail = _clean(title, budget) if budget > 0 else ""
    name = f"{head} - {tail}" if tail else head
    return name.encode()[:NAME_BYTES].decode(errors="ignore").rstrip(". ") or "video"


def episode_subdir(show, year, season):
    folder = "Specials" if int(season) == 0 else f"Season {_number(season)}"
    return f"{_show(show, year)}/{folder}"


def plan(series, selection):
    lookup = {
        (s, e["episode"]): e for s, eps in series["seasons"].items() for e in eps
    }
    items = []
    for s, ep in sorted(set(selection)):
        entry = lookup.get((s, ep))
        if entry is None:
            continue
        items.append({
            "season": s,
            "episode": ep,
            "url": entry["url"],
            "name": episode_name(series["name"], series["year"], s, ep, entry["title"]),
            "subdir": episode_subdir(series["name"], series["year"], s),
        })
    return items


def _ranges(numbers):
    out = []
    start = prev = None
    for n in sorted(set(numbers)):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return out


def summary_lines(series, selection):
    by_season = {}
    for s, e in set(selection):
        by_season.setdefault(s, []).append(e)
    total = sum(len(v) for v in by_season.values())
    seasons = len(by_season)
    lines = [_show_title(series)]
    lines.append(
        f"{seasons} season{'s' if seasons != 1 else ''}, "
        f"{total} episode{'s' if total != 1 else ''} selected"
    )
    for s in sorted(by_season):
        parts = [f"E{a}" if a == b else f"E{a}-{b}" for a, b in _ranges(by_season[s])]
        lines.append(f"S{s}: {', '.join(parts)} ({len(by_season[s])})")
    return lines


def _show_title(series):
    year = series.get("year")
    return f"{series['name']} ({year})" if year is not None else series["name"]
