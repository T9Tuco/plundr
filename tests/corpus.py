import html as _h
import json
import re

D = "https://tv.example"
ADJ = ["Copper", "Hollow", "Silent", "Amber", "Crimson", "Velvet", "Northern", "Gilded", "Wandering", "Frozen",
       "Paper", "Midnight", "Salt", "Ivory", "Rusted", "Lantern", "Thorn", "Cobalt", "Marble", "Wild"]
NOUN = ["Heron", "Orchard", "Harbor", "Cartographer", "Lighthouse", "Meridian", "Foxes", "Archive", "Garrison", "Aviary",
        "Embers", "Tide", "Conservatory", "Caravan", "Observatory", "Bridge", "Sparrows", "Vault", "Mill", "Reef"]
TA = ["Broken", "Quiet", "Last", "Hidden", "Burning", "Distant", "Second", "Paper", "Glass", "Borrowed", "Open",
      "Falling", "Sleeping", "Stolen", "Winter", "Golden"]
TB = ["Promise", "Letter", "Harbor", "Signal", "Garden", "Verdict", "Mirror", "Crossing", "Lantern", "Debt", "Hunt",
      "Orchard", "Echo", "Finale", "Choir", "Tide"]
LG = {
    "en": ("Episode", "Season", "Specials"), "de": ("Folge", "Staffel", "Specials"),
    "fr": ("Épisode", "Saison", "Spéciaux"), "es": ("Capítulo", "Temporada", "Especiales"),
    "it": ("Episodio", "Stagione", "Speciali"), "pt": ("Episódio", "Temporada", "Especiais"),
    "nl": ("Aflevering", "Seizoen", "Specials"), "pl": ("Odcinek", "Sezon", "Odcinki specjalne"),
    "tr": ("Bölüm", "Sezon", "Özel Bölümler"), "ru": ("Серия", "Сезон", "Спецвыпуски"),
    "ja": ("第{n}話", "シーズン{n}", "スペシャル"), "sv": ("Avsnitt", "Säsong", "Specialavsnitt"),
}
ST = {
    "en": "/{sl}/season-{s}/episode-{e}", "de": "/serie/{sl}/staffel-{s}/folge-{e}",
    "fr": "/{sl}/saison-{s}/episode-{e}", "es": "/{sl}/temporada-{s}/capitulo-{e}",
    "it": "/{sl}/stagione-{s}/episodio-{e}", "pt": "/{sl}/temporada-{s}/episodio-{e}",
    "nl": "/{sl}/seizoen-{s}/aflevering-{e}", "pl": "/{sl}/sezon-{s}/odcinek-{e}",
    "tr": "/{sl}/sezon-{s}/bolum-{e}", "ru": "/{sl}/sezon-{s}/seriya-{e}", "ja": "/{sl}/s{s}/ep{e}",
    "sv": "/{sl}/sasong-{s}/avsnitt-{e}", "sxe": "/{sl}/s{S}e{E}", "x": "/{sl}/{s}x{E}",
    "q": "/{sl}/watch?season={s}&ep={e}", "opaque": "/watch/{k}", "path": "/show/{sl}/{s}/{e}",
    "slug": "/{sl}-s{s}-e{e}-{t}", "abs": "/{sl}/episode-{e}",
}
CASES = []


def esc(s):
    return _h.escape(str(s), quote=True)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def name_of(i):
    return f"The {ADJ[i % 20]} {NOUN[(i * 7 + 3 + i // 20) % 20]}"


def title(i, s, n):
    k = int(n * 2) + s * 13
    return f"{TA[(k + i) % 16]} {TB[(k * 3 + i) % 16]}"


def nf(n):
    return str(n)


def pn(e, pad=False):
    if isinstance(e, float):
        return str(e).replace(".", "-")
    return f"{e:02d}" if pad else str(e)


def path(st, sl, s, e, t, k):
    return ST[st].format(sl=sl, s=s, S=f"{s:02d}", e=pn(e), E=pn(e, 1), t=slugify(t), k=k)


def home(st, sl):
    return {"de": "/serie/", "path": "/show/", "opaque": "/series/"}.get(st, "/") + sl


def rg(n, skip=(), extra=()):
    return sorted([x for x in range(1, n + 1) if x not in skip] + list(extra))


def epw(l, n):
    w = LG[l][0]
    return w.format(n=n) if "{n}" in w else f"{w} {n}"


def sw(l, s, ova=False):
    if s == 0:
        return "OVA" if ova else LG[l][2]
    w = LG[l][1]
    return w.format(n=s) if "{n}" in w else f"{w} {s}"


def label(l, fmt, n, t):
    d = nf(n)
    return {"ep_dash": f"{epw(l, d)} - {t}", "num_dot": f"{d}. {t}", "word_colon": f"{epw(l, d)}: {t}",
            "E": f"E{d:0>2} {t}", "Ep": f"Ep. {d} {t}", "hash": f"#{d} {t}", "pad": f"{d:0>2} {t}",
            "title_only": t, "num_only": d}[fmt]


def mkeps(i, st, sl, seasons, base="", k0=48000):
    k, out = k0, {}
    for s in sorted(seasons):
        v = seasons[s]
        nums = list(range(1, v + 1)) if isinstance(v, int) else v
        out[s] = []
        for n in nums:
            k += 7
            t = title(i, s, n)
            p = path(st, sl, s, n, t, k)
            out[s].append(dict(s=s, n=n, t=t, path=p, href=base + p, url=D + p))
    return out


def lnk(e, txt, cls=""):
    return f'<a{cls} href="{esc(e["href"])}">{txt}</a>'


def it_li(eps, l, f):
    return '<ul class="eps">' + "".join(f"<li>{lnk(e, label(l, f, e['n'], e['t']))}</li>" for e in eps) + "</ul>"


