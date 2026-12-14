import html
import re


def fact(category, key, label, value, detail=None):
    """One normalised observation.

    `value` is what the diff engine compares; `detail` is context carried along
    (release notes, raw strings) that must never trigger a change on its own.
    category: pricing | product | offer | metric
    """
    return {"category": category, "key": key, "label": label,
            "value": value, "detail": detail}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def money(s):
    """'₹ 1,299.00' -> 1299.0 (None if no number)."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", s.replace("\xa0", " "))
    return float(m.group(1).replace(",", "")) if m else None


def visible_text(page):
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()
