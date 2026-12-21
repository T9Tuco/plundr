import re

DEFAULT_RANKING = ["VOE", "Vidoza", "Filemoon", "Vidmoly", "Luluvdo", "Doodstream"]

ALIASES = [
    ("Doodstream", re.compile(r"^(dood\w*|d0+o*d|d000d|ds2play|ds2video|dooood|vide0|playmogo|all3do)$")),
    ("Filemoon", re.compile(r"^(byse\w*|filemoon|moonplayer|kerapoxy)$")),
    ("Luluvdo", re.compile(r"^(luluvdo|lulustream|lulu)$")),
    ("Vidmoly", re.compile(r"^vidmoly$")),
    ("Vidoza", re.compile(r"^vidoza$")),
    ("VOE", re.compile(r"^voe$")),
]

QUALITY = {"hd": 0, "sd": 1}


class FallbackError(Exception):
    pass


def clean(label):
    if label is None:
        return ""
    return re.sub(r"[\s_\-]+", "", str(label).strip().lower())


def normalize(label):
    text = clean(label)
    text = re.sub(r"\.[a-z]{2,}$", "", text)
    for name, pattern in ALIASES:
        if pattern.match(text):
            return name
    return text


def quality_rank(tag):
    return QUALITY.get(clean(tag), len(QUALITY))


def lang_key(label):
    return str(label).strip().lower() if label is not None else ""


def rank_table(ranking):
    table = {}
    for position, name in enumerate(DEFAULT_RANKING if ranking is None else ranking):
        key = normalize(name)
        if key and key not in table:
            table[key] = position
    return table


def ranked(entries, table):
    unknown = {}
    base = max(table.values()) + 1 if table else 0
    keyed = []
    for index, entry in enumerate(entries):
        host = normalize(entry.get("host"))
        if host in table:
            rank = table[host]
        else:
            rank = base + unknown.setdefault(host, len(unknown))
        keyed.append((rank, quality_rank(entry.get("tag")), index, entry))
    keyed.sort(key=lambda item: item[:3])
    return [item[3] for item in keyed]


def order_entries(entries, lang=None, ranking=None, allow_other_langs=False):
    table = rank_table(ranking)
    entries = list(entries or [])
    if lang is None:
        return ranked(entries, table)
    wanted = lang_key(lang)
    mine = [e for e in entries if lang_key(e.get("lang")) == wanted]
    rest = [e for e in entries if lang_key(e.get("lang")) != wanted]
    result = ranked(mine, table)
    if allow_other_langs:
        result += ranked(rest, table)
    return result


def available_langs(entries):
    seen = []
    keys = set()
    for entry in entries or []:
        label = entry.get("lang")
        if label is None or not str(label).strip():
            continue
        key = lang_key(label)
        if key not in keys:
            keys.add(key)
            seen.append(label)
    return seen


def first_working(entries, attempt, on_fail=None, catch=(Exception,), max_attempts=6):
    entries = list(entries or [])
    if not entries or max_attempts < 1:
        raise FallbackError("no hosters to try")
    failures = []
    for entry in entries[:max_attempts]:
        try:
            return entry, attempt(entry)
        except catch as exc:
            if on_fail is not None:
                on_fail(entry, exc)
            failures.append("%s: %s" % (entry.get("host") or "?", str(exc)[:80]))
    raise FallbackError("all hosters failed: " + "; ".join(failures))
