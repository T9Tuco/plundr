import copy
import unittest

import fallback
from fallback import FallbackError, available_langs, first_working, normalize, order_entries


def e(host, lang="Deutsch", tag="HD", p="x"):
    return {"lang": lang, "host": host, "tag": tag, "p": p}


def hosts(entries):
    return [x["host"] for x in entries]


class NormalizeTests(unittest.TestCase):
    def test_canonical(self):
        for name in fallback.DEFAULT_RANKING:
            self.assertEqual(normalize(name), name)

    def test_case_and_space(self):
        self.assertEqual(normalize("  voe "), "VOE")
        self.assertEqual(normalize("VIDOZA"), "Vidoza")

    def test_dood_variants(self):
        for label in ("Dood", "DoodStream", "doodstream", "dood.to", "Dood Stream"):
            self.assertEqual(normalize(label), "Doodstream")

    def test_lulu_variants(self):
        for label in ("lulustream", "Luluvdo", "LULU"):
            self.assertEqual(normalize(label), "Luluvdo")

    def test_domain_suffix(self):
        self.assertEqual(normalize("voe.sx"), "VOE")
        self.assertEqual(normalize("filemoon.to"), "Filemoon")

    def test_unknown_lowercased(self):
        self.assertEqual(normalize(" Streamtape "), "streamtape")

    def test_none_and_empty(self):
        self.assertEqual(normalize(None), "")
        self.assertEqual(normalize(""), "")
        self.assertEqual(normalize("   "), "")

    def test_non_string(self):
        self.assertEqual(normalize(5), "5")


