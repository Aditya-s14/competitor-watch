"""Deliver the digest. Slack if SLACK_WEBHOOK_URL is set, otherwise just the file."""
import json
import os
import urllib.request

from .config import DATA
from .http import SSL


def send(text, db):
    if not text:
        return "nothing new, no alert sent"
    path = DATA / "exports" / "digest-latest.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    where = f"digest written to {path.relative_to(DATA.parent)}"
    hook = os.environ.get("SLACK_WEBHOOK_URL")
    if hook:
        req = urllib.request.Request(hook, data=json.dumps({"text": text}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20, context=SSL)
        where += " and posted to Slack"
    # Mark as delivered only after delivery worked, so a failed post is retried next run.
    db.execute("UPDATE changes SET notified=1 WHERE notified=0")
    db.execute("UPDATE news SET is_new=0 WHERE is_new=1")
    db.commit()
    return where
