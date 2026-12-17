import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze

BASE = "https://tv.example/show/little-show"


def page(body, title="Little Show - Stream anschauen", h1="Little Show"):
    heading = f"<h1>{h1}</h1>" if h1 else ""
    return f"<html><head><title>{title}</title></head><body>{heading}{body}</body></html>"


def links(season, count, style="staffel-{s}/episode-{e}", prefix=BASE, titles=None):
    out = []
    for e in range(1, count + 1):
        href = f"{prefix}/" + style.format(s=season, e=e)
        label = titles[e - 1] if titles else f"Episode {e}"
        out.append(f'<li><a href="{href}">{label}</a></li>')
    return "<ul>" + "".join(out) + "</ul>"


def stub(pages):
    calls = []

    def fetch(url, referer=None):
        calls.append(url)
        if url not in pages:
            raise OSError("not found")
        return url, pages[url]

    fetch.calls = calls
    return fetch


def counts(show):
    return {n: len(v) for n, v in show["seasons"].items()}


class FlatListTest(unittest.TestCase):
    def test_all_seasons_on_one_page_with_numbered_urls(self):
        body = "<h2>Staffel 1</h2>" + links(1, 12) + "<h2>Staffel 2</h2>" + links(2, 13)
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 12, 2: 13})
        self.assertEqual(analyze.totals(show), (2, 25))
        self.assertEqual(show["warnings"], [])

    def test_english_urls(self):
        body = links(1, 3, "season-{s}/episode-{e}") + links(2, 3, "season-{s}/episode-{e}")
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3, 2: 3})

    def test_season_and_episode_as_path_segments(self):
        body = links(1, 3, "season/{s}/episode/{e}") + links(3, 3, "season/{s}/episode/{e}")
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3, 3: 3})
        self.assertTrue(any("missing between" in w for w in show["warnings"]))

    def test_s01e02_urls(self):
        body = links(1, 3, "watch-s{s:02d}e{e:02d}") + links(2, 3, "watch-s{s:02d}e{e:02d}")
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3, 2: 3})

    def test_1x02_urls(self):
        body = links(1, 3, "{s}x{e:02d}") + links(2, 3, "{s}x{e:02d}")
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3, 2: 3})

    def test_german_folge_urls(self):
        body = links(1, 3, "staffel-{s}/folge-{e}")
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_query_string_urls(self):
        body = "".join(f'<a href="{BASE}?season=1&amp;episode={e}">E{e}</a>' for e in range(1, 4))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_relative_links_are_made_absolute(self):
        body = "".join(f'<a href="/show/little-show/staffel-1/episode-{e}">x</a>' for e in range(1, 4))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(show["seasons"][1][0]["url"], "https://tv.example/show/little-show/staffel-1/episode-1")

    def test_titles_lose_their_number_prefix(self):
        body = links(1, 3, titles=["Episode 1 - Pilot", "2. Second Day", "Folge 3: Third Wave"])
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual([e["title"] for e in show["seasons"][1]], ["Pilot", "Second Day", "Third Wave"])

    def test_plain_episode_labels_give_no_title(self):
        show = analyze.discover(stub({BASE: page(links(1, 3))}), BASE)
        self.assertEqual([e["title"] for e in show["seasons"][1]], ["", "", ""])

    def test_episodes_are_sorted_and_deduplicated(self):
        anchors = [f'<a href="{BASE}/staffel-1/episode-{e}">Episode {e}</a>' for e in (3, 1, 2)]
        body = "".join(anchors) + f'<a href="{BASE}/staffel-1/episode-2">again</a>'
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual([e["episode"] for e in show["seasons"][1]], [1, 2, 3])


