import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import embedded

BASE = "https://tv.example/show/aurora-falls"


def ld(obj):
    return '<script type="application/ld+json">%s</script>' % json.dumps(obj)


def js(text):
    return "<script>%s</script>" % text


def blob(obj):
    return '<script type="application/json">%s</script>' % json.dumps(obj)


def doc(*parts):
    return "<html><head></head><body>%s</body></html>" % "".join(parts)


def find(result, season, episode):
    for e in result["episodes"]:
        if e["season"] == season and e["episode"] == episode:
            return e
    return None


class ResultShape(unittest.TestCase):
    def test_empty_page_has_all_keys(self):
        r = embedded.extract("", BASE)
        self.assertEqual(
            r, {"episodes": [], "season_links": {}, "name": None, "year": None, "sources": []}
        )

    def test_plain_html_has_no_results(self):
        r = embedded.extract(doc("<h1>Hello</h1><p>nothing</p>"), BASE)
        self.assertEqual(r["episodes"], [])
        self.assertEqual(r["sources"], [])

    def test_non_string_input(self):
        for bad in (None, 5, [], {}):
            self.assertEqual(embedded.extract(bad, BASE)["episodes"], [])

    def test_bytes_input_is_decoded(self):
        page = doc(ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "Pilot", "url": "/e1"})).encode()
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_none_base_url(self):
        page = doc(ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "Pilot", "url": "/e1"}))
        r = embedded.extract(page, None)
        self.assertEqual(r["episodes"][0]["url"], "/e1")

    def test_oversized_page_ignored(self):
        page = doc(ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "Pilot"})) + "x" * (3 * 1024 * 1024)
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])


class JsonLd(unittest.TestCase):
    def series(self):
        return {
            "@context": "https://schema.org",
            "@type": "TVSeries",
            "name": "Aurora Falls",
            "startDate": "2019-04-01",
            "containsSeason": [
                {
                    "@type": "TVSeason",
                    "seasonNumber": 1,
                    "url": "/aurora-falls/staffel-1",
                    "episode": [
                        {"@type": "TVEpisode", "episodeNumber": 1, "name": "Pilot", "url": "/aurora-falls/staffel-1/episode-1"},
                        {"@type": "TVEpisode", "episodeNumber": 2, "name": "Tides", "url": "/aurora-falls/staffel-1/episode-2"},
                    ],
                },
                {"@type": "TVSeason", "seasonNumber": 2, "url": "/aurora-falls/staffel-2"},
            ],
        }

    def test_series_with_nested_seasons(self):
        r = embedded.extract(doc(ld(self.series())), BASE)
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(find(r, 1, 2)["title"], "Tides")
        self.assertEqual(find(r, 1, 2)["url"], "https://tv.example/aurora-falls/staffel-1/episode-2")
        self.assertEqual(find(r, 1, 1)["source"], "jsonld")

    def test_series_name_and_year(self):
        r = embedded.extract(doc(ld(self.series())), BASE)
        self.assertEqual(r["name"], "Aurora Falls")
        self.assertEqual(r["year"], 2019)

    def test_season_links_from_jsonld(self):
        r = embedded.extract(doc(ld(self.series())), BASE)
        self.assertEqual(
            r["season_links"],
            {1: "https://tv.example/aurora-falls/staffel-1", 2: "https://tv.example/aurora-falls/staffel-2"},
        )

    def test_sources_lists_jsonld(self):
        r = embedded.extract(doc(ld(self.series())), BASE)
        self.assertEqual(r["sources"], ["jsonld"])

    def test_graph(self):
        g = {"@context": "https://schema.org", "@graph": [{"@type": "WebSite", "name": "TV"}, self.series()]}
        r = embedded.extract(doc(ld(g)), BASE)
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(r["name"], "Aurora Falls")

    def test_array_of_objects(self):
        arr = [
            {"@type": "TVEpisode", "episodeNumber": 1, "name": "A", "url": "/a", "partOfSeason": {"@type": "TVSeason", "seasonNumber": 3}},
            {"@type": "TVEpisode", "episodeNumber": 2, "name": "B", "url": "/b", "partOfSeason": {"@type": "TVSeason", "seasonNumber": 3}},
        ]
        r = embedded.extract(doc(ld(arr)), BASE)
        self.assertEqual(find(r, 3, 1)["title"], "A")
        self.assertEqual(find(r, 3, 2)["title"], "B")

    def test_part_of_season_integer(self):
        e = {"@type": "TVEpisode", "episodeNumber": 4, "name": "Four", "partOfSeason": 2}
        self.assertIsNotNone(find(embedded.extract(doc(ld(e)), BASE), 2, 4))

    def test_part_of_series_gives_name(self):
        e = {
            "@type": "TVEpisode",
            "episodeNumber": 1,
            "name": "Pilot",
            "partOfSeason": {"@type": "TVSeason", "seasonNumber": 1},
            "partOfSeries": {"@type": "TVSeries", "name": "Aurora Falls"},
        }
        r = embedded.extract(doc(ld(e)), BASE)
        self.assertEqual(r["name"], "Aurora Falls")
        self.assertEqual(len(r["episodes"]), 1)

    def test_item_list_of_episodes(self):
        il = {
            "@type": "ItemList",
            "name": "Episodes of Aurora Falls",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "item": {"@type": "TVEpisode", "name": "Pilot", "url": "/e1"}},
                {"@type": "ListItem", "position": 2, "item": {"@type": "TVEpisode", "name": "Tides", "url": "/e2"}},
            ],
        }
        r = embedded.extract(doc(ld(il)), BASE)
        self.assertEqual([e["episode"] for e in r["episodes"]], [1, 2])
        self.assertEqual(r["episodes"][1]["url"], "https://tv.example/e2")

    def test_item_list_plain_url_items(self):
        il = {
            "@type": "ItemList",
            "name": "Folgen",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Eins", "url": "https://tv.example/f1"},
                {"@type": "ListItem", "position": 2, "name": "Zwei", "url": "https://tv.example/f2"},
            ],
        }
        r = embedded.extract(doc(ld(il)), BASE)
        self.assertEqual([e["title"] for e in r["episodes"]], ["Eins", "Zwei"])

    def test_item_list_item_as_string_url(self):
        il = {
            "@type": "ItemList",
            "name": "Episode list",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "item": "/episode-1", "name": "One"},
                {"@type": "ListItem", "position": 2, "item": "/episode-2", "name": "Two"},
            ],
        }
        r = embedded.extract(doc(ld(il)), BASE)
        self.assertEqual(r["episodes"][0]["url"], "https://tv.example/episode-1")

    def test_item_list_of_seasons(self):
        il = {
            "@type": "ItemList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "item": {"@type": "TVSeason", "url": "/s1", "name": "Season 1"}},
                {"@type": "ListItem", "position": 2, "item": {"@type": "TVSeason", "url": "/s2", "name": "Season 2"}},
            ],
        }
        r = embedded.extract(doc(ld(il)), BASE)
        self.assertEqual(r["season_links"], {1: "https://tv.example/s1", 2: "https://tv.example/s2"})
        self.assertEqual(r["episodes"], [])

    def test_breadcrumbs_are_not_episodes(self):
        bc = {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://tv.example/"},
                {"@type": "ListItem", "position": 2, "name": "Series", "item": "https://tv.example/series"},
                {"@type": "ListItem", "position": 3, "name": "Aurora Falls", "item": "https://tv.example/series/aurora-falls"},
            ],
        }
        self.assertEqual(embedded.extract(doc(ld(bc)), BASE)["episodes"], [])

    def test_unrelated_item_list_is_not_episodes(self):
        il = {
            "@type": "ItemList",
            "name": "Top products",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Lamp", "url": "https://shop.example/lamp"},
                {"@type": "ListItem", "position": 2, "name": "Chair", "url": "https://shop.example/chair"},
            ],
        }
        self.assertEqual(embedded.extract(doc(ld(il)), BASE)["episodes"], [])

    def test_episode_without_number_but_typed(self):
        e = {"@type": "TVEpisode", "name": "Special", "url": "/special"}
        r = embedded.extract(doc(ld(e)), BASE)
        self.assertEqual(r["episodes"][0]["episode"], None)
        self.assertEqual(r["episodes"][0]["title"], "Special")

    def test_type_as_list(self):
        e = {"@type": ["Thing", "TVEpisode"], "episodeNumber": 7, "name": "Seven"}
        self.assertEqual(len(embedded.extract(doc(ld(e)), BASE)["episodes"]), 1)

    def test_year_from_date_published(self):
        s = {"@type": "TVSeries", "name": "X Show", "datePublished": "2021-09-30T10:00:00Z"}
        self.assertEqual(embedded.extract(doc(ld(s)), BASE)["year"], 2021)

    def test_year_ignores_garbage(self):
        s = {"@type": "TVSeries", "name": "X Show", "datePublished": "tomorrow"}
        self.assertIsNone(embedded.extract(doc(ld(s)), BASE)["year"])

    def test_two_ld_blocks(self):
        a = ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "A", "partOfSeason": 1})
        b = ld({"@type": "TVEpisode", "episodeNumber": 2, "name": "B", "partOfSeason": 1})
        self.assertEqual(len(embedded.extract(doc(a, b), BASE)["episodes"]), 2)

    def test_ld_with_trailing_comma_is_tolerated(self):
        page = doc('<script type="application/ld+json">{"@type":"TVEpisode","episodeNumber":1,"name":"A",}</script>')
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_ld_with_html_comment_wrapper(self):
        page = doc('<script type="application/ld+json"><!-- {"@type":"TVEpisode","episodeNumber":1,"name":"A"} --></script>')
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_season_dict_keyed_by_number(self):
        data = {
            "@type": "TVSeries",
            "name": "Keyed",
            "season": [
                {"@type": "TVSeason", "seasonNumber": "1", "episode": [{"@type": "TVEpisode", "episodeNumber": "1", "name": "A"}]},
                {"@type": "TVSeason", "seasonNumber": "2", "episode": [{"@type": "TVEpisode", "episodeNumber": "1", "name": "B"}]},
            ],
        }
        r = embedded.extract(doc(ld(data)), BASE)
        self.assertEqual(find(r, 1, 1)["title"], "A")
        self.assertEqual(find(r, 2, 1)["title"], "B")


