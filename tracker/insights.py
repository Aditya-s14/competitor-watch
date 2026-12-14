"""Turn the data into the few sentences a person would actually say out loud.

Each rule is a plain function of the dashboard view: no model, no network, so
every sentence is reproducible and traceable to rows the reader can open.
A rule returns (weight, sentence, what to open as evidence) or nothing.
"""
from datetime import datetime, timedelta


def _short(app_name):
    return app_name.split(":")[0].split(" - ")[0].strip()


def _inr(v):
    return f"₹{v:,.0f}"


def _day(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def _list(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def launches(view, c, window_days=60):
    now = datetime.fromisoformat(view["generated_at"]).replace(tzinfo=None)
    new = [a for a in view["portfolio"][c["id"]] if not a["flagship"] and a["released"]
           and now - datetime.fromisoformat(a["released"]) <= timedelta(days=window_days)]
    if not new:
        return None
    names = _list([f"{_short(a['name'])} ({_day(a['released'])})" for a in new])
    noun = "a new app" if len(new) == 1 else f"{len(new)} new apps"
    return 100, f"The company behind {c['name']} launched {noun} in the last {window_days} days: {names}.", f"apps:{c['id']}"


def sibling_outearns(view, c):
    apps = view["portfolio"][c["id"]]
    flag = next((a for a in apps if a["flagship"]), None)
    ranked = sorted((a for a in apps if not a["flagship"] and a["gross_genre"]), key=lambda a: a["gross_genre"])
    if not flag or not ranked or (flag["gross_genre"] and flag["gross_genre"] <= ranked[0]["gross_genre"]):
        return None
    s = ranked[0]
    flag_rank = f"#{flag['gross_genre']:.0f}" if flag["gross_genre"] else "outside the top 100"
    return 90, (f"{_short(s['name'])} now out-ranks {c['name']} itself for App Store revenue: "
                f"#{s['gross_genre']:.0f} against {flag_rank} among top-grossing {s['genre']} apps."), f"apps:{c['id']}"


def earnings_gap(view):
    flags = []
    for c in view["companies"]:
        f = next((a for a in view["portfolio"][c["id"]] if a["flagship"]), None)
        if f and f["gross_genre"]:
            flags.append((f["gross_genre"], c["name"], f["genre"]))
    if len(flags) < 2 or len({genre for _, _, genre in flags}) > 1:
        return None  # ranks in different categories are not comparable
    flags.sort()
    (r1, n1, genre), (r2, n2, _) = flags[0], flags[1]
    return 80, f"{n1} is the #{r1:.0f} top-grossing {genre} app on India's App Store. {n2} is #{r2:.0f}.", f"apps:{view['companies'][0]['id']}"


def price_test(view, c):
    multi = [p for p in view["current"][c["id"]]["prices"] if p["kind"] == "subscription" and len(p["prices"]) >= 3]
    if not multi:
        return None
    p = max(multi, key=lambda p: len(p["prices"]))
    return 70, (f"{c['name']} lists {p['label']} at {len(p['prices'])} different prices "
                f"({', '.join(_inr(x) for x in p['prices'])}), which points to price testing or to tiers sharing one name."), f"company:{c['id']}"


def yearly_saving(view, c):
    subs = [p for p in view["current"][c["id"]]["prices"] if p["kind"] == "subscription" and len(p["prices"]) == 1]
    monthly = next((p for p in subs if p["months"] == 1), None)
    yearly = next((p for p in subs if p["months"] == 12), None)
    if not monthly or not yearly:
        return None
    per_month, saving = yearly["prices"][0] / 12, 1 - yearly["prices"][0] / 12 / monthly["prices"][0]
    if saving < 0.05:
        return None
    return 60, (f"Paying yearly on {c['name']} works out to {_inr(per_month)} a month, "
                f"{saving:.0%} less than the {_inr(monthly['prices'][0])} monthly plan."), f"company:{c['id']}"


def entry_gap(view):
    low = [(min(x for p in view["current"][c["id"]]["prices"] for x in p["prices"]), c["name"])
           for c in view["companies"] if view["current"][c["id"]]["prices"]]
    if len(low) < 2 or low[0][0] == low[1][0]:
        return None
    low.sort()
    return 40, (f"The cheapest way to pay is {_inr(low[0][0])} on {low[0][1]} "
                f"and {_inr(low[1][0])} on {low[1][1]}."), f"company:{view['companies'][0]['id']}"


def build(view, limit=4):
    found = [earnings_gap(view), entry_gap(view)]
    for c in view["companies"]:
        found += [launches(view, c), sibling_outearns(view, c), price_test(view, c), yearly_saving(view, c)]
    ranked = sorted((f for f in found if f), key=lambda f: -f[0])
    return [{"text": text, "open": target} for _, text, target in ranked[:limit]]
