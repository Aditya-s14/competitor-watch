"""Presentation layer: one JSON view of the database, rendered three ways -
an HTML dashboard, CSV exports, and a Markdown digest for alerts."""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import insights
from .config import DATA, DOCS
from .pipeline import UNSEEN_DAYS

TEMPLATE = Path(__file__).with_name("dashboard.html")


def build(cfg, db):
    companies = [{"id": c["id"], "name": c["name"], "color": c.get("color"),
                  "color_dark": c.get("color_dark") or c.get("color")} for c in cfg["company"]]
    flagship = {c["id"]: str(c.get("appstore_id")) for c in cfg["company"]}
    view = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "companies": companies, "current": {}, "history": {}, "health": [], "metrics": {},
            "portfolio": {}}
    for c in companies:
        cid = c["id"]
        facts, prices, apps = {}, [], []
        # Price lists and offers are samples (see pipeline.UNSEEN_DAYS): the current
        # list is everything seen recently, each item at its latest price.
        recent = {}
        for row in db.execute(
                "SELECT facts FROM snapshots WHERE company=? AND status='ok' AND origin='live' AND "
                "julianday(COALESCE(last_seen, observed_at)) >= (SELECT MAX(julianday(observed_at)) "
                "FROM snapshots WHERE company=? AND status='ok') - ? ORDER BY observed_at",
                (cid, cid, UNSEEN_DAYS)):
            for f in json.loads(row["facts"]):
                if f["key"].startswith(("iap:", "web:")):
                    recent[f["key"]] = f
        for row in db.execute(
                "SELECT s.* FROM snapshots s JOIN (SELECT source, MAX(observed_at) m FROM snapshots "
                "WHERE company=? AND status='ok' GROUP BY source) t "
                "ON s.source=t.source AND s.observed_at=t.m WHERE s.company=?", (cid, cid)):
            latest = json.loads(row["facts"])
            for f in latest + [f for k, f in recent.items()
                               if k[:4] == {"appstore_page": "iap:", "website": "web:"}.get(row["source"])
                               and k not in {x["key"] for x in latest}]:
                if f["key"].startswith("app:"):
                    apps.append({"id": f["key"][4:], "name": f["value"], **(f.get("detail") or {})})
                elif f["key"].startswith("iap:"):
                    d = f.get("detail") or {}
                    months = d.get("months")
                    prices.append({"label": f["label"], "prices": f["value"], "kind": d.get("kind"),
                                   "months": months,
                                   "per_month": [round(p / months) for p in f["value"]] if months else None})
                else:
                    facts[f["key"]] = {"label": f["label"], "value": f["value"], "detail": f.get("detail")}
        prices.sort(key=lambda p: (p["kind"] != "subscription", p["months"] or 99, p["prices"][0]))
        view["current"][cid] = {"facts": facts, "prices": prices}

        # Price history matrix: one row per in-app purchase, one column per snapshot.
        snaps = db.execute("SELECT observed_at, origin, facts FROM snapshots WHERE company=? AND "
                           "source='appstore_page' AND status='ok' ORDER BY observed_at", (cid,)).fetchall()
        # Daily runs mostly repeat yesterday's prices, so a column is kept only
        # when the price list differs from the previous column; the newest
        # snapshot is always shown so the table ends at "now".
        kept = []
        for n, s in enumerate(snaps):
            cells = {f["key"]: f for f in json.loads(s["facts"]) if f["key"].startswith("iap:")}
            state = {k: f["value"] for k, f in cells.items()}
            same = kept and kept[-1][2] == state
            if same and n == len(snaps) - 1 and kept[-1][0]["origin"] == "live":
                kept[-1] = (s, cells, state)
            elif not same or n == len(snaps) - 1:
                kept.append((s, cells, state))
        dates, rows = [], {}
        for i, (s, cells, _) in enumerate(kept):
            dates.append({"date": s["observed_at"][:10], "origin": s["origin"]})
            for key, f in cells.items():
                r = rows.setdefault(key, {"label": f["label"], "cells": {}})
                r["cells"][i] = f["value"]
        view["history"][cid] = {"dates": dates, "rows": sorted(
            rows.values(), key=lambda r: (-len(r["cells"]), r["label"]))}

        m = {}
        for row in db.execute("SELECT metric, observed_at, value FROM metrics WHERE company=? "
                              "ORDER BY observed_at", (cid,)):
            m.setdefault(row["metric"], []).append([row["observed_at"][:10], row["value"]])
        view["metrics"][cid] = {k: v for k, v in m.items() if ":" not in k}
        latest = lambda key: (m.get(key) or [[None, None]])[-1][1]
        view["portfolio"][cid] = [
            {**a, "flagship": a["id"] == flagship[cid], "ratings": latest(f"ratings:{a['id']}"),
             "gross": latest(f"gross_rank:{a['id']}"), "gross_genre": latest(f"gross_genre_rank:{a['id']}")}
            for a in apps]

        for row in db.execute(
                "SELECT source, status, error, last_seen checked, url, "
                "(SELECT MAX(last_seen) FROM snapshots o WHERE o.company=s.company AND "
                " o.source=s.source AND o.status='ok') last_ok FROM snapshots s WHERE company=? "
                "AND observed_at=(SELECT MAX(observed_at) FROM snapshots x WHERE x.company=s.company "
                "AND x.source=s.source)", (cid,)):
            view["health"].append({"company": cid, **dict(row)})

    view["changes"] = [
        {**dict(r), "old_value": json.loads(r["old_value"]), "new_value": json.loads(r["new_value"]),
         "detail": json.loads(r["detail"] or "null")}
        for r in db.execute("SELECT * FROM changes ORDER BY effective_at DESC, id DESC LIMIT 400")]
    view["news"] = [dict(r) for r in db.execute(
        "SELECT company,title,url,publisher,published_at,tags,is_new FROM news "
        "ORDER BY published_at DESC LIMIT 60")]
    runs = db.execute("SELECT COUNT(*) n, MIN(started_at) first, MAX(started_at) last FROM runs").fetchone()
    view["runs"] = dict(runs)
    view["insights"] = insights.build(view)
    return view