def it_ol(eps, l, f):
    return '<ol class="episodes">' + "".join(f"<li>{lnk(e, e['t'])}</li>" for e in eps) + "</ol>"


def it_table(eps, l, f):
    rows = "".join(f'<tr><td class="n">{nf(e["n"])}</td><td>{lnk(e, e["t"])}</td><td>2021-03-{int(e["n"]) % 28 + 1:02d}</td></tr>' for e in eps)
    return f"<table class=\"episodes\"><thead><tr><th>#</th><th>Title</th><th>Aired</th></tr></thead><tbody>{rows}</tbody></table>"


def it_dl(eps, l, f):
    return "<dl>" + "".join(f"<dt>{epw(l, nf(e['n']))}</dt><dd>{lnk(e, e['t'])}</dd>" for e in eps) + "</dl>"


def it_card(eps, l, f):
    return '<div class="cards">' + "".join(
        f'<div class="card">{lnk(e, "<img src=\"/img/" + slugify(e["t"]) + ".jpg\" alt=\"" + esc(label(l, "ep_dash", e["n"], e["t"])) + "\" loading=\"lazy\">")}'
        f'<div class="body"><span class="badge">E{nf(e["n"]):0>2}</span><h4>{lnk(e, e["t"])}</h4><p>A new story unfolds.</p></div></div>'
        for e in eps) + "</div>"


def it_span(eps, l, f):
    return "<ul>" + "".join(f'<li>{lnk(e, "<span class=\"num\">" + nf(e["n"]) + "</span><span class=\"title\">" + e["t"] + "</span>")}</li>' for e in eps) + "</ul>"


def it_grid(eps, l, f):
    return '<div class="ep-grid">' + "".join(lnk(e, nf(e["n"]), ' class="ep-btn"').replace("<a ", f'<a title="{esc(e["t"])}" ', 1) for e in eps) + "</div>"


def it_dup(eps, l, f):
    return "<ul>" + "".join(f'<li>{lnk(e, "<img src=\"/img/p.jpg\" alt=\"\">")}{lnk(e, label(l, f, e["n"], e["t"]))}</li>' for e in eps) + "</ul>"


def it_dual(eps, l, f):
    x = it_li(eps, l, f)
    return f'<div class="d-none d-md-block">{x}</div><div class="d-md-none">{x}</div>'


def it_data(eps, l, f):
    return "<ul>" + "".join(f'<li data-season="{e["s"]}" data-episode="{nf(e["n"])}">{lnk(e, label(l, f, e["n"], e["t"]))}</li>' for e in eps) + "</ul>"


def it_rows(eps, l, f):
    return "".join(f'<div class="row"><div class="c1">{nf(e["n"]):0>2}</div><div class="c2">{lnk(e, e["t"])}</div><div class="c3">24 min</div></div>' for e in eps)


ITEM = {"li": it_li, "ol": it_ol, "table": it_table, "dl": it_dl, "card": it_card, "span": it_span, "grid": it_grid,
        "dup": it_dup, "dual": it_dual, "data": it_data, "rows": it_rows}


def hd(tag, cnt=False):
    def f(secs, it, l, fm, ova):
        o = []
        for s, eps in secs:
            t = sw(l, s, ova) + (f" · {len(eps)} episodes" if cnt else "")
            h = {"strong": f"<p><strong>{t}</strong></p>", "div": f'<div class="season-head">{t}</div>'}.get(tag, f"<{tag}>{t}</{tag}>")
            b = h + it(eps, l, fm)
            o.append(f'<section class="season">{b}</section>' if tag in ("h3", "div") else b)
        return "".join(o)
    return f


def tabs(dt):
    def f(secs, it, l, fm, ova):
        bt, pn_ = "", ""
        for j, (s, eps) in enumerate(secs):
            on, hid = ("true", "") if j == 0 else ("false", " hidden")
            if dt:
                bt += f'<button class="tab{" active" if j == 0 else ""}" data-target="#season-{s}">{sw(l, s, ova)}</button>'
                pn_ += f'<div class="pane" id="season-{s}"{hid}>{it(eps, l, fm)}</div>'
            else:
                bt += f'<button role="tab" id="tab-{s}" aria-controls="pane-{s}" aria-selected="{on}">{sw(l, s, ova)}</button>'
                pn_ += f'<div role="tabpanel" id="pane-{s}" aria-labelledby="tab-{s}"{hid}>{it(eps, l, fm)}</div>'
        return f'<div class="tabs"><div class="tablist" role="tablist">{bt}</div>{pn_}</div>'
    return f


def details(secs, it, l, fm, ova):
    return "".join(f'<details{" open" if j == 0 else ""}><summary>{sw(l, s, ova)} ({len(eps)})</summary>{it(eps, l, fm)}</details>' for j, (s, eps) in enumerate(secs))


def collapse(secs, it, l, fm, ova):
    return "".join(f'<button class="accordion-btn" data-bs-toggle="collapse" data-bs-target="#c{s}" aria-expanded="false">{sw(l, s, ova)}</button><div id="c{s}" class="collapse">{it(eps, l, fm)}</div>' for s, eps in secs)


def none(secs, it, l, fm, ova):
    return "".join(it(eps, l, fm) for s, eps in secs)


SECT = {"h2": hd("h2"), "h3": hd("h3"), "h4": hd("h4"), "strong": hd("strong"), "div": hd("div"), "h3c": hd("h3", True),
        "tabs": tabs(False), "tabsdt": tabs(True), "details": details, "collapse": collapse, "none": none}


