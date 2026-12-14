"""Run with:  python -m unittest discover tests -v"""
import json
import tempfile
import unittest
from pathlib import Path

from tracker import insights, pipeline, store
from tracker.collectors import appstore, news, playstore, portfolio, website
from tracker.diff import diff, health

MODERN = '''<ul><li><div class="text-pair svelte-1"><span>Premium Monthly</span> <span>₹&nbsp;99</span> </div></li>
<li><div class="text-pair svelte-1"><span>Premium Yearly</span> <span>₹&nbsp;899</span> </div></li>
<li><div class="text-pair svelte-1"><span>Quarterly Premium</span> <span>₹&nbsp;299</span> </div></li>
<li><div class="text-pair svelte-1"><span>Quarterly Premium </span> <span>₹&nbsp;499</span> </div></li>
<li><div class="text-pair svelte-1"><span>80 coins</span> <span>₹&nbsp;39</span> </div></li></ul>
{"text":"New: sleep timer.\\nBug fixes.","style":"overview","wantsCollapsedNewlines":true,"primarySubtitle":"Version 3.8.6","secondarySubtitle":"Fri Dec 04 2026 06:53:00 GMT+0000 (Coordinated Universal Time)"}'''

LEGACY = '''<li class="list-with-numbers__item">
<span class="list-with-numbers__item__title"><span class="truncate-single-line">Buy coins worth ₹29</span></span>
<span class="list-with-numbers__item__price small-hide">₹&nbsp;29</span></li>
<p class="l-column whats-new__latest__version">Version 2.1.6</p>'''

PLAY = '''["Jun 20, 2018",[1,2]],null,null,["100,000,000+",100000000,148770767,"100M+"],null,null,[2],["₹9.00 - ₹16,800.00 per item",[0]]
["Install"],null,[1,1,0],["₹39.00 – ₹499.00 per item",[0]]
<div class="lXlx5">Updated on</div><div class="xg1aie">13 Dec 2026</div>
<div itemprop="description">Brand new design.</div>'''


def by_key(facts):
    return {f["key"]: f for f in facts}


class Parsers(unittest.TestCase):
    def test_appstore_modern_layout(self):
        f = by_key(appstore.parse_page(MODERN))
        self.assertEqual(f["iap:premium-monthly"]["value"], [99.0])
        self.assertEqual(f["iap:quarterly-premium"]["value"], [299.0, 499.0])  # same name, two SKUs
        self.assertEqual(f["iap:premium-yearly"]["detail"], {"kind": "subscription", "months": 12})
        self.assertEqual(f["iap:80-coins"]["detail"]["kind"], "coin_pack")
        self.assertEqual(f["ios_version"]["value"], "3.8.6")
        self.assertEqual(f["ios_version"]["detail"]["released"], "2026-12-04")
        self.assertIn("sleep timer", f["ios_version"]["detail"]["notes"])

    def test_appstore_legacy_layout_from_archive(self):
        f = by_key(appstore.parse_page(LEGACY))
        self.assertEqual(f["iap:buy-coins-worth-29"]["value"], [29.0])
        self.assertEqual(f["ios_version"]["value"], "2.1.6")

    def test_play_takes_own_price_band_not_a_similar_apps(self):
        f = by_key(playstore.parse(PLAY))
        self.assertEqual(f["play_iap_range"]["value"], [9.0, 16800.0])
        self.assertEqual(f["play_installs"]["value"], 148770767)

    def test_play_date_format_is_normalised(self):
        self.assertEqual(playstore.iso_date("13 Dec 2026"), playstore.iso_date("Dec 13, 2026"))
        self.assertEqual(playstore.iso_date("14 Sept 2018"), "2018-09-14")

    def test_website_named_pattern(self):
        page = "<title>Kuku</title><p>Unlock 3 Day Free Trial of premium for just ₹1 ! Start</p>"
        f = by_key(website.parse(page, {"trial_offer": r"(\d+ Day Free Trial[^!.]{0,80}?₹\s?\d+)"}))
        self.assertEqual(f["web:trial_offer"]["value"], "3 Day Free Trial of premium for just ₹1")

    def test_news_tags(self):
        self.assertEqual(news.tag("Kuku FM launches new subscription plan"), ["pricing", "launch"])


