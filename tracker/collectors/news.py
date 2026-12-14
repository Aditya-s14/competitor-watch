"""Google News RSS: launches, pricing moves and funding that never hit a pricing page."""
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from ..http import fetch

TAGS = {
    "pricing": ["price", "pricing", "subscription", "plan", "tariff", "discount", "free trial", "paywall", "₹"],
    "launch": ["launch", "rolls out", "roll out", "introduc", "unveil", "new feature", "debut", "expands", "foray"],
    "funding": ["raise", "funding", "ipo", "valuation", "drhp", "investor", "series "],
    "financials": ["revenue", "profit", "loss", "fy2", "arr", "ebitda"],
    "partnership": ["partner", "tie-up", "ties up", "acquire", "acquisition", "deal"],
    "ai": [" ai ", "ai-", "genai", "artificial intelligence"],
}


def tag(title):
    t = f" {title.lower()} "
    return [name for name, words in TAGS.items() if any(w in t for w in words)]


def parse(xml_text, max_age_days=120, now=None):
    now = now or datetime.now(timezone.utc)
    items = []
    for item in ET.fromstring(xml_text).iter("item"):
        title = (item.findtext("title") or "").strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate"))
        except Exception:
            continue
        if now - published > timedelta(days=max_age_days):
            continue
        publisher = (item.findtext("source") or "").strip()
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3]
        items.append({"title": title, "url": item.findtext("link") or "",
                      "publisher": publisher, "published_at": published.isoformat(),
                      "tags": tag(title)})
    return sorted(items, key=lambda i: i["published_at"], reverse=True)


def collect(company, settings):
    q = urllib.parse.quote(company["news_query"])
    c = settings.get("country", "in").upper()
    url = f"https://news.google.com/rss/search?q={q}&hl=en-{c}&gl={c}&ceid={c}:en"
    text = fetch(url, settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30))
    return url, text, parse(text, settings.get("news_max_age_days", 120))
