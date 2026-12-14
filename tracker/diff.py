"""Change detection: compare two normalised snapshots of the same source.

Pure functions, no I/O, so every rule is unit-testable. The rules encode what a
pricing or product person would actually want to be woken up for.
"""
import re

# A snapshot missing one of these is a scraper problem, not a market event.
# It is stored as 'suspect' and never diffed, so a broken parser cannot
# announce that a competitor "removed all its plans".
EXPECTED = {
    "appstore_page": ["pricing"],
    "appstore_api": ["product"],
    "play_store": ["pricing", "product"],
    "website": ["product"],
    "portfolio": ["product"],
}

# Release notes are mostly "bug fixes and improvements"; these words mark the
# releases that actually say something.
SIGNAL = re.compile(r"\b(new|introduc\w*|launch\w*|you can|redesign\w*|refresh\w*|added|feature\w*)\b", re.I)


def health(source, facts):
    have = {f["category"] for f in facts}
    missing = [c for c in EXPECTED.get(source, []) if c not in have]
    return ("suspect", f"no {', '.join(missing)} facts parsed") if missing else ("ok", None)


def rupees(v):
    if isinstance(v, list):
        return ", ".join(rupees(x) for x in v)
    if isinstance(v, (int, float)):
        return f"₹{v:,.0f}" if float(v).is_integer() else f"₹{v:,.2f}"
    return str(v)


def _pricing(key, label, old, new):
    is_iap = key.startswith("iap:")
    if old is None:
        kind = "iap_listed" if is_iap else "added"
        return kind, "medium", None, f"{label} first seen on the price list, at {rupees(new)}"
    if new is None:
        kind = "iap_delisted" if is_iap else "removed"
        return kind, "medium", None, f"{label} ({rupees(old)}) no longer listed"
    if len(old) == 1 and len(new) == 1 and old[0]:
        pct = round((new[0] - old[0]) / old[0] * 100, 1)
        kind = "price_increase" if pct > 0 else "price_decrease"
        return kind, "high", pct, f"{label}: {rupees(old)} → {rupees(new)} ({pct:+.0f}%)"
    if key == "play_iap_range" and len(old) == 2 and len(new) == 2:
        part = "ceiling" if old[0] == new[0] else "floor" if old[1] == new[1] else "band"
        return "price_band_changed", "medium", None, (
            f"Google Play price {part} moved: {rupees(old[0])}–{rupees(old[1])} → "
            f"{rupees(new[0])}–{rupees(new[1])}")
    # Several SKUs share this name. A price point joining or leaving the set is
    # a new or retired variant; only a different set altogether is a re-price.
    if set(old) < set(new):
        extra = sorted(set(new) - set(old))
        return "price_point_added", "medium", None, (
            f"{label}: new price point {rupees(extra)} alongside {rupees(old)}")
    if set(new) < set(old):
        gone = sorted(set(old) - set(new))
        return "price_point_removed", "medium", None, (
            f"{label}: price point {rupees(gone)} dropped, {rupees(new)} remains")
    return "price_changed", "high", None, f"{label}: {rupees(old)} → {rupees(new)}"


def _product(key, label, old, new, detail):
    if key in ("ios_version", "android_updated"):
        notes = (detail or {}).get("notes") or ""
        substantive = bool(SIGNAL.search(notes))
        platform = "iOS" if key == "ios_version" else "Android"
        what = f"{platform} release {new}" if key == "ios_version" else f"Android update shipped {new}"
        summary = what + (": " + " ".join(notes.split())[:160] if notes else "")
        return "release", "medium" if substantive else "low", summary
    return "positioning", "medium", f"{label} changed: “{str(old)[:90]}” → “{str(new)[:90]}”"


def diff(source, old_facts, new_facts):
    """Return change dicts between two fact lists from the same source."""
    old = {f["key"]: f for f in old_facts if f["category"] != "metric"}
    new = {f["key"]: f for f in new_facts if f["category"] != "metric"}
    changes = []
    for key in sorted(old.keys() | new.keys()):
        o, n = old.get(key), new.get(key)
        if o and n and o["value"] == n["value"]:
            continue
        ref = n or o
        cat, label = ref["category"], ref["label"]
        ov, nv = (o or {}).get("value"), (n or {}).get("value")
        pct = None
        if cat == "pricing":
            kind, severity, pct, summary = _pricing(key, label, ov, nv)
        elif cat == "offer":
            kind = "offer_added" if o is None else "offer_removed" if n is None else "offer_changed"
            severity = "high" if kind == "offer_changed" else "medium"
            summary = {"offer_added": f"New offer: {nv}", "offer_removed": f"Offer withdrawn: {ov}",
                       "offer_changed": f"Offer changed: “{ov}” → “{nv}”"}[kind]
        elif key.startswith("app:"):  # the developer's list of apps
            d = ref.get("detail") or {}
            if o is None:
                kind, severity = "app_launched", "high"
                summary = f"New app: {nv} ({d.get('genre')}), released {d.get('released')}"
            elif n is None:
                kind, severity, summary = "app_withdrawn", "medium", f"App no longer listed: {ov}"
            else:
                kind, severity, summary = "app_renamed", "medium", f"App renamed: “{ov}” → “{nv}”"
        else:  # product
            if o is None or n is None:
                continue  # a field appearing/disappearing is parser coverage, not news
            kind, severity, summary = _product(key, label, ov, nv, n.get("detail"))
        changes.append({"source": source, "category": cat, "key": key, "label": label,
                        "change_type": kind, "old": ov, "new": nv, "delta_pct": pct,
                        "severity": severity, "summary": summary, "detail": ref.get("detail")})
    return changes
