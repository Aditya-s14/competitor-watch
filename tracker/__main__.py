"""python -m tracker <command>

  run        collect every source, detect changes, rebuild dashboard, alert
  backfill   rebuild real price history from Internet Archive copies
  report     rebuild dashboard and exports from the database (no network)
  rebuild    re-derive the whole change log from stored snapshots, e.g.
             after a diff rule changes (no network, no alerts)
  demo       show change detection on a throwaway copy of the database
             with a clearly labelled simulated price move
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from . import config, notify, pipeline, report, store


def publish(cfg, db, alert=True):
    view = report.build(cfg, db)
    text = report.digest(view, db)
    print("dashboard:", report.write_dashboard(view).relative_to(config.ROOT))
    print("exports:  ", report.write_exports(view).relative_to(config.ROOT))
    if alert:
        print("alerts:   ", notify.send(text, db))
    return text


def demo(cfg):
    """Copy the real database, append a made-up "tomorrow" snapshot with one
    price raised, and print what the tracker would report. Nothing is written
    to the real database or dashboard."""
    tmp = Path(tempfile.mkdtemp()) / "demo.db"
    shutil.copy(config.DATA / "tracker.db", tmp)
    db = store.connect(tmp)
    cid = cfg["company"][0]["id"]
    snaps = store.ok_snapshots(db, cid, "appstore_page")
    if not snaps:
        sys.exit("no snapshots yet; run `python -m tracker run` first")
    facts = json.loads(snaps[-1]["facts"])
    target = next(f for f in facts if f["key"].startswith("iap:") and len(f["value"]) == 1)
    was = target["value"][0]
    target["value"] = [round(was * 1.2)]
    store.add_snapshot(db, None, cid, "appstore_page", "2099-01-01T00:00:00+00:00", "live", "ok", facts)
    print(f"SIMULATED: pretending the next scrape shows {target['label']} at "
          f"₹{target['value'][0]} instead of ₹{was:.0f}\n")
    apps = store.ok_snapshots(db, cid, "portfolio")
    if apps:
        listed = json.loads(apps[-1]["facts"]) + [{
            "category": "product", "key": "app:0", "label": "Example Shorts", "value": "Example Shorts",
            "detail": {"released": "2099-01-01", "genre": "Entertainment"}}]
        store.add_snapshot(db, None, cid, "portfolio", "2099-01-01T00:00:00+00:00", "live", "ok", listed)
        print("SIMULATED: pretending a new app called Example Shorts appears on its developer account\n")
    for source in ("appstore_page", "portfolio"):
        for c in pipeline.replay(db, cid, source):
            print(f"  {c['severity'].upper():<6} {c['change_type']:<15} {c['summary']}")


def main():
    p = argparse.ArgumentParser(prog="tracker", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["run", "backfill", "report", "rebuild", "demo"])
    p.add_argument("--config")
    p.add_argument("--only", nargs="*", help="company ids to limit a run to")
    p.add_argument("--no-alert", action="store_true")
    a = p.parse_args()
    cfg = config.load(a.config)
    if a.command == "demo":
        return demo(cfg)
    db = store.connect()
    if a.command == "run":
        totals = pipeline.run(cfg, db, a.only)
        print("run:", totals)
        publish(cfg, db, not a.no_alert)
        # Non-zero exit when sources break, so the scheduler surfaces it.
        sys.exit(1 if totals["error"] + totals["suspect"] > totals["ok"] else 0)
    if a.command == "backfill":
        pipeline.backfill(cfg, db)
    if a.command == "rebuild":
        db.execute("DELETE FROM changes")
        pairs = db.execute("SELECT DISTINCT company, source FROM snapshots").fetchall()
        n = sum(len(pipeline.replay(db, r["company"], r["source"])) for r in pairs)
        db.execute("UPDATE changes SET notified=1")
        db.commit()
        print(f"rebuilt {n} changes from snapshots")
    publish(cfg, db, alert=False)


if __name__ == "__main__":
    main()