class NextData(unittest.TestCase):
    def page(self, data):
        return doc('<script id="__NEXT_DATA__" type="application/json">%s</script>' % json.dumps(data))

    def test_nested_seasons_with_episode_lists(self):
        data = {
            "props": {
                "pageProps": {
                    "show": {
                        "title": "Aurora Falls",
                        "year": 2020,
                        "seasons": [
                            {"number": 1, "episodes": [{"number": 1, "title": "Pilot", "slug": "/aurora/1/1"}, {"number": 2, "title": "Tides", "slug": "/aurora/1/2"}]},
                            {"number": 2, "episodes": [{"number": 1, "title": "Back", "slug": "/aurora/2/1"}]},
                        ],
                    }
                }
            }
        }
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(len(r["episodes"]), 3)
        self.assertEqual(find(r, 2, 1)["title"], "Back")
        self.assertEqual(find(r, 2, 1)["url"], "https://tv.example/aurora/2/1")
        self.assertEqual(find(r, 2, 1)["source"], "next_data")
        self.assertEqual(r["name"], "Aurora Falls")
        self.assertEqual(r["year"], 2020)
        self.assertIn("next_data", r["sources"])

    def test_flat_list_with_season_keys(self):
        data = {"props": {"pageProps": {"episodes": [
            {"season": 1, "episode": 1, "title": "A", "url": "/a"},
            {"season": 1, "episode": 2, "title": "B", "url": "/b"},
            {"season": 2, "episode": 1, "title": "C", "url": "/c"},
        ]}}}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(find(r, 2, 1)["title"], "C")
        self.assertEqual(len(r["episodes"]), 3)

    def test_season_number_keys_alternatives(self):
        for skey in ("seasonNumber", "season_number", "s", "seasonId"):
            data = {"episodes": [{skey: 4, "episodeNumber": 3, "title": "T", "url": "/t"}]}
            self.assertIsNotNone(find(embedded.extract(self.page(data), BASE), 4, 3), skey)

    def test_episode_key_alternatives(self):
        for ekey in ("episode", "episodeNumber", "episode_number", "ep", "number", "num", "index", "position", "no", "order", "sort", "e"):
            data = {"episodes": [{"season": 1, ekey: 6, "title": "T", "url": "/t"}]}
            self.assertIsNotNone(find(embedded.extract(self.page(data), BASE), 1, 6), ekey)

    def test_title_key_alternatives(self):
        for tkey in ("title", "name", "label", "headline"):
            data = {"episodes": [{"episode": 1, tkey: "Hello"}]}
            self.assertEqual(embedded.extract(self.page(data), BASE)["episodes"][0]["title"], "Hello", tkey)

    def test_url_key_alternatives(self):
        for ukey in ("url", "link", "href", "permalink"):
            data = {"episodes": [{"episode": 1, "title": "T", ukey: "/x/1"}]}
            self.assertEqual(embedded.extract(self.page(data), BASE)["episodes"][0]["url"], "https://tv.example/x/1", ukey)

    def test_slug_only_when_path_like(self):
        a = embedded.extract(self.page({"episodes": [{"episode": 1, "title": "T", "slug": "plain-slug"}]}), BASE)
        b = embedded.extract(self.page({"episodes": [{"episode": 1, "title": "T", "slug": "show/e1"}]}), BASE)
        c = embedded.extract(self.page({"episodes": [{"episode": 1, "title": "T", "slug": "/show/e1"}]}), BASE)
        self.assertIsNone(a["episodes"][0]["url"])
        self.assertEqual(b["episodes"][0]["url"], "https://tv.example/show/show/e1")
        self.assertEqual(c["episodes"][0]["url"], "https://tv.example/show/e1")

    def test_id_is_title_like_but_url_only_when_path_like(self):
        r = embedded.extract(self.page({"episodes": [{"episode": 1, "id": 77}, {"episode": 2, "id": "/watch/9"}]}), BASE)
        self.assertIsNone(r["episodes"][0]["url"])
        self.assertEqual(r["episodes"][1]["url"], "https://tv.example/watch/9")

    def test_season_objects_keyed_by_number(self):
        data = {"seasons": {"1": [{"episode": 1, "title": "A"}], "2": [{"episode": 1, "title": "B"}]}}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(find(r, 1, 1)["title"], "A")
        self.assertEqual(find(r, 2, 1)["title"], "B")

    def test_season_dict_with_episode_dict_by_number(self):
        data = {"seasons": {"1": {"episodes": {"1": {"title": "A", "url": "/a"}, "2": {"title": "B", "url": "/b"}}}}}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(find(r, 1, 2)["title"], "B")

    def test_episodes_dict_keyed_by_number(self):
        data = {"episodes": {"1": {"title": "A"}, "2": {"title": "B"}}}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual([e["episode"] for e in r["episodes"]], [1, 2])

    def test_season_links_from_season_objects(self):
        data = {"seasons": [{"number": 1, "url": "/s1", "title": "Season 1"}, {"number": 2, "url": "/s2", "title": "Season 2"}]}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(r["season_links"], {1: "https://tv.example/s1", 2: "https://tv.example/s2"})
        self.assertEqual(r["episodes"], [])

    def test_season_without_number_uses_title_text(self):
        data = {"seasons": [{"title": "Staffel 3", "url": "/s3"}]}
        self.assertEqual(embedded.extract(self.page(data), BASE)["season_links"], {3: "https://tv.example/s3"})

    def test_items_list_with_season_context(self):
        data = {"seasons": [{"season": 2, "items": [{"number": 1, "title": "A"}, {"number": 2, "title": "B"}]}]}
        r = embedded.extract(self.page(data), BASE)
        self.assertEqual(find(r, 2, 2)["title"], "B")

    def test_children_videos_entries_data_lists(self):
        for lk in ("children", "videos", "entries", "data", "list"):
            data = {"season": 1, lk: [{"number": 1, "title": "A"}]}
            self.assertIsNotNone(find(embedded.extract(self.page(data), BASE), 1, 1), lk)


