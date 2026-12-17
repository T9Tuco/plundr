import html
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze
from corpus import CASES

RESULTS = []
BUDGET = 400


def make_fetch(pages):
    calls = [0]

    def fetch(url, referer=None):
        calls[0] += 1
        if calls[0] > BUDGET:
            raise RuntimeError("fetch budget exceeded")
        key = url if url in pages else url.split("#")[0]
        if key in pages:
            return key, pages[key]
        raise OSError(f"unknown url {url}")
    return fetch


def judge(case):
    fetch = make_fetch(case["pages"])
    try:
        got = analyze.discover(fetch, case["start"], (case["start"], case["pages"][case["start"]]))
    except Exception as exc:
        return f"crashed: {type(exc).__name__}: {exc}"
    expect = case["expect"]
    if expect is None:
        return None if got is None else f"expected None, got seasons {sorted((got.get('seasons') or {}))}"
    if not isinstance(got, dict):
        return "expected a series, got None"
    counts = {s: len(v) for s, v in (got.get("seasons") or {}).items()}
    if counts != expect["seasons"]:
        return f"counts {counts} != {expect['seasons']}"
    if expect["name"] is not None and (got.get("name") or "").strip() != expect["name"]:
        return f"name {got.get('name')!r} != {expect['name']!r}"
    return None


class CorpusRun(unittest.TestCase):
    def test_cases(self):
        for case in CASES:
            with self.subTest(case=case["id"], hard=case["hard"]):
                problem = judge(case)
                RESULTS.append((case, problem))
                if not case["hard"]:
                    self.assertIsNone(problem, case["note"])


class CorpusSelfCheck(unittest.TestCase):
    def test_sizes(self):
        pos = [c for c in CASES if c["expect"]]
        neg = [c for c in CASES if c["expect"] is None]
        hard = [c for c in pos if c["hard"]]
        self.assertGreaterEqual(len(pos), 70)
        self.assertGreaterEqual(len(neg), 30)
        self.assertTrue(0.10 <= len(hard) / len(pos) <= 0.20, len(hard) / len(pos))
        self.assertEqual(len({c["id"] for c in CASES}), len(CASES))

    def test_pages_and_start(self):
        for c in CASES:
            with self.subTest(case=c["id"]):
                self.assertIn(c["start"], c["pages"])
                self.assertTrue(all(isinstance(h, str) for h in c["pages"].values()))

    def test_expected_counts_match_generator_metadata(self):
        for c in CASES:
            if not c["expect"]:
                self.assertIsNone(c["eps"])
                continue
            with self.subTest(case=c["id"]):
                blob = "".join(c["pages"].values())
                self.assertEqual({s: len(v) for s, v in c["eps"].items()}, c["expect"]["seasons"])
                tokens = [t for v in c["eps"].values() for t in v]
                self.assertEqual(len(set(tokens)), len(tokens))
                for t in tokens:
                    self.assertTrue(t in blob or html.escape(t) in blob or html.escape(t, quote=False) in blob, t)

    def test_names_present_in_start_page(self):
        for c in CASES:
            if c["expect"] and c["expect"]["name"]:
                with self.subTest(case=c["id"]):
                    self.assertIn(c["expect"]["name"], c["pages"][c["start"]])


def tearDownModule():
    done = list(RESULTS)
    if not done:
        return
    def tally(rows):
        return sum(p is None for _, p in rows), sum(p is not None for _, p in rows)
    groups = {
        "positive": [r for r in done if r[0]["expect"] and not r[0]["hard"]],
        "hard": [r for r in done if r[0]["hard"]],
        "negative": [r for r in done if r[0]["expect"] is None],
    }
    parts = []
    for k, rows in groups.items():
        ok, bad = tally(rows)
        parts.append(f"{k} {ok} passed / {bad} failed")
    print(f"\nCORPUS SUMMARY: {'; '.join(parts)}")
    for c, p in done:
        if p is not None and c["hard"]:
            print(f"  hard fail {c['id']}: {p}")
