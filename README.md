# Ninth Circuit Oral Arguments podcast

An unofficial podcast feed of every recorded oral argument before the U.S. Court
of Appeals for the Ninth Circuit, rebuilt daily.

**Feed:** `https://blindsey01.github.io/ca9-argument-podcast/feed.xml`
(subscribe page: https://blindsey01.github.io/ca9-argument-podcast/)

## How it works

- The court publishes a daily public data export of its argument recordings
  (`media-N.gz` files described in the court's
  [Public Data guide](https://cdn.ca9.uscourts.gov/assets/Public-Data.pdf)).
- `build_feed.py` reads that export, keeps the last 90 days of arguments, and
  writes `site/feed.xml` plus a small subscribe page. Episodes point straight at
  the court's own MP3s, so no audio is copied or re-hosted.
- A GitHub Actions workflow runs it twice a day and publishes `site/` to GitHub
  Pages. Each MP3's size is looked up once and cached in `data/sizes.json`.

## Settings

Environment variables for `build_feed.py`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `FEED_DAYS` | 90 | How many days of arguments the feed keeps |
| `FEED_MAX_ITEMS` | 600 | Upper limit on episodes |
| `FEED_BASE_URL` | set by the workflow | Where the site is served |

The feed sets `itunes:block` so it stays out of the public Apple Podcasts
directory; you subscribe to it by URL.