def side(i, st, lang, noise):
    rel, lat = "", ""
    for j in range(4 * noise):
        o = name_of(200 + i + j)
        osl = slugify(o)
        eps = "".join(f'<a href="{esc(path(st, osl, 1, q, "Pilot", 90000 + j * 3 + q))}">{label(lang, "ep_dash", q, "Pilot")}</a>' for q in range(1, noise + 1))
        rel += f'<li><a href="/{osl}"><img src="/p/{osl}.jpg" alt="{o}"></a>{eps}</li>'
    for j in range(5 * noise):
        o = name_of(300 + i + j)
        t = title(i + 9, 2, 4 + j)
        lat += f'<li><a href="{esc(path(st, slugify(o), 2 + j % 3, 4 + j, t, 91000 + j))}">{o}: {label(lang, "ep_dash", 4 + j, t)}</a></li>'
    return f'<aside><section class="related"><h3>You may also like</h3><ul>{rel}</ul></section><section class="latest"><h3>Latest episodes</h3><ul>{lat}</ul></section></aside>'


def doc(i, name, body, lang="en", st="en", sl="", noise=1, extra="", head="", year=2019):
    o = f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8"><title>{esc(name)} - Watch Online</title><meta property="og:title" content="{esc(name)}">{head}</head><body>'
    if noise:
        o += '<header><nav><a href="/">Home</a><a href="/series">Series</a><a href="/movies">Movies</a><a href="/genres">Genres</a><a href="/login">Login</a></nav>'
        o += f'<nav aria-label="breadcrumb"><a href="/">Home</a> / <a href="/series">Series</a> / <a href="{home(st, sl)}">{esc(name)}</a></nav></header>'
    o += f'<main><h1>{esc(name)}</h1><span class="year">{year}</span><p class="desc">A fictional story told in many chapters.</p>{body}{extra}</main>'
    if noise:
        o += side(i, st, lang, noise)
        o += ('<footer><a href="/about">About</a><a href="/terms">Terms</a><a href="/dmca">DMCA</a><div class="share">'
              '<a href="https://social.test/share?u=https%3A%2F%2Ftv.example%2Fx">Share</a><a href="https://chirp.test/intent?text=Watch+Season+1+Episode+1">Tweet</a></div>'
              '<iframe src="https://adserve.test/banner?slot=s1e1"></iframe><a href="https://adserve.test/go/season-1/episode-1">Ad</a></footer>')
    return o + "</body></html>"


def add(id, note, start, pages, eps, name, hard=False):
    expect = {"seasons": {s: len(v) for s, v in eps.items()}, "name": name}
    CASES.append(dict(id=id, note=note, start=start, pages=pages, expect=expect, hard=hard,
                      eps={s: [e["href"] for e in v] for s, v in eps.items()}))


def neg(id, note, start, pages, hard=False):
    CASES.append(dict(id=id, note=note, start=start, pages=pages, expect=None, hard=hard, eps=None))


def secs_of(eps):
    return sorted(eps.items())


def extra_html(eps, sl):
    first = eps[min(s for s in eps if s > 0)][0]
    return (f'<div class="actions"><a class="btn" href="{esc(first["href"])}">Next episode</a><a href="/{sl}/trailer">Trailer</a>'
            f'<a href="/{sl}/season-1/recap">Recap</a><a href="https://videos.test/watch?v=trailer-2">Trailer 2</a></div>')


def show(lang, st, sect, item, fmt, seasons, noise=1, hard=False, extra=False, ova=False):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    eps = mkeps(i, st, sl, seasons, D if i % 3 == 0 else "")
    body = SECT[sect](secs_of(eps), ITEM[item], lang, fmt, ova)
    start = D + home(st, sl)
    page = doc(i, name, body, lang, st, sl, noise, extra_html(eps, sl) if extra else "")
    add(f"layout-{i:02d}-{lang}-{st}-{sect}-{item}", f"{sect} sections with {item} items, {st} urls, {fmt} labels, noise {noise}",
        start, {start: page}, eps, name, hard)