class JsonScripts(unittest.TestCase):
    def test_application_json_blob(self):
        r = embedded.extract(doc(blob({"episodes": [{"season": 1, "episode": 1, "title": "A", "url": "/a"}]})), BASE)
        self.assertEqual(r["episodes"][0]["source"], "json_script")
        self.assertEqual(r["sources"], ["json_script"])

    def test_text_json_type(self):
        page = doc('<script type="text/json">{"episodes":[{"episode":1,"title":"A"}]}</script>')
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_vendor_plus_json_type(self):
        page = doc('<script type="application/vnd.show+json">{"episodes":[{"episode":1,"title":"A"}]}</script>')
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_blob_may_be_a_list(self):
        r = embedded.extract(doc(blob([{"season": 1, "episode": 1, "title": "A"}])), BASE)
        self.assertEqual(len(r["episodes"]), 1)


class Numbers(unittest.TestCase):
    def run_one(self, rec):
        rec = dict(rec, title=rec.get("title", "T"))
        r = embedded.extract(doc(blob({"episodes": [rec]})), BASE)
        return r["episodes"]

    def test_string_numbers(self):
        e = self.run_one({"season": "2", "episode": "05"})[0]
        self.assertEqual((e["season"], e["episode"]), (2, 5))

    def test_float_like_string(self):
        e = self.run_one({"season": "1.0", "episode": "5.0"})[0]
        self.assertEqual((e["season"], e["episode"]), (1, 5))

    def test_float_value_whole(self):
        self.assertEqual(self.run_one({"season": 1, "episode": 5.0})[0]["episode"], 5)

    def test_decimal_kept_as_int_part_with_title(self):
        e = self.run_one({"season": 1, "episode": "5.5", "title": "Extra"})[0]
        self.assertEqual(e["episode"], 5)
        self.assertEqual(e["title"], "Extra")

    def test_decimal_dropped_without_title(self):
        r = embedded.extract(doc(blob({"episodes": [{"season": 1, "episode": "5.5", "url": "/x"}]})), BASE)
        self.assertEqual(r["episodes"], [])

    def test_zero_episode_is_valid(self):
        self.assertEqual(self.run_one({"season": 0, "episode": 0})[0]["episode"], 0)

    def test_negative_and_garbage_numbers_rejected(self):
        for bad in (-1, "abc", "", None, True, [1], 10 ** 9):
            self.assertEqual(self.run_one({"season": 1, "episode": bad, "number": bad}), [], repr(bad))


class RecordsWithoutUrls(unittest.TestCase):
    def test_title_and_numbers_only(self):
        r = embedded.extract(doc(blob({"episodes": [{"season": 1, "episode": 1, "title": "A"}, {"season": 1, "episode": 2, "title": "B"}]})), BASE)
        self.assertEqual(len(r["episodes"]), 2)
        self.assertIsNone(r["episodes"][0]["url"])

    def test_dangerous_urls_are_dropped(self):
        for bad in ("javascript:void(0)", "#", "data:text/plain,x", "mailto:a@b.test", ""):
            r = embedded.extract(doc(blob({"episodes": [{"episode": 1, "title": "A", "url": bad}]})), BASE)
            self.assertIsNone(r["episodes"][0]["url"], bad)

    def test_localized_title_dict(self):
        r = embedded.extract(doc(blob({"episodes": [{"episode": 1, "title": {"de": "Hallo", "en": "Hello"}}]})), BASE)
        self.assertEqual(r["episodes"][0]["title"], "Hallo")


