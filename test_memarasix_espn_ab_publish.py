import copy
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from memarasix_espn_ab_publish import verify, publish, write, read

NOW = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)
DAY = NOW.astimezone(ZoneInfo("Europe/Sarajevo")).date().isoformat()
STAMP = "2026-11-21T09:30:00+00:00"
FEED = {
    "date": DAY, "generated_at_utc": STAMP,
    "expires_at_utc": "2026-11-22T08:00:00+00:00",
    "football_candidates": [
        {"fixture_id":"espn:football:ger.1:1","home":"Alpha","away":"Beta",
         "league":"ger.1","start_utc":"2026-11-21T15:00:00Z"},
        {"fixture_id":"espn:football:eng.1:2","home":"Gamma","away":"Delta",
         "league":"eng.1","start_utc":"2026-11-21T16:00:00Z"},
    ],
}
def leg(ident, home, away, pick, odd):
    return {
        "fixture_id": f"alternate:{ident}", "home": home, "away": away,
        "league": "eng.1", "start_utc": "2026-11-21T15:00:00Z",
        "pick": pick, "odd": odd, "odds_type": "bookmaker",
        "bookmaker": "Public price reference", "source": "https://example.org/quote",
        "quote_checked_at_utc": "2026-11-21T09:55:00Z",
        "final_probability_pct": 81, "analysis": "Confirmed form and risks.",
    }


A = {"id": "A", "analysis": "Independent scouting", "combined_odds": 1.89,
     "matches": [leg(1, "Alpha", "Beta", "1", 1.35), leg(2, "Gamma", "Delta", "GG", 1.4)]}
B = {"id": "B", "analysis": "Independent goals analysis", "combined_odds": 2.475,
     "matches": [leg(3, "Dynamo", "City", "3+", 1.5), leg(4, "Town", "Forest", "3+", 1.65)]}
APPROVAL = {"date":DAY,"feed_generated_at_utc":STAMP,
            "approval_source":"chatgpt_ai_analyst",
            "publication_allowed":True,
            "approved_at_utc":"2026-11-21T09:56:00Z","tickets":[A,B]}
CURRENT = {"date":"2026-11-20","settled":True,"bank_after":200.0,
           "tickets":[{"id":"C","stake":2.0,"status":"objavljen"}]}