S2 = {1: 12, 2: 13}
show("en", "en", "h2", "li", "ep_dash", S2)
show("de", "de", "h3", "li", "word_colon", {1: 10, 2: 8, 3: 12})
show("fr", "fr", "h4", "li", "num_dot", {1: 6, 2: 6})
show("es", "es", "strong", "li", "hash", {1: 9, 2: 11})
show("it", "it", "div", "table", "pad", {1: 8, 2: 8, 3: 4})
show("pt", "pt", "tabs", "li", "Ep", {1: 13, 2: 13})
show("nl", "nl", "tabsdt", "card", "ep_dash", {1: 7, 2: 7})
show("pl", "pl", "details", "li", "word_colon", {1: 10, 2: 10, 3: 10})
show("tr", "tr", "collapse", "dl", "ep_dash", {1: 9, 2: 14})
show("ru", "ru", "h2", "span", "ep_dash", {1: 8, 2: 12})
show("ja", "ja", "h3", "grid", "num_only", {1: 12, 2: 12})
show("sv", "sv", "tabs", "table", "pad", {1: 10, 2: 10})
show("en", "sxe", "h2", "li", "E", {1: 10, 2: 10, 3: 6})
show("en", "x", "h3", "li", "pad", {1: 8, 2: 12})
show("en", "q", "h2", "li", "Ep", {1: 5, 2: 7, 3: 9})
show("en", "opaque", "tabs", "li", "ep_dash", S2)
show("en", "opaque", "h2", "table", "pad", {1: 10, 2: 11})
show("en", "path", "details", "card", "ep_dash", {1: 6, 2: 6, 3: 6})
show("en", "slug", "h3", "li", "title_only", {1: 8, 2: 8}, hard=True)
show("de", "sxe", "tabsdt", "li", "E", {1: 12, 2: 12})
show("fr", "x", "collapse", "span", "ep_dash", {1: 6, 2: 10})
show("es", "q", "h4", "dl", "word_colon", {1: 12, 2: 12})
show("en", "en", "h2", "dual", "ep_dash", {1: 10, 2: 10})
show("en", "en", "h3", "dup", "ep_dash", S2)
show("de", "de", "h2", "data", "word_colon", {1: 12, 2: 10})
show("it", "opaque", "details", "rows", "E", {1: 8, 2: 9})
show("pt", "path", "h3", "grid", "num_only", {1: 12, 2: 12, 3: 12})
show("nl", "q", "tabs", "card", "num_dot", {1: 10, 2: 10})
show("pl", "sxe", "h2", "ol", "title_only", {1: 13, 2: 13}, hard=True)
show("tr", "tr", "tabsdt", "table", "pad", {1: 13, 2: 13})
show("ru", "slug", "h3", "li", "num_dot", {1: 12, 2: 12})
show("ja", "ja", "tabs", "card", "ep_dash", {1: 12, 2: 12})
show("sv", "sv", "h2", "dl", "word_colon", {1: 8, 2: 10})
show("en", "en", "h2", "li", "ep_dash", {1: rg(12, skip=(5,)), 2: rg(13, skip=(1, 13))})
show("en", "en", "h2", "li", "ep_dash", {0: 3, 1: 12, 2: 13}, noise=2, extra=True)
show("de", "de", "h2", "li", "word_colon", {0: 4, 1: 10, 2: 10})
show("en", "sxe", "tabs", "li", "E", {0: 2, 1: 12, 2: 12}, ova=True)
show("fr", "fr", "h2", "li", "num_dot", {1: 24, 2: 24, 3: 24, 4: 12})
show("en", "en", "none", "li", "ep_dash", {1: 6})
show("es", "es", "h3", "table", "pad", {0: 2, 1: rg(12, skip=(7,)), 2: 13})
show("en", "en", "h2", "li", "ep_dash", S2, extra=True)
show("de", "de", "details", "li", "word_colon", {1: 10, 2: 10}, extra=True)
show("en", "en", "h3c", "li", "ep_dash", S2)
show("en", "sxe", "h2", "grid", "num_only", {1: 12, 2: 12, 3: 12})
show("it", "it", "tabs", "li", "ep_dash", {1: 12, 2: 12}, noise=2)
show("en", "opaque", "collapse", "card", "ep_dash", {1: 10, 2: 10, 3: 10})
show("en", "en", "h2", "table", "pad", S2, noise=2)
show("ru", "ru", "collapse", "li", "title_only", {1: 10, 2: 12}, hard=True)
show("en", "opaque", "h2", "ol", "title_only", S2, hard=True)
show("ja", "ja", "strong", "table", "pad", {0: 1, 1: 12, 2: 12})
show("fr", "x", "h2", "li", "E", {1: 12, 2: 12})
show("sv", "opaque", "tabsdt", "dup", "ep_dash", {1: 12, 2: 12})
show("tr", "q", "h3", "rows", "pad", {1: 13, 2: 13})
show("nl", "nl", "h2", "li", "Ep", {1: 10, 2: 10, 3: 10, 4: 10, 5: 10})
show("en", "en", "h2", "li", "ep_dash", {1: rg(13, extra=(12.5,)), 2: 12}, hard=True)


def surl(kind, sl, s):
    return {"season": f"/{sl}/season-{s}" if s else f"/{sl}/specials", "de": f"/serie/{sl}/staffel-{s}" if s else f"/serie/{sl}/filme",
            "q": f"/{sl}?season={s}", "n": f"/{sl}/{s}", "fr": f"/{sl}/saison-{s}"}[kind]


def season_nav(kind, sl, l, ss, ova=False):
    return '<nav class="season-nav">' + "".join(f'<a href="{esc(surl(kind, sl, s))}">{sw(l, s, ova)}</a>' for s in ss) + "</nav>"


def crawl(lang, st, kind, seasons, item="li", fmt="ep_dash", hard=False, ova=False):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    eps = mkeps(i, st, sl, seasons, D if i % 2 else "")
    ss = sorted(eps)
    ov = "<ul class=\"season-list\">" + "".join(
        f'<li><a href="{esc(surl(kind, sl, s))}"><img src="/img/{sl}-{s}.jpg" alt="{sw(lang, s, ova)}"></a><a href="{esc(surl(kind, sl, s))}">{sw(lang, s, ova)}</a><span>{len(eps[s])} episodes</span></li>' for s in ss) + "</ul>"
    start = D + home(st, sl) if kind not in ("q", "n") or st != "q" else D + f"/{sl}"
    if kind in ("q", "n"):
        start = D + f"/{sl}"
    pages = {start: doc(i, name, ov, lang, st, sl, 1)}
    for s in ss:
        body = season_nav(kind, sl, lang, ss, ova) + f"<h2>{sw(lang, s, ova)}</h2>" + ITEM[item](eps[s], lang, fmt)
        pages[D + surl(kind, sl, s)] = doc(i, name, body, lang, st, sl, 1)
    add(f"crawl-{i:02d}-{lang}-{kind}-{item}", f"overview links to one page per season ({len(ss)} seasons), {kind} season urls", start, pages, eps, name, hard)


crawl("en", "en", "season", {1: 12, 2: 13, 3: 8})
crawl("de", "de", "de", {1: 12, 2: 12, 3: 12, 4: 6})
crawl("en", "q", "q", {1: 10, 2: 10})
crawl("fr", "fr", "fr", {1: 8, 2: 8, 3: 8, 4: 8, 5: 8})
crawl("es", "es", "season", {1: 13, 2: 13, 3: 13}, "table", "pad")
crawl("en", "opaque", "n", {1: 10, 2: 11, 3: 12}, "li", "E")
crawl("ja", "ja", "n", {1: 12, 2: 12}, "card", "ep_dash")
crawl("en", "en", "season", {0: 3, 1: 12, 2: 12}, hard=True)
crawl("it", "it", "season", {1: 6, 2: 7}, "dl", "word_colon", hard=False)


