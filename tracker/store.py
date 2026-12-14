"""SQLite store. Snapshots are the source of truth; changes are derived from
them and can always be rebuilt by replaying snapshots in order.

A snapshot row is written only when something differs from the previous one,
so storage grows with the number of changes, not the number of runs."""
import json
import sqlite3

from .config import DATA

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, started_at TEXT, finished_at TEXT, mode TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS snapshots(
  id INTEGER PRIMARY KEY, run_id INTEGER, company TEXT, source TEXT,
  observed_at TEXT, origin TEXT, status TEXT, error TEXT, url TEXT,
  facts TEXT, raw_path TEXT, content_hash TEXT,
  UNIQUE(company, source, observed_at));
CREATE TABLE IF NOT EXISTS changes(
  id INTEGER PRIMARY KEY, company TEXT, source TEXT, category TEXT, key TEXT,
  label TEXT, change_type TEXT, old_value TEXT, new_value TEXT, delta_pct REAL,
  severity TEXT, summary TEXT, detail TEXT, effective_at TEXT, previous_at TEXT,
  origin TEXT, notified INTEGER DEFAULT 0,
  UNIQUE(company, source, key, change_type, effective_at));
CREATE TABLE IF NOT EXISTS metrics(  -- value NULL = not ranked / not available that day
  company TEXT, metric TEXT, observed_at TEXT, value REAL,
  UNIQUE(company, metric, observed_at));
CREATE TABLE IF NOT EXISTS news(
  id INTEGER PRIMARY KEY, company TEXT, title TEXT, url TEXT, publisher TEXT,
  published_at TEXT, tags TEXT, first_seen TEXT, is_new INTEGER DEFAULT 0,
  UNIQUE(company, title));
"""


def connect(path=None):
    path = path or DATA / "tracker.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    if "last_seen" not in [r["name"] for r in db.execute("PRAGMA table_info(snapshots)")]:
        db.execute("ALTER TABLE snapshots ADD COLUMN last_seen TEXT")
        db.execute("UPDATE snapshots SET last_seen=observed_at")
    return db


def add_snapshot(db, run_id, company, source, observed_at, origin, status,
                 facts=None, error=None, url=None, raw_path=None, content_hash=None):
    cur = db.execute(
        "INSERT OR IGNORE INTO snapshots(run_id,company,source,observed_at,origin,status,"
        "error,url,facts,raw_path,content_hash,last_seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, company, source, observed_at, origin, status, error, url,
         json.dumps(facts or [], ensure_ascii=False), raw_path, content_hash, observed_at))
    return cur.rowcount == 1


def ok_snapshots(db, company, source):
    return db.execute("SELECT * FROM snapshots WHERE company=? AND source=? AND status='ok' "
                      "ORDER BY observed_at", (company, source)).fetchall()


def same_as_latest(db, company, source, status, facts, error):
    """If this observation repeats the latest stored one, return that row's id.
    Most days nothing changes, so the tracker records "still true as of today"
    on the existing row instead of storing another copy."""
    row = db.execute("SELECT id, status, facts, error FROM snapshots WHERE company=? AND source=? "
                     "ORDER BY observed_at DESC LIMIT 1", (company, source)).fetchone()
    if row and row["status"] == status and row["error"] == error and \
            json.loads(row["facts"]) == json.loads(json.dumps(facts)):
        return row["id"]
    return None


def add_change(db, c):
    cur = db.execute(
        "INSERT OR IGNORE INTO changes(company,source,category,key,label,change_type,old_value,"
        "new_value,delta_pct,severity,summary,detail,effective_at,previous_at,origin,notified) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (c["company"], c["source"], c["category"], c["key"], c["label"], c["change_type"],
         json.dumps(c["old"], ensure_ascii=False), json.dumps(c["new"], ensure_ascii=False),
         c.get("delta_pct"), c["severity"], c["summary"],
         json.dumps(c.get("detail"), ensure_ascii=False), c["effective_at"], c["previous_at"],
         c["origin"], c.get("notified", 0)))
    return cur.rowcount == 1
