import re
import urllib.parse

import embedded
import structure

SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script>", re.I | re.S)
START = re.compile(r"[=:]\s*(?=[\[{])")
SEASON_KEY = re.compile(r"(?:^|[^a-z])(?:season|staffel|saison|temporada|stagione|seizoen|sezon|s)[-_ ]?0*(\d{1,3})$", re.I)
MAX_SCRIPT = 2 * 1024 * 1024
MAX_STARTS = 400
MAX_ITEMS = 5000


def season_of_key(key):
    key = str(key)
    if re.fullmatch(r"\d{1,3}", key):
        return int(key)
    m = SEASON_KEY.search(key)
    return int(m.group(1)) if m else None


def int_value(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == int(v):
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\s*\d{1,4}\s*", v):
        return int(v)
    return None


def link_value(v, base):
    if not isinstance(v, str) or len(v) > 600 or len(v) < 2:
        return None
    if v.startswith(("http://", "https://", "//", "/")):
        url = urllib.parse.urljoin(base, v)
        parts = urllib.parse.urlparse(url)
        if parts.scheme in ("http", "https") and parts.netloc.lower() == urllib.parse.urlparse(base).netloc.lower():
            return url
    return None


def analyse_list(items, season, key_hint, base):
    rows = [d for d in items if isinstance(d, dict)]
    if len(rows) < 3 or len(rows) != len(items):
        return None
    fields = {}
    for d in rows:
        for k, v in d.items():
            fields.setdefault(k, []).append(v)
    url_field = None
    best = 0
    for k, values in fields.items():
        urls = [link_value(v, base) for v in values]
        good = [u for u in urls if u]
        if len(good) >= 0.8 * len(rows) and len(set(good)) >= 0.8 * len(rows) and len(good) > best:
            url_field, best = k, len(good)
    if url_field is None:
        return None
    num_field = None
    for k, values in fields.items():
        if k == url_field or len(values) != len(rows):
            continue
        nums = [int_value(v) for v in values]
        if any(n is None for n in nums) or not all(1 <= n <= 9999 for n in nums):
            continue
        if all(b > a for a, b in zip(nums, nums[1:])) and nums[0] <= 3:
            num_field = k
            break
    if num_field is None:
        return None
    title_field = None
    variety = 0
    for k, values in fields.items():
        if k in (url_field, num_field):
            continue
        texts = [v for v in values if isinstance(v, str) and v.strip() and not link_value(v, base)]
        if len(texts) >= 0.8 * len(rows) and len(set(texts)) > variety:
            title_field, variety = k, len(set(texts))
    out = []
    for d in rows:
        url = link_value(d[url_field], base)
        if not url:
            continue
        title = d.get(title_field) if title_field else ""
        out.append({"season": season, "episode": int_value(d[num_field]), "title": re.sub(r"\s+", " ", title).strip() if isinstance(title, str) else "", "url": url, "source": "value shape"})
    urls = [e["url"] for e in out]
    skeletons = {structure.skeleton(u) for u in urls}
    evidence = bool(season is not None or re.search(r"episod|folge|season|staffel|seri|eps", str(key_hint), re.I) or any(structure.classify_href(u) != (None, None) for u in urls))
    if not evidence or len(skeletons) > max(2, len(urls) // 3):
        return None
    return out


def walk(value, season, key_hint, base, out, budget):
    budget[0] -= 1
    if budget[0] < 0:
        return
    if isinstance(value, list):
        found = analyse_list(value, season, key_hint, base) if value and isinstance(value[0], dict) else None
        if found:
            out.extend(found)
            return
        for item in value[:MAX_ITEMS]:
            walk(item, season, key_hint, base, out, budget)
    elif isinstance(value, dict):
        for k, v in list(value.items())[:MAX_ITEMS]:
            walk(v, season_of_key(k) if season_of_key(k) is not None else season, k, base, out, budget)


def literal_values(text):
    values = []
    count = 0
    for m in START.finditer(text):
        count += 1
        if count > MAX_STARTS:
            break
        start = m.end()
        end = embedded._balanced(text, start)
        if end <= start:
            continue
        value = embedded._load(text[start:end])
        if value is embedded._FAIL:
            continue
        name = re.search(r"([A-Za-z_$][\w$]*)\s*[\"']?\s*$", text[max(0, m.start() - 60):m.start()])
        values.append((name.group(1) if name else "", value))
    return values


def extract(page, base):
    out = []
    for body in SCRIPT.findall(page or ""):
        if len(body) > MAX_SCRIPT or len(body) < 40:
            continue
        for name, value in literal_values(body):
            walk(value, season_of_key(name), name, base, out, [200000])
    seen = set()
    episodes = []
    for e in out:
        if e["url"] in seen or e["episode"] is None:
            continue
        seen.add(e["url"])
        episodes.append(e)
    return episodes