def selpage(i, lang, st, sl, name, kind, s, ss, eps, mode):
    if kind == "urls":
        opts = "".join(f'<option value="{esc(surl("season", sl, t))}"{" selected" if t == s else ""}>{sw(lang, t)}</option>' for t in ss)
    else:
        opts = "".join(f'<option value="{t}"{" selected" if t == s else ""}>{sw(lang, t)}</option>' for t in ss)
    sel = f'<form class="season-form" method="get" action="/{sl}"><select name="season" class="season-select" onchange="this.form.submit()">{opts}</select></form>'
    if mode == "eps":
        eo = "".join(f'<option value="{esc(e["href"])}">{label(lang, "ep_dash", e["n"], e["t"])}</option>' for e in eps[s])
        return doc(i, name, sel + f'<select class="episode-select" onchange="location=this.value"><option value="">Episode</option>{eo}</select>', lang, st, sl, 1)
    return doc(i, name, sel + f"<h2>{sw(lang, s)}</h2>" + it_li(eps[s], lang, "ep_dash"), lang, st, sl, 1)


def select_case(lang, kind, seasons, mode="list", hard=False):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    eps = mkeps(i, "en", sl, seasons, D)
    ss = sorted(eps)
    pages = {}
    for s in ss:
        u = D + (surl("season", sl, s) if kind == "urls" else (f"/{sl}" if s == 1 else f"/{sl}?season={s}"))
        pages[u] = selpage(i, lang, "en", sl, name, kind, s, ss, eps, mode)
    start = D + (surl("season", sl, 1) if kind == "urls" else f"/{sl}")
    if mode == "eps" and len(ss) == 1:
        pages[start] = selpage(i, lang, "en", sl, name, kind, 1, ss, eps, mode)
    add(f"select-{i:02d}-{lang}-{kind}-{mode}", f"season dropdown ({kind}) with {mode} of the current season in the page", start, pages, eps, name, hard)


select_case("en", "urls", {1: 12, 2: 13, 3: 10})
select_case("de", "nums", {1: 8, 2: 8})
select_case("en", "urls", {1: 20})
select_case("fr", "urls", {1: 6, 2: 7}, "eps", hard=True)
select_case("en", "nums", {1: 9, 2: 9, 3: 9, 4: 9}, "list")


def paged(kind, total, per, hard=False, two=False):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    eps = mkeps(i, "en", sl, {1: total} if not two else {1: 12, 2: 13}, D)
    flat = [e for s in sorted(eps) for e in eps[s]]
    chunks = [flat[j:j + per] for j in range(0, len(flat), per)]
    pu = lambda p: D + (f"/{sl}" if p == 1 else (f"/{sl}?page={p}" if kind != "path" else f"/{sl}/page/{p}"))
    pages = {}
    for p, ch in enumerate(chunks, 1):
        secs = {}
        for e in ch:
            secs.setdefault(e["s"], []).append(e)
        body = SECT["h2"](sorted(secs.items()), it_li, "en", "ep_dash", False)
        nxt = f'<link rel="next" href="{esc(pu(p + 1))}">' if p < len(chunks) else ""
        pag = '<ul class="pagination">' + "".join(f'<li><a href="{esc(pu(q))}">{q}</a></li>' for q in range(1, len(chunks) + 1)) + "</ul>"
        if kind == "relnext" and p < len(chunks):
            pag += f'<a rel="next" class="next" href="{esc(pu(p + 1))}">Next »</a>'
        pages[pu(p)] = doc(i, name, body + pag + f"<p>Page {p} of {len(chunks)}</p>", "en", "en", sl, 1, head=nxt)
    add(f"paged-{i:02d}-{kind}", f"episode list split over {len(chunks)} pages ({kind})", pu(1), pages, eps, name, hard)


paged("relnext", 24, 12)
paged("query", 30, 10)
paged("path", 18, 9)
paged("relnext", 25, 10, hard=True, two=True)


def jq(v):
    return json.dumps(v, ensure_ascii=False)


def js(v):
    return "[" + ",".join("{" + ",".join(f"{k}:{x}" if isinstance(x, int) else f"{k}:'{x}'" for k, x in d.items()) + "}" for d in v) + "]"


def flat(eps):
    return [e for s in sorted(eps) for e in eps[s]]


