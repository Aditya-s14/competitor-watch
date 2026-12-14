"""Google Play product page: price band, last update, what's new, installs."""
import re
from datetime import datetime

from ..http import fetch
from .common import clean, fact, money

# The page embeds other apps' price bands too ("similar apps"). The app's own
# band is the one that directly follows its install-count block.
OWN = re.compile(r'\["[\d,]+\+",(\d+),(\d+),"[^"]+"\].{0,120}?\["([^"\]]*?per item)"', re.S)
UPDATED = re.compile(r'Updated on</div><div[^>]*>([^<]+)<')
WHATS_NEW = re.compile(r'itemprop="description">(.*?)</div>', re.S)
RATING = re.compile(r'aria-label="Rated ([\d.]+) stars')
TITLE = re.compile(r'<h1[^>]*>(?:<span[^>]*>)?(.*?)</', re.S)


def iso_date(s):
    """Play renders 'Dec 11, 2026' or '13 Dec 2026' depending on the edge
    locale; normalise so a format flip is never reported as an update."""
    s = s.strip().replace("Sept", "Sep")
    for fmt in ("%b %d, %Y", "%d %b %Y", "%B %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return s


def parse(page):
    facts = []
    m = OWN.search(page)
    if m:
        lo_hi = [money(p) for p in re.split(r"\s[–-]\s", m.group(3))]
        facts.append(fact("pricing", "play_iap_range", "Google Play in-app price band",
                          [p for p in lo_hi if p is not None]))
        facts.append(fact("metric", "play_installs", "Google Play installs", int(m.group(2))))
    notes = [clean(n) for n in WHATS_NEW.findall(page)]
    m = UPDATED.search(page)
    if m:
        facts.append(fact("product", "android_updated", "Android app updated", iso_date(m.group(1)),
                          {"notes": notes[-1][:600] if notes else ""}))
    m = RATING.search(page)
    if m:
        facts.append(fact("metric", "play_rating", "Google Play rating", float(m.group(1))))
    m = TITLE.search(page)
    if m and clean(m.group(1)):
        facts.append(fact("product", "play_title", "Google Play title", clean(m.group(1))))
    return facts


def collect(company, settings):
    c = settings.get("country", "in").upper()
    url = f"https://play.google.com/store/apps/details?id={company['play_package']}&hl=en_{c}&gl={c}"
    text = fetch(url, settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30))
    return url, text, parse(text)
