import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from memarasix_daily_rollover import rollover
import memarasix_espn_ab_publish as ab
from memarasix_espn_ab_publish import read, write
from memarasix_football_c import APPROVAL, publish, select
from settle_virtual_tickets import settle
from sync_live_scores import check_pick


DAY = "2026-12-24"
NOW = datetime(2026, 12, 24, 12, 45, tzinfo=timezone.utc)


def candidate(index, probability, odd=1.6):
    return {"fixture_id": f"espn:football:eng.1:{100 + index}", "league": "eng.1",
            "home": f"Home {index}", "away": f"Away {index}", "pick": "2+", "goals_line": 1.5,
            "odd": odd, "odds_type": "bookmaker", "bookmaker": "Public bookmaker",
            "source": "https://example.test/over-under", "analysis": "Documented goals estimate.",
            "start_utc": DAY + "T15:00:00Z", "quote_checked_at_utc": DAY + "T12:41:00Z",
            "final_probability_pct": probability}


def approval(probabilities):
    return {"date": DAY, "approval_source": "chatgpt_ai_analyst", "publication_allowed": True,
            "approved_at_utc": DAY + "T12:42:00Z",
            "candidates": [candidate(i, p) for i, p in enumerate(probabilities)]}


def scheduled_review(day=DAY, count=4):
    local = datetime.fromisoformat(day).replace(hour=13, tzinfo=ab.SAR)
    now = local.astimezone(timezone.utc)
    review = approval([80] * count)
    review.update(date=day, publication_mode="scheduled_1300", approved_at_utc=now.isoformat())
    for row in review["candidates"]:
        row.update(start_utc=(now + timedelta(hours=1)).isoformat(),
                   quote_checked_at_utc=(now - timedelta(minutes=1)).isoformat())
    return now, review


