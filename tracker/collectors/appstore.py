"""Apple App Store: the one place every consumer app must publish its prices.

Two sources:
  appstore_api  - iTunes lookup API (JSON): title, description, rating.
  appstore_page - product page (HTML): the "In-App Purchases" price list, plus
                  version and release notes. Old layouts are parsed too, so the
                  same parser can replay archived copies of the page.

Caveat that shapes the diff rules: Apple lists only the *top* in-app purchases,
so an item entering or leaving the list can mean popularity moved, not that the
catalogue changed. A changed price on an item that stays listed is unambiguous.
"""
import json
import re
from datetime import datetime

from ..http import fetch
from .common import clean, fact, money, slug

MODERN = re.compile(
    r'<div class="text-pair[^"]*">\s*<span>(.*?)</span>\s*<span>(.*?)</span>', re.S)
LEGACY = re.compile(
    r'list-with-numbers__item__title">(.*?)</span>\s*</span>\s*'
    r'<span class="list-with-numbers__item__price[^"]*">(.*?)</span>', re.S)
VERSION = re.compile(r'(?:whats-new__latest__version">|"primarySubtitle":")Version ([\d.]+)')
WHATS_NEW = re.compile(
    r'"text":"((?:[^"\\]|\\.)*)","style":"overview"[^{}]*?'
    r'"primarySubtitle":"Version ([\d.]+)","secondarySubtitle":"([^"]+)"')

PERIODS = [("year", 12), ("annual", 12), ("half", 6), ("6 month", 6),
           ("quarter", 3), ("3 month", 3), ("month", 1), ("week", 0.25)]


def classify(name):
    """Bucket an in-app purchase so unlike things are never compared."""
    n = name.lower()
    if "coin" in n:
        return "coin_pack", None
    for word, months in PERIODS:
        if word in n:
            return "subscription", months
    if any(w in n for w in ("premium", "plan", "subscription", "vip", "pass")):
        return "subscription", None
    return "other", None


def parse_page(page, currency="₹"):
    pairs = MODERN.findall(page) or LEGACY.findall(page)
    by_name = {}
    for raw_name, raw_price in pairs:
        name, price = clean(raw_name), clean(raw_price)
        if currency not in price or money(price) is None:
            continue
        by_name.setdefault(name, set()).add(money(price))
    facts = []
    for name, prices in by_name.items():
        kind, months = classify(name)
        # A name can carry several prices (regional / legacy SKUs), so the
        # value is the sorted price list rather than a single number.
        facts.append(fact("pricing", f"iap:{slug(name)}", name, sorted(prices),
                          {"kind": kind, "months": months}))
    m = WHATS_NEW.search(page)
    if m:
        try:
            notes = json.loads(f'"{m.group(1)}"')
        except ValueError:
            notes = m.group(1)
        try:
            released = datetime.strptime(m.group(3)[:15], "%a %b %d %Y").date().isoformat()
        except ValueError:
            released = ""
        facts.append(fact("product", "ios_version", "iOS app version", m.group(2),
                          {"released": released, "notes": notes.strip()[:600]}))
    else:
        m = VERSION.search(page)
        if m:
            facts.append(fact("product", "ios_version", "iOS app version", m.group(1)))
    return facts


def parse_lookup(text):
    results = json.loads(text).get("results", [])
    if not results:
        return []
    r = results[0]
    desc = (r.get("description") or "").strip()
    out = [
        fact("product", "ios_title", "App Store title", r.get("trackName")),
        fact("product", "ios_description", "App Store description", desc[:400]),
        fact("metric", "ios_rating", "App Store rating", round(r.get("averageUserRating") or 0, 2)),
        fact("metric", "ios_rating_count", "App Store ratings", r.get("userRatingCount") or 0),
    ]
    return [f for f in out if f["value"] not in (None, "")]


def collect_api(company, settings):
    url = (f"https://itunes.apple.com/lookup?id={company['appstore_id']}"
           f"&country={settings.get('country', 'in')}")
    text = fetch(url, settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30))
    return url, text, parse_lookup(text)


def collect_page(company, settings):
    url = f"https://apps.apple.com/{settings.get('country', 'in')}/app/id{company['appstore_id']}"
    text = fetch(url, settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30))
    return url, text, parse_page(text, settings.get("currency", "₹"))