def data_case(kind, lang="en", st="en", seasons=None, dom=False, hard=False, rel=False):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    seasons = seasons or S2
    eps = mkeps(i, st, sl, seasons, "" if rel else D)
    if kind == "api":
        for e in flat(eps):
            e["href"] = e["path"].lstrip("/")
    shell = '<div id="app"></div>'
    head = script = ""
    if kind in ("jsonld", "jsonld_graph"):
        if kind == "jsonld":
            ld = {"@context": "https://schema.org", "@type": "TVSeries", "name": name, "startDate": "2019-04-02",
                  "containsSeason": [{"@type": "TVSeason", "seasonNumber": s, "numberOfEpisodes": len(v),
                                      "episode": [{"@type": "TVEpisode", "episodeNumber": e["n"], "name": e["t"], "url": e["href"]} for e in v]} for s, v in sorted(eps.items())]}
        else:
            ld = {"@context": "https://schema.org", "@graph": [{"@type": "TVSeries", "name": name}] + [
                {"@type": "TVEpisode", "episodeNumber": e["n"], "name": e["t"], "url": e["href"], "partOfSeason": {"@type": "TVSeason", "seasonNumber": e["s"]}} for e in flat(eps)]}
        head = f'<script type="application/ld+json">{jq(ld)}</script>'
        if dom:
            shell = SECT["tabs"](secs_of(eps), it_li, lang, "ep_dash", False)
    elif kind == "micro":
        shell = f'<div itemscope itemtype="https://schema.org/TVSeries"><meta itemprop="name" content="{esc(name)}">' + "".join(
            f'<div itemprop="containsSeason" itemscope itemtype="https://schema.org/TVSeason"><meta itemprop="seasonNumber" content="{s}">' + "".join(
                f'<div itemprop="episode" itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="{nf(e["n"])}"><a itemprop="url" href="{esc(e["href"])}"><span itemprop="name">{e["t"]}</span></a></div>' for e in v) + "</div>"
            for s, v in sorted(eps.items())) + "</div>"
    elif kind == "next":
        nd = {"props": {"pageProps": {"show": {"title": name, "seasons": [{"number": s, "episodes": [{"number": e["n"], "title": e["t"], "href": e["href"]} for e in v]} for s, v in sorted(eps.items())]}}}, "page": "/[slug]", "buildId": "k3j2h"}
        script = f'<script id="__NEXT_DATA__" type="application/json">{jq(nd)}</script>'
    elif kind == "next_alt":
        nd = {"props": {"pageProps": {"data": {"name": name, "seasonList": [{"seasonNumber": s, "items": [{"episodeNumber": e["n"], "name": e["t"], "path": e["href"]} for e in v]} for s, v in sorted(eps.items())]}}}}
        script = f'<script id="__NEXT_DATA__" type="application/json">{jq(nd)}</script>'
    elif kind == "state":
        stt = {"series": {"name": name}, "episodesBySeason": {str(s): [{"ep": e["n"], "t": e["t"], "u": e["href"]} for e in v] for s, v in sorted(eps.items())}}
        script = f"<script>window.__INITIAL_STATE__ = {jq(stt)};window.__ready = true;</script>"
    elif kind == "const":
        script = "<script>const episodes = " + js([{"season": e["s"], "episode": e["n"], "title": e["t"], "url": e["href"]} for e in flat(eps)]) + ";\nrender(episodes);</script>"
    elif kind == "const_split":
        script = "<script>" + "".join(f"const season{s} = " + js([{"n": e["n"], "title": e["t"], "link": e["href"]} for e in v]) + ";\n" for s, v in sorted(eps.items())) + "const seasons = [season1, season2];</script>"
    elif kind == "json":
        script = '<script type="application/json" id="ep-data">' + jq([{"s": e["s"], "e": e["n"], "title": e["t"], "link": e["href"]} for e in flat(eps)]) + "</script>"
    elif kind == "attr":
        shell = f'<div id="app" data-episodes="{esc(jq([{"season": e["s"], "number": e["n"], "name": e["t"], "url": e["href"]} for e in flat(eps)]))}"></div>'
    elif kind == "li_attr":
        shell = it_data(flat(eps), lang, "ep_dash")
    elif kind == "api":
        script = '<script type="application/json" data-api="episodes">' + jq({"data": [{"id": 1000 + j, "season_number": e["s"], "episode_number": e["n"], "name": e["t"], "path": e["href"]} for j, e in enumerate(flat(eps))], "meta": {"total": len(flat(eps))}}) + "</script>"
    start = D + home(st, sl)
    page = doc(i, name, shell + script, lang, st, sl, 1, head=head)
    add(f"data-{i:02d}-{kind}{'-dom' if dom else ''}{'-rel' if rel else ''}", f"embedded {kind} data, urls {'relative' if rel else 'absolute'}", start, {start: page}, eps, name, hard)


data_case("jsonld")
data_case("jsonld", dom=True, st="sxe", seasons={1: 8, 2: 8, 3: 8})
data_case("jsonld", rel=True, st="opaque")
data_case("jsonld_graph", hard=True)
data_case("micro")
data_case("micro", lang="de", st="de", seasons={1: 10, 2: 10, 3: 10}, rel=True)
data_case("next")
data_case("next_alt", st="opaque", rel=True)
data_case("state", hard=True)
data_case("const", st="q")
data_case("const_split", hard=True)
data_case("json", lang="fr", st="fr")
data_case("attr")
data_case("li_attr", st="sxe", seasons={1: 12, 2: 12, 3: 12})
data_case("api", st="opaque", rel=True, hard=True)


def hash_case(kind, hard=True):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    seasons = {1: 12} if kind == "single" else {1: 10, 2: 12}
    eps = mkeps(i, "en", sl, seasons, "")
    for e in flat(eps):
        e["href"] = f"#ep{e['n']}" if kind == "single" else (f"/stream/{sl}-{e['s']}-{e['n']}" if kind == "button" else f"#s{e['s']}e{e['n']}")
    if kind == "button":
        it = lambda v, l, f: "".join(f'<button class="ep" data-episode="{e["n"]}" data-src="{e["href"]}">E{e["n"]}</button>' for e in v)
    else:
        it = lambda v, l, f: "<ul>" + "".join(f'<li><a href="{e["href"]}" data-season="{e["s"]}" data-episode="{e["n"]}">{label("en", "ep_dash", e["n"], e["t"])}</a></li>' for e in v) + "</ul>"
    body = SECT["tabs" if kind != "single" else "none"](secs_of(eps), it, "en", "ep_dash", False)
    start = D + home("en", sl)
    add(f"hash-{i:02d}-{kind}", f"single page app navigation by {kind}", start, {start: doc(i, name, body, "en", "en", sl, 1)}, eps, name, hard)


hash_case("single")
hash_case("multi")
hash_case("button")


def absolute(item, total, hard=False, lang="en"):
    i = len(CASES)
    name = name_of(i)
    sl = slugify(name)
    eps = mkeps(i, "abs", sl, {1: total}, "" if i % 2 else D)
    body = f"<h2>All episodes</h2>" + ITEM[item](eps[1], lang, "ep_dash")
    start = D + "/" + sl
    add(f"absolute-{i:02d}-{item}-{total}", f"absolute numbering 1..{total}, no seasons", start, {start: doc(i, name, body, lang, "abs", sl, 1)}, eps, name, hard)


absolute("li", 80)
absolute("grid", 80, hard=True)
absolute("table", 52, lang="ja")