class FootballCTests(unittest.TestCase):
    def test_championship_live_and_espn(self):
        review = approval([90]*4)
        for i, leg in enumerate(review["candidates"]):
            provider = "espn" if i % 2 else "livescore"
            leg.update(league="eng.2", fixture_id=f"{provider}:football:eng.2:{100+i}")
        ticket, audit = select(review, NOW)
        self.assertEqual(len(ticket["matches"]), 4)

    def test_scheduled_1400_kickoff_in_winter_and_summer(self):
        for day in ("2026-12-27", "2027-07-01"):
            now, review = scheduled_review(day, 11)
            review["candidates"][0]["start_utc"] = (now + timedelta(minutes=59)).isoformat()
            for delay in (0, 15, 16, 39):
                with self.subTest(day=day, delay=delay):
                    ticket, audit = select(review, now + timedelta(minutes=delay))
                    self.assertEqual(len(ticket["matches"]), 4)
                    self.assertEqual((audit["candidate_count"], audit["eligible_count"],
                                      audit["combination_count"]), (11, 10, 210))
                    self.assertEqual(audit["approved_at_utc"], now.isoformat())
                    self.assertAlmostEqual(float(audit["best_probability_pct_exact"]), 40.96)
            for delay in (40, 45):
                ticket, audit = select(review, now + timedelta(minutes=delay))
                self.assertIsNone(ticket)
                self.assertEqual(audit["combination_count"], 0)

    def test_scheduled_submission_window_and_empty_pool(self):
        now, review = scheduled_review(count=0)
        for seconds in (-1, 0, 900, 901):
            at = now + timedelta(seconds=seconds)
            review["approved_at_utc"] = at.isoformat()
            if seconds in (0, 900):
                ticket, audit = select(review, at)
                self.assertIsNone(ticket)
                self.assertEqual((audit["status"], audit["combination_count"]), ("skipped", 0))
            else:
                with self.assertRaisesRegex(ValueError, "Scheduled C approval"):
                    select(review, at)

    def test_shared_ledger_in_both_publication_orders(self):
        now, review = scheduled_review()
        tickets = []
        for tid, offset, price, pick in (("A", 20, 1.35, "1X"), ("B", 30, 1.5, "3+")):
            matches = [dict(candidate(i, 85, price), pick=pick, start_utc=(now + timedelta(hours=2)).isoformat(),
                            quote_checked_at_utc=now.isoformat()) for i in (offset, offset + 1)]
            tickets.append(dict(id=tid, combined_odds=round(price ** 2, 4), analysis="Test only", matches=matches))
        ab_review = dict(review, tickets=tickets)
        del ab_review["candidates"]
        for first, second in ((ab.publish, publish), (publish, ab.publish)):
            with self.subTest(first=first.__module__), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                write(root / "data.json", dict(date=DAY, bank_before=223.23, bank_after=223.23,
                                               bank_after_stakes=223.23, tickets=[], settled=True))
                write(root / APPROVAL, review)
                write(root / ab.APPROVAL, ab_review)
                for publisher in (first, second):
                    self.assertEqual(publisher(root, now)["status"], "published")
                after = read(root / "data.json")
                self.assertCountEqual([t["id"] for t in after["tickets"]], ["A", "B", "C"])
                self.assertEqual((after["daily_stake"], after["bank_after_stakes"], after["bank_after"]),
                                 (22.32, 200.91, 200.91))
                self.assertEqual(next(t["stake"] for t in after["tickets"] if t["id"] == "C"), 3.35)
                for publisher in (first, second):
                    self.assertEqual(publisher(root, now)["status"], "no_update")
                self.assertEqual(read(root / "data.json"), after)

    def test_threshold_is_applied_to_exact_product(self):
        for probabilities, best, allowed in (
            ([75, 80, 50, 50], 15, False),
            ([75, 80, 80, 62.4999], 29.999952, False),
            ([75, 80, 80, 62.5], 30, True),
            ([75, 80, 80, 66], 31.68, True),
        ):
            with self.subTest(probabilities=probabilities):
                ticket, audit = select(approval(probabilities), NOW)
                self.assertAlmostEqual(audit["best_probability_pct"], best)
                self.assertEqual(ticket is not None, allowed)
                if allowed:
                    self.assertEqual(len(ticket["matches"]), 4)
                    self.assertAlmostEqual(ticket["joint_probability_pct_if_independent"], best)

    def test_higher_probability_wins_and_similar_odds_break_a_tie(self):
        review = approval([92, 86, 80, 75, 75, 74])
        for row, odd in zip(review["candidates"], [1.45, 1.48, 1.50, 1.85, 1.52, 1.49]):
            row["odd"] = odd
        ticket, _ = select(review, NOW)
        self.assertEqual({row["fixture_id"] for row in ticket["matches"]},
                         {f"espn:football:eng.1:{i}" for i in (100, 101, 102, 104)})

    def test_no_duplicate_late_wrong_market_or_nonbookmaker_legs(self):
        review = approval([95] * 9)
        rows = review["candidates"]
        rows[3].update(fixture_id="livescore:football:eng.1:900", home=rows[0]["home"], away=rows[0]["away"])
        rows[4].update(start_utc=DAY + "T13:05:00Z")  # exactly 20 minutes away
        rows[5].update(pick="3+")
        rows[6].update(goals_line=2)  # refunds on two goals
        rows[7].update(fixture_id="unverified:fixture")
        rows[8].update(odds_type="model_fair", bookmaker=None, fair_probability_pct=62.5,
                       probability_model="Model for testing")
        ticket, audit = select(review, NOW)
        self.assertIsNone(ticket)
        self.assertEqual((audit["status"], audit["eligible_count"], len(audit["rejected"])), ("skipped", 3, 6))

    def test_skip_has_no_stake_and_preserves_existing_ab(self):
        old = {"date": DAY, "bank_before": 100, "bank_after": 92, "bank_after_stakes": 92,
               "daily_stake": 8, "tickets": [{"id": "A", "stake": 5}, {"id": "B", "stake": 3}],
               "pending_ticket_statuses": {"A": "objavljen", "B": "objavljen"}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "data.json", old)
            write(root / APPROVAL, approval([75, 80, 50, 50]))
            self.assertEqual(publish(root, NOW)["status"], "skipped")
            updated = read(root / "data.json")
            self.assertEqual(updated["tickets"], old["tickets"])
            self.assertEqual((updated["bank_after"], updated["daily_stake"]), (92, 8))
            self.assertEqual(updated["pending_ticket_statuses"]["C"], "preskočen")

    def test_rejects_stale_approval_and_preserves_an_existing_c(self):
        review = approval([75, 80, 80, 90])
        review["date"] = "2026-12-23"
        with self.assertRaisesRegex(ValueError, "not for today"):
            select(review, NOW)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = {"date": DAY, "bank_before": 100, "bank_after": 98.5, "bank_after_stakes": 98.5,
                        "tickets": [{"id": "C", "stake": 1.5, "matches": [{"sport": "basketball"}]}]}
            write(root / "data.json", original)
            write(root / APPROVAL, approval([75, 80, 80, 90]))
            self.assertEqual(publish(root, NOW)["status"], "no_update")
            self.assertEqual(read(root / "data.json"), original)

    def test_publish_four_legs_once_then_settle_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "data.json", {"date": DAY, "bank_before": 100, "bank_after": 100,
                                       "bank_after_stakes": 100, "settled": True, "tickets": []})
            write(root / APPROVAL, approval([80] * 4))
            self.assertEqual(publish(root, NOW)["tickets"], ["C"])
            ledger = read(root / "data.json")
            ticket, = ledger["tickets"]
            self.assertEqual((ticket["stake"], ledger["bank_after"], ledger["reserved_nba_c_budget"]),
                             (1.5, 98.5, 1.5))
            self.assertEqual(publish(root, NOW)["status"], "no_update")
            self.assertEqual(ledger, read(root / "data.json"))
            self.assertFalse(check_pick("2+", 1, 0))
            self.assertTrue(check_pick("2+", 1, 1))
            snapshot = {"date": DAY, "source": "espn-public-unofficial", "updated_at_utc": DAY + "T17:00:00Z",
                        "matches": [{"ticket": "C", "index": i, "league": "eng.1",
                                     "home": leg["home"], "away": leg["away"], "source": "espn-public-unofficial",
                                     "event_id": str(100 + i), "state": "final", "score": "1:1",
                                     "result_status": "pogođen"} for i, leg in enumerate(ticket["matches"])]}
            booked, settled = settle(ledger, snapshot)
            self.assertEqual(settled, ["C"])
            self.assertEqual((booked["settled"], booked["tickets"][0]["payout"], booked["bank_after"]),
                             (True, 9.83, 108.33))
            self.assertEqual(settle(booked, snapshot), (booked, []))
            _, archive, changed = rollover(booked, [], "2026-12-25")
            self.assertTrue(changed)
            self.assertEqual(archive[0]["tickets"][0]["id"], "C")

    def test_publication_uses_only_c_reserve_and_preserves_ab(self):
        existing = [{"id": "A", "stake": 5.5, "status": "objavljen"},
                    {"id": "B", "stake": 3.0, "status": "objavljen"}]
        original = {"date": DAY, "bank_before": 100, "bank_after": 91.5, "bank_after_stakes": 91.5,
                    "tickets": existing, "published_at_utc": DAY + "T12:00:00Z",
                    "pending_ticket_statuses": {"A": "objavljen", "B": "objavljen"}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "data.json", original)
            write(root / APPROVAL, approval([80] * 4))
            self.assertEqual(publish(root, NOW)["tickets"], ["C"])
            updated = read(root / "data.json")
            self.assertEqual(updated["tickets"][:2], existing)
            self.assertEqual(updated["published_at_utc"], original["published_at_utc"])
            self.assertEqual((updated["daily_stake"], updated["bank_after_stakes"]), (10, 90))
