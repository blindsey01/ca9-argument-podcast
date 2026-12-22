# Federal appeals court oral argument podcasts

Unofficial podcast feeds of oral arguments before the U.S. Courts of Appeals,
one feed per court, rebuilt twice a day.

**Subscribe:** https://blindsey01.github.io/ca9-argument-podcast/

| Court | Feed (under `https://blindsey01.github.io/ca9-argument-podcast/`) | Read from |
| --- | --- | --- |
| First | `ca1/feed.xml` | court's RSS feed (about a month) |
| Second | `ca2/feed.xml` | search form |
| Third | `ca3/feed.xml` | file list (gives posting dates, not argument dates) |
| Fourth | `ca4/feed.xml` | recordings page |
| Fifth | `ca5/feed.xml` | court's RSS feed (most recent recordings) |
| Sixth | `ca6/feed.xml` | recordings page |
| Seventh | `ca7/feed.xml` | recordings search (past month) |
| Eighth | `ca8/feed.xml` | court's RSS feed (recent recordings) |
| Ninth | `feed.xml` | [daily public data export](https://cdn.ca9.uscourts.gov/assets/Public-Data.pdf) |
| Tenth | `ca10/feed.xml` | recordings search |
| Eleventh | `ca11/feed.xml` | recordings page |
| D.C. | `cadc/feed.xml` | monthly recordings pages |
| Federal | `cafc/feed.xml` | court's RSS feed of audio postings |

The Ninth Circuit was the first feed here and keeps its original address.

## How it works

- `courts.py` has one small reader per court. `build_feed.py` runs them all and
  writes a `feed.xml` per court plus the subscribe page. Episodes point straight
  at the courts' own MP3s, so no audio is copied or re-hosted.
- Episodes are saved in `data/episodes/`. Some courts list only the last few
  weeks, so their feeds grow to the full 90 days over time. If a court's site
  can't be read, its feed stays up with the saved episodes.
- MP3 sizes are looked up once and cached in `data/sizes.json`.
- A GitHub Actions workflow runs twice a day and publishes `site/` to GitHub
  Pages. If a court hasn't been readable for more than 3 days, the run's `check`
  job fails after publishing, so GitHub sends an email.

The court page formats were worked out with help from
[Juriscraper](https://github.com/freelawproject/juriscraper), the Free Law
Project's court scrapers.

## Running it

    pip install -r requirements.txt
    python3 build_feed.py          # all courts
    python3 build_feed.py ca5      # refresh one court, keep the others as saved
    python3 -m unittest discover -s tests

| Variable | Default | Meaning |
| --- | --- | --- |
| `FEED_DAYS` | 90 | How many days of arguments the feeds keep |
| `FEED_MAX_ITEMS` | 600 | Upper limit on episodes per feed |
| `FEED_BASE_URL` | set by the workflow | Where the site is served |

The feeds set `itunes:block` so they stay out of the public Apple Podcasts
directory; you subscribe by URL.
