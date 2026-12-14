"""SQLite store. Snapshots are the source of truth; changes are derived from
them and can always be rebuilt by replaying snapshots in order."""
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
CREATE TABLE IF NOT EXISTS metrics(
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
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def add_snapshot(db, run_id, company, source, observed_at, origin, status,
                 facts=None, error=None, url=None, raw_path=None, content_hash=None):
    cur = db.execute(
        "INSERT OR IGNORE INTO snapshots(run_id,company,source,observed_at,origin,status,"
        "error,url,facts,raw_path,content_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, company, source, observed_at, origin, status, error, url,
         json.dumps(facts or [], ensure_ascii=False), raw_path, content_hash))
    return cur.rowcount == 1


def ok_snapshots(db, company, source, last=None):  # last=N: newest N only
    q = ("SELECT * FROM snapshots WHERE company=? AND source=? AND status='ok' "
         "ORDER BY observed_at")
    rows = db.execute(q, (company, source)).fetchall()
    return rows[-last:] if last else rows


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
