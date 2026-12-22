"""Parser tests. The samples are cut-down copies of each court's markup."""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_feed
import courts


def brief(eps):
    return [(e["docket"], e["name"], e["date"], e["url"]) for e in eps]


class Parsers(unittest.TestCase):
    def test_ca1(self):
        eps = courts.parse_ca1(b"""<?xml version="1.0"?><rss><channel><item>
            <title>Case: 25-1412, Suiza Dairy, Inc. v Gonzalez-Beiro</title>
            <link>https://www.ca1.uscourts.gov/sites/ca1/files/oralargs/25-1412_20261106.mp3</link>
            <description>&lt;strong&gt;[Argued: 11-06-2026 ]&lt;/strong&gt;</description>
            <pubDate>2026-11-06 16:00:00</pubDate><dc:creator>First Circuit</dc:creator>
            </item></channel></rss>""")
        self.assertEqual(brief(eps), [(
            "25-1412", "Suiza Dairy, Inc. v Gonzalez-Beiro", "2026-11-06",
            "https://www.ca1.uscourts.gov/sites/ca1/files/oralargs/25-1412_20261106.mp3")])

    def test_ca2(self):
        eps = courts.parse_ca2("""<html><table class="ResultsTable"><tr>
            <td class="ResultsItemLeft"><a href="/audio/25-100.mp3">\ufeff25-100</a></td>
            <td class="ResultsItemRight"><b>Caption: </b>\ufeffSMITH V. ACME LLC<br>
            <b>Date Argued: </b>\ufeff12/3/2026<br></td></tr></table></html>""")
        self.assertEqual(brief(eps), [("25-100", "Smith v. Acme LLC", "2026-12-03",
                                       "https://ww3.ca2.uscourts.gov/audio/25-100.mp3")])

    def test_ca3(self):
        row = '<tr><td><a href="oralarg/{0}">{0}</a></td><td>10/20/2026 3:26:06 PM</td></tr>'
        names = ["24-2856_USAvBaukman_a.mp3", "24-2856_USAvBaukman.mp3",
                 "25-1863_25-1965_PietyFoleyvDrexelUniv.mp3"]
        eps = courts.parse_ca3(f"<table>{''.join(row.format(n) for n in names)}</table>",
                               "https://www2.ca3.uscourts.gov/OralArgContentsAll.html")
        self.assertEqual(brief(eps), [
            ("24-2856", "USA v. Baukman", "2026-10-20",
             "https://www2.ca3.uscourts.gov/oralarg/24-2856_USAvBaukman.mp3"),
            ("25-1863, 25-1965", "Piety Foley v. Drexel Univ", "2026-10-20",
             "https://www2.ca3.uscourts.gov/oralarg/25-1863_25-1965_PietyFoleyvDrexelUniv.mp3")])

    def test_ca4(self):
        eps = courts.parse_ca4("""<table><tr><th>Argument Date</th></tr><tr><td>12/11/2026</td>
            <td><a href="/OAarchive/mp3/24-4121-20261211.mp3">24-4121</a></td>
            <td>US v. Robert Overstreet, II</td><td>A, B, C</td><td>X; Y</td></tr></table>""",
            "https://www.ca4.uscourts.gov/oral-argument/listen-to-oral-arguments")
        self.assertEqual(brief(eps), [("24-4121", "US v. Robert Overstreet, II", "2026-12-11",
                         "https://www.ca4.uscourts.gov/OAarchive/mp3/24-4121-20261211.mp3")])
        self.assertEqual(eps[0]["notes"], ["Panel: A, B, C", "Counsel: X; Y"])

    def test_ca5(self):
        eps = courts.parse_ca5(b"""<rss><channel><item><title>x</title>
            <link>https://www.ca5.uscourts.gov/OralArgRecordings/25/25-11302_12-4-2026.mp3</link>
            <description>25-11302&lt;br/&gt;O&amp;#39;Neil v. HHS&lt;br/&gt;Argued December 4, 2026&lt;br/&gt;&lt;br/&gt;Appearing:&lt;br/&gt;Jo Roe \xe2\x80\x94 Appellant&lt;br/&gt;</description>
            </item></channel></rss>""")
        self.assertEqual(brief(eps), [(
            "25-11302", "O'Neil v. HHS", "2026-12-04",
            "https://www.ca5.uscourts.gov/OralArgRecordings/25/25-11302_12-4-2026.mp3")])
        self.assertEqual(eps[0]["notes"], ["Counsel: Jo Roe \u2014 Appellant"])

    def test_ca6(self):
        eps = courts.parse_ca6("""<table><tr><td>25-5614 USA v Edward Kelley</td>
            <td><a href="audio/12-16-2026 - Wednesday/25-5614 USA v Edward Kelley.mp3">Play</a></td>
            <td><a href="save/12-16-2026 - Wednesday/25-5614 USA v Edward Kelley.zip">Save</a></td>
            </tr></table>""", "https://www.opn.ca6.uscourts.gov/internet/court_audio/aud1.php")
        self.assertEqual(brief(eps), [(
            "25-5614", "USA v Edward Kelley", "2026-12-16",
            "https://www.opn.ca6.uscourts.gov/internet/court_audio/audio/"
            "12-16-2026%20-%20Wednesday/25-5614%20USA%20v%20Edward%20Kelley.mp3")])

    def test_ca7(self):
        eps = courts.parse_ca7("""<table><tr bgcolor="#fff"><td>25-1234</td><td>Doe v. Roe</td>
            <td>Civil</td><td>12/09/2026</td><td><a href="/sound/2026/a.25-1234.mp3">Listen</a></td>
            </tr></table>""", "https://media.ca7.uscourts.gov/oralArguments/oar.jsp")
        self.assertEqual(brief(eps), [("25-1234", "Doe v. Roe", "2026-12-09",
                                       "https://media.ca7.uscourts.gov/sound/2026/a.25-1234.mp3")])

    def test_ca8(self):
        item = """<item><title>{}</title><description>Argued on or about 10/20/2026
            </description><enclosure url="http://media-oa.ca8.uscourts.gov/OAaudio/{}.mp3"/></item>"""
        eps = courts.parse_ca8(("<rss><channel>" + item.format("25-3067: Elmer Portillo vs. Todd Blanche", "a")
                                + item.format("25-9999: ", "b") + "</channel></rss>").encode())
        self.assertEqual(brief(eps), [("25-3067", "Elmer Portillo vs. Todd Blanche", "2026-10-20",
                                       "https://media-oa.ca8.uscourts.gov/OAaudio/a.mp3")])

    def test_ca10(self):
        eps = courts.parse_ca10("""<table><tr><td></td><td>25-4013</td><td>Brown v. Flowers</td>
            <td>Thursday, November 20, 2025</td><td>Courtroom III</td>
            <td><a href="/sites/ca10/files/oralarguments/25-4013.mp3">mp3</a></td></tr></table>""",
            "https://www.ca10.uscourts.gov/oralargument/search-results")
        self.assertEqual(brief(eps), [(
            "25-4013", "Brown v. Flowers", "2025-11-20",
            "https://www.ca10.uscourts.gov/sites/ca10/files/oralarguments/25-4013.mp3")])

    def test_ca11(self):
        path = "/sites/default/files/oral_argument_recordings/26-10070_12162026.mp3"
        eps = courts.parse_ca11(f"""<table><tr><td>26-10070</td><td>Hayes v. Eichelberg</td>
            <td>2026-12-16</td><td>x</td><td><a href="{path}">Download</a></td><td>45.64 MB</td>
            </tr></table>""", "https://www.ca11.uscourts.gov/oral-argument-recordings")
        self.assertEqual(brief(eps), [("26-10070", "Hayes v. Eichelberg", "2026-12-16",
                                       "https://www.ca11.uscourts.gov" + path)])

    def test_cadc(self):
        eps = courts.parse_cadc("""<body><div><div><div><div>
            <a href="/recordings/docs/2026/05/25-5339.mp3">25-5339</a></div></div></div>
            <div><div>SGCI Holdings III LLC v. FCC</div><div>Judges: Srinivasan, Pillard</div>
            <div>Lawyers: Patrick Strawbridge</div><div>05/15/2026</div></div></div></body>""",
            "https://media.cadc.uscourts.gov/recordings/bydate/2026/5")
        self.assertEqual(brief(eps), [("25-5339", "SGCI Holdings III LLC v. FCC", "2026-05-15",
                         "https://media.cadc.uscourts.gov/recordings/docs/2026/05/25-5339.mp3")])
        self.assertEqual(eps[0]["notes"],
                         ["Panel: Srinivasan, Pillard", "Counsel: Patrick Strawbridge"])

    def test_cafc(self):
        eps = courts.parse_cafc(b"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/">
            <channel><item><title>2025-1337: Ildico Inc. v. US</title><description>posted</description>
            <content:encoded><![CDATA[<a href="https://www.cafc.uscourts.gov/oral-arguments/25-1337_06092026.mp3">mp3</a>]]></content:encoded>
            </item></channel></rss>""")
        self.assertEqual(brief(eps), [("2025-1337", "Ildico Inc. v. US", "2026-06-09",
                         "https://www.cafc.uscourts.gov/oral-arguments/25-1337_06092026.mp3")])


class SavedEpisodes(unittest.TestCase):
    today = date(2026, 12, 22)

    def run_court(self, found, complete, saved):
        ep = lambda n, d: courts.episode(f"https://x/{n}.mp3", n, n, d)
        fetcher = mock.Mock(side_effect=found) if isinstance(found, Exception) else \
            (lambda *_: [ep(*f) for f in found])
        court = courts.Court("t", "Test Circuit", courts.ET, "#000", fetcher, "", complete=complete)
        old = {"last_read": "2026-12-01", "episodes": [ep(*s) for s in saved]}
        with mock.patch.object(build_feed, "load_saved", return_value=old), \
                mock.patch.object(Path, "write_text"), mock.patch.object(build_feed, "warn"):
            out = build_feed.update_court(court, self.today)
        return out["last_read"], [e["name"] for e in out["episodes"]]

    def test_recent_only_listing_is_added_to_saved(self):
        self.assertEqual(
            self.run_court([("b", "2026-12-20")], False, [("a", "2026-11-01"), ("old", "2026-08-01")]),
            ("2026-12-22", ["b", "a"]))

    def test_complete_listing_replaces_saved(self):
        self.assertEqual(self.run_court([("b", "2026-12-20")], True, [("a", "2026-11-01")]),
                         ("2026-12-22", ["b"]))

    def test_failure_keeps_saved(self):
        self.assertEqual(self.run_court(OSError("down"), True, [("a", "2026-11-01")]),
                         ("2026-12-01", ["a"]))

    def test_empty_listing(self):
        # Suspicious right after a sitting, normal during a recess.
        self.assertEqual(self.run_court([], False, [("a", "2026-12-18")])[0], "2026-12-01")
        self.assertEqual(self.run_court([], False, [("a", "2026-11-01")])[0], "2026-12-22")


if __name__ == "__main__":
    unittest.main()
