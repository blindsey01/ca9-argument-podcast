#!/usr/bin/env python3
"""Build a podcast RSS feed of Ninth Circuit oral argument audio.

Source: the court's official daily public data export (see
https://cdn.ca9.uscourts.gov/assets/Public-Data.pdf). The export lists every
recorded argument with its case name, panel, location and the path of its MP3
on the court's CDN. Episodes link straight to the court's MP3s, so no audio is
re-hosted.

Standard library only. Usage:
    FEED_BASE_URL=https://you.github.io/repo python3 build_feed.py
"""
import email.utils
import gzip
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

EXPORT_URL = "https://circ9-export-public.s3.us-west-2.amazonaws.com/media-{n}.gz"
AUDIO_BASE = "https://cdn.ca9.uscourts.gov/datastore/media/"
YOUTUBE_BASE = "https://www.youtube.com/watch?v="
PACIFIC = ZoneInfo("America/Los_Angeles")
USER_AGENT = "ca9-argument-podcast/1.0 (+personal podcast feed)"

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
SIZES_FILE = ROOT / "data" / "sizes.json"

BASE_URL = os.environ.get("FEED_BASE_URL", "https://example.github.io/ca9-podcast").rstrip("/")
DAYS = int(os.environ.get("FEED_DAYS", "90"))          # how far back the feed reaches
MAX_ITEMS = int(os.environ.get("FEED_MAX_ITEMS", "600"))
MAX_HEAD_REQUESTS = int(os.environ.get("FEED_MAX_HEAD", "800"))


def fetch(url, method="GET", timeout=60):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def load_export():
    """Download media-1.gz, media-2.gz, ... until one is missing."""
    rows = []
    n = 1
    while True:
        try:
            with fetch(EXPORT_URL.format(n=n), timeout=120) as r:
                data = gzip.decompress(r.read()).decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) and n > 1:
                break
            raise
        for line in data.splitlines():
            line = line.strip()
            if not line:
                continue
            item = json.loads(line).get("Item", {})
            # DynamoDB JSON: {"field": {"S": "value"}} -> {"field": "value"}
            rows.append({k: next(iter(v.values())) for k, v in item.items()})
        n += 1
    print(f"export: {n - 1} files, {len(rows)} records", file=sys.stderr)
    return rows


def clean(s):
    return " ".join((s or "").split())


def published_at(r):
    created = clean(r.get("created_date"))
    try:
        dt = datetime.strptime(created, "%Y-%m-%d %H:%M:%S").replace(tzinfo=PACIFIC)
    except ValueError:
        dt = datetime.strptime(r["hearing_date"], "%Y-%m-%d").replace(hour=17, tzinfo=PACIFIC)
    return dt


def select_episodes(rows):
    cutoff = (datetime.now(PACIFIC) - timedelta(days=DAYS)).strftime("%Y-%m-%d")
    seen, eps = set(), []
    for r in rows:
        audio = clean(r.get("audio_file_name"))
        if r.get("active", "1") != "1" or not audio.lower().endswith(".mp3"):
            continue
        if clean(r.get("hearing_date")) < cutoff or audio in seen:
            continue
        seen.add(audio)
        r["_audio_url"] = AUDIO_BASE + audio.lstrip("/")
        r["_published"] = published_at(r)
        eps.append(r)
    eps.sort(key=lambda r: (r["_published"], r.get("case_num", "")), reverse=True)
    return eps[:MAX_ITEMS]


def fill_sizes(eps):
    """Look up each MP3's byte size once (podcast apps like a real length) and cache it."""
    sizes = json.loads(SIZES_FILE.read_text()) if SIZES_FILE.exists() else {}
    budget = MAX_HEAD_REQUESTS
    for r in eps:
        url = r["_audio_url"]
        if url not in sizes and budget > 0:
            budget -= 1
            try:
                with fetch(url, method="HEAD", timeout=30) as resp:
                    length = int(resp.headers.get("Content-Length") or 0)
                if length > 0:
                    sizes[url] = length
            except Exception as e:  # leave uncached; retried on the next run
                print(f"HEAD failed {url}: {e}", file=sys.stderr)
        r["_size"] = sizes.get(url, 0)
    keep = {r["_audio_url"] for r in eps}
    sizes = {k: v for k, v in sizes.items() if k in keep}
    SIZES_FILE.parent.mkdir(parents=True, exist_ok=True)
    SIZES_FILE.write_text(json.dumps(sizes, indent=0, sort_keys=True) + "\n")


