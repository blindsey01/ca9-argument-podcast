#!/usr/bin/env python3
"""Build podcast RSS feeds of federal appeals court oral argument audio.

One feed per court; courts.py knows where each court lists its recordings.
Episodes link straight to the courts' own MP3s, so no audio is re-hosted.

Every episode is also saved in data/episodes/. That keeps 90 days of arguments
for courts that only list the last few weeks, and keeps a feed online when its
court's site is down or has changed.

Usage:
    FEED_BASE_URL=https://you.github.io/repo python3 build_feed.py [court ...]
"""
import email.utils
import html
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from courts import COURTS, fetch

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
SIZES_FILE = ROOT / "data" / "sizes.json"
EPISODES_DIR = ROOT / "data" / "episodes"

BASE_URL = os.environ.get("FEED_BASE_URL", "https://example.github.io/podcast").rstrip("/")
DAYS = int(os.environ.get("FEED_DAYS", "90"))          # how far back the feeds reach
MAX_ITEMS = int(os.environ.get("FEED_MAX_ITEMS", "600"))  # per feed
SIZE_SECONDS = int(os.environ.get("FEED_SIZE_SECONDS", "240"))  # per run, for size lookups
STALE_DAYS = 3        # report a court once it has been unreadable this long
QUIET_DAYS = 14       # an empty listing is suspicious if the court sat this recently


def warn(msg):
    # "::warning::" makes GitHub Actions show the line on the run's summary page.
    print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "warning: ") + msg, file=sys.stderr)


# --- collecting episodes ---------------------------------------------------

def load_saved(court):
    f = EPISODES_DIR / f"{court.id}.json"
    return json.loads(f.read_text()) if f.exists() else {"last_read": "", "episodes": []}