class Urls(unittest.TestCase):
    def one(self, url, base=BASE):
        r = embedded.extract(doc(blob({"episodes": [{"episode": 1, "title": "A", "url": url}]})), base)
        return r["episodes"][0]["url"]

    def test_absolute(self):
        self.assertEqual(self.one("https://videos.test/v/1"), "https://videos.test/v/1")

    def test_root_relative(self):
        self.assertEqual(self.one("/watch/1"), "https://tv.example/watch/1")

    def test_relative(self):
        self.assertEqual(self.one("e1", "https://tv.example/show/aurora/"), "https://tv.example/show/aurora/e1")

    def test_protocol_relative(self):
        self.assertEqual(self.one("//videos.test/v/2"), "https://videos.test/v/2")

    def test_protocol_relative_on_http_base(self):
        self.assertEqual(self.one("//videos.test/v/2", "http://tv.example/x"), "http://videos.test/v/2")

    def test_query_only_relative(self):
        self.assertEqual(self.one("?ep=3", "https://tv.example/show"), "https://tv.example/show?ep=3")


class FalsePositives(unittest.TestCase):
    def none(self, data):
        r = embedded.extract(doc(blob(data)), BASE)
        self.assertEqual(r["episodes"], [], data)
        return r

    def test_products(self):
        self.none({"products": [{"id": 1, "name": "Lamp", "number": 1, "url": "/p/1"}, {"id": 2, "name": "Chair", "number": 2, "url": "/p/2"}]})

    def test_gallery_images(self):
        self.none({"images": [{"index": 1, "title": "Sunset", "url": "/img/1.jpg"}, {"index": 2, "title": "Beach", "url": "/img/2.jpg"}]})

    def test_numbered_menu(self):
        self.none({"menu": [{"order": 1, "label": "Home", "href": "/"}, {"order": 2, "label": "About", "href": "/about"}]})

    def test_ranked_list(self):
        self.none({"top": [{"position": 1, "name": "Alice", "link": "/u/alice"}, {"position": 2, "name": "Bob", "link": "/u/bob"}]})

    def test_pagination(self):
        self.none({"pages": [{"number": 1, "url": "/page/1"}, {"number": 2, "url": "/page/2"}]})

    def test_items_list_without_season_context(self):
        self.none({"items": [{"number": 1, "title": "Thing"}, {"number": 2, "title": "Other"}]})

    def test_sibling_list_does_not_inherit_season(self):
        data = {"season": 1, "episodes": [{"number": 1, "title": "A"}], "gallery": [{"number": 1, "title": "Pic", "url": "/g/1"}]}
        r = embedded.extract(doc(blob(data)), BASE)
        self.assertEqual([e["title"] for e in r["episodes"]], ["A"])

    def test_actor_list_in_series_is_ignored(self):
        data = {"@type": "TVSeries", "name": "S", "actor": [{"@type": "Person", "position": 1, "name": "Alice"}]}
        r = embedded.extract(doc(ld(data)), BASE)
        self.assertEqual(r["episodes"], [])

    def test_season_object_not_taken_as_episode(self):
        data = {"seasons": [{"number": 1, "title": "Season 1", "episodes": [{"number": 1, "title": "A"}]}]}
        r = embedded.extract(doc(blob(data)), BASE)
        self.assertEqual([(e["season"], e["episode"]) for e in r["episodes"]], [(1, 1)])

    def test_episode_looking_name_is_accepted_without_context(self):
        r = embedded.extract(doc(blob({"things": [{"number": 3, "name": "Episode 3", "url": "/x/episode-3"}]})), BASE)
        self.assertEqual(len(r["episodes"]), 1)


class Duplicates(unittest.TestCase):
    def test_identical_records_collapse(self):
        rec = {"season": 1, "episode": 1, "title": "A", "url": "/a"}
        r = embedded.extract(doc(blob({"episodes": [rec, dict(rec), dict(rec)]})), BASE)
        self.assertEqual(len(r["episodes"]), 1)

    def test_same_data_in_jsonld_and_next_data(self):
        a = ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "A", "url": "/a", "partOfSeason": 1})
        b = '<script id="__NEXT_DATA__" type="application/json">%s</script>' % json.dumps({"episodes": [{"season": 1, "episode": 1, "title": "A", "url": "/a"}]})
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(len(r["episodes"]), 1)
        self.assertEqual(r["sources"], ["jsonld", "next_data"])

    def test_later_source_fills_missing_url(self):
        a = blob({"episodes": [{"season": 1, "episode": 1, "title": "A"}]})
        b = ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "A", "url": "/a", "partOfSeason": 1})
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(len(r["episodes"]), 1)
        self.assertEqual(r["episodes"][0]["url"], "https://tv.example/a")

    def test_unknown_season_upgraded_by_same_url(self):
        a = blob({"episodes": [{"episode": 1, "title": "A", "url": "/a"}]})
        b = blob({"episodes": [{"season": 2, "episode": 1, "title": "A", "url": "/a"}]})
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(len(r["episodes"]), 1)
        self.assertEqual(r["episodes"][0]["season"], 2)

    def test_same_number_other_season_is_kept(self):
        r = embedded.extract(doc(blob({"episodes": [{"season": 1, "episode": 1, "title": "A"}, {"season": 2, "episode": 1, "title": "B"}]})), BASE)
        self.assertEqual(len(r["episodes"]), 2)

    def test_first_season_link_wins(self):
        a = blob({"seasons": [{"number": 1, "url": "/first"}]})
        b = blob({"seasons": [{"number": 1, "url": "/second"}]})
        self.assertEqual(embedded.extract(doc(a, b), BASE)["season_links"], {1: "https://tv.example/first"})


class Malformed(unittest.TestCase):
    def test_broken_json_blob(self):
        for text in ('{"episodes": [', "{", "}{", "[[[[", '{"a": }', "not json", "null", "5", '"str"', ""):
            page = doc('<script type="application/json">%s</script>' % text)
            self.assertEqual(embedded.extract(page, BASE)["episodes"], [], text)

    def test_unclosed_script(self):
        page = '<html><script type="application/json">{"episodes":[{"episode":1,"title":"A"}]}'
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_garbage_html(self):
        page = "<<<>>><script <div></script></p></select><option>&&&;;;<!--"
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_binary_like_text(self):
        self.assertEqual(embedded.extract("\x00\x01\x02" * 1000, BASE)["episodes"], [])


