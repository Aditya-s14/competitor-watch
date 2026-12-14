"""Company website: positioning (title / description) and named offer patterns.

Free-form marketing pages are too noisy to diff wholesale, so each company
declares the few things worth watching as named regexes in the config.
"""
import html
import re

from ..http import fetch
from .common import fact, visible_text

TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
DESC = re.compile(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', re.I)


def parse(page, patterns):
    facts = []
    m = TITLE.search(page)
    if m:
        facts.append(fact("product", "web_title", "Website headline", html.unescape(m.group(1)).strip()))
    m = DESC.search(page)
    if m:
        facts.append(fact("product", "web_description", "Website description",
                          html.unescape(m.group(1)).strip()[:300]))
    text = visible_text(page)
    for name, pattern in patterns.items():
        m = re.search(pattern, text, re.I)
        if m:
            value = re.sub(r"\s+", " ", m.group(1 if m.groups() else 0)).strip()
            # Sites show another offer to visitors abroad; keep the two apart so a
            # run from a different country is not read as the offer changing.
            abroad = bool(re.search(r"[$€£]", value))
            facts.append(fact("offer", f"web:{name}" + (":intl" if abroad else ""),
                              name.replace("_", " ").capitalize() + (" (seen from abroad)" if abroad else ""), value))
    return facts


def collect(company, settings):
    url = company["website"]
    text = fetch(url, settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30))
    return url, text, parse(text, company.get("web_patterns", {}))
