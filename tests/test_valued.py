import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import valued

BASE = "https://tv.example/show/x"


def script(value, prefix="window.__STATE__ = "):
    return "<html><body><script>" + prefix + json.dumps(value) + ";</script></body></html>"


def episodes(n, url="/show/x/season-1/episode-{}", num="ep", link="u", title="t", start=1):
    return [{num: i, link: url.format(i), title: f"Title {i}"} for i in range(start, start + n)]


class ShapeTest(unittest.TestCase):
    def test_field_names_do_not_matter(self):
        for num, link, title in (("ep", "u", "t"), ("n", "href", "label"), ("a", "b", "c"), ("idx", "permalink", "caption")):
            found = valued.extract(script({"episodes": episodes(5, num=num, link=link, title=title)}), BASE)
            self.assertEqual([e["episode"] for e in found], [1, 2, 3, 4, 5], (num, link))

    def test_seasons_come_from_numeric_keys(self):
        data = {"episodesBySeason": {"1": episodes(3), "2": episodes(4, url="/show/x/season-2/episode-{}")}}
        found = valued.extract(script(data), BASE)
        self.assertEqual(sorted({e["season"] for e in found}), [1, 2])
        self.assertEqual(len(found), 7)

    def test_seasons_come_from_season_named_keys(self):
        data = {"season1": episodes(3), "season2": episodes(3, url="/show/x/season-2/episode-{}")}
        found = valued.extract(script(data), BASE)
        self.assertEqual(sorted({e["season"] for e in found}), [1, 2])

    def test_unquoted_js_objects(self):
        text = "<script>const season1 = [{n:1,title:'A',link:'/show/x/season-1/episode-1'},{n:2,title:'B',link:'/show/x/season-1/episode-2'},{n:3,title:'C',link:'/show/x/season-1/episode-3'}];</script>"
        found = valued.extract(text, BASE)
        self.assertEqual([(e["season"], e["episode"]) for e in found], [(1, 1), (1, 2), (1, 3)])

    def test_titles_are_found(self):
        found = valued.extract(script({"episodes": episodes(3)}), BASE)
        self.assertEqual(found[1]["title"], "Title 2")

    def test_relative_urls_are_made_absolute(self):
        found = valued.extract(script({"episodes": episodes(3)}), BASE)
        self.assertTrue(found[0]["url"].startswith("https://tv.example/"))

    def test_other_hosts_are_ignored(self):
        data = {"episodes": episodes(4, url="https://ads.example/x/{}")}
        self.assertEqual(valued.extract(script(data), BASE), [])


class RejectionTest(unittest.TestCase):
    def test_products_are_not_episodes(self):
        items = [{"id": i, "name": f"Chair {i}", "url": f"/shop/chairs/chair-{i}"} for i in range(1, 8)]
        self.assertEqual(valued.extract(script({"products": items}), BASE), [])

    def test_gallery_items_are_not_episodes(self):
        items = [{"pos": i, "src": f"/img/photo-{i}.jpg", "caption": f"Photo {i}"} for i in range(1, 9)]
        self.assertEqual(valued.extract(script({"gallery": items}), BASE), [])

    def test_unordered_numbers_are_not_episodes(self):
        items = [{"n": n, "u": f"/show/x/season-1/episode-{n}"} for n in (5, 3, 9, 1, 7)]
        self.assertEqual(valued.extract(script({"episodes": items}), BASE), [])

    def test_too_few_items(self):
        self.assertEqual(valued.extract(script({"episodes": episodes(2)}), BASE), [])

    def test_missing_urls(self):
        items = [{"ep": i, "t": f"T{i}"} for i in range(1, 6)]
        self.assertEqual(valued.extract(script({"episodes": items}), BASE), [])

    def test_scattered_urls_without_evidence(self):
        items = [{"i": i, "u": f"/page{i}/{chr(96 + i)}{chr(97 + i)}x"} for i in range(1, 9)]
        self.assertEqual(valued.extract(script({"things": items}), BASE), [])

    def test_unrelated_numbers_with_urls_but_no_episode_hint(self):
        items = [{"i": i, "u": f"/news/story-{i}"} for i in range(1, 9)]
        self.assertEqual(valued.extract(script({"stories": items}), BASE), [])


class RobustnessTest(unittest.TestCase):
    def test_garbage_does_not_raise(self):
        for text in ("", "<script>", "<script>var a = [{{{;</script>", "<script>x = [" + "[" * 5000 + "</script>", "<script>" + "a=1;" * 3000 + "</script>"):
            valued.extract(text, BASE)

    def test_deep_nesting_is_survived(self):
        value = current = []
        for _ in range(500):
            nxt = []
            current.append(nxt)
            current = nxt
        valued.extract(script(value), BASE)

    def test_duplicate_urls_are_kept_once(self):
        items = episodes(4) + episodes(4)
        found = valued.extract(script({"episodes": items}), BASE)
        self.assertLessEqual(len(found), 4)

    def test_season_keys(self):
        self.assertEqual(valued.season_of_key("2"), 2)
        self.assertEqual(valued.season_of_key("season3"), 3)
        self.assertEqual(valued.season_of_key("s4"), 4)
        self.assertIsNone(valued.season_of_key("episodes"))


if __name__ == "__main__":
    unittest.main()