class Limits(unittest.TestCase):
    def test_huge_nesting_is_ignored(self):
        text = "[" * 5000 + "]" * 5000
        page = doc('<script type="application/json">%s</script>' % text)
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_depth_over_30_is_ignored(self):
        inner = {"episodes": [{"episode": 1, "title": "Deep"}]}
        for _ in range(40):
            inner = {"x": inner}
        self.assertEqual(embedded.extract(doc(blob(inner)), BASE)["episodes"], [])

    def test_depth_within_limit_is_read(self):
        inner = {"episodes": [{"episode": 1, "title": "Ok"}]}
        for _ in range(10):
            inner = {"x": inner}
        self.assertEqual(len(embedded.extract(doc(blob(inner)), BASE)["episodes"]), 1)

    def test_more_than_20000_records_are_ignored(self):
        data = {"episodes": [{"season": 1, "episode": i, "title": "T"} for i in range(1, 20002)]}
        self.assertEqual(embedded.extract(doc(blob(data)), BASE)["episodes"], [])

    def test_20000_records_are_read(self):
        data = {"episodes": [{"season": 1, "episode": i, "title": "T"} for i in range(1, 20001)]}
        self.assertEqual(len(embedded.extract(doc(blob(data)), BASE)["episodes"]), 20000)


class Hostile(unittest.TestCase):
    def test_script_tag_text_inside_json_string(self):
        data = {"episodes": [{"episode": 1, "title": "<\\/script><script>alert(1)</script>", "url": "/a"}]}
        text = json.dumps(data).replace("</", "<\\/")
        page = doc('<script type="application/json">%s</script>' % text)
        r = embedded.extract(page, BASE)
        self.assertEqual(len(r["episodes"]), 1)
        self.assertIn("script", r["episodes"][0]["title"])

    def test_unicode_titles(self):
        data = {"episodes": [{"episode": 1, "title": "Größe \u00fcber alles \u2603 日本語 Привет", "url": "/a"}]}
        r = embedded.extract(doc(blob(data)), BASE)
        self.assertEqual(r["episodes"][0]["title"], "Größe \u00fcber alles \u2603 日本語 Привет")

    def test_json_escapes_in_title(self):
        page = doc('<script type="application/json">{"episodes":[{"episode":1,"title":"a\\"b\\\\c\\n\\u00e9\\ud83d\\ude00"}]}</script>')
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], 'a"b\\c \u00e9\U0001F600')

    def test_lone_surrogate_is_replaced(self):
        page = doc('<script type="application/json">{"episodes":[{"episode":1,"title":"x\\ud800y"}]}</script>')
        t = embedded.extract(page, BASE)["episodes"][0]["title"]
        t.encode("utf-8")
        self.assertEqual(t, "x\ufffdy")

    def test_title_whitespace_and_entities(self):
        data = {"episodes": [{"episode": 1, "title": "  Tom &amp;   Jerry \n "}]}
        self.assertEqual(embedded.extract(doc(blob(data)), BASE)["episodes"][0]["title"], "Tom & Jerry")

    def test_very_long_title_is_trimmed(self):
        data = {"episodes": [{"episode": 1, "title": "x" * 5000}]}
        self.assertLessEqual(len(embedded.extract(doc(blob(data)), BASE)["episodes"][0]["title"]), 300)

    def test_prototype_like_keys(self):
        data = {"__proto__": {"episodes": [{"episode": 1, "title": "A"}]}, "constructor": 1}
        self.assertEqual(len(embedded.extract(doc(blob(data)), BASE)["episodes"]), 1)

    def test_non_string_keys_and_values(self):
        data = {"episodes": [{"episode": 1, "title": 12345, "url": ["x"]}, 5, None, "str", [1, 2]]}
        r = embedded.extract(doc(blob(data)), BASE)
        self.assertEqual(r["episodes"], [])


class WindowState(unittest.TestCase):
    def test_initial_state_assignment(self):
        page = doc(js('window.__INITIAL_STATE__ = {"episodes":[{"season":1,"episode":1,"title":"A","url":"/a"}]};'))
        r = embedded.extract(page, BASE)
        self.assertEqual(r["episodes"][0]["source"], "window_state")
        self.assertEqual(r["sources"], ["window_state"])

    def test_nuxt_assignment(self):
        page = doc(js('window.__NUXT__={"data":{"show":{"seasons":[{"number":2,"episodes":[{"number":1,"title":"A"}]}]}}};'))
        self.assertIsNotNone(find(embedded.extract(page, BASE), 2, 1))

    def test_data_assignment(self):
        page = doc(js('window.__DATA__ = {"episodes":[{"episode":4,"title":"A"}]}'))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["episode"], 4)

    def test_bare_assignment_without_window(self):
        page = doc(js('__INITIAL_STATE__ = {"episodes":[{"episode":4,"title":"A"}]};'))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_bracket_assignment(self):
        page = doc(js('window["__DATA__"] = {"episodes":[{"episode":4,"title":"A"}]};'))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_json_parse_form(self):
        inner = json.dumps({"episodes": [{"episode": 2, "title": "Zwei"}]})
        page = doc(js("window.__INITIAL_STATE__ = JSON.parse(%s);" % json.dumps(inner)))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], "Zwei")

    def test_json_parse_single_quoted_with_escapes(self):
        page = doc(js("window.__DATA__ = JSON.parse('{\\\"episodes\\\":[{\\\"episode\\\":2,\\\"title\\\":\\\"It\\'s\\\"}]}');"))
        r = embedded.extract(page, BASE)
        self.assertEqual(r["episodes"][0]["title"], "It's")

    def test_nuxt_iife_is_skipped_without_error(self):
        page = doc(js("window.__NUXT__=(function(a,b){return {episodes:[{episode:a,title:b}]}}(1,'x'));"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_strings_with_braces_and_brackets(self):
        page = doc(js('window.__DATA__ = {"episodes":[{"episode":1,"title":"a } ] ) \\" { ["},{"episode":2,"title":"b"}]};'))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 2)

    def test_comparison_is_not_assignment(self):
        page = doc(js('if (window.__DATA__ == {"episodes":[{"episode":1,"title":"A"}]}) {}'))
        self.assertNotIn("window_state", embedded.extract(page, BASE)["sources"])

    def test_unterminated_object_is_ignored(self):
        page = doc(js('window.__DATA__ = {"episodes":[{"episode":1,"title":"A"}'))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])