class Diffing(unittest.TestCase):
    def setUp(self):
        self.base = appstore.parse_page(MODERN)

    def changed(self, mutate):
        new = json.loads(json.dumps(self.base))
        mutate(new)
        return diff("appstore_page", self.base, new)

    def test_identical_snapshots_are_silent(self):
        self.assertEqual(self.changed(lambda f: None), [])

    def test_price_increase_is_high_with_percentage(self):
        (c,) = self.changed(lambda f: f[0].update(value=[129.0]))
        self.assertEqual((c["change_type"], c["severity"], c["delta_pct"]), ("price_increase", "high", 30.3))
        self.assertIn("₹99 → ₹129", c["summary"])

    def test_price_decrease(self):
        (c,) = self.changed(lambda f: f[1].update(value=[799.0]))
        self.assertEqual(c["change_type"], "price_decrease")

    def test_extra_sku_under_same_name_is_not_a_reprice(self):
        (c,) = self.changed(lambda f: f[2].update(value=[299.0, 499.0, 699.0]))
        self.assertEqual((c["change_type"], c["severity"]), ("price_point_added", "medium"))

    def test_item_leaving_top_list_is_medium_not_high(self):
        (c,) = self.changed(lambda f: f.pop(0))
        self.assertEqual((c["change_type"], c["severity"]), ("iap_delisted", "medium"))

    def test_release_with_real_notes_outranks_boilerplate(self):
        def bump(notes):
            def m(f):
                f[-1].update(value="3.9.0", detail={"notes": notes})
            return m
        self.assertEqual(self.changed(bump("Introducing offline downloads"))[0]["severity"], "medium")
        self.assertEqual(self.changed(bump("Bug fixes and performance improvements"))[0]["severity"], "low")

    def test_changed_notes_alone_do_not_fire(self):
        self.assertEqual(self.changed(lambda f: f[-1]["detail"].update(notes="reworded")), [])

    def test_metrics_never_fire(self):
        a = [{"category": "metric", "key": "r", "label": "r", "value": 4.1, "detail": None}]
        b = [{"category": "metric", "key": "r", "label": "r", "value": 4.2, "detail": None}]
        self.assertEqual(diff("appstore_api", a, b), [])


class Safety(unittest.TestCase):
    def test_page_without_prices_is_quarantined(self):
        self.assertEqual(health("appstore_page", appstore.parse_page("<html>blocked</html>"))[0], "suspect")
        self.assertEqual(health("appstore_page", appstore.parse_page(MODERN))[0], "ok")

    def test_broken_scrape_between_good_ones_is_skipped_and_replay_is_idempotent(self):
        db = store.connect(Path(tempfile.mkdtemp()) / "t.db")
        good = appstore.parse_page(MODERN)
        pricier = json.loads(json.dumps(good))
        pricier[0]["value"] = [149.0]
        for when, status, facts in [("2026-01-01", "ok", good), ("2026-01-02", "suspect", []),
                                    ("2026-01-03", "ok", pricier)]:
            store.add_snapshot(db, 1, "x", "appstore_page", when, "live", status, facts)
        first = pipeline.replay(db, "x", "appstore_page")
        self.assertEqual([c["change_type"] for c in first], ["price_increase"])
        self.assertEqual(first[0]["previous_at"], "2026-01-01")
        self.assertEqual(pipeline.replay(db, "x", "appstore_page"), [])  # no duplicate alert

    def test_item_relisted_at_new_price_is_a_reprice(self):
        db = store.connect(Path(tempfile.mkdtemp()) / "t.db")
        f = lambda price: [{"category": "pricing", "key": "iap:premium", "label": "Premium",
                            "value": [price], "detail": None}]
        other = [{"category": "pricing", "key": "iap:coins", "label": "Coins", "value": [9.0], "detail": None}]
        for when, facts in [("2026-01-01", f(109.0) + other), ("2026-02-01", other),
                            ("2026-03-01", f(129.0) + other)]:
            store.add_snapshot(db, 1, "x", "appstore_page", when, "live", "ok", facts)
        kinds = [(c["change_type"], c["delta_pct"]) for c in pipeline.replay(db, "x", "appstore_page")]
        self.assertEqual(kinds, [("iap_delisted", None), ("price_increase", 18.3)])

    def test_item_missing_from_one_sample_is_not_a_change(self):
        # The App Store shows a different sample of purchases per request.
        db = store.connect(Path(tempfile.mkdtemp()) / "t.db")
        item = lambda key, price: {"category": "pricing", "key": key, "label": key, "value": [price], "detail": None}
        a, b, c = item("iap:yearly", 899.0), item("iap:quarterly", 349.0), item("iap:coins", 39.0)
        for when, facts in [("2026-12-01", [a, b]), ("2026-12-02", [a, c]), ("2026-12-03", [a, b])]:
            store.add_snapshot(db, 1, "x", "appstore_page", when, "live", "ok", facts)
        got = [(x["change_type"], x["key"]) for x in pipeline.replay(db, "x", "appstore_page")]
        self.assertEqual(got, [("iap_listed", "iap:coins")])  # first sighting only; no drop, no return

    def test_offer_seen_from_abroad_is_kept_apart(self):
        pattern = {"trial_offer": r"(\d+ Day Free Trial[^!.]{0,80}?[₹$]\s?\d+)"}
        home = by_key(website.parse("<p>Unlock 3 Day Free Trial for just ₹1!</p>", pattern))
        away = by_key(website.parse("<p>Unlock 7 Day Free Trial for just $2!</p>", pattern))
        self.assertIn("web:trial_offer", home)
        self.assertEqual(list(away), ["web:trial_offer:intl"])


