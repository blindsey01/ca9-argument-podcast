"""Where each federal court of appeals publishes its argument audio.

Each fetcher returns a list of episode dicts:
    url        the court's own MP3
    name       case name
    docket     case number(s)
    date       YYYY-MM-DD, the argument date (or posting date, see date_label)
    published  ISO datetime with offset
    notes      extra lines for the show notes (panel, counsel, ...)
    video      optional link to a video of the argument
"""
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from lxml import etree
from lxml import html as lhtml

USER_AGENT = "ca9-argument-podcast/1.0 (+personal podcast feed)"
YOUTUBE_BASE = "https://www.youtube.com/watch?v="
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y", "%A, %B %d, %Y", "%B %d, %Y",
                "%b %d, %Y")
MAX_PAGES = 60


# --- helpers ---------------------------------------------------------------

def fetch(url, method="GET", timeout=60, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method="POST" if data else method,
                                 headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def get(url, data=None):
    with fetch(url, data=data) as r:
        return r.read()


def clean(s):
    return " ".join((s or "").replace("\ufeff", " ").split())


def text(el):
    return clean(el.text_content())


def iso_date(s):
    """YYYY-MM-DD, or "" if unreadable (build_feed.py reports and skips those)."""
    s = clean(s)
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def audio_url(base, href):
    """Absolute https URL, with spaces and the like percent-encoded."""
    p = urllib.parse.urlsplit(urllib.parse.urljoin(base, href.strip()))
    return urllib.parse.urlunsplit((
        "https", p.netloc, urllib.parse.quote(p.path, safe="/%&()+,;=@:!$'*~"),
        urllib.parse.quote(p.query, safe="/%&()+,;=@:!$'*~?"), ""))


def fix_caps(name):
    """Title-case a caption the court typed entirely in capitals."""
    if not name.isupper():
        return name
    keep = {"USA", "US", "LLC", "LLP", "LP", "II", "III", "IV", "NLRB", "SEC", "FCC", "EPA"}
    out = []
    for w in name.split():
        if w.strip(",.") in keep or re.fullmatch(r"(?:[A-Z]\.){2,},?", w):
            out.append(w)
        elif w in ("V.", "V", "VS."):
            out.append("v.")
        else:
            out.append(re.sub(r"[A-Z]+", lambda m: m.group().capitalize(), w))
    return re.sub(r"'S\b", "'s", " ".join(out))


def episode(url, name, docket, date, notes=(), video="", published=""):
    return {"url": url, "name": fix_caps(clean(name)), "docket": clean(docket), "date": date,
            "published": published, "notes": [clean(n) for n in notes if clean(n)], "video": video}


def rows_with_audio(page, base):
    """(cells, audio URL) for every table row that links to an MP3."""
    for tr in page.xpath("//tr"):
        if tr.xpath(".//tr"):
            continue
        links = [h for h in tr.xpath("./td//a/@href") if ".mp3" in h.lower()]
        if links:
            yield tr.xpath("./td"), audio_url(base, links[0])


def rss_items(data):
    return etree.fromstring(data, etree.XMLParser(recover=True, resolve_entities=False)).iter("item")


# --- one fetcher per court -------------------------------------------------

def ca1(cutoff, today):
    return parse_ca1(get("https://www.ca1.uscourts.gov/doarrss/feed"))


def parse_ca1(data):
    out = []
    for it in rss_items(data):
        # <title>Case: 24-1344, US v Lugo-Montalvo</title>
        m = re.match(r"(?:Case:\s*)?([^,\s]+),?\s+(.+)", clean(it.findtext("title")))
        link = clean(it.findtext("link"))
        argued = re.search(r"\d{2}-\d{2}-\d{4}", it.findtext("description") or "")
        if m and argued and ".mp3" in link:
            out.append(episode(audio_url("https://www.ca1.uscourts.gov", link), m[2], m[1],
                               iso_date(argued[0])))
    return out


CA2 = "https://ww3.ca2.uscourts.gov"


def ca2(cutoff, today):
    start, end = iso_to_date(cutoff), iso_to_date(today)
    # The search form on /oral_arguments.html, restricted by argument date.
    return parse_ca2(get(CA2 + "/dtSearch/dtisapi6.dll", data={
        "index": "*{aaa02d786aee6c9336b7efb2e231863a} audio",
        "request": "", "searchType": "allwords", "cmd": "search",
        "SearchForm": "%%SearchForm%%", "dtsPdfWh": "*", "OrigSearchForm": "/oral_arguments.html",
        "autoStopLimit": "5000", "pageSize": "1000", "sort": "Date",
        "StartDate": cutoff, "EndDate": today,
        "fileConditions": f'xfilter(date "{start:%Y/%m/%d}~~{end:%Y/%m/%d}")',
        "booleanConditions": ""}))


def parse_ca2(data):
    out = []
    for tr in lhtml.fromstring(data).xpath('//table[@class="ResultsTable"]//tr'):
        a = tr.xpath('.//td[@class="ResultsItemLeft"]//a[@href]')
        right = tr.xpath('.//td[@class="ResultsItemRight"]')
        if not a or not right:
            continue
        fields = {}
        for b in right[0].iter("b"):
            nxt = b.getnext()
            value = clean(b.tail) or (text(nxt) if nxt is not None and nxt.tag == "a" else "")
            fields[text(b).rstrip(": ")] = value
        if fields.get("Date Argued") and fields.get("Caption"):
            out.append(episode(audio_url(CA2, a[0].get("href")), fields["Caption"], text(a[0]),
                               iso_date(fields["Date Argued"])))
    return out


def ca3(cutoff, today):
    url = "https://www2.ca3.uscourts.gov/OralArgContentsAll.html"
    return parse_ca3(get(url), url)


def parse_ca3(data, base):
    """The court lists files only: '24-2856_USAvBaukman.mp3' and when each was posted."""
    out, seen = [], set()
    rows = list(rows_with_audio(lhtml.fromstring(data), base))
    # '24-3226_USAvHodges_a.mp3' is a re-upload of '24-3226_USAvHodges.mp3'.
    for cells, url in sorted(rows, key=lambda r: len(r[1])):
        posted = re.search(r"\d{1,2}/\d{1,2}/\d{4}", " ".join(text(c) for c in cells[1:]))
        stem = urllib.parse.unquote(url.rsplit("/", 1)[1]).rsplit(".", 1)[0]
        stem = re.sub(r"_[a-z]$", "", stem)
        if not posted or stem in seen:
            continue
        seen.add(stem)
        m = re.match(r"(?:\d{2}-\d{3,4}[_&\s]*)+", stem)
        dockets = re.findall(r"\d{2}-\d{3,4}", m[0]) if m else []
        out.append(episode(url, split_file_name(stem[m.end():] if m else stem), ", ".join(dockets),
                           iso_date(posted[0])))
    return out


def split_file_name(s):
    """'LaureanovAttyGenUSA_EnBanc' -> 'Laureano v. Atty Gen USA En Banc'"""
    s = s.replace("_", " ")
    s = re.sub(r"(?<=[A-Za-z.,])\s?v\.?\s?(?=[A-Z])", " v. ", s, count=1)
    s = re.sub(r"etal\b\.?|etal(?=[A-Z ])", " et al.", s)
    s = re.sub(r"(?<=[a-z,.])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    s = re.sub(r"\b(Mc|Mac) (?=[A-Z])", r"\1", s)
    s = re.sub(r"\b(Commiss?ioner|Secretary|Dep(?:ar)?t(?:ment)?|State|City|County|University|"
               r"Township|Borough|Bank|Estate|Board)of(the)?\b",
               lambda m: f"{m[1]} of" + (" the" if m[2] else ""), s)
    s = re.sub(r"^In ?[Rr]e\b", "In re", clean(s))
    return clean(s)


def ca4(cutoff, today):
    url = "https://www.ca4.uscourts.gov/oral-argument/listen-to-oral-arguments"
    return parse_ca4(get(url), url)


def parse_ca4(data, base):
    # Argument Date | Case Number | Case Name | Panel | Counsel
    out = []
    for cells, url in rows_with_audio(lhtml.fromstring(data), base):
        t = [text(c) for c in cells] + ["", ""]
        out.append(episode(url, t[2], t[1], iso_date(t[0]),
                           [t[3] and f"Panel: {t[3]}", t[4] and f"Counsel: {t[4]}"]))
    return out


def ca5(cutoff, today):
    return parse_ca5(get("https://www.ca5.uscourts.gov/feeds/oral-arguments"))


def parse_ca5(data):
    out = []
    for it in rss_items(data):
        # "19-40930<br/>USA v. Senegal<br/>Argued August 4, 2026<br/><br/>Appearing:<br/>..."
        # Entities inside are escaped twice, hence the extra unescape.
        desc = re.split(r"<br\s*/?>", html.unescape(it.findtext("description") or ""))
        f = [clean(x) for x in desc]
        link = clean(it.findtext("link"))
        if len(f) < 3 or not f[2].startswith("Argued") or ".mp3" not in link.lower():
            continue
        counsel = "; ".join(x for x in f[3:] if x and x != "Appearing:")
        out.append(episode(audio_url("https://www.ca5.uscourts.gov", link), f[1], f[0],
                           iso_date(f[2].removeprefix("Argued")),
                           [counsel and f"Counsel: {counsel}"]))
    return out


def ca6(cutoff, today):
    url = "https://www.opn.ca6.uscourts.gov/internet/court_audio/aud1.php"
    return parse_ca6(get(url), url)


def parse_ca6(data, base):
    # Everything is in the link: .../audio/12-16-2026 - Wednesday/25-5614 USA v Edward Kelley.mp3
    out = []
    for href in lhtml.fromstring(data).xpath("//a/@href"):
        parts = urllib.parse.unquote(href).split("/")
        if len(parts) < 2 or not parts[-1].lower().endswith(".mp3"):
            continue
        day = re.match(r"\d{2}-\d{2}-\d{4}", parts[-2])
        m = re.match(r"((?:\d{2}-\d{4}[\s,_&]*)+)(.*)\.mp3$", parts[-1], re.I)
        if day and m:
            out.append(episode(audio_url(base, href), m[2],
                               ", ".join(re.findall(r"\d{2}-\d{4}", m[1])), iso_date(day[0])))
    return out


def ca7(cutoff, today):
    url = ("https://media.ca7.uscourts.gov/oralArguments/oar.jsp"
           "?caseyear=&casenumber=&period=Past+month")
    return parse_ca7(get(url), url)


def parse_ca7(data, base):
    # Case number | Case name | (type) | Date | audio link
    out = []
    for cells, url in rows_with_audio(lhtml.fromstring(data), base):
        t = [text(c) for c in cells]
        out.append(episode(url, t[1], t[0], iso_date(t[3])))
    return out


def ca8(cutoff, today):
    return parse_ca8(get("https://media-oa.ca8.uscourts.gov/circ8rss.xml"))


def parse_ca8(data):
    out = []
    for it in rss_items(data):
        # <title>25-2050: Arkansas Cryptomining Association vs. Alan York</title>
        docket, _, name = clean(it.findtext("title")).partition(":")
        enc = it.find("enclosure")
        day = re.search(r"\d{1,2}/\d{1,2}/\d{4}", it.findtext("description") or "")
        if name.strip() and enc is not None and enc.get("url") and day:
            out.append(episode(audio_url("https://media-oa.ca8.uscourts.gov", enc.get("url")),
                               name, docket, iso_date(day[0])))
    return out


def ca9(cutoff, today):
    """The court's daily public data export.

    See https://cdn.ca9.uscourts.gov/assets/Public-Data.pdf. Download media-1.gz,
    media-2.gz, ... until one is missing.
    """
    out, n = [], 1
    while True:
        url = f"https://circ9-export-public.s3.us-west-2.amazonaws.com/media-{n}.gz"
        try:
            data = get(url)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) and n > 1:
                return out
            raise
        out += parse_ca9(gzip.decompress(data).decode("utf-8"), cutoff)
        n += 1


def parse_ca9(lines, cutoff):
    out = []
    for line in lines.splitlines():
        if not line.strip():
            continue
        # DynamoDB JSON: {"field": {"S": "value"}} -> {"field": "value"}
        item = json.loads(line).get("Item", {})
        r = {k: clean(str(next(iter(v.values())))) for k, v in item.items()}
        audio = r.get("audio_file_name", "")
        day = r.get("hearing_date", "")
        if r.get("active", "1") != "1" or not audio.lower().endswith(".mp3") or day < cutoff:
            continue
        try:
            published = datetime.strptime(r.get("created_date", ""), "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=ZoneInfo("America/Los_Angeles")).isoformat()
        except ValueError:
            published = ""
        yt = r.get("youtube_code", "")
        ep = episode(
            "https://cdn.ca9.uscourts.gov/datastore/media/" + audio.lstrip("/"),
            r.get("case_name", ""), r.get("case_num", ""), day,
            [r.get("cr_display", ""),
             r.get("case_panel") and f"Panel: {r['case_panel']}",
             r.get("associated_cases") and f"Related cases: {r['associated_cases']}"],
            YOUTUBE_BASE + yt if yt else "", published)
        ep["location"] = r.get("hearing_location", "")
        out.append(ep)
    return out


def ca10(cutoff, today):
    start, end = iso_to_date(cutoff), iso_to_date(today)
    base = "https://www.ca10.uscourts.gov/oralargument/search-results"
    query = {"field_oa_hearing_date_value[min][date]": f"{start.month}/{start.day}/{start.year}",
             "field_oa_hearing_date_value[max][date]": f"{end.month}/{end.day}/{end.year}"}
    return paged(lambda n: parse_ca10(
        get(f"{base}?{urllib.parse.urlencode({**query, 'page': n})}"), base), delay=10)


def parse_ca10(data, base):
    # (blank) | Case # | Party Names | Date Argued | Location | Recording
    out = []
    for cells, url in rows_with_audio(lhtml.fromstring(data), base):
        t = [text(c) for c in cells]
        out.append(episode(url, t[2], t[1], iso_date(t[3]), [t[4]]))
    return out


def ca11(cutoff, today):
    base = "https://www.ca11.uscourts.gov/oral-argument-recordings"
    # Newest first, so stop at the first page that is entirely too old.
    return paged(lambda n: parse_ca11(get(f"{base}?page={n}"), base),
                 done=lambda eps: all(e["date"] < cutoff for e in eps))


def parse_ca11(data, base):
    # Docket No. | Case Name | Argument Date | Recording File | Download | File Size
    out = []
    for cells, url in rows_with_audio(lhtml.fromstring(data), base):
        t = [text(c) for c in cells]
        out.append(episode(url, t[1], t[0], iso_date(t[2])))
    return out


def cadc(cutoff, today):
    out, day = [], iso_to_date(today)
    while day.strftime("%Y-%m") >= cutoff[:7]:
        url = f"https://media.cadc.uscourts.gov/recordings/bydate/{day.year}/{day.month}"
        try:
            out += parse_cadc(get(url), url)
        except urllib.error.HTTPError as e:
            if e.code != 404:  # a month with no arguments yet
                raise
        day = day.replace(day=1) - timedelta(days=1)
    return out


def parse_cadc(data, base):
    out = []
    link = "a[contains(@href, '/recordings/docs/') and contains(@href, '.mp3')]"
    for row in lhtml.fromstring(data).xpath(f"//div[div[div[div[{link}]]]]"):
        a = row.xpath(f".//{link}")[0]
        # name | "Judges: ..." | "Lawyers: ..." | date
        t = [text(c) for c in row.xpath("div[2]/div")]
        day = re.search(r"\d{1,2}/\d{1,2}/\d{4}", " ".join(t[1:]))
        if len(t) < 4 or not day:
            continue
        judges, lawyers = (x.split(":", 1)[-1].strip() for x in t[1:3])
        out.append(episode(audio_url(base, a.get("href")), t[0], text(a), iso_date(day[0]),
                           [judges and f"Panel: {judges}", lawyers and f"Counsel: {lawyers}"]))
    return out


def cafc(cutoff, today):
    return parse_cafc(get("https://www.cafc.uscourts.gov/category/oral-argument/feed/"))


def parse_cafc(data):
    out = []
    ns = "{http://purl.org/rss/1.0/modules/content/}encoded"
    for it in rss_items(data):
        # <title>2025-1337: Ildico Inc. v. US</title>; the MP3 link is in the post body and its
        # name ends in the argument date: 25-1337_06092026.mp3
        docket, _, name = clean(html.unescape(it.findtext("title") or "")).partition(":")
        body = f"{it.findtext(ns) or ''} {it.findtext('description') or ''}"
        m = re.search(r"""href=["']([^"']+?_(\d{8})[^"'/]*?\.mp3)["']""", body, re.I)
        if m and name:
            out.append(episode(audio_url("https://www.cafc.uscourts.gov", m[1]), name, docket,
                               datetime.strptime(m[2], "%m%d%Y").strftime("%Y-%m-%d")))
    return out


def iso_to_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def paged(get_page, done=lambda eps: False, delay=0.5):
    out, seen = [], set()
    for n in range(MAX_PAGES):
        if n:
            time.sleep(delay)
        eps = get_page(n)
        new = [e for e in eps if e["url"] not in seen]
        if not new:  # past the end; some sites repeat the last page
            break
        seen.update(e["url"] for e in new)
        out += new
        if done(eps):
            break
    return out


# --- registry --------------------------------------------------------------

@dataclass(frozen=True)
class Court:
    id: str
    name: str                 # "Ninth Circuit"
    tz: str
    color: str                # cover background
    fetch: Callable
    page: str                 # the court's own recordings page
    # True when the fetcher returns everything in the feed's date range, so the
    # result replaces what was saved. False when the court only lists recent
    # recordings; those are added to the saved list.
    complete: bool = True
    date_label: str = "Argued"
    delay: float = 0.2        # seconds between requests; 10 where the site's robots.txt asks for it
    folder: str = ""          # where the feed lives on the site

    @property
    def path(self):
        return f"{self.folder}/" if self.folder else ""


def _court(id, name, tz, color, page, folder=None, **kw):
    return Court(id, name, tz, color, globals()[id], page,
                 folder=id if folder is None else folder, **kw)


ET, CT, MT, PT = "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"

COURTS = [
    _court("ca1", "First Circuit", ET, "#1d3557", "https://www.ca1.uscourts.gov/oralargsrss",
           complete=False, delay=10),
    _court("ca2", "Second Circuit", ET, "#4a1942", "https://ww3.ca2.uscourts.gov/oral_arguments.html"),
    _court("ca3", "Third Circuit", ET, "#5a2a1b", "https://www2.ca3.uscourts.gov/OralArgContents30.html",
           date_label="Posted"),
    _court("ca4", "Fourth Circuit", ET, "#12444f",
           "https://www.ca4.uscourts.gov/oral-argument/listen-to-oral-arguments"),
    _court("ca5", "Fifth Circuit", CT, "#6b1f2a",
           "https://www.ca5.uscourts.gov/oral-argument-information/oral-argument-recordings",
           complete=False),
    _court("ca6", "Sixth Circuit", ET, "#2f3e6b",
           "https://www.opn.ca6.uscourts.gov/internet/court_audio/aud1.php", delay=10),
    _court("ca7", "Seventh Circuit", CT, "#3b3b3b",
           "https://media.ca7.uscourts.gov/oralArguments/oar.jsp", complete=False),
    _court("ca8", "Eighth Circuit", CT, "#5b4a12", "https://www.ca8.uscourts.gov/node/170",
           complete=False),
    # The first feed this site had, so it stays at the site root: subscribers use that URL.
    _court("ca9", "Ninth Circuit", PT, "#1f3b2d", "https://www.ca9.uscourts.gov/cases/streams-videos/", folder=""),
    _court("ca10", "Tenth Circuit", MT, "#6a3d14",
           "https://www.ca10.uscourts.gov/oralargument/search-results", delay=10),
    _court("ca11", "Eleventh Circuit", ET, "#0f4c3a",
           "https://www.ca11.uscourts.gov/oral-argument-recordings"),
    _court("cadc", "D.C. Circuit", ET, "#24243e", "https://media.cadc.uscourts.gov/recordings"),
    _court("cafc", "Federal Circuit", ET, "#50263f",
           "https://www.cafc.uscourts.gov/home/oral-argument/listen-to-oral-arguments/",
           complete=False),
]