class InlineAssignments(unittest.TestCase):
    def test_const_episodes_array(self):
        page = doc(js('const episodes = [{"season":1,"episode":1,"title":"A","url":"/a"},{"season":1,"episode":2,"title":"B","url":"/b"}];'))
        r = embedded.extract(page, BASE)
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(r["episodes"][0]["source"], "inline_js")
        self.assertEqual(r["sources"], ["inline_js"])

    def test_var_seasons_object_keyed_by_number(self):
        page = doc(js('var seasons = {1: [{ep: 1, title: "A"}], 2: [{ep: 1, title: "B"}]};'))
        r = embedded.extract(page, BASE)
        self.assertEqual(find(r, 2, 1)["title"], "B")

    def test_let_declaration(self):
        page = doc(js('let episodeList = [{episode: 3, title: "C"}];'))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["episode"], 3)

    def test_object_property_form(self):
        page = doc(js('app.init({ name: "x", episodes: [{episode: 1, title: "A"}, {episode: 2, title: "B"}], other: 1 });'))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 2)

    def test_quoted_property_form(self):
        page = doc(js('var cfg = {"episodes": [{"episode": 1, "title": "A"}]};'))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_single_quotes(self):
        page = doc(js("var episodes = [{episode: 1, title: 'It\\'s here', url: '/a'}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], "It's here")

    def test_unquoted_keys_and_trailing_commas(self):
        page = doc(js("var episodes = [{season: 1, episode: 1, title: 'A',}, {season: 1, episode: 2, title: 'B',},];"))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 2)

    def test_numeric_unquoted_keys_in_records(self):
        page = doc(js("var episodes = {1: {title: 'A'}, 2: {title: 'B'}};"))
        self.assertEqual([e["episode"] for e in embedded.extract(page, BASE)["episodes"]], [1, 2])

    def test_comments_inside_literal(self):
        page = doc(js("var episodes = [ // first\n {episode: 1, /* t */ title: 'A'},\n];"))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_undefined_and_bang_values(self):
        page = doc(js("var episodes = [{episode: 1, title: 'A', extra: undefined, flag: !0, off: !1}];"))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_hex_and_underscore_numbers(self):
        page = doc(js("var episodes = [{episode: 0x0A, title: 'A'}, {episode: 1_1, title: 'B'}];"))
        self.assertEqual([e["episode"] for e in embedded.extract(page, BASE)["episodes"]], [10, 11])

    def test_backtick_strings(self):
        page = doc(js("var episodes = [{episode: 1, title: `Back tick`}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], "Back tick")

    def test_hex_and_unicode_escapes(self):
        page = doc(js("var episodes = [{episode: 1, title: 'A\\x41\\u00e9\\u{1F600}'}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], "AA\u00e9\U0001F600")

    def test_function_calls_make_literal_unusable(self):
        page = doc(js("var episodes = [{episode: 1, title: 'A', date: new Date(2020, 1)}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_never_evaluates_code(self):
        page = doc(js("var episodes = [{episode: (function(){ throw 1 })(), title: 'A'}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_unrelated_variable_names_are_ignored(self):
        page = doc(js("var products = [{number: 1, title: 'Lamp', season: 1}];"))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_seasons_with_nested_episodes(self):
        page = doc(js("var seasons = [{number: 1, url: '/s1', episodes: [{number: 1, title: 'A'}]}, {number: 2, url: '/s2', episodes: []}];"))
        r = embedded.extract(page, BASE)
        self.assertEqual(r["season_links"], {1: "https://tv.example/s1", 2: "https://tv.example/s2"})
        self.assertEqual(len(r["episodes"]), 1)

    def test_strings_with_script_text_and_brackets(self):
        page = doc(js("var episodes = [{episode: 1, title: 'x ] } <script> // not a comment'}, {episode: 2, title: 'y'}];"))
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 2)

    def test_module_script_type(self):
        page = doc('<script type="module">const episodes = [{episode: 1, title: "A"}];</script>')
        self.assertEqual(len(embedded.extract(page, BASE)["episodes"]), 1)

    def test_non_js_script_types_are_skipped(self):
        page = doc('<script type="text/template">var episodes = [{episode: 1, title: "A"}];</script>')
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_many_matches_do_not_hang(self):
        page = doc(js("var episodes = [1];" * 5000))
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])


class MixedSources(unittest.TestCase):
    def test_sources_in_order_of_discovery(self):
        a = ld({"@type": "TVSeries", "name": "Aurora Falls", "startDate": "2019"})
        b = blob({"episodes": [{"season": 1, "episode": 1, "title": "A", "url": "/a"}]})
        c = js("var episodes = [{season: 1, episode: 2, title: 'B', url: '/b'}];")
        r = embedded.extract(doc(a, b, c), BASE)
        self.assertEqual(r["sources"], ["jsonld", "json_script", "inline_js"])
        self.assertEqual(r["name"], "Aurora Falls")
        self.assertEqual(len(r["episodes"]), 2)

    def test_season_links_merge_across_sources(self):
        a = blob({"seasons": [{"number": 1, "url": "/s1"}]})
        b = js("var seasons = [{number: 2, url: '/s2'}];")
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(sorted(r["season_links"]), [1, 2])

    def test_broken_source_does_not_hide_good_one(self):
        a = '<script type="application/ld+json">{broken</script>'
        b = blob({"episodes": [{"episode": 1, "title": "A"}]})
        self.assertEqual(len(embedded.extract(doc(a, b), BASE)["episodes"]), 1)

    def test_name_from_untyped_series_object(self):
        r = embedded.extract(doc(blob({"title": "Aurora Falls", "year": 2018, "episodes": [{"episode": 1, "title": "A"}]})), BASE)
        self.assertEqual((r["name"], r["year"]), ("Aurora Falls", 2018))


def episode_div(num, name, url, extra=""):
    return (
        '<div itemprop="episode" itemscope itemtype="https://schema.org/TVEpisode">'
        '<meta itemprop="episodeNumber" content="%s"><a itemprop="url" href="%s"><span itemprop="name">%s</span></a>%s</div>'
        % (num, url, name, extra)
    )


class Microdata(unittest.TestCase):
    def test_nested_series_season_episode(self):
        page = doc(
            '<div itemscope itemtype="https://schema.org/TVSeries"><meta itemprop="name" content="Aurora Falls">'
            '<div itemprop="containsSeason" itemscope itemtype="https://schema.org/TVSeason">'
            '<meta itemprop="seasonNumber" content="2"><a itemprop="url" href="/s2">Season 2</a>'
            + episode_div(1, "Back", "/s2/e1")
            + episode_div(2, "Again", "/s2/e2")
            + "</div></div>"
        )
        r = embedded.extract(page, BASE)
        self.assertEqual(find(r, 2, 1)["title"], "Back")
        self.assertEqual(find(r, 2, 2)["url"], "https://tv.example/s2/e2")
        self.assertEqual(find(r, 2, 1)["source"], "microdata")
        self.assertEqual(r["name"], "Aurora Falls")
        self.assertEqual(r["season_links"], {2: "https://tv.example/s2"})
        self.assertEqual(r["sources"], ["microdata"])

    def test_standalone_episode_with_part_of_season(self):
        page = doc(
            '<div itemscope itemtype="http://schema.org/TVEpisode">'
            '<span itemprop="episodeNumber">7</span><h2 itemprop="name">Seven</h2>'
            '<link itemprop="url" href="/e7">'
            '<div itemprop="partOfSeason" itemscope itemtype="http://schema.org/TVSeason"><span itemprop="seasonNumber">3</span></div></div>'
        )
        r = embedded.extract(page, BASE)
        self.assertEqual(r["episodes"][0]["season"], 3)
        self.assertEqual(r["episodes"][0]["episode"], 7)
        self.assertEqual(r["episodes"][0]["url"], "https://tv.example/e7")

    def test_part_of_season_as_meta(self):
        page = doc(
            '<div itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="partOfSeason" content="4">'
            '<meta itemprop="episodeNumber" content="2"><meta itemprop="name" content="Two"></div>'
        )
        self.assertIsNotNone(find(embedded.extract(page, BASE), 4, 2))

    def test_episode_without_url(self):
        page = doc('<div itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="1"><span itemprop="name">Solo</span></div>')
        e = embedded.extract(page, BASE)["episodes"][0]
        self.assertIsNone(e["url"])
        self.assertEqual(e["title"], "Solo")

    def test_unclosed_tags_do_not_break_scope(self):
        page = doc(
            '<ul itemscope itemtype="https://schema.org/TVSeason"><meta itemprop="seasonNumber" content="1">'
            '<li itemprop="episode" itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="1"><span itemprop="name">A<br>'
            '<li itemprop="episode" itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="2"><span itemprop="name">B'
        )
        r = embedded.extract(page, BASE)
        self.assertEqual(sorted(e["episode"] for e in r["episodes"]), [1, 2])

    def test_non_episode_microdata_is_ignored(self):
        page = doc('<div itemscope itemtype="https://schema.org/Product"><span itemprop="name">Lamp</span><meta itemprop="position" content="1"></div>')
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_itemprop_without_scope_is_ignored(self):
        page = doc('<span itemprop="episodeNumber">3</span><span itemprop="name">X</span>')
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])

    def test_hostile_text_inside_props(self):
        page = doc(
            '<div itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="1">'
            '<span itemprop="name">&lt;script&gt;x&lt;/script&gt; \u00e9\u65e5</span></div>'
        )
        self.assertEqual(embedded.extract(page, BASE)["episodes"][0]["title"], "<script>x</script> \u00e9\u65e5")

    def test_microdata_and_jsonld_merge(self):
        a = ld({"@type": "TVEpisode", "episodeNumber": 1, "name": "A", "partOfSeason": 1})
        b = (
            '<div itemscope itemtype="https://schema.org/TVEpisode"><meta itemprop="partOfSeason" content="1">'
            '<meta itemprop="episodeNumber" content="1"><a itemprop="url" href="/a">A</a><meta itemprop="name" content="A"></div>'
        )
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(len(r["episodes"]), 1)
        self.assertEqual(r["episodes"][0]["url"], "https://tv.example/a")
        self.assertEqual(r["sources"], ["jsonld", "microdata"])

    def test_many_unclosed_tags_stay_fast(self):
        page = doc("<div itemscope itemtype='https://schema.org/Thing'>" + "<p>x" * 20000)
        self.assertEqual(embedded.extract(page, BASE)["episodes"], [])


def select(options, **attrs):
    a = "".join(' %s="%s"' % (k.replace("_", "-"), v) for k, v in attrs.items())
    opts = "".join('<option value="%s">%s</option>' % (v, t) for v, t in options)
    return "<select%s>%s</select>" % (a, opts)


class SeasonDropdowns(unittest.TestCase):
    def links(self, label, n=3):
        opts = [("/show/s%d" % i, "%s %d" % (label, i)) for i in range(1, n + 1)]
        return embedded.extract(doc(select(opts)), BASE)

    def test_season_words_in_many_languages(self):
        for label in ("Season", "Staffel", "Saison", "Temporada", "Stagione", "Seizoen", "Sezon", "Сезон", "Series"):
            r = self.links(label)
            self.assertEqual(sorted(r["season_links"]), [1, 2, 3], label)
            self.assertEqual(r["season_links"][2], "https://tv.example/show/s2", label)
            self.assertEqual(r["sources"], ["select"], label)

    def test_japanese_labels(self):
        for fmt in ("シーズン%d", "第%d期", "%d期"):
            opts = [("/s%d" % i, fmt % i) for i in (1, 2)]
            r = embedded.extract(doc(select(opts)), BASE)
            self.assertEqual(sorted(r["season_links"]), [1, 2], fmt)

    def test_number_before_word(self):
        opts = [("/s1", "1. Staffel"), ("/s2", "2. Staffel")]
        self.assertEqual(sorted(embedded.extract(doc(select(opts)), BASE)["season_links"]), [1, 2])

    def test_fullwidth_digits(self):
        opts = [("/s1", "シーズン１"), ("/s2", "シーズン２")]
        self.assertEqual(sorted(embedded.extract(doc(select(opts)), BASE)["season_links"]), [1, 2])

    def test_placeholder_option_is_skipped(self):
        opts = [("", "Choose season"), ("/s1", "Season 1"), ("/s2", "Season 2")]
        self.assertEqual(sorted(embedded.extract(doc(select(opts)), BASE)["season_links"]), [1, 2])

    def test_plain_numbers_with_hint_and_urls(self):
        opts = [("/s1", "1"), ("/s2", "2"), ("/s3", "3")]
        r = embedded.extract(doc(select(opts, id="season-select")), BASE)
        self.assertEqual(sorted(r["season_links"]), [1, 2, 3])

    def test_plain_numbers_with_hint_via_class_and_aria(self):
        opts = [("/s1", "1"), ("/s2", "2")]
        for attr in ({"class_": "staffel-picker"}, {"aria_label": "Season"}, {"name": "seasonNo"}):
            attr = {k.rstrip("_"): v for k, v in attr.items()}
            r = embedded.extract(doc(select(opts, **attr)), BASE)
            self.assertEqual(sorted(r["season_links"]), [1, 2], attr)

    def test_plain_numbers_without_hint_are_ignored(self):
        opts = [("10", "10"), ("20", "20"), ("50", "50")]
        r = embedded.extract(doc(select(opts)), BASE)
        self.assertEqual((r["episodes"], r["season_links"]), ([], {}))

    def test_plain_number_values_without_urls_give_no_links(self):
        opts = [("1", "Season 1"), ("2", "Season 2")]
        r = embedded.extract(doc(select(opts)), BASE)
        self.assertEqual(r["season_links"], {})
        self.assertEqual(r["sources"], [])

    def test_url_pattern_decides_without_hint(self):
        opts = [("/show/staffel-1", "1"), ("/show/staffel-2", "2")]
        r = embedded.extract(doc(select(opts)), BASE)
        self.assertEqual(sorted(r["season_links"]), [1, 2])

    def test_absolute_and_protocol_relative_values(self):
        opts = [("https://videos.test/s1", "Season 1"), ("//videos.test/s2", "Season 2")]
        r = embedded.extract(doc(select(opts)), BASE)
        self.assertEqual(r["season_links"], {1: "https://videos.test/s1", 2: "https://videos.test/s2"})

    def test_data_url_attribute(self):
        page = doc('<select><option value="1" data-url="/s1">Season 1</option><option value="2" data-url="/s2">Season 2</option></select>')
        self.assertEqual(sorted(embedded.extract(page, BASE)["season_links"]), [1, 2])

    def test_option_end_tags_missing(self):
        page = doc('<select><option value="/s1">Season 1<option value="/s2">Season 2</select>')
        self.assertEqual(sorted(embedded.extract(page, BASE)["season_links"]), [1, 2])

    def test_unclosed_select(self):
        page = '<select><option value="/s1">Season 1<option value="/s2">Season 2'
        self.assertEqual(sorted(embedded.extract(page, BASE)["season_links"]), [1, 2])

    def test_language_and_quality_selects_are_ignored(self):
        a = select([("de", "Deutsch"), ("en", "English")])
        b = select([("720", "720p"), ("1080", "1080p")])
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual((r["episodes"], r["season_links"], r["sources"]), ([], {}, []))

    def test_per_page_select_is_ignored(self):
        r = embedded.extract(doc(select([("10", "10 per page"), ("25", "25 per page")])), BASE)
        self.assertEqual(r["sources"], [])

    def test_year_select_is_ignored(self):
        r = embedded.extract(doc(select([("/y/2019", "2019"), ("/y/2020", "2020")])), BASE)
        self.assertEqual(r["season_links"], {})

    def test_season_select_with_zero(self):
        opts = [("/s0", "Season 0"), ("/s1", "Season 1")]
        self.assertEqual(sorted(embedded.extract(doc(select(opts)), BASE)["season_links"]), [0, 1])


class EpisodeDropdowns(unittest.TestCase):
    def eps(self, opts, **attrs):
        return embedded.extract(doc(select(opts, **attrs)), BASE)["episodes"]

    def test_episode_dash_title(self):
        e = self.eps([("/e5", "Episode 5 - Tides"), ("/e6", "Episode 6 - Sunrise")])
        self.assertEqual((e[0]["episode"], e[0]["title"], e[0]["url"]), (5, "Tides", "https://tv.example/e5"))
        self.assertEqual(e[0]["source"], "select")

    def test_folge_without_title(self):
        e = self.eps([("/f5", "Folge 5"), ("/f6", "Folge 6")])
        self.assertEqual([(x["episode"], x["title"]) for x in e], [(5, ""), (6, "")])

    def test_dotted_number_with_title_needs_hint(self):
        self.assertEqual(self.eps([("/a", "5. Tides"), ("/b", "6. Sunrise")]), [])
        e = self.eps([("/a", "5. Tides"), ("/b", "6. Sunrise")], id="episode-select")
        self.assertEqual([(x["episode"], x["title"]) for x in e], [(5, "Tides"), (6, "Sunrise")])

    def test_ep_abbreviations(self):
        for text in ("Ep. 3 Tides", "Ep 3: Tides", "E03 Tides", "EP3 - Tides", "Aflevering 3 Tides", "Odcinek 3 Tides", "Episodio 3 - Tides", "Эпизод 3 Tides"):
            e = self.eps([("/x", text), ("/y", text.replace("3", "4"))])
            self.assertEqual((e[0]["episode"], e[0]["title"]), (3, "Tides"), text)

    def test_japanese_episode(self):
        e = self.eps([("/a", "第5話 Tides"), ("/b", "第6話 Sunrise")])
        self.assertEqual([x["episode"] for x in e], [5, 6])

    def test_season_and_episode_code(self):
        e = self.eps([("/a", "S02E05 - Tides"), ("/b", "S02E06 - Sunrise")])
        self.assertEqual((e[0]["season"], e[0]["episode"], e[0]["title"]), (2, 5, "Tides"))

    def test_season_from_url(self):
        e = self.eps([("/show/staffel-3/episode-1", "Folge 1"), ("/show/staffel-3/episode-2", "Folge 2")])
        self.assertEqual([x["season"] for x in e], [3, 3])

    def test_plain_numbers_with_hint(self):
        e = self.eps([("1", "1"), ("2", "2"), ("3", "3")], id="episodeSelect")
        self.assertEqual([x["episode"] for x in e], [1, 2, 3])
        self.assertTrue(all(x["url"] is None for x in e))

    def test_plain_numbers_without_hint_ignored(self):
        self.assertEqual(self.eps([("1", "1"), ("2", "2")]), [])

    def test_episode_urls_without_text_numbers(self):
        e = self.eps([("/show/episode-1", "Pilot 1"), ("/show/episode-2", "Tides 2")])
        self.assertEqual([x["episode"] for x in e], [1, 2])

    def test_mixed_all_option_is_skipped(self):
        e = self.eps([("", "All episodes"), ("/e1", "Episode 1 - A"), ("/e2", "Episode 2 - B")])
        self.assertEqual(len(e), 2)

    def test_season_and_episode_selects_together(self):
        page = doc(
            select([("/s1", "Season 1"), ("/s2", "Season 2")], id="season"),
            select([("/s1/e1", "Episode 1 - A"), ("/s1/e2", "Episode 2 - B")], id="episode"),
        )
        r = embedded.extract(page, BASE)
        self.assertEqual(sorted(r["season_links"]), [1, 2])
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(r["sources"], ["select"])

    def test_season_text_wins_over_season_hint_on_episodes(self):
        e = self.eps([("/a", "Episode 1"), ("/b", "Episode 2")], id="season-episodes")
        self.assertEqual(len(e), 2)

    def test_dropdown_episode_merges_with_json(self):
        a = blob({"episodes": [{"season": 1, "episode": 1, "title": "A", "url": "/s1/e1"}]})
        b = select([("/s1/e1", "Episode 1 - A"), ("/s1/e2", "Episode 2 - B")], id="eps")
        r = embedded.extract(doc(a, b), BASE)
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(r["sources"], ["json_script", "select"])

    def test_huge_select_is_bounded(self):
        opts = [("/e%d" % i, "Episode %d" % i) for i in range(1, 8000)]
        r = embedded.extract(doc(select(opts)), BASE)
        self.assertLessEqual(len(r["episodes"]), 5000)


if __name__ == "__main__":
    unittest.main()