LOOKUP = json.dumps({"results": [
    {"wrapperType": "artist", "artistName": "Maker"},
    {"wrapperType": "software", "trackId": 1, "trackName": "Radio: Stories", "releaseDate": "2021-06-13T07:00:00Z",
     "primaryGenreName": "Entertainment", "primaryGenreId": 6016, "userRatingCount": 900},
    {"wrapperType": "software", "trackId": 2, "trackName": "Radio TV", "releaseDate": "2026-12-05T08:00:00Z",
     "primaryGenreName": "Entertainment", "primaryGenreId": 6016, "userRatingCount": 3}]})


class Portfolio(unittest.TestCase):
    def test_apps_are_facts_and_ranks_are_metrics(self):
        f = by_key(portfolio.parse(LOOKUP, lambda app, genre: (84, 18) if app == "2" else (None, 50)))
        self.assertEqual(f["app:2"]["detail"], {"released": "2026-12-05", "genre": "Entertainment"})
        self.assertEqual((f["gross_genre_rank:2"]["category"], f["gross_genre_rank:2"]["value"]), ("metric", 18))
        self.assertIsNone(f["gross_rank:1"]["value"])  # outside the chart

    def test_new_app_on_developer_account_is_a_high_severity_launch(self):
        both = portfolio.parse(LOOKUP)
        before = [x for x in both if not x["key"].endswith(":2")]
        (c,) = diff("portfolio", before, both)
        self.assertEqual((c["change_type"], c["severity"]), ("app_launched", "high"))
        self.assertIn("Radio TV", c["summary"])


class Insights(unittest.TestCase):
    def view(self):
        app = lambda i, name, released, flagship, rank: {
            "id": i, "name": name, "released": released, "genre": "Entertainment", "flagship": flagship,
            "ratings": 1, "gross": None, "gross_genre": rank}
        plan = lambda label, prices, months: {"label": label, "prices": prices, "kind": "subscription",
                                              "months": months, "per_month": None}
        return {"generated_at": "2026-12-14T00:00:00+00:00",
                "companies": [{"id": "a", "name": "Radio"}, {"id": "b", "name": "Rival"}],
                "portfolio": {"a": [app("1", "Radio: Stories", "2021-06-13", True, 50),
                                    app("2", "Radio TV: Dramas", "2026-12-05", False, 18)],
                              "b": [app("3", "Rival", "2020-01-01", True, 11)]},
                "current": {"a": {"prices": [plan("Monthly", [99.0], 1), plan("Yearly", [899.0], 12),
                                             plan("Quarterly", [299.0, 499.0, 699.0], 3)]},
                            "b": {"prices": [plan("Premium", [129.0], None)]}}}

    def test_rules_fire_on_the_right_evidence(self):
        v, a = self.view(), {"id": "a", "name": "Radio"}
        self.assertIn("launched a new app in the last 60 days: Radio TV (5 Dec)", insights.launches(v, a)[1])
        self.assertIn("#18 against #50", insights.sibling_outearns(v, a)[1])
        self.assertIn("Rival is the #11", insights.earnings_gap(v)[1])
        self.assertIn("₹75 a month, 24% less", insights.yearly_saving(v, a)[1])
        self.assertIn("3 different prices", insights.price_test(v, a)[1])

    def test_rules_stay_silent_without_evidence(self):
        v, b = self.view(), {"id": "b", "name": "Rival"}
        self.assertEqual([insights.launches(v, b), insights.sibling_outearns(v, b),
                          insights.yearly_saving(v, b), insights.price_test(v, b)], [None] * 4)

    def test_only_the_strongest_few_are_shown(self):
        top = insights.build(self.view(), limit=2)
        self.assertEqual(len(top), 2)
        self.assertIn("launched", top[0]["text"])


class Config(unittest.TestCase):
    def test_fallback_toml_reader_handles_the_config_shape(self):
        from tracker.config import _mini_toml
        cfg = _mini_toml("[settings]\ncountry = \"in\"  # note\nn = 30\n[[company]]\nid = 'a'\n"
                         "[company.web_patterns]\nx = '(\\d+ Day)'\n[[company]]\nid = 'b'\n")
        self.assertEqual(cfg["settings"], {"country": "in", "n": 30})
        self.assertEqual(cfg["company"], [{"id": "a", "web_patterns": {"x": r"(\d+ Day)"}}, {"id": "b"}])


if __name__ == "__main__":
    unittest.main()