def pg(title, body, lang="en"):
    return (f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8"><title>{esc(title)}</title></head><body>'
            f'<header><nav><a href="/">Home</a><a href="/about">About</a><a href="/contact">Contact</a></nav></header><main><h1>{esc(title)}</h1>{body}</main>'
            '<footer><a href="/terms">Terms</a><a href="/privacy">Privacy</a></footer></body></html>')


def ul(items):
    return "<ul>" + "".join(f'<li><a href="{esc(h)}">{esc(t)}</a></li>' for h, t in items) + "</ul>"


def one(id, note, path_, body, title="Page", extra=None, hard=False):
    u = D + path_
    pages = {u: pg(title, body)}
    pages.update(extra or {})
    neg(id, note, u, pages, hard)


def N(i):
    return name_of(400 + i)


n0 = N(0)
sl0 = slugify(n0)
one("neg-movie", "single movie page", f"/movie/{sl0}", f'<p>{n0}: a feature film, 118 minutes.</p><a class="btn" href="/movie/{sl0}/play">Play</a><a href="/movie/{sl0}/trailer">Trailer</a>' + ul([(f"/movie/{slugify(N(j))}", N(j)) for j in range(1, 7)]), n0)
one("neg-episode-page", "single episode page with previous and next links", f"/{sl0}/season-2/episode-5",
    f'<div class="player"></div><p>Season 2, Episode 5</p><a href="/{sl0}/season-2/episode-4">Previous</a><a href="/{sl0}/season-2/episode-6">Next</a><a href="/{sl0}">All episodes</a>', f"{n0} S2E5")
one("neg-episode-page-siblings", "episode page whose prev/next pages exist", f"/{sl0}/s02e05", '<a href="/' + sl0 + '/s02e04">prev</a><a href="/' + sl0 + '/s02e06">next</a>', "S2E5",
    {D + f"/{sl0}/s02e04": pg("S2E4", "<a href='/%s/s02e05'>next</a>" % sl0), D + f"/{sl0}/s02e06": pg("S2E6", "<a href='/%s/s02e05'>prev</a>" % sl0)})
