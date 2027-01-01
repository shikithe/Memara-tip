import datetime as dt
import gzip
import unittest
from memarasix_quote_snapshot import offer_rows, date_ok, fon_rows, sb_quotes, sb_page_ok, Page, SAR, UTC, decode_body

class QuoteSnapshotTests(unittest.TestCase):
    def test_compressed_feed_despite_identity(self):
        data=b'{"events": []}'
        self.assertEqual(decode_body(gzip.compress(data)), data.decode())
        self.assertEqual(decode_body(data), data.decode())
    def sample(self):
        return offer_rows("Datum: 2026-12-27\nENGLESKA – PREMIER LEAGUE\n1. Coventry – Chelsea\nPočetak: 15:00 BiH\nLiveScore ID: 123\n","2026-12-27")[0]
    def test_date_and_identity(self):
        row=self.sample()
        self.assertEqual(row["start_utc"],"2026-12-27T14:00:00+00:00")
        with self.assertRaises(ValueError):
            offer_rows("Datum: 2026-12-26\n","2026-12-27")
    def test_started_and_changed_kickoff_and_lead(self):
        r=self.sample(); event={"Esd":"20261227140000","Eps":"NS","T1":[{"Nm":"Coventry City"}],"T2":[{"Nm":"Chelsea"}]}
        now=dt.datetime.fromisoformat("2026-12-27T12:00:00+00:00")
        self.assertTrue(date_ok(r,{},event,now)[0])
        self.assertFalse(date_ok(r,{},dict(event,Eps="1'"),now)[0])
        self.assertFalse(date_ok(r,{},dict(event,Esd="20261227150000"),now)[0])
        self.assertFalse(date_ok(r,{},event,dt.datetime.fromisoformat("2026-12-27T13:40:00+00:00"))[0])
    def test_fon_factors_only_exact_line_and_blocked(self):
        r=self.sample()
        e={"id":10,"level":1,"place":"line","startTime":dt.datetime.fromisoformat(r["start_utc"]).timestamp(),"sportId":1,"team1":"Coventry City","team2":"Chelsea"}
        data={"events":[e],"sports":[{"id":1,"name":"England. Premier League"}],
              "customFactors":[{"e":10,"factors":[{"f":1730,"pt":"1.5","v":1.2},{"f":1731,"pt":"1.5","v":3.8},
                {"f":1733,"pt":"2","v":1.1},{"f":930,"pt":"2.5","v":1.7},{"f":931,"pt":"2.5","v":2.1},{"f":925,"v":1.1,"blocked":True}]}]}
        q,_=fon_rows(data,r,["Coventry City","Chelsea"])
        self.assertEqual(q["quotes"]["Fonbet"],{"2+":"1.2","U2+":"3.8","3+":"1.7","U3+":"2.1"})
        data["eventBlocks"]=[{"eventId":10,"state":"blocked"}]
        self.assertIsNone(fon_rows(data,r,["Coventry City","Chelsea"])[0])
        data["eventBlocks"]=[]; e["team2"]="Chelsea Women"
        self.assertIsNone(fon_rows(data,r,["Coventry City","Chelsea"])[0])
    def test_singlebet_exact_time_teams_market(self):
        r=self.sample(); html="""<h1>Coventry v Chelsea</h1> Kick-off Sun 27 Dec, 15:00 WAT starts in — 
        Match Winner Bookmaker Home Draw Away bet365 5.00 4.10 1.65 Double Chance Bookmaker Home/Draw Home/Away Draw/Away bet365 2.25 1.22 1.17 Goals Over/Under Line 2.5 (main line) Bookmaker Over Under bet365 1.62 2.30 Line 2 Bookmaker Over Under bet365 1.15 5.00 Line 1.5 Bookmaker Over Under bet365 1.20 4.50 Both Teams To Score Bookmaker Yes No bet365 1.67 2.10 Home/Away Bookmaker"""
        page=Page(html)
        self.assertTrue(sb_page_ok(page,r,["Coventry City","Chelsea"]))
        self.assertFalse(sb_page_ok(Page(html.replace("Chelsea</h1>","Arsenal</h1>")),r,["Coventry City","Chelsea"]))
        self.assertFalse(sb_page_ok(Page(html.replace("15:00 WAT","15:30 WAT")),r,["Coventry City","Chelsea"]))
        self.assertEqual(sb_quotes(page.text)["bet365"]["2+"],"1.20")
        self.assertEqual(sb_quotes(page.text)["bet365"]["3+"],"1.62")
        self.assertNotIn("2+",sb_quotes(page.text.replace("Line 1.5 Bookmaker Over Under","Line 1.25 Bookmaker Over Under"))["bet365"])
if __name__=="__main__":unittest.main()

class ChampionshipTests(unittest.TestCase):
    def test_separate_english_divisions(self):
        rows = offer_rows("""Datum: 2027-01-01
ENGLESKA – PREMIER LEAGUE
1. Leeds United – Everton
21:00 BiH | LiveScore 1793699
ENGLESKA – CHAMPIONSHIP
2. Birmingham City – Portsmouth
16:00 BiH | LiveScore 1802609""", "2027-01-01")
        self.assertEqual([r["league"] for r in rows], ["eng.1", "eng.2"])
        self.assertEqual(rows[1]["live_id"], "1802609")
        self.assertEqual(rows[1]["start_utc"], "2027-01-01T15:00:00+00:00")
