"""Orchestration: collect -> archive -> snapshot -> diff -> record."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import diff as differ
from . import store
from .collectors import SOURCES, appstore, news
from .config import DATA
from .http import archive, fetch


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# The App Store shows a sample of an app's in-app purchases, and the sample
# differs between requests and between the places a request comes from. A
# website can likewise show a different offer per country. So one absence is
# not news: an item counts as gone only after this many days unseen.
UNSEEN_DAYS = 30


def _days(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days


def replay(db, company, source):
    """Derive changes from consecutive good snapshots. Idempotent: a change is
    unique on (company, source, key, type, effective_at), so replaying history
    never duplicates and never re-alerts."""
    snaps = store.ok_snapshots(db, company, source)
    added, seen, gone = [], {}, set()   # seen: key -> (value, when last seen, fact)
    for prev, cur in zip(snaps, snaps[1:]):
        old_facts, cur_facts = json.loads(prev["facts"]), json.loads(cur["facts"])
        prev_seen = prev["last_seen"] or prev["observed_at"]
        for f in old_facts:
            seen[f["key"]] = (f["value"], prev_seen, f)
        found = []
        for c in differ.diff(source, old_facts, cur_facts):
            key, sampled = c["key"], c["key"].startswith(("iap:", "web:"))
            if sampled and c["new"] is None:
                continue  # missing from one sample; handled by the unseen rule below
            was = seen.get(key)
            if sampled and c["old"] is None and was and was[0] == c["new"] and key not in gone:
                continue  # same item, same price, back in the sample
            if sampled and c["old"] is None and was and was[0] != c["new"]:
                # Back at another price: a re-price, compared with when it was last seen.
                again = differ.diff(source, [was[2]], [f for f in cur_facts if f["key"] == key])[0]
                c.update(again, previous_at=was[1], summary=again["summary"] + ", since last seen")
            elif sampled and c["old"] is None and was:
                c["summary"] = f"{c['label']} back on the price list, at {differ.rupees(c['new'])}"
            gone.discard(key)
            found.append(c)
        here = {f["key"] for f in cur_facts}
        for key, (value, when, f) in seen.items():
            if (key.startswith("iap:") and key not in here and key not in gone
                    and _days(when, cur["observed_at"]) >= UNSEEN_DAYS):
                gone.add(key)
                c = differ.diff(source, [f], [])[0]
                c.update(previous_at=when, severity="low",
                         summary=f"{c['label']} ({differ.rupees(value)}) not seen on the list since {when[:10]}")
                found.append(c)
        for c in found:
            c.setdefault("previous_at", prev_seen)
            c.update(company=company, effective_at=cur["observed_at"], origin=cur["origin"],
                     notified=0 if cur["origin"] == "live" else 1)
            if store.add_change(db, c):
                added.append(c)
    return added


def _collect(job):
    company, source, collector, settings = job
    try:
        return job, collector(company, settings), None
    except Exception as e:  # one dead source must not sink the run
        return job, None, f"{type(e).__name__}: {e}"[:300]


def run(cfg, db, only=None, log=print):
    settings = cfg["settings"]
    started = now_iso()
    stamp = started.replace(":", "").replace("-", "")[:15]
    run_id = db.execute("INSERT INTO runs(started_at,mode) VALUES(?,?)", (started, "live")).lastrowid
    totals = {"ok": 0, "suspect": 0, "error": 0, "changes": 0, "news": 0, "stored": 0}
    jobs = []
    for company in cfg["company"]:
        if only and company["id"] not in only:
            continue
        jobs += [(company, source, collector, settings)
                 for source, (collector, needs) in SOURCES.items() if company.get(needs)]
        if company.get("news_query"):
            jobs.append((company, "news", news.collect, settings))

    # Fetching is all waiting on the network, so do it at once; the database
    # is then written from this thread only.
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_collect, jobs))

    for (company, source, _, _), result, error in results:
        cid = company["id"]
        if source == "news":
            if error:
                log(f"  {cid:<9} news           error    [{error}]")
                continue
            seen_before = db.execute("SELECT COUNT(*) FROM news WHERE company=?", (cid,)).fetchone()[0]
            fresh = 0
            for i in result[2]:
                fresh += db.execute(
                    "INSERT OR IGNORE INTO news(company,title,url,publisher,published_at,tags,"
                    "first_seen,is_new) VALUES(?,?,?,?,?,?,?,?)",
                    (cid, i["title"], i["url"], i["publisher"], i["published_at"],
                     ",".join(i["tags"]), started, 1 if seen_before else 0)).rowcount
            totals["news"] += fresh if seen_before else 0
            log(f"  {cid:<9} {'news':<14} ok       {len(result[2]):>2} items  {fresh} new")
            continue

        url, raw, facts = result or (None, None, [])
        status, error = ("error", error) if error else differ.health(source, facts)
        totals[status] += 1
        for f in facts:
            if f["category"] == "metric":
                last = db.execute("SELECT value FROM metrics WHERE company=? AND metric=? "
                                  "ORDER BY observed_at DESC LIMIT 1", (cid, f["key"])).fetchone()
                if not last or last["value"] != f["value"]:
                    db.execute("INSERT OR IGNORE INTO metrics VALUES(?,?,?,?)",
                               (cid, f["key"], started, f["value"]))
        facts = [f for f in facts if f["category"] != "metric"]
        same = store.same_as_latest(db, cid, source, status, facts, error)
        if same:
            db.execute("UPDATE snapshots SET last_seen=? WHERE id=?", (started, same))
            log(f"  {cid:<9} {source:<14} {status:<8} unchanged" + (f"  [{error}]" if error else ""))
            continue
        raw_path, digest = archive(cid, source, stamp, raw) if raw else (None, None)
        store.add_snapshot(db, run_id, cid, source, started, "live", status,
                           facts, error, url, raw_path, digest)
        totals["stored"] += 1
        new = replay(db, cid, source) if status == "ok" else []
        totals["changes"] += len(new)
        log(f"  {cid:<9} {source:<14} {status:<8} {len(facts):>2} facts  "
            f"{len(new)} change(s)" + (f"  [{error}]" if error else ""))
        for c in new:
            log(f"      {c['severity'].upper():<6} {c['summary']}")
    db.execute("UPDATE runs SET finished_at=?, summary=? WHERE id=?",
               (now_iso(), json.dumps(totals), run_id))
    db.commit()
    return totals


def backfill(cfg, db, per_year=12, since=2022, log=print):
    """Rebuild real price history from the Internet Archive's copies of each
    App Store page, parsed with the same parser as the live run. Raw pages are
    not saved again: the stored archive URL already is the permanent copy."""
    settings = cfg["settings"]
    bucket = max(1, 12 // per_year)
    for company in cfg["company"]:
        cid, app_id = company["id"], company.get("appstore_id")
        if not app_id:
            continue
        cdx = ("https://web.archive.org/cdx/search/cdx?url=apps.apple.com/"
               f"{settings.get('country', 'in')}/app/*&output=json&filter=statuscode:200"
               f"&filter=urlkey:.*id{app_id}.*&collapse=timestamp:6&fl=timestamp,original&limit=500")
        # The wildcard index scan is slow and often times out, so its result is
        # cached; delete data/wayback_index.json to refresh it.
        cache = DATA / "wayback_index.json"
        index = json.loads(cache.read_text()) if cache.exists() else {}
        if app_id not in index:
            try:
                index[app_id] = json.loads(fetch(cdx, timeout=120, retries=3, backoff=10) or "[]")[1:]
                cache.write_text(json.dumps(index))
            except Exception as e:
                log(f"  {cid}: archive index unavailable ({e})")
                continue
        picked = {}
        for ts, original in index[app_id]:
            if int(ts[:4]) >= since:
                picked.setdefault((ts[:4], (int(ts[4:6]) - 1) // bucket), (ts, original))
        log(f"  {cid}: {len(index[app_id])} archived months, using {len(picked)}")
        for ts, original in sorted(picked.values()):
            observed = datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()
            if db.execute("SELECT 1 FROM snapshots WHERE company=? AND source='appstore_page' AND "
                          "(observed_at=? OR (origin='wayback' AND observed_at<=? AND last_seen>=?))",
                          (cid, observed, observed, observed)).fetchone():
                continue
            url = f"https://web.archive.org/web/{ts}id_/{original}"
            try:
                facts = appstore.parse_page(fetch(url, timeout=90, retries=3, backoff=8),
                                            settings.get("currency", "₹"))
                status, error = differ.health("appstore_page", facts)
            except Exception as e:
                facts, status, error = [], "error", str(e)[:300]
            if status != "ok":
                log(f"    {ts[:8]} skipped ({error})")
                continue  # an unreadable archive copy adds nothing; try again next backfill
            store.add_snapshot(db, None, cid, "appstore_page", observed, "wayback", status, facts, None, url)
            db.commit()
            log(f"    {ts[:8]} ok  {sum(f['category'] == 'pricing' for f in facts)} prices")
        _compact(db, cid)
        # Wipe and re-derive so late-arriving history slots in between snapshots.
        db.execute("DELETE FROM changes WHERE company=? AND source='appstore_page' AND origin='wayback'", (cid,))
        added = replay(db, cid, "appstore_page")
        db.commit()
        log(f"  {cid}: {len(added)} historical change(s) derived")


def _compact(db, company):
    """Fold an archived snapshot into the one before it when nothing differs,
    keeping only the date it was last seen. History stays exact, rows stay few."""
    kept = None
    for row in store.ok_snapshots(db, company, "appstore_page"):
        if kept and row["origin"] == "wayback" and row["facts"] == kept["facts"]:
            db.execute("UPDATE snapshots SET last_seen=? WHERE id=?", (row["observed_at"], kept["id"]))
            db.execute("DELETE FROM snapshots WHERE id=?", (row["id"],))
        else:
            kept = row