def update_court(court, today):
    """Read the court's listing and merge it into the saved episodes."""
    cutoff = (today - timedelta(days=DAYS)).isoformat()
    saved = load_saved(court)
    old = {e["url"]: e for e in saved["episodes"]}
    try:
        found = court.fetch(cutoff, today.isoformat())
        undated = [e for e in found if not e["date"]]
        if undated:
            warn(f"{court.id}: skipped {len(undated)} recordings without a readable date")
            found = [e for e in found if e["date"]]
        recent = (today - timedelta(days=QUIET_DAYS)).isoformat()
        if not found and (court.complete or any(e["date"] >= recent for e in old.values())):
            raise ValueError("the listing had no recordings; has the page changed?")
    except Exception as e:  # one court's trouble must not take down the other feeds
        warn(f"{court.id}: using saved episodes, could not read the court's site: {e!r}")
    else:
        merged = {} if court.complete else dict(old)
        for e in found:
            if e["url"] not in merged or not court.complete:
                merged[e["url"]] = e
        old = merged
        saved["last_read"] = today.isoformat()
    # A listed date in the future is a typo on the court's page; it would sit on top forever.
    eps = [e for e in old.values() if cutoff <= e["date"] <= today.isoformat()]
    eps.sort(key=lambda e: (published(court, e), e["docket"]), reverse=True)
    saved["episodes"] = eps[:MAX_ITEMS]
    EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    (EPISODES_DIR / f"{court.id}.json").write_text(
        json.dumps(saved, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return saved


def published(court, e):
    if e["published"]:
        return datetime.fromisoformat(e["published"])
    # Courts mostly give only a date. Late afternoon, but never in the future:
    # podcast apps hide episodes that aren't out yet.
    day = datetime.strptime(e["date"], "%Y-%m-%d").replace(hour=17, tzinfo=ZoneInfo(court.tz))
    if day > datetime.now(timezone.utc):
        day = day.replace(hour=0)
    return day


def look_up_sizes(court, urls):
    """Byte sizes of the given MP3s, as many as fit in SIZE_SECONDS at the court's pace."""
    found, failures, deadline = {}, 0, time.monotonic() + SIZE_SECONDS
    for url in urls:
        # Whatever is left out is looked up on the next run.
        if failures >= 5 or time.monotonic() > deadline:
            break
        try:
            with fetch(url, method="HEAD", timeout=30) as resp:
                length = int(resp.headers.get("Content-Length") or 0)
            if length > 0:
                found[url] = length
            failures = 0
        except Exception as e:
            failures += 1
            print(f"HEAD failed {url}: {e}", file=sys.stderr)
        time.sleep(court.delay)
    return found


def fill_sizes(by_court):
    """Look up each MP3's byte size once (podcast apps like a real length) and cache it."""
    sizes = json.loads(SIZES_FILE.read_text()) if SIZES_FILE.exists() else {}
    keep = {e["url"] for _, eps in by_court for e in eps}
    sizes = {k: v for k, v in sizes.items() if k in keep}
    # Courts in parallel, one request at a time to each.
    with ThreadPoolExecutor(len(by_court)) as pool:
        for found in pool.map(lambda c: look_up_sizes(
                c[0], [e["url"] for e in c[1] if e["url"] not in sizes]), by_court):
            sizes = {**sizes, **found}
    for court, eps in by_court:
        known = sum(e["url"] in sizes for e in eps)
        print(f"{court.id}: {len(eps)} episodes, {known} with a known size", file=sys.stderr)
    SIZES_FILE.write_text(json.dumps(sizes, indent=0, sort_keys=True) + "\n")
    return sizes


# --- writing the site ------------------------------------------------------

def episode_xml(court, e, size):
    name = e["name"] or "Unnamed case"
    d = date.fromisoformat(e["date"])
    when = f"{court.date_label} {d:%B} {d.day}, {d.year}"
    if e.get("location"):
        when += f" in {e['location']}"
    lines = [f"No. {e['docket']}"] if e["docket"] else []
    lines += [when, *e["notes"]]
    notes = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    if e["video"]:
        notes += f'<p><a href="{html.escape(e["video"])}">Watch the video</a></p>'
    title = f"{name} ({e['docket']})" if e["docket"] else name

    return f"""    <item>
      <title>{escape(title)}</title>
      <description>{escape(notes)}</description>
      <itunes:summary>{escape(" · ".join(lines))}</itunes:summary>
      <link>{escape(e["video"] or e["url"])}</link>
      <guid isPermaLink="false">{escape(e["url"])}</guid>
      <pubDate>{email.utils.format_datetime(published(court, e))}</pubDate>
      <enclosure url="{escape(e["url"], {'"': "&quot;"})}" length="{size}" type="audio/mpeg"/>
      <itunes:episodeType>full</itunes:episodeType>
      <itunes:explicit>false</itunes:explicit>
    </item>"""


def build_feed(court, eps, sizes):
    now = email.utils.format_datetime(datetime.now(timezone.utc))
    items = "\n".join(episode_xml(court, e, sizes.get(e["url"], 0)) for e in eps)
    title = f"{court.name} Oral Arguments"
    home = f"{BASE_URL}/{court.path}"
    desc = (f"Oral arguments before the U.S. Court of Appeals for the {court.name}, "
            "updated daily from the court's public recordings. Unofficial; audio is served by the court.")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{title}</title>
    <link>{home}</link>
    <atom:link href="{home}feed.xml" rel="self" type="application/rss+xml"/>
    <description>{escape(desc)}</description>
    <language>en-us</language>
    <lastBuildDate>{now}</lastBuildDate>
    <ttl>180</ttl>
    <image><url>{home}cover.png</url><title>{title}</title><link>{home}</link></image>
    <itunes:image href="{home}cover.png"/>
    <itunes:author>U.S. Court of Appeals for the {court.name} (unofficial feed)</itunes:author>
    <itunes:summary>{escape(desc)}</itunes:summary>
    <itunes:category text="Government"/>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <itunes:block>Yes</itunes:block>
{items}
  </channel>
</rss>
"""


def court_section(court, eps):
    feed = f"{BASE_URL}/{court.path}feed.xml"
    host_path = feed.split("://", 1)[1]
    latest = "\n".join(
        f'<li><a href="{html.escape(e["url"])}">{html.escape(e["name"] or e["docket"])}</a> '
        f'<small>{e["date"]}</small></li>' for e in eps[:10])
    return f"""<section id="{court.id}">
<img src="{court.path}cover.png" alt="" loading="lazy">
<div><h2>{court.name}</h2>
<p>{len(eps)} arguments, newest {eps[0]["date"]} · <a href="{html.escape(court.page)}">court's page</a></p>
<p><a class="btn" href="podcast://{host_path}">Apple Podcasts</a>
<a class="btn" href="overcast://x-callback-url/add?url={feed}">Overcast</a>
<a class="btn" href="pktc://subscribe/{host_path}">Pocket Casts</a>
<a class="btn" href="castro://subscribe/{host_path}">Castro</a></p>
<p><code>{feed}</code></p>
<details><summary>Latest arguments</summary><ul>
{latest}
</ul></details></div>
</section>"""


def build_index(by_court):
    alternates = "\n".join(
        f'<link rel="alternate" type="application/rss+xml" title="{c.name} Oral Arguments" '
        f'href="{BASE_URL}/{c.path}feed.xml">' for c, _ in by_court)
    sections = "\n".join(court_section(c, eps) for c, eps in by_court)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Federal appeals court oral argument podcasts</title>
{alternates}
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem}}
section{{display:flex;gap:1rem;padding:1.25rem 0;border-top:1px solid #ddd}} section>div{{min-width:0}}
section img{{width:88px;height:88px;border-radius:10px;flex:none}} h2{{margin:0;font-size:1.25rem}} section p{{margin:.35rem 0}}
code{{word-break:break-all;font-size:.85rem}} a.btn{{display:inline-block;margin:.2rem .35rem .2rem 0;padding:.4rem .75rem;border-radius:8px;background:#1f3b2d;color:#fff;text-decoration:none;font-size:.9rem}}
li{{margin:.4rem 0}} small{{color:#666}} summary{{cursor:pointer}}</style></head>
<body>
<h1>Federal appeals court oral arguments</h1>
<p>Unofficial podcast feeds, one per court, rebuilt daily from the courts' public recordings.
Each covers the last {DAYS} days. Tap your podcast app to subscribe, or add a feed by URL.</p>
{sections}
</body></html>
"""


def main():
    today = datetime.now(ZoneInfo("America/New_York")).date()
    only = set(sys.argv[1:])
    unknown = only - {c.id for c in COURTS}
    if unknown:
        sys.exit(f"unknown court: {', '.join(sorted(unknown))}")

    by_court, stale = [], []
    for court in COURTS:
        saved = load_saved(court) if only and court.id not in only else update_court(court, today)
        if saved["last_read"] < (today - timedelta(days=STALE_DAYS)).isoformat():
            stale.append(court.id)
        if saved["episodes"]:
            by_court.append((court, saved["episodes"]))
    if not by_court:
        sys.exit("no episodes found; refusing to publish empty feeds")

    sizes = {} if os.environ.get("FEED_SKIP_SIZES") == "1" else fill_sizes(by_court)
    for court, eps in by_court:
        folder = SITE / court.folder
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "feed.xml").write_text(build_feed(court, eps, sizes), encoding="utf-8")
    (SITE / "index.html").write_text(build_index(by_court), encoding="utf-8")

    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"stale={' '.join(stale)}\n")


if __name__ == "__main__":
    main()