def write_dashboard(view, path=None):
    """Render the dashboard, and beside it the same data told as a scroll story."""
    path = path or DOCS / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(view, ensure_ascii=False).replace("</", "<\\/")
    for template, target in ((TEMPLATE, path), (TEMPLATE.with_name("story.html"), path.with_name("story.html"))):
        target.write_text(template.read_text(encoding="utf-8").replace("/*__DATA__*/null", payload),
                          encoding="utf-8")
    return path


def write_exports(view, folder=None):
    folder = folder or DATA / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    names = {c["id"]: c["name"] for c in view["companies"]}
    with open(folder / "current_prices.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["company", "item", "type", "billing_months", "price_inr", "per_month_inr"])
        for cid, cur in view["current"].items():
            for p in cur["prices"]:
                for i, price in enumerate(p["prices"]):
                    w.writerow([names[cid], p["label"], p["kind"], p["months"] or "", price,
                                p["per_month"][i] if p["per_month"] else ""])
    with open(folder / "changes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["effective_at", "previous_at", "company", "category", "change_type", "severity",
                    "item", "old", "new", "delta_pct", "source", "origin", "summary"])
        for c in view["changes"]:
            w.writerow([c["effective_at"], c["previous_at"], names.get(c["company"]), c["category"],
                        c["change_type"], c["severity"], c["label"], json.dumps(c["old_value"]),
                        json.dumps(c["new_value"]), c["delta_pct"], c["source"], c["origin"], c["summary"]])
    with open(folder / "news.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["published_at", "company", "title", "publisher", "tags", "url"])
        for n in view["news"]:
            w.writerow([n["published_at"], names.get(n["company"]), n["title"], n["publisher"],
                        n["tags"], n["url"]])
    return folder


def digest(view, db, pending_only=True):
    """Markdown summary of what is new since the last alert. Returns '' if nothing."""
    names = {c["id"]: c["name"] for c in view["companies"]}
    q = "SELECT * FROM changes WHERE origin='live'" + (" AND notified=0" if pending_only else "")
    order = {"high": 0, "medium": 1, "low": 2}
    changes = sorted(db.execute(q).fetchall(), key=lambda r: order[r["severity"]])
    headlines = [n for n in view["news"] if n["is_new"] and
                 set(n["tags"].split(",")) & {"pricing", "launch"}] if pending_only else []
    problems = [h for h in view["health"] if h["status"] != "ok"]
    if not (changes or headlines or problems):
        return ""
    out = [f"# Competitor watch: {view['generated_at'][:10]}", ""]
    if view.get("insights"):
        out += ["## Worth knowing"] + [f"- {i['text']}" for i in view["insights"]] + [""]
    if changes:
        out.append(f"## {len(changes)} change(s) detected")
        for r in changes:
            out.append(f"- **{r['severity'].upper()}** · {names.get(r['company'])} · {r['summary']} "
                       f"_(vs {r['previous_at'][:10]}, {r['source']})_")
        out.append("")
    if headlines:
        out.append("## Headlines tagged pricing / launch")
        out += [f"- {names.get(n['company'])}: [{n['title']}]({n['url']}) ({n['publisher']})"
                for n in headlines[:10]] + [""]
    if problems:
        out.append("## Sources needing attention")
        out += [f"- {names.get(h['company'])} / {h['source']}: {h['status']}: {h['error']}"
                for h in problems] + [""]
    return "\n".join(out)