blog = {D + f"/blog/page/{p}": pg(f"Blog page {p}", ul([(f"/blog/post-{p * 10 + j}", f"Notes on gardening, part {p * 10 + j}") for j in range(10)]) + ul([(f"/blog/page/{q}", str(q)) for q in (1, 2, 3)])) for p in (2, 3)}
one("neg-blog-pages", "blog with /page/N pagination", "/blog", ul([(f"/blog/post-{j}", f"Notes on gardening, part {j}") for j in range(10)]) + ul([(f"/blog/page/{q}", str(q)) for q in (1, 2, 3)]) + '<a rel="next" href="/blog/page/2">Older</a>', "Blog", blog)
one("neg-forum", "forum thread list", "/forum", "<table>" + "".join(f'<tr><td><a href="/forum/thread/{4100 + j}">Re: How do I fix my kettle {j}?</a></td><td>{j * 3} replies</td></tr>' for j in range(25)) + "</table>" + ul([("/forum?page=2", "2"), ("/forum?page=3", "3")]), "Forum")
one("neg-catalogue-parts", "product catalogue with Part 1..12 items", "/shop/pipes", ul([(f"/shop/pipe-part-{j}", f"Copper pipe, Part {j}") for j in range(1, 13)]) + "<p>Free shipping over 50.</p>", "Pipes")
one("neg-gallery", "photo gallery 1..24", "/gallery/harvest", "".join(f'<a href="/gallery/harvest/photo-{j}"><img src="/img/h{j}.jpg" alt="Photo {j}"></a>' for j in range(1, 25)), "Harvest photos")
one("neg-calendar", "calendar archive by month", "/archive/2022", ul([(f"/archive/2022/{j:02d}", m) for j, m in enumerate("January February March April May June July August September October November December".split(), 1)]), "Archive 2022")
one("neg-book-chapters", "chapter list of a book", "/books/the-long-road", ul([(f"/books/the-long-road/chapter-{j}", f"Chapter {j}") for j in range(1, 31)]), "The Long Road")
one("neg-sitemap", "sitemap-like list of numbered articles", "/sitemap", ul([(f"/articles/{j}", f"Article {j}: tips and tricks") for j in range(1, 60)]), "Sitemap")
one("neg-search", "search results mentioning episodes", "/search?q=episode+5", ul([(f"/news/{j}", t) for j, t in enumerate([f"{N(1)} season 2 episode 4 recap", f"{N(2)} episode 5 review", f"{N(3)} season 1 episode 1 reaction", "Best episode 5 moments"] * 3)]) + "<p>Page 1 of 7</p>", "Search results")
yrs = {D + f"/news/{y}": pg(f"News {y}", ul([(f"/news/{y}/story-{j}", f"Story {j}") for j in range(1, 6)])) for y in range(2019, 2025)}
one("neg-news-archive", "news archive 2019..2024", "/news", ul([(f"/news/{y}", str(y)) for y in range(2019, 2025)]), "News", yrs)
one("neg-top10", "top 10 episodes listicle linking to unrelated pages", "/lists/best-episodes", "".join(f'<h2>{j}. "{title(7, 1, j)}" (Season {1 + j % 3}, Episode {j + 2})</h2><p>Great stuff. <a href="/reviews/review-{j}">Read the review</a></p>' for j in range(1, 11)), "10 best episodes of " + N(4))
one("neg-season-links-dead", "season links only, no episode pages loadable", f"/{sl0}", ul([(f"/{sl0}/season-{j}", f"Season {j}") for j in range(1, 5)]), n0)
neg("neg-empty", "empty page", D + "/empty", {D + "/empty": ""})
one("neg-login", "login page", "/login", '<form method="post"><input name="user"><input name="pass" type="password"><button>Sign in</button></form><a href="/register">Register</a>', "Sign in")
neg("neg-404", "404 body", D + "/gone", {D + "/gone": pg("404 Not Found", "<p>The page you requested does not exist.</p><a href='/'>Back home</a>")})
one("neg-homepage-rows", "homepage with many shows, one episode link each", "/", "".join(f'<h3>Row {r}</h3>' + ul([(f"/{slugify(N(10 + r * 5 + j))}/season-1/episode-1", f"{N(10 + r * 5 + j)} - Episode 1") for j in range(5)]) for r in range(1, 4)), "Welcome")
one("neg-movie-franchise", "movie franchise parts", f"/franchise/{sl0}", ul([(f"/movie/{sl0}-part-{j}", f"{n0} Part {j}") for j in range(1, 6)]), n0 + " collection")
one("neg-album-tracks", "music album track list", "/albums/salt-and-tide", ul([(f"/tracks/salt-{j}", f"Track {j}") for j in range(1, 15)]), "Salt and Tide")
one("neg-recipe-steps", "recipe steps", "/recipes/bread", "<ol>" + "".join(f'<li id="step{j}">Step {j}: knead the dough.</li>' for j in range(1, 11)) + "</ol>" + "".join(f'<a href="#step{j}">{j}</a>' for j in range(1, 11)), "Bread")
one("neg-faq", "numbered faq", "/faq", "".join(f'<h3 id="q{j}"><a href="#q{j}">{j}. Question number {j}</a></h3><p>Answer.</p>' for j in range(1, 16)), "FAQ")
one("neg-changelog", "release changelog", "/changelog", ul([(f"/releases/v1.{j}", f"Version 1.{j}") for j in range(1, 13)]), "Changelog")
one("neg-filmography", "actor filmography by year", "/people/jan-dorn", ul([(f"/{slugify(N(20 + j))}/season-1/episode-1", f"{2010 + j}: {N(20 + j)} (guest, 1 episode)") for j in range(10)]), "Jan Dorn")
one("neg-tv-guide", "tv guide with episodes of many shows", "/guide", "<table>" + "".join(f'<tr><td>{18 + j // 4}:{(j % 4) * 15:02d}</td><td><a href="/{slugify(N(30 + j))}/s0{1 + j % 3}e0{1 + j % 5}">{N(30 + j)} S0{1 + j % 3}E0{1 + j % 5}</a></td></tr>' for j in range(16)) + "</table>", "Tonight")
one("neg-shop-pages", "shop listing with page parameter", "/shop?page=1", ul([(f"/shop/item-{j}", f"Lamp model {j}") for j in range(1, 11)]) + ul([(f"/shop?page={q}", str(q)) for q in range(1, 10)]), "Lamps", {D + f"/shop?page={q}": pg("Lamps", ul([(f"/shop/item-{q * 10 + j}", f"Lamp model {q * 10 + j}") for j in range(10)])) for q in range(2, 10)})
one("neg-jobs", "job board", "/jobs", ul([(f"/jobs/{100 + j}", f"Technician wanted, position {j}") for j in range(1, 21)]), "Jobs")
one("neg-reports", "quarterly report archive", "/reports", "<table>" + "".join(f'<tr><td>{y}</td>' + "".join(f'<td><a href="/reports/{y}-q{q}.pdf">Q{q}</a></td>' for q in range(1, 5)) + "</tr>" for y in range(2019, 2025)) + "</table>", "Reports")
one("neg-tags", "tag cloud", "/tags", ul([(f"/tag/topic-{j}", f"topic {j}") for j in range(1, 40)]), "Tags")
one("neg-comments", "numbered comment pages", "/post/77/comments", ul([(f"/post/77/comments?page={q}", f"Page {q}") for q in range(1, 9)]) + "".join(f"<p>Comment {j}</p>" for j in range(1, 20)), "Comments")
one("neg-fixtures", "sports fixtures by matchday", "/league/2023", ul([(f"/league/2023/matchday-{j}", f"Matchday {j}") for j in range(1, 39)]), "League 2023")
one("neg-season-tickets", "season ticket product tiers", "/tickets", "<h2>Season tickets</h2>" + ul([(f"/tickets/tier-{j}", f"Tier {j}") for j in range(1, 5)]) + "<h2>Single games</h2>" + ul([(f"/tickets/game-{j}", f"Game {j}") for j in range(1, 11)]), "Tickets")
one("neg-seasonal-anime", "seasonal anime chart listing different shows", "/charts/spring", "".join(f'<h2>{d}</h2>' + ul([(f"/{slugify(N(50 + k * 6 + j))}", N(50 + k * 6 + j)) for j in range(6)]) for k, d in enumerate(["Spring 2024", "Summer 2024", "Autumn 2024"])), "Seasonal chart")
one("neg-episode-page-related", "episode page with related episodes of other shows", f"/{sl0}/season-1/episode-3", f"<p>{n0} S1E3</p>" + ul([(f"/{slugify(N(60 + j))}/season-1/episode-{j + 1}", f"{N(60 + j)} Episode {j + 1}") for j in range(8)]), "Watch")
one("neg-wizard-steps", "checkout wizard with numbered steps", "/checkout/step-1", ul([(f"/checkout/step-{j}", f"Step {j}") for j in range(1, 6)]), "Checkout", {D + f"/checkout/step-{j}": pg(f"Step {j}", "<p>form</p>") for j in range(2, 6)})
one("neg-lectures", "lecture slide decks", "/slides", ul([(f"/slides/week-{j}.pdf", f"Week {j} slides") for j in range(1, 14)]), "Slides")
one("neg-playlist-ids", "video playlist of unrelated clips", "/playlist/9", ul([(f"/watch/{73000 + j * 17}", f"Clip {j}: {title(3, 1, j)}") for j in range(1, 16)]), "Mixed clips")