def episode_xml(r):
    name = clean(r.get("case_name")) or "Unnamed case"
    num = clean(r.get("case_num"))
    date = datetime.strptime(r["hearing_date"], "%Y-%m-%d")
    date_txt = f"{date:%B} {date.day}, {date.year}"
    loc = clean(r.get("hearing_location"))
    room = clean(r.get("cr_display"))
    panel = clean(r.get("case_panel"))
    yt = clean(r.get("youtube_code"))
    related = clean(r.get("associated_cases"))

    lines = [f"No. {num}", f"Argued {date_txt}" + (f" in {loc}" if loc else "")]
    if room:
        lines.append(room)
    if panel:
        lines.append(f"Panel: {panel}")
    if related:
        lines.append(f"Related cases: {related}")
    summary = " · ".join(lines)
    notes = "".join(f"<p>{html.escape(l)}</p>" for l in lines)
    if yt:
        notes += f'<p><a href="{YOUTUBE_BASE}{html.escape(yt)}">Watch the video</a></p>'
    link = YOUTUBE_BASE + yt if yt else r["_audio_url"]

    return f"""    <item>
      <title>{escape(name)} ({escape(num)})</title>
      <description>{escape(notes)}</description>
      <itunes:summary>{escape(summary)}</itunes:summary>
      <link>{escape(link)}</link>
      <guid isPermaLink="false">{escape(r["_audio_url"])}</guid>
      <pubDate>{email.utils.format_datetime(r["_published"])}</pubDate>
      <enclosure url="{escape(r["_audio_url"])}" length="{r["_size"]}" type="audio/mpeg"/>
      <itunes:episodeType>full</itunes:episodeType>
      <itunes:explicit>false</itunes:explicit>
    </item>"""


def build_feed(eps):
    now = email.utils.format_datetime(datetime.now(timezone.utc))
    items = "\n".join(episode_xml(r) for r in eps)
    title = "Ninth Circuit Oral Arguments"
    desc = ("Every recorded oral argument before the U.S. Court of Appeals for the Ninth Circuit, "
            "updated daily from the court's public data. Unofficial; audio is served by the court.")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{title}</title>
    <link>{BASE_URL}/</link>
    <atom:link href="{BASE_URL}/feed.xml" rel="self" type="application/rss+xml"/>
    <description>{escape(desc)}</description>
    <language>en-us</language>
    <lastBuildDate>{now}</lastBuildDate>
    <ttl>180</ttl>
    <image><url>{BASE_URL}/cover.png</url><title>{title}</title><link>{BASE_URL}/</link></image>
    <itunes:image href="{BASE_URL}/cover.png"/>
    <itunes:author>U.S. Court of Appeals for the Ninth Circuit (unofficial feed)</itunes:author>
    <itunes:summary>{escape(desc)}</itunes:summary>
    <itunes:category text="Government"/>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <itunes:block>Yes</itunes:block>
{items}
  </channel>
</rss>
"""


def build_index(eps):
    feed = f"{BASE_URL}/feed.xml"
    host_path = feed.split("://", 1)[1]
    rows = "\n".join(
        f'<li><a href="{html.escape(r["_audio_url"])}">{html.escape(clean(r.get("case_name")))}</a> '
        f'<small>{html.escape(r["hearing_date"])} · {html.escape(clean(r.get("hearing_location")))}</small></li>'
        for r in eps[:50])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ninth Circuit Oral Arguments podcast</title>
<link rel="alternate" type="application/rss+xml" title="Ninth Circuit Oral Arguments" href="{feed}">
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem}}
img{{width:160px;border-radius:12px}} code{{word-break:break-all}} a.btn{{display:inline-block;margin:.25rem .5rem .25rem 0;padding:.5rem .9rem;border-radius:8px;background:#1f3b2d;color:#fff;text-decoration:none}}
li{{margin:.4rem 0}} small{{color:#666}}</style></head>
<body>
<img src="cover.png" alt="">
<h1>Ninth Circuit Oral Arguments</h1>
<p>Unofficial podcast feed, rebuilt daily from the court's public data. {len(eps)} arguments from the last {DAYS} days.</p>
<p>Feed URL: <code>{feed}</code></p>
<p><a class="btn" href="podcast://{host_path}">Apple Podcasts</a>
<a class="btn" href="overcast://x-callback-url/add?url={feed}">Overcast</a>
<a class="btn" href="pktc://subscribe/{host_path}">Pocket Casts</a>
<a class="btn" href="castro://subscribe/{host_path}">Castro</a></p>
<h2>Latest</h2>
<ul>
{rows}
</ul>
</body></html>
"""


def main():
    eps = select_episodes(load_export())
    if not eps:
        sys.exit("no episodes found; refusing to publish an empty feed")
    if os.environ.get("FEED_SKIP_SIZES") != "1":
        fill_sizes(eps)
    else:
        for r in eps:
            r["_size"] = 0
    SITE.mkdir(exist_ok=True)
    (SITE / "feed.xml").write_text(build_feed(eps), encoding="utf-8")
    (SITE / "index.html").write_text(build_index(eps), encoding="utf-8")
    print(f"wrote {len(eps)} episodes, newest {eps[0]['hearing_date']}", file=sys.stderr)


if __name__ == "__main__":
    main()