class ESPNABTests(unittest.TestCase):
    def test_five_top_divisions_accept_verified_livescore_identities(self):
        for league, event_id in (("isr.1", "1800696"), ("egy.1", "1857579"),
                                 ("tun.1", "1873748"), ("ksa.1", "1845663"),
                                 ("irn.1", "1918637")):
            for pick in ("1", "X", "2", "1X", "X2", "2+", "3+", "GG"):
                with self.subTest(league=league, pick=pick):
                    approval = copy.deepcopy(APPROVAL)
                    first = approval["tickets"][0]["matches"][0]
                    second = approval["tickets"][1]["matches"][0]
                    fixture_id = f"livescore:football:{league}:{event_id}"
                    first.update(league=league, fixture_id=fixture_id, pick=pick)
                    second.update(league=league, fixture_id=f"livescore:football:{league}:12345")
                    tickets = verify(approval, None, CURRENT, NOW)
                    self.assertEqual(tickets[0]["matches"][0]["fixture_id"], fixture_id)
                    for invalid in (f"espn:football:{league}:{event_id}", "fairxg:example",
                                    f"livescore:football:{league}:unknown"):
                        first["fixture_id"] = invalid
                        with self.assertRaisesRegex(ValueError, "requires a LiveScore football fixture ID"):
                            verify(approval, None, CURRENT, NOW)
                    first["fixture_id"] = fixture_id
                    first["event_id"] = "9999"
                    with self.assertRaisesRegex(ValueError, "does not match the LiveScore"):
                        verify(approval, None, CURRENT, NOW)
                    first.pop("event_id")
                    first["fixture_id"] = f"livescore:football:srb.1:{event_id}"
                    with self.assertRaisesRegex(ValueError, "unsupported league"):
                        verify(approval, None, CURRENT, NOW)

    def test_new_competitions_and_conference_market_restrictions(self):
        for league in ("eng.2", "tur.1", "uefa.champions", "uefa.europa", "uefa.europa.conf"):
            for pick in ("1", "X", "2", "1X", "X2", "2+", "3+", "GG"):
                with self.subTest(league=league, pick=pick):
                    altered = copy.deepcopy(APPROVAL)
                    altered["tickets"][0]["matches"][0].update(league=league, pick=pick)
                    altered["tickets"][1]["matches"][0].update(league=league)
                    if league == "uefa.europa.conf" and pick not in ("3+", "GG"):
                        with self.assertRaisesRegex(ValueError, "Conference League"):
                            verify(altered, None, CURRENT, NOW)
                    else:
                        self.assertEqual(len(verify(altered, None, CURRENT, NOW)), 2)
        altered = copy.deepcopy(APPROVAL)
        altered["tickets"][1]["matches"][0].update(league="uefa.europa.conf", pick="GG")
        with self.assertRaisesRegex(ValueError, "invalid market"):
            verify(altered, None, CURRENT, NOW)
        altered = copy.deepcopy(APPROVAL)
        altered["tickets"][0]["matches"][0].update(league="eng.3")
        with self.assertRaisesRegex(ValueError, "unsupported league"):
            verify(altered, None, CURRENT, NOW)

    def test_new_markets_are_a_only_and_require_adequate_probability(self):
        for pick in ("1X", "X2", "2+"):
            with self.subTest(pick=pick):
                approval = copy.deepcopy(APPROVAL)
                leg = approval["tickets"][0]["matches"][0]
                leg["pick"] = pick
                leg["final_probability_pct"] = 75
                self.assertEqual(verify(approval, None, CURRENT, NOW)[0]["matches"][0]["pick"], pick)
                leg["final_probability_pct"] = 74
                with self.assertRaisesRegex(ValueError, "each leg"):
                    verify(approval, None, CURRENT, NOW)
                leg["final_probability_pct"] = 75
                approval["tickets"][1]["matches"][0]["pick"] = pick
                with self.assertRaisesRegex(ValueError, "invalid market"):
                    verify(approval, None, CURRENT, NOW)

    def test_no_draw_double_chance_is_rejected_for_new_a_even_with_positive_edge(self):
        for league in ("eng.1", "eng.2", "tur.1", "uefa.europa.conf", "egy.1"):
            with self.subTest(league=league):
                approval = copy.deepcopy(APPROVAL)
                match = approval["tickets"][0]["matches"][0]
                match.update(pick="12", league=league, final_probability_pct=99)
                if league == "egy.1":
                    match["fixture_id"] = "livescore:football:egy.1:1857579"
                with self.assertRaisesRegex(ValueError, "invalid market for ticket A"):
                    verify(approval, None, CURRENT, NOW)

    def test_rejecting_12_preserves_bank_and_existing_c_and_allows_b_separately(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            c = {"id": "C", "stake": 3.0, "status": "objavljen"}
            data = {"date": DAY, "settled": False, "bank_before": 200.0,
                    "bank_after": 197.0, "bank_after_stakes": 197.0, "tickets": [c]}
            write(root/"data.json", data)
            approval = copy.deepcopy(APPROVAL)
            approval["tickets"][0]["matches"][0].update(pick="12", final_probability_pct=99)
            write(root/"memarasix-football-ai-approved.json", approval)
            with self.assertRaisesRegex(ValueError, "invalid market for ticket A"):
                publish(root, NOW)
            self.assertEqual(read(root/"data.json"), data)
            approval["tickets"] = [copy.deepcopy(B)]
            write(root/"memarasix-football-ai-approved.json", approval)
            self.assertEqual(publish(root, NOW)["tickets"], ["B"])
            self.assertEqual(read(root/"data.json")["tickets"][0], c)

    def test_exact_limits_and_leg_thresholds(self):
        for i, other, prices in [(0, 1.25, [1.35999, 1.36, 1.6, 1.60001]),
                                 (1, 1.6, [1.24999, 1.25, 1.875, 1.87501])]:
            for j, price in enumerate(prices):
                ap = copy.deepcopy(APPROVAL)
                ticket = ap["tickets"][i]
                ticket["matches"][0]["odd"] = other
                ticket["matches"][1]["odd"] = price
                ticket["combined_odds"] = round(other * price, 2)
                if j in (0, 3):
                    with self.assertRaisesRegex(ValueError, "combined odds must"):
                        verify(ap, None, CURRENT, NOW)
                else:
                    self.assertEqual(len(verify(ap, None, CURRENT, NOW)), 2)
            ap = copy.deepcopy(APPROVAL)
            leg1 = ap["tickets"][i]["matches"][0]
            leg1["odd"] = 1.25
            ap["tickets"][i]["combined_odds"] = 1.75 if i == 0 else 2.0625
            for pct in (79.99, 80):
                leg1["final_probability_pct"] = pct
                with self.assertRaisesRegex(ValueError, "each leg"):
                    verify(ap, None, CURRENT, NOW)
            leg1["final_probability_pct"] = 80.01
            self.assertEqual(len(verify(ap, None, CURRENT, NOW)), 2)
            leg1["bookmaker"] = "Another"
            with self.assertRaisesRegex(ValueError, "same bookmaker"):
                verify(ap, None, CURRENT, NOW)

    def test_two_tickets_without_kvoter(self):
        self.assertEqual([t["id"] for t in verify(APPROVAL, FEED, CURRENT, NOW)],["A","B"])

    def test_rejects_fairxg_and_alternative_model_odds_without_bookmaker(self):
        altered = copy.deepcopy(APPROVAL)
        first, second = altered["tickets"][1]["matches"]
        first.update(odds_type="fairxg_fair", source="https://fairxg.com/match/example")
        second.update(odds_type="model_fair", fair_probability_pct=60.6,
                      probability_model="Documented alternative model")
        for match in (first, second):
            del match["bookmaker"]
        with self.assertRaisesRegex(ValueError, "actual bookmaker"):
            verify(altered, None, CURRENT, NOW)
        second["fair_probability_pct"] = 70
        with self.assertRaisesRegex(ValueError, "match its probability"):
            verify(altered, None, CURRENT, NOW)

    def test_rejects_bad_market_and_exact_odds_outside_range(self):
        altered = copy.deepcopy(APPROVAL)
        altered["tickets"][1]["matches"][0]["pick"] = "1"
        with self.assertRaisesRegex(ValueError, "invalid market"):
            verify(altered, None, CURRENT, NOW)
        altered["tickets"][1]["matches"][0].update(pick="3+", odd=1.21)
        with self.assertRaisesRegex(ValueError, "combined odds must"):
            verify(altered, None, CURRENT, NOW)
        altered["tickets"][1]["matches"].pop()
        with self.assertRaisesRegex(ValueError, "exactly two"):
            verify(altered, None, CURRENT, NOW)

    def test_rejects_repeated_fixture_under_another_source_id(self):
        altered = copy.deepcopy(APPROVAL)
        altered["tickets"][1]["matches"][0].update(home="FC Alpha", away="Beta CF")
        with self.assertRaisesRegex(ValueError, "cannot appear twice"):
            verify(altered, None, CURRENT, NOW)
        altered["tickets"].pop(0)
        with self.assertRaisesRegex(ValueError, "cannot appear twice"):
            verify(altered, None, {"date": DAY, "tickets": [A]}, NOW)

    def test_daily_window_and_twenty_minute_lead(self):
        altered = copy.deepcopy(APPROVAL)
        first = altered["tickets"][0]["matches"][0]
        first["start_utc"] = "2026-11-22T07:59:00Z"
        self.assertEqual(len(verify(altered, None, CURRENT, NOW)), 2)
        first["start_utc"] = "2026-11-22T08:00:00Z"
        with self.assertRaisesRegex(ValueError, "outside the daily"):
            verify(altered, None, CURRENT, NOW)
        first["start_utc"] = "2026-11-21T10:20:00Z"
        with self.assertRaisesRegex(ValueError, "more than 20"):
            verify(altered, None, CURRENT, NOW)
        first["start_utc"] = "2026-11-21T15:00:00Z"
        with self.assertRaisesRegex(ValueError, "publication window"):
            verify(altered, None, CURRENT, NOW + timedelta(hours=2, seconds=1))

    def test_scheduled_publication_window_and_first_kickoff(self):
        approval = copy.deepcopy(APPROVAL)
        approval["publication_mode"] = "scheduled_1300"
        scheduled_at = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
        first = approval["tickets"][0]["matches"][0]
        first["start_utc"] = "2026-11-21T13:00:00Z"

        with self.assertRaisesRegex(ValueError, "publication window"):
            verify(approval, None, CURRENT, scheduled_at - timedelta(seconds=1))
        for minutes in (0, 5, 15):
            with self.subTest(minutes=minutes):
                self.assertEqual(len(verify(approval, None, CURRENT,
                                            scheduled_at + timedelta(minutes=minutes))), 2)
        with self.assertRaisesRegex(ValueError, "publication window"):
            verify(approval, None, CURRENT, scheduled_at + timedelta(minutes=15, seconds=1))

        first["start_utc"] = "2026-11-21T12:59:00Z"
        with self.assertRaisesRegex(ValueError, "at or after 14:00"):
            verify(approval, None, CURRENT, scheduled_at)
        first["start_utc"] = "2026-11-22T07:59:00Z"
        with self.assertRaisesRegex(ValueError, "outside the daily"):
            verify(approval, None, CURRENT, scheduled_at)

    def test_scheduled_publication_uses_sarajevo_summer_time(self):
        approval = copy.deepcopy(APPROVAL)
        day = "2027-07-17"
        approval.update(date=day, publication_mode="scheduled_1300",
                        approved_at_utc=day + "T11:02:00Z")
        for ticket in approval["tickets"]:
            for match in ticket["matches"]:
                match.update(start_utc=day + "T12:00:00Z",
                             quote_checked_at_utc=day + "T10:45:00Z")
        scheduled_run = datetime(2027, 7, 17, 11, 3, tzinfo=timezone.utc)
        self.assertEqual(len(verify(approval, None, CURRENT, scheduled_run)), 2)
        approval["tickets"][0]["matches"][0]["start_utc"] = day + "T11:59:00Z"
        with self.assertRaisesRegex(ValueError, "at or after 14:00"):
            verify(approval, None, CURRENT, scheduled_run)

    def test_old_approval_date_is_rejected(self):
        altered = copy.deepcopy(APPROVAL)
        altered["date"] = "2026-11-20"
        with self.assertRaisesRegex(ValueError, "today"):
            verify(altered, None, CURRENT, NOW)

    def test_explicit_december_2_exception_keeps_kickoff_and_does_not_repeat(self):
        approval = copy.deepcopy(APPROVAL)
        approval["publication_override"] = "user_requested_2026-12-02"
        for day in ("2026-12-02", "2026-12-03"):
            now = datetime.fromisoformat(day + "T18:00:00+00:00")
            approval.update(date=day, approved_at_utc=day + "T17:59:00Z")
            for ticket in approval["tickets"]:
                for match in ticket["matches"]:
                    match.update(start_utc=day + "T20:30:00Z",
                                 quote_checked_at_utc=day + "T17:55:00Z")
            if day == "2026-12-02":
                self.assertEqual(len(verify(approval, None, CURRENT, now)), 2)
                with self.assertRaisesRegex(ValueError, "more than 20"):
                    verify(approval, None, CURRENT, now.replace(hour=20, minute=10))
            else:
                with self.assertRaisesRegex(ValueError, "invalid approval timestamp"):
                    verify(approval, None, CURRENT, now)

    def test_preserve_nba_c_and_idempotence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            data={"date":DAY,"settled":False,"bank_before":200.0,
                  "bank_after":198.0,"tickets":[{"id":"C","stake":2.0,"status":"objavljen"}]}
            write(root/"data.json",data)
            write(root/"memarasix-football-ai-approved.json",APPROVAL)
            result=publish(root,NOW,FEED)
            self.assertEqual(result["status"],"published")
            after=read(root/"data.json")
            self.assertEqual({t["id"] for t in after["tickets"]},{"A","B","C"})
            self.assertEqual(next(t for t in after["tickets"] if t["id"]=="C"),data["tickets"][0])
            self.assertEqual(publish(root,NOW,FEED)["status"],"no_update")
            self.assertEqual(read(root/"data.json"),after)

    def test_ab_only_cannot_consume_nba_c_reserve(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            data={"date":DAY,"settled":True,"bank_before":200.0,
                  "bank_after":200.0,"tickets":[]}
            write(root/"data.json",data)
            write(root/"memarasix-football-ai-approved.json",APPROVAL)
            result=publish(root,NOW,FEED)
            self.assertEqual(result["status"],"published")
            after=read(root/"data.json")
            self.assertEqual(after["football_ab_budget"],17.0)
            self.assertEqual(after["reserved_nba_c_budget"],3.0)
            self.assertEqual(after["daily_budget"],20.0)
            self.assertEqual(after["daily_stake"],17.0)
            self.assertEqual(sum(x["stake"] for x in after["tickets"]),17.0)
            self.assertEqual(after["bank_after_stakes"],183.0)

    def test_existing_c_stake_cannot_be_overwritten_or_exceed_daily_ten_percent(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            c={"id":"C","stake":3.0,"status":"objavljen"}
            data={"date":DAY,"settled":False,"bank_before":200.0,
                  "bank_after":197.0,"tickets":[c]}
            write(root/"data.json",data)
            write(root/"memarasix-football-ai-approved.json",APPROVAL)
            result=publish(root,NOW,FEED)
            self.assertEqual(result["status"],"published")
            after=read(root/"data.json")
            self.assertEqual(after["tickets"][0],c)
            self.assertEqual(after["daily_stake"],20.0)
            self.assertEqual(after["football_ab_budget"],17.0)
            self.assertEqual(after["reserved_nba_c_budget"],3.0)
            self.assertEqual(after["bank_after"],180.0)
            self.assertEqual(publish(root,NOW,FEED)["status"],"no_update")

    def test_publish_A_and_B_independently_on_two_approval_pushes(self):
        # Ticket A is ready first; B is not a prerequisite. Later B is appended.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            data={"date":DAY,"settled":True,"bank_before":200.0,
                  "bank_after":200.0,"tickets":[]}
            write(root/"data.json",data)
            first=copy.deepcopy(APPROVAL)
            first["tickets"]=[copy.deepcopy(A)]
            write(root/"memarasix-football-ai-approved.json",first)
            out_a=publish(root,NOW,FEED)
            self.assertEqual(out_a["status"],"published")
            self.assertEqual(out_a["tickets"],["A"])
            after_a=read(root/"data.json")
            self.assertEqual([t["id"] for t in after_a["tickets"]],["A"])
            self.assertEqual(len(after_a["tickets"][0]["matches"]),2)
            self.assertAlmostEqual(after_a["tickets"][0]["stake"],12.28)
            a_saved=copy.deepcopy(after_a["tickets"][0])
            first_published_at=after_a["published_at_utc"]
            # The next approved file may contain only the new B ticket.
            second=copy.deepcopy(APPROVAL)
            second["approved_at_utc"]="2026-11-21T09:57:00+00:00"
            second["tickets"]=[copy.deepcopy(B)]
            write(root/"memarasix-football-ai-approved.json",second)
            out_b=publish(root,NOW,FEED)
            self.assertEqual(out_b["status"],"published")
            self.assertEqual(out_b["tickets"],["B"])
            after_b=read(root/"data.json")
            self.assertEqual([t["id"] for t in after_b["tickets"]],["A","B"])
            self.assertEqual(after_b["tickets"][0],a_saved)
            self.assertEqual(after_b["published_at_utc"],first_published_at)
            self.assertEqual(len(after_b["tickets"][1]["matches"]),2)
            self.assertAlmostEqual(after_b["tickets"][1]["stake"],4.72)
            self.assertAlmostEqual(after_b["daily_stake"],17.0)
            self.assertAlmostEqual(after_b["reserved_nba_c_budget"],3.0)
            self.assertEqual(publish(root,NOW,FEED)["status"],"no_update")

    def test_later_ticket_preserves_an_early_payout_and_reconciles_base(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            existing_b = dict(B, stake=4.72, payout=11.68, status="dobitan")
            data = {"date": DAY, "bank_before": 200.0, "bank_after": 206.96,
                    "bank_after_stakes": 195.28, "tickets": [existing_b]}
            write(root/"data.json", data)
            write(root/"memarasix-football-ai-approved.json", APPROVAL)
            self.assertEqual(publish(root, NOW)["tickets"], ["A"])
            result = read(root/"data.json")
            self.assertEqual(result["bank_after_stakes"], 183.0)
            self.assertEqual(result["bank_after"], 194.68)
            self.assertEqual(result["tickets"][0], existing_b)

    def test_unarchived_prior_tickets_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root/"data.json", CURRENT)
            write(root/"memarasix-football-ai-approved.json", APPROVAL)
            with self.assertRaisesRegex(ValueError, "must be archived"):
                publish(root, NOW)
            self.assertEqual(read(root/"data.json"), CURRENT)

    def test_stale_approval_does_not_publish_or_rewrite_today_data(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            current={"date":DAY,"settled":True,"bank_before":200.0,
                     "bank_after":200.0,"tickets":[]}
            stale=copy.deepcopy(APPROVAL)
            stale["date"]="2026-11-20"
            stale["approved_at_utc"]="2026-11-20T09:56:00Z"
            write(root/"data.json",current)
            write(root/"memarasix-football-ai-approved.json",stale)
            with self.assertRaisesRegex(ValueError,"not for today"):
                publish(root,NOW,FEED)
            self.assertEqual(read(root/"data.json"),current)

    def test_unsettled_previous_day_fails_without_changes(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            before={"date":"2026-11-20","settled":False,"bank_after":200,"tickets":[]}
            write(root/"data.json",before)
            write(root/"memarasix-football-ai-approved.json",APPROVAL)
            with self.assertRaisesRegex(ValueError,"settled"):
                publish(root,NOW,FEED)
            self.assertEqual(read(root/"data.json"),before)

if __name__ == "__main__":
    unittest.main()