class OverviewTest(unittest.TestCase):
    def pages(self):
        overview = page(
            "".join(f'<a href="{BASE}/staffel-{n}">Staffel {n}</a>' for n in (1, 2))
            + f'<a href="{BASE}/staffel-1">Staffel 1</a>'
        )
        return {
            BASE: overview,
            f"{BASE}/staffel-1": page(links(1, 4)),
            f"{BASE}/staffel-2": page(links(2, 5)),
        }

    def test_season_pages_are_followed(self):
        fetch = stub(self.pages())
        show = analyze.discover(fetch, BASE)
        self.assertEqual(counts(show), {1: 4, 2: 5})
        self.assertEqual(show["pages"], 3)
        self.assertEqual(sorted(set(fetch.calls)), sorted([BASE, f"{BASE}/staffel-1", f"{BASE}/staffel-2"]))

    def test_each_season_page_is_fetched_once(self):
        fetch = stub(self.pages())
        analyze.discover(fetch, BASE)
        self.assertEqual(len(fetch.calls), 3)

    def test_a_failing_season_page_is_reported_not_fatal(self):
        pages = self.pages()
        del pages[f"{BASE}/staffel-2"]
        show = analyze.discover(stub(pages), BASE)
        self.assertEqual(counts(show), {1: 4})
        self.assertIn("the page of season 2 could not be loaded", show["warnings"])

    def test_season_pages_without_season_in_their_episode_links(self):
        pages = {
            BASE: page(f'<a href="{BASE}/staffel-1">Staffel 1</a>'),
            f"{BASE}/staffel-1": page(links(1, 3, "episode-{e}")),
        }
        show = analyze.discover(stub(pages), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_specials_page_becomes_season_zero(self):
        pages = {
            BASE: page(f'<a href="{BASE}/staffel-1">Staffel 1</a><a href="{BASE}/filme">Filme</a>'),
            f"{BASE}/staffel-1": page(links(1, 3)),
            f"{BASE}/filme": page("".join(f'<a href="{BASE}/filme/film-{n}">Film {n}</a>' for n in (1, 2))),
        }
        show = analyze.discover(stub(pages), BASE)
        self.assertEqual(counts(show), {0: 2, 1: 3})

    def test_page_limit_is_respected(self):
        n = analyze.MAX_PAGES + 10
        pages = {BASE: page("".join(f'<a href="{BASE}/staffel-{i}">Staffel {i}</a>' for i in range(1, n + 1)))}
        for i in range(1, n + 1):
            pages[f"{BASE}/staffel-{i}"] = page(links(i % 90 + 1, 2, "staffel-" + str(i) + "/episode-{e}"))
        fetch = stub(pages)
        show = analyze.discover(fetch, BASE)
        self.assertLessEqual(len(fetch.calls), analyze.MAX_PAGES)
        self.assertTrue(any("stopped after" in w for w in show["warnings"]))

    def test_a_season_page_with_hosters_is_not_scanned(self):
        pages = {BASE: page(f'<a href="{BASE}/staffel-1">Staffel 1</a>'), f"{BASE}/staffel-1": '<div class="provider-row"></div>' + links(1, 3)}
        self.assertIsNone(analyze.discover(stub(pages), BASE))


class HeadingTest(unittest.TestCase):
    def test_numbers_under_season_headings(self):
        body = (
            "<h3>Season 1</h3>" + "".join(f'<a href="/watch/{100 + e}">Episode {e}</a>' for e in range(1, 4))
            + "<h3>Season 2</h3>" + "".join(f'<a href="/watch/{200 + e}">Episode {e}</a>' for e in range(1, 3))
        )
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3, 2: 2})
        self.assertTrue(show["warnings"][0].startswith("the episode links are outside"))

    def test_bare_numbers_under_a_heading(self):
        body = "<h3>Staffel 1</h3>" + "".join(f'<a href="{BASE}/play/{900 + e}">{e}</a>' for e in range(1, 4))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_episodes_without_any_season_are_assumed_season_one(self):
        body = links(0, 0) + "".join(f'<a href="{BASE}/episode-{e}">Episode {e}</a>' for e in range(1, 4))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})
        self.assertTrue(any("season 1 was assumed" in w for w in show["warnings"]))


class StructuredTest(unittest.TestCase):
    def test_marked_up_seasons_win(self):
        body = (
            '<span class="series-year">2020</span>'
            '<div class="season" data-season="1"><ul><li><a class="episode" data-ep="1" href="/a/1">Pilot</a></li><li><a class="episode" data-ep="2" href="/a/2">Two</a></li></ul></div>'
            '<div class="season" data-season="2"><ul><li><a class="episode" data-ep="1" href="/a/3">Return</a></li></ul></div>'
        )
        show = analyze.discover(stub({BASE: page(body, h1="")}), BASE)
        self.assertEqual(counts(show), {1: 2, 2: 1})
        self.assertEqual(show["year"], 2020)
        self.assertIn("markup", show["method"])