class OrderTests(unittest.TestCase):
    def test_default_ranking_order(self):
        data = [e("Doodstream"), e("Luluvdo"), e("Vidmoly"), e("Filemoon"), e("Vidoza"), e("VOE")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), fallback.DEFAULT_RANKING)

    def test_lang_filter_excludes_others_by_default(self):
        data = [e("VOE", "English"), e("Vidoza", "Deutsch")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["Vidoza"])

    def test_allow_other_langs_appends_after(self):
        data = [e("VOE", "English"), e("Doodstream", "Deutsch"), e("Vidoza", "English")]
        out = order_entries(data, "Deutsch", allow_other_langs=True)
        self.assertEqual([(x["lang"], x["host"]) for x in out],
                         [("Deutsch", "Doodstream"), ("English", "VOE"), ("English", "Vidoza")])

    def test_lang_case_insensitive(self):
        data = [e("VOE", "DEUTSCH"), e("Vidoza", "deutsch")]
        self.assertEqual(len(order_entries(data, "Deutsch")), 2)

    def test_lang_exact_not_prefix(self):
        data = [e("VOE", "Deutsch Sub"), e("Vidoza", "Deutsch")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["Vidoza"])

    def test_lang_none_keeps_all(self):
        data = [e("VOE", "English"), e("Vidoza", "Deutsch"), e("X", None)]
        self.assertEqual(len(order_entries(data)), 3)

    def test_lang_none_ranks_across_languages(self):
        data = [e("Vidoza", "English"), e("VOE", "Deutsch")]
        self.assertEqual(hosts(order_entries(data)), ["VOE", "Vidoza"])

    def test_unknown_after_known(self):
        data = [e("Mystery"), e("Doodstream")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["Doodstream", "Mystery"])

    def test_unknown_stable_by_original_order(self):
        data = [e("Zed"), e("Alpha"), e("Mid")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["Zed", "Alpha", "Mid"])

    def test_unknown_groups_by_host_first_seen(self):
        data = [e("Zed", tag="SD"), e("Alpha"), e("Zed", tag="HD")]
        out = order_entries(data, "Deutsch")
        self.assertEqual([(x["host"], x["tag"]) for x in out],
                         [("Zed", "HD"), ("Zed", "SD"), ("Alpha", "HD")])

    def test_quality_hd_before_sd(self):
        data = [e("VOE", tag="SD", p="a"), e("VOE", tag="HD", p="b")]
        self.assertEqual([x["p"] for x in order_entries(data, "Deutsch")], ["b", "a"])

    def test_quality_other_tags_last(self):
        data = [e("VOE", tag="CAM", p="a"), e("VOE", tag="SD", p="b"), e("VOE", tag="HD", p="c"), e("VOE", tag=None, p="d")]
        self.assertEqual([x["p"] for x in order_entries(data, "Deutsch")], ["c", "b", "a", "d"])

    def test_quality_does_not_beat_hoster_rank(self):
        data = [e("Doodstream", tag="HD"), e("VOE", tag="SD")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["VOE", "Doodstream"])

    def test_quality_case_insensitive(self):
        data = [e("VOE", tag="sd", p="a"), e("VOE", tag=" hd ", p="b")]
        self.assertEqual([x["p"] for x in order_entries(data, "Deutsch")], ["b", "a"])

    def test_duplicates_stable(self):
        data = [e("VOE", p="1"), e("VOE", p="2"), e("VOE", p="3")]
        self.assertEqual([x["p"] for x in order_entries(data, "Deutsch")], ["1", "2", "3"])

    def test_alias_labels_rank_like_canonical(self):
        data = [e("Dood"), e("lulustream"), e("voe")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["voe", "lulustream", "Dood"])

    def test_custom_ranking(self):
        data = [e("VOE"), e("Doodstream"), e("Vidoza")]
        out = order_entries(data, "Deutsch", ranking=["Doodstream", "Vidoza"])
        self.assertEqual(hosts(out), ["Doodstream", "Vidoza", "VOE"])

    def test_custom_ranking_aliases(self):
        data = [e("VOE"), e("Doodstream")]
        out = order_entries(data, "Deutsch", ranking=["dood", "voe"])
        self.assertEqual(hosts(out), ["Doodstream", "VOE"])

    def test_ranking_duplicates_first_wins(self):
        data = [e("A"), e("B")]
        self.assertEqual(hosts(order_entries(data, "Deutsch", ranking=["B", "A", "B"])), ["B", "A"])

    def test_ranking_unknown_names_ignored(self):
        data = [e("VOE"), e("Vidoza")]
        out = order_entries(data, "Deutsch", ranking=["nothing", "Vidoza", "VOE"])
        self.assertEqual(hosts(out), ["Vidoza", "VOE"])

    def test_empty_ranking_keeps_order(self):
        data = [e("Vidoza"), e("VOE")]
        self.assertEqual(hosts(order_entries(data, "Deutsch", ranking=[])), ["Vidoza", "VOE"])

    def test_ranking_with_none_entries(self):
        data = [e("VOE"), e("Vidoza")]
        out = order_entries(data, "Deutsch", ranking=[None, "Vidoza"])
        self.assertEqual(hosts(out), ["Vidoza", "VOE"])

    def test_missing_keys(self):
        data = [{"p": "1"}, {"host": "VOE"}, {"lang": "Deutsch", "p": "2"}]
        out = order_entries(data)
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0], {"host": "VOE"})

    def test_none_host_is_unknown(self):
        data = [e(None), e("VOE")]
        self.assertEqual(hosts(order_entries(data, "Deutsch")), ["VOE", None])

    def test_empty_and_none_input(self):
        self.assertEqual(order_entries([], "Deutsch"), [])
        self.assertEqual(order_entries(None), [])

    def test_no_match_returns_empty(self):
        self.assertEqual(order_entries([e("VOE", "English")], "Deutsch"), [])

    def test_no_mutation(self):
        data = [e("Doodstream"), e("VOE")]
        snapshot = copy.deepcopy(data)
        out = order_entries(data, "Deutsch", allow_other_langs=True)
        self.assertEqual(data, snapshot)
        self.assertIsNot(out, data)

    def test_returns_same_entry_objects(self):
        item = e("VOE")
        self.assertIs(order_entries([item], "Deutsch")[0], item)

    def test_tuple_input(self):
        self.assertEqual(hosts(order_entries((e("Doodstream"), e("VOE")))), ["VOE", "Doodstream"])

    def test_large_list(self):
        data = [e("Host%d" % (i % 50), p=str(i)) for i in range(20000)]
        data.append(e("VOE", p="last"))
        out = order_entries(data, "Deutsch")
        self.assertEqual(len(out), 20001)
        self.assertEqual(out[0]["p"], "last")


class LangTests(unittest.TestCase):
    def test_first_seen_order(self):
        data = [e("A", "Deutsch"), e("B", "English"), e("C", "Deutsch")]
        self.assertEqual(available_langs(data), ["Deutsch", "English"])

    def test_case_distinct_merged(self):
        data = [e("A", "Deutsch"), e("B", "DEUTSCH")]
        self.assertEqual(available_langs(data), ["Deutsch"])

    def test_missing_and_none_skipped(self):
        self.assertEqual(available_langs([{"host": "A"}, e("B", None), e("C", " "), e("D", "English")]), ["English"])

    def test_empty(self):
        self.assertEqual(available_langs([]), [])
        self.assertEqual(available_langs(None), [])


