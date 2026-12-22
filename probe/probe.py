"""Temporary: run each reader once and log what the courts returned."""
import base64, gzip, sys, traceback, urllib.error
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import courts
real = courts.get
hosts = set()
def dump(tag, b):
    s = base64.b64encode(gzip.compress(b)).decode()
    print(f"@@BEGIN {tag}")
    for i in range(0, len(s), 4000): print(s[i:i+4000])
    print("@@END")
def get(url, data=None):
    hosts.add(urlsplit(url).netloc)
    try:
        b = real(url, data)
    except urllib.error.HTTPError as e:
        print("  HTTP", e.code, url, dict(e.headers), e.read(500)); raise
    print("  ok", len(b), url); dump(url, b); return b
courts.get = get
today = date.today(); cutoff = today - timedelta(days=90)
for c in courts.COURTS:
    if c.id == "ca9": continue
    print("=====", c.id)
    try:
        eps = c.fetch(cutoff.isoformat(), today.isoformat())
        inr = [e for e in eps if e["date"] >= cutoff.isoformat()]
        print("RESULT", c.id, len(eps), "parsed,", len(inr), "in range", min((e["date"] for e in eps), default=""), max((e["date"] for e in eps), default=""))
        for e in inr[:3]: print("   ", e)
    except Exception:
        print("RESULT", c.id, "FAILED"); traceback.print_exc(file=sys.stdout)
for u in ("https://ww3.ca2.uscourts.gov/oral_arguments.html", *(f"https://{h}/robots.txt" for h in sorted(hosts))):
    try: get(u)
    except Exception as e: print("  extra failed", u, repr(e))