class RejectionTest(unittest.TestCase):
    def test_a_playable_page_is_not_a_series(self):
        body = '<div class="provider-row"><button data-p="x" aria-label="VOE"></button></div>' + links(1, 5)
        self.assertIsNone(analyze.discover(stub({BASE: page(body)}), BASE))

    def test_a_page_without_episodes(self):
        self.assertIsNone(analyze.discover(stub({BASE: page("<p>hello</p><a href='/about'>About</a>")}), BASE))

    def test_other_sites_are_ignored(self):
        body = "".join(f'<a href="https://ads.example/show/little-show/staffel-1/episode-{e}">x</a>' for e in range(1, 5))
        self.assertIsNone(analyze.discover(stub({BASE: page(body)}), BASE))

    def test_unsafe_schemes_are_ignored(self):
        body = '<a href="javascript:play(1)">Episode 1</a><a href="mailto:a@b.c">Episode 2</a>' + links(1, 3)
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_a_single_link_is_not_enough(self):
        self.assertIsNone(analyze.discover(stub({BASE: page(links(1, 1))}), BASE))

    def test_absurd_numbers_are_dropped(self):
        body = links(1, 3) + f'<a href="{BASE}/staffel-1/episode-99999">x</a><a href="{BASE}/staffel-500/episode-1">x</a>'
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_episode_zero_is_dropped_outside_specials(self):
        body = links(1, 3) + f'<a href="{BASE}/staffel-1/episode-0">x</a>'
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertEqual(counts(show), {1: 3})

    def test_broken_html_does_not_crash(self):
        analyze.discover(stub({BASE: "<a href=<<<>>>"}), BASE)
        analyze.discover(stub({BASE: ""}), BASE)
        analyze.discover(stub({BASE: "\x00\x01<a href='" + BASE + "/staffel-1/episode-1'>"}), BASE)


class WarningTest(unittest.TestCase):
    def test_gaps_are_named(self):
        body = "".join(f'<a href="{BASE}/staffel-1/episode-{e}">x</a>' for e in (1, 2, 5, 6))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertIn("Season 1 has gaps: E3, E4 missing", show["warnings"])

    def test_late_start_is_named(self):
        body = "".join(f'<a href="{BASE}/staffel-1/episode-{e}">x</a>' for e in (4, 5, 6))
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertIn("Season 1 starts at episode 4", show["warnings"])

    def test_missing_season_is_named(self):
        body = links(1, 3) + links(3, 2)
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertIn("seasons 2 to 2 are missing between season 1 and 3", show["warnings"])

    def test_clean_series_has_no_warnings(self):
        show = analyze.discover(stub({BASE: page(links(1, 6) + links(2, 6))}), BASE)
        self.assertEqual(show["warnings"], [])


class MetadataTest(unittest.TestCase):
    def test_name_and_year_from_the_heading(self):
        show = analyze.discover(stub({BASE: page(links(1, 3), h1="Little Show (2020)")}), BASE)
        self.assertEqual((show["name"], show["year"]), ("Little Show", 2020))

    def test_name_from_the_title_when_there_is_no_heading(self):
        show = analyze.discover(stub({BASE: page(links(1, 3), title="Little Show (2020) - Stream anschauen", h1="")}), BASE)
        self.assertEqual((show["name"], show["year"]), ("Little Show", 2020))

    def test_unknown_name_has_a_fallback(self):
        show = analyze.discover(stub({BASE: "<html><body>" + links(1, 3) + "</body></html>"}), BASE)
        self.assertEqual(show["name"], "Unknown Series")

    def test_entities_in_the_name(self):
        show = analyze.discover(stub({BASE: page(links(1, 3), h1="Tom &amp; Jerry")}), BASE)
        self.assertEqual(show["name"], "Tom & Jerry")


class SummaryTest(unittest.TestCase):
    def test_totals_and_season_lines(self):
        show = analyze.discover(stub({BASE: page(links(1, 12) + links(2, 13))}), BASE)
        self.assertEqual(analyze.totals(show), (2, 25))
        self.assertEqual(analyze.season_lines(show), ["Season 1: 12 episodes (E1-12)", "Season 2: 13 episodes (E1-13)"])

    def test_single_episode_season_line(self):
        show = {"seasons": {1: [{"episode": 4, "title": "", "url": "u"}]}}
        self.assertEqual(analyze.season_lines(show), ["Season 1: 1 episode (E4)"])

    def test_specials_label(self):
        show = {"seasons": {0: [{"episode": 1, "title": "", "url": "u"}, {"episode": 2, "title": "", "url": "u"}]}}
        self.assertEqual(analyze.season_lines(show), ["Specials: 2 episodes (E1-2)"])


class SpeedTest(unittest.TestCase):
    def test_a_long_series_is_analysed_quickly(self):
        body = "".join(links(s, 60) for s in range(1, 11))
        start = time.time()
        show = analyze.discover(stub({BASE: page(body)}), BASE)
        self.assertLess(time.time() - start, 2.0)
        self.assertEqual(analyze.totals(show), (10, 600))


class ClassifyTest(unittest.TestCase):
    def test_href_shapes(self):
        cases = {
            "/a/staffel-2/episode-7": (2, 7),
            "/a/season-1": (1, None),
            "/a/episode-3": (None, 3),
            "/a/s03e04": (3, 4),
            "/a/film-2": (0, 2),
            "/a/about": (None, None),
        }
        for href, want in cases.items():
            self.assertEqual(analyze.classify_href(href), want, href)


if __name__ == "__main__":
    unittest.main()
