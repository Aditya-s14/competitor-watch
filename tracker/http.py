"""HTTP fetch with retries, plus a gzip archive of every raw response.

The archive is the audit trail: any number on the dashboard can be traced back
to the exact bytes it was parsed from, and parsers can be re-run on old pages.
"""
import gzip
import hashlib
import os
import ssl
import time
import urllib.error
import urllib.request

from .config import DATA

DEFAULT_UA = "Mozilla/5.0"


class FetchError(Exception):
    pass


def _ssl_context():
    """Some Python installs (python.org builds on macOS) ship without root
    certificates, so every HTTPS request fails. Verification stays on; we just
    point at a certificate bundle that exists: certifi if installed, else the
    operating system's."""
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats()["x509_ca"]:
        return ctx
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for bundle in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if os.path.exists(bundle):
            return ssl.create_default_context(cafile=bundle)
    return ctx


SSL = _ssl_context()


def fetch(url, ua=DEFAULT_UA, timeout=30, retries=3, backoff=2.0):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": ua, "Accept-Language": "en-IN,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout, context=SSL) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return body.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:  # timeouts, resets, DNS
            last = e
        time.sleep(backoff * (attempt + 1))
    raise FetchError(f"{url}: {last}")


def archive(company, source, stamp, text):
    """Save raw response; returns (relative path, content hash)."""
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    folder = DATA / "raw" / company / source
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stamp}.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(text)
    return str(path.relative_to(DATA.parent)), digest