class FirstWorkingTests(unittest.TestCase):
    def test_first_success(self):
        data = [e("VOE", p="1"), e("Vidoza", p="2")]
        entry, result = first_working(data, lambda x: "url-" + x["p"])
        self.assertEqual((entry["p"], result), ("1", "url-1"))

    def test_falls_through(self):
        calls = []

        def attempt(x):
            calls.append(x["host"])
            if x["host"] != "Vidoza":
                raise ValueError("bad")
            return "ok"

        entry, result = first_working([e("VOE"), e("Filemoon"), e("Vidoza")], attempt)
        self.assertEqual(calls, ["VOE", "Filemoon", "Vidoza"])
        self.assertEqual(result, "ok")

    def test_stops_after_success(self):
        calls = []
        first_working([e("A"), e("B")], lambda x: calls.append(x["host"]))
        self.assertEqual(calls, ["A"])

    def test_falsy_result_is_success(self):
        entry, result = first_working([e("A"), e("B")], lambda x: None)
        self.assertEqual(entry["host"], "A")
        self.assertIsNone(result)

    def test_on_fail_called(self):
        seen = []

        def attempt(x):
            if x["host"] == "A":
                raise RuntimeError("boom")
            return 1

        first_working([e("A"), e("B")], attempt, on_fail=lambda en, ex: seen.append((en["host"], str(ex))))
        self.assertEqual(seen, [("A", "boom")])

    def test_all_fail_message(self):
        def attempt(x):
            raise ValueError("nope " + x["host"])

        with self.assertRaises(FallbackError) as ctx:
            first_working([e("VOE"), e("Vidoza")], attempt)
        text = str(ctx.exception)
        self.assertIn("VOE: nope VOE", text)
        self.assertIn("Vidoza: nope Vidoza", text)

    def test_error_truncated(self):
        def attempt(x):
            raise ValueError("z" * 500)

        with self.assertRaises(FallbackError) as ctx:
            first_working([e("VOE")], attempt)
        self.assertIn("VOE: " + "z" * 80, str(ctx.exception))
        self.assertNotIn("z" * 81, str(ctx.exception))

    def test_empty_entries(self):
        with self.assertRaises(FallbackError) as ctx:
            first_working([], lambda x: 1)
        self.assertEqual(str(ctx.exception), "no hosters to try")

    def test_none_entries(self):
        with self.assertRaises(FallbackError):
            first_working(None, lambda x: 1)

    def test_fallback_error_is_exception(self):
        self.assertTrue(issubclass(FallbackError, Exception))

    def test_keyboard_interrupt_propagates(self):
        def attempt(x):
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            first_working([e("A"), e("B")], attempt)

    def test_system_exit_propagates(self):
        def attempt(x):
            raise SystemExit(2)

        with self.assertRaises(SystemExit):
            first_working([e("A")], attempt)

    def test_keyboard_interrupt_skips_on_fail(self):
        seen = []

        def attempt(x):
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            first_working([e("A")], attempt, on_fail=lambda *a: seen.append(a))
        self.assertEqual(seen, [])

    def test_catch_narrow_lets_others_through(self):
        def attempt(x):
            raise KeyError("k")

        with self.assertRaises(KeyError):
            first_working([e("A"), e("B")], attempt, catch=(ValueError,))

    def test_catch_custom_class(self):
        class ResolveError(Exception):
            pass

        def attempt(x):
            if x["host"] == "A":
                raise ResolveError("r")
            return "fine"

        self.assertEqual(first_working([e("A"), e("B")], attempt, catch=(ResolveError,))[1], "fine")

    def test_max_attempts_default_six(self):
        calls = []

        def attempt(x):
            calls.append(1)
            raise ValueError("x")

        with self.assertRaises(FallbackError):
            first_working([e("H%d" % i) for i in range(100)], attempt)
        self.assertEqual(len(calls), 6)

    def test_max_attempts_custom(self):
        calls = []

        def attempt(x):
            calls.append(1)
            raise ValueError("x")

        with self.assertRaises(FallbackError):
            first_working([e("H%d" % i) for i in range(10)], attempt, max_attempts=2)
        self.assertEqual(len(calls), 2)

    def test_success_beyond_limit_not_reached(self):
        def attempt(x):
            if x["host"] == "H3":
                return "ok"
            raise ValueError("x")

        with self.assertRaises(FallbackError):
            first_working([e("H%d" % i) for i in range(5)], attempt, max_attempts=3)

    def test_max_attempts_zero(self):
        with self.assertRaises(FallbackError):
            first_working([e("A")], lambda x: 1, max_attempts=0)

    def test_missing_host_in_message(self):
        def attempt(x):
            raise ValueError("bad")

        with self.assertRaises(FallbackError) as ctx:
            first_working([{"p": "1"}], attempt)
        self.assertIn("?: bad", str(ctx.exception))

    def test_generator_input(self):
        entry, _ = first_working((x for x in [e("A")]), lambda x: 1)
        self.assertEqual(entry["host"], "A")

    def test_works_with_order_entries(self):
        data = [e("Doodstream"), e("VOE")]
        entry, _ = first_working(order_entries(data, "Deutsch"), lambda x: x["host"])
        self.assertEqual(entry["host"], "VOE")


if __name__ == "__main__":
    unittest.main()
