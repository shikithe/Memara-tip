import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from football_identity import identity, norm
from football_scores_livescore import extract as extract_livescore
from settle_virtual_tickets import settle
from sync_live_scores import extract, run, check_pick


class FootballLiveScoreTests(unittest.TestCase):
    def test_double_chance_and_over_15_final_result_and_settlement(self):
        cases = {"1X": (True, True, False, True), "X2": (False, True, True, True),
                 "12": (True, False, True, False), "2+": (False, True, True, False)}
        scorelines = [(1, 0), (1, 1), (0, 2), (0, 0)]
        for pick, expected in cases.items():
            for (home, away), won in zip(scorelines, expected):
                with self.subTest(pick=pick, score=(home, away)), tempfile.TemporaryDirectory() as tmp:
                    self.assertIs(check_pick(pick, home, away), won)
                    now = datetime.now(timezone.utc).replace(microsecond=0)
                    match = {"fixture_id": "espn:football:eng.1:1234",
                             "start_utc": now.isoformat(), "league": "eng.1",
                             "home": "Alpha", "away": "Beta", "pick": pick, "odd": 1.4}
                    data = {"date": now.date().isoformat(), "bank_before": 100,
                            "bank_after_stakes": 95, "bank_after": 95, "tickets": [
                                {"id": "A", "status": "objavljen", "stake": 5,
                                 "combined_odds": 1.4, "matches": [match]}]}
                    event = {"id": "1234", "date": now.isoformat(),
                             "status": {"period": 2, "type": {"state": "in", "shortDetail": "67'"}},
                             "competitions": [{"competitors": [
                                 {"homeAway": "home", "score": str(home), "team": {"name": "Alpha"}},
                                 {"homeAway": "away", "score": str(away), "team": {"name": "Beta"}},
                             ]}]}
                    published, output = Path(tmp)/"data.json", Path(tmp)/"live.json"
                    published.write_text(json.dumps(data), encoding="utf-8")
                    with patch("sync_live_scores.fetch", return_value=[event]):
                        run(published, output)
                        row, = json.loads(output.read_text())["matches"]
                        self.assertEqual(row["state"], "live")
                        if pick != "2+":
                            self.assertNotIn(row.get("result_status"), ("pogođen", "promašen"))
                        event["status"] = {"period": 2, "type": {"state": "post", "completed": True}}
                        run(published, output)
                    snapshot = json.loads(output.read_text())
                    booked, settled = settle(data, snapshot)
                    self.assertEqual(settled, ["A"])
                    self.assertEqual(booked["tickets"][0]["status"], "dobitan" if won else "izgubljen")
                    self.assertEqual(booked["bank_after"], 102.0 if won else 95.0)
                    self.assertEqual(settle(booked, snapshot), (booked, []))

    def test_salzburg_sparta_provider_aliases(self):
        self.assertEqual(norm('Red Bull Salzburg'), norm('FC Salzburg'))
        self.assertEqual(norm('RB Salzburg'), norm('Salzburg'))
        self.assertEqual(norm('Sparta Praha'), norm('Sparta Prague'))
        self.assertNotEqual(norm('Red Bull Salzburg'), norm('RB Leipzig'))
        self.assertNotEqual(norm('Sparta Prague'), norm('Slavia Prague'))

    def test_inter_espn_provider_alias(self):
        self.assertEqual(norm('Inter'), norm('Internazionale'))
        self.assertEqual(norm('Inter Milan'), norm('Internazionale'))
        self.assertNotEqual(norm('Inter'), norm('AC Milan'))

    def test_champions_league_provider_name_aliases(self):
        self.assertEqual(norm('Viking Stavanger'), norm('Viking FK'))
        self.assertEqual(norm('Feyenoord Rotterdam'), norm('Feyenoord'))
        self.assertEqual(norm('Sabah Baku'), norm('Sabah FK'))
        self.assertNotEqual(norm('Viking Stavanger'), norm('Villarreal'))

    def test_european_competitions_live_score_and_regular_time_settlement(self):
        for league in ("uefa.champions", "uefa.europa", "uefa.europa.conf"):
            with self.subTest(league=league), tempfile.TemporaryDirectory() as tmp:
                now = datetime.now(timezone.utc).replace(microsecond=0)
                match = {"fixture_id": f"espn:football:{league}:1234",
                         "start_utc": now.isoformat(), "league": league,
                         "home": "Alpha", "away": "Beta", "pick": "3+", "odd": 1.5}
                data = {"date": now.date().isoformat(), "bank_before": 100,
                        "bank_after_stakes": 95, "bank_after": 95, "tickets": [
                            {"id": "B", "status": "objavljen", "stake": 5,
                             "odds": 1.5, "matches": [match]}]}
                event = {"id": "1234", "date": now.isoformat(),
                         "status": {"period": 2, "type": {"state": "in", "shortDetail": "67'"}},
                         "competitions": [{"competitors": [
                             {"homeAway": "home", "score": "2", "team": {"name": "Alpha"}},
                             {"homeAway": "away", "score": "1", "team": {"name": "Beta"}},
                         ]}]}
                published, output = Path(tmp)/"data.json", Path(tmp)/"live.json"
                published.write_text(json.dumps(data), encoding="utf-8")
                with patch("sync_live_scores.fetch", return_value=[event]):
                    run(published, output)
                    row, = json.loads(output.read_text())["matches"]
                    self.assertEqual((row["league"], row["score"], row["minute"], row["state"]),
                                     (league, "2:1", "67", "live"))
                    event["status"] = {"period": 2, "type": {"state": "post", "completed": True}}
                    run(published, output)
                snapshot = json.loads(output.read_text())
                booked, settled = settle(data, snapshot)
                self.assertEqual(settled, ["B"])
                self.assertEqual(booked["bank_after"], 102.5)
                self.assertEqual(settle(booked, snapshot), (booked, []))

    def test_extra_time_does_not_count_as_regular_time(self):
        event = {"id": "1234", "date": "2026-12-02T19:30:00Z",
                 "status": {"period": 3, "type": {"state": "in", "shortDetail": "105'"}},
                 "competitions": [{"competitors": [
                     {"homeAway": "home", "score": "2", "team": {"name": "Alpha"}},
                     {"homeAway": "away", "score": "1", "team": {"name": "Beta"}},
                 ]}]}
        row, = extract([event], "uefa.europa")
        self.assertEqual((row["state"], row["home_score"], row["away_score"]), ("unverified", None, None))
        home, away = event["competitions"][0]["competitors"]
        home["linescores"] = [{"period": 1, "value": 0}, {"period": 2, "value": 1}, {"period": 3, "value": 1}]
        away["linescores"] = [{"period": 1, "value": 1}, {"period": 2, "value": 0}, {"period": 3, "value": 0}]
        row, = extract([event], "uefa.europa")
        self.assertEqual((row["state"], row["home_score"], row["away_score"]), ("final", 1, 1))
        del home["linescores"]
        event["status"] = {"type": {"state": "post", "completed": True, "description": "After Extra Time"}}
        row, = extract([event], "uefa.europa")
        self.assertEqual(row["state"], "unverified")

    def test_livescore_fallback_maps_minute_and_settles_only_the_matched_fixture(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        match = {"fixture_id": "espn:football:pol.1:1234", "start_utc": now.isoformat(),
                 "league": "pol.1", "home": "Alpha", "away": "Beta", "pick": "3+", "odd": 1.5}
        data = {"date": now.date().isoformat(), "bank_before": 100, "bank_after_stakes": 95,
                "bank_after": 95, "tickets": [
                    {"id": "B", "status": "objavljen", "stake": 5, "odds": 1.5, "matches": [match]}]}
        event = {"Eid": "18123", "Esd": int(now.strftime("%Y%m%d%H%M%S")),
                 "T1": [{"Nm": "Alpha FC"}], "T2": [{"Nm": "Beta"}],
                 "Eps": "67'", "Tr1": "1", "Tr2": "1"}
        stage = {"Ccd": "poland", "CompId": "92", "Events": [event]}
        with tempfile.TemporaryDirectory() as tmp:
            published, output = Path(tmp)/"data.json", Path(tmp)/"live.json"
            published.write_text(json.dumps(data), encoding="utf-8")
            with patch("sync_live_scores.fetch", side_effect=OSError("ESPN unavailable")), \
                    patch("sync_live_scores.fetch_livescore", side_effect=lambda _: extract_livescore([stage])):
                run(published, output)
                live = json.loads(output.read_text())
                row, = live["matches"]
                self.assertEqual((row["source"], row["score"], row["minute"]), ("livescore-public", "1:1", "67"))
                event.update(Eps="FT", Tr1="3")
                run(published, output)
                final = json.loads(output.read_text())
                booked, settled = settle(data, final)
                self.assertEqual(settled, ["B"])
                self.assertEqual(booked["bank_after"], 102.5)
                self.assertTrue(booked["settled"])
                self.assertEqual(settle(booked, final), (booked, []))
                final["matches"][0]["fixture_id"] = "another-fixture"
                unchanged, settled = settle(data, final)
                self.assertEqual(settled, [])
                self.assertFalse(unchanged["settled"])

    def test_direct_livescore_tracking_and_settlement_for_five_top_divisions(self):
        leagues = (
            ("israel", "premier-league", None, "state-cup", "isr.1"),
            ("egypt", "premier-league", "94", "2-division-a", "egy.1"),
            ("tunisia", "ligue-i", None, "ligue-ii", "tun.1"),
            ("saudi-arabia", "saudi-professional-league", "403", "super-cup", "ksa.1"),
            ("iran", "persian-gulf-pro-league", None, "azadegan-league", "irn.1"),
        )
        now = datetime.now(timezone.utc).replace(microsecond=0)
        for country, stage_slug, comp_id, excluded, league in leagues:
            with self.subTest(league=league), tempfile.TemporaryDirectory() as tmp:
                match = {"fixture_id": f"livescore:football:{league}:18123",
                         "start_utc": now.isoformat(), "league": league,
                         "home": "Alpha", "away": "Beta", "pick": "3+", "odd": 1.5}
                data = {"date": now.date().isoformat(), "bank_before": 100,
                        "bank_after_stakes": 95, "bank_after": 95, "tickets": [
                            {"id": "B", "status": "objavljen", "stake": 5,
                             "odds": 1.5, "matches": [match]}]}
                event = {"Eid": "18123", "Esd": int(now.strftime("%Y%m%d%H%M%S")),
                         "T1": [{"Nm": "Alpha FC"}], "T2": [{"Nm": "Beta"}], "Eps": "NS"}
                stage = {"Ccd": country, "Scd": stage_slug,
                         "Events": [event, {**event, "Eid": "18124"}]}
                if comp_id:
                    stage["CompId"] = comp_id
                excluded_stage = {"Ccd": country, "Scd": excluded, "Events": [event]}
                self.assertEqual(extract_livescore([excluded_stage]), [])

                published, output = Path(tmp)/"data.json", Path(tmp)/"live.json"
                published.write_text(json.dumps(data), encoding="utf-8")
                with patch("sync_live_scores.fetch") as espn, \
                        patch("sync_live_scores.fetch_livescore", side_effect=lambda _: extract_livescore([stage])) as feed:
                    run(published, output)
                    row, = json.loads(output.read_text())["matches"]
                    self.assertEqual((row["state"], row["event_id"]), ("scheduled", "18123"))
                    feed.assert_called_once_with(now.strftime("%Y%m%d"))
                    event["Eid"] = "18125"
                    run(published, output)
                    row, = json.loads(output.read_text())["matches"]
                    self.assertEqual(row["state"], "unverified")
                    event.update(Eid="18123", Eps="67'", Tr1="1", Tr2="1")
                    run(published, output)
                    row, = json.loads(output.read_text())["matches"]
                    self.assertEqual((row["source"], row["score"], row["minute"]),
                                     ("livescore-public", "1:1", "67"))
                    event.update(Eps="FT", Tr1="3")
                    run(published, output)
                    espn.assert_not_called()

                final = json.loads(output.read_text())
                booked, settled = settle(data, final)
                self.assertEqual(settled, ["B"])
                self.assertEqual(booked["bank_after"], 102.5)
                self.assertTrue(booked["settled"])
                self.assertEqual(settle(booked, final), (booked, []))
                for wrong in ({"event_id": "18124"}, {"source": "espn-public-unofficial"}):
                    invalid = {**final, "matches": [{**final["matches"][0], **wrong}]}
                    unchanged, settled = settle(data, invalid)
                    self.assertEqual(settled, [])
                    self.assertFalse(unchanged["settled"])

    def test_scheduled_match_without_scores_is_identified_without_a_result(self):
        event = {
            "id": "1", "date": "2026-12-02T19:30:00Z",
            "status": {"type": {"state": "pre"}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "team": {"displayName": "Man City"}},
                {"homeAway": "away", "team": {"displayName": "Leeds United FC"}},
            ]}],
        }
        row, = extract([event], "eng.1")
        self.assertEqual(row["home_names"], {"manchester city"})
        self.assertEqual(row["away_names"], {"leeds united"})
        self.assertEqual(row["state"], "scheduled")
        self.assertIsNone(row["home_score"])
        self.assertIsNone(row["minute"])

    def test_fairxg_leg_matches_ordered_espn_short_names_and_preserves_its_identity(self):
        now = datetime.now(timezone.utc)
        kickoff = now.isoformat()
        fixture_id = "fairxg:feyenoord-vs-ajax:" + now.date().isoformat()
        ticket = {"date": now.date().isoformat(), "tickets": [{"id": "B", "matches": [{
            "fixture_id": fixture_id, "home": "Feyenoord", "away": "Ajax",
            "league": "ned.1", "start_utc": kickoff, "pick": "3+",
        }]}]}
        event = {
            "id": "401875535",
            "date": kickoff,
            "status": {"type": {"state": "in", "shortDetail": "45'+2'"}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "score": "1", "team": {
                    "displayName": "Feyenoord Rotterdam", "shortDisplayName": "Feyenoord",
                }},
                {"homeAway": "away", "score": "1", "team": {
                    "displayName": "Ajax Amsterdam", "shortDisplayName": "Ajax",
                }},
            ]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            published = Path(tmp) / "data.json"
            output = Path(tmp) / "live.json"
            published.write_text(json.dumps(ticket), encoding="utf-8")
            with patch("sync_live_scores.fetch", return_value=[event]):
                run(published, output)
            row = json.loads(output.read_text())["matches"][0]
            self.assertEqual(row["fixture_id"], fixture_id)
            self.assertEqual(row["event_id"], "401875535")
            self.assertEqual((row["state"], row["score"], row["minute"]), ("live", "1:1", "45+2"))

            with patch("sync_live_scores.fetch", return_value=[event, {**event, "id": "999"}]):
                run(published, output)
            stale = json.loads(output.read_text())["matches"][0]
            self.assertEqual((stale["state"], stale["score"], stale["minute"]), ("stale", "1:1", "45+2"))
            self.assertEqual(stale["observed_at_utc"], row["observed_at_utc"])

            event["status"] = {"type": {"state": "in", "shortDetail": "HT"}}
            with patch("sync_live_scores.fetch", return_value=[event]):
                run(published, output)
            half_time = json.loads(output.read_text())["matches"][0]
            self.assertEqual((half_time["state"], half_time["match_phase"]), ("live", "half_time"))
            self.assertIsNone(half_time["minute"])
            self.assertEqual(half_time["last_minute"], "45+2")

    def test_fixture_identity_from_published_ai_ticket(self):
        match={"fixture_id":"espn:football:tur.1:401888248",
               "match":"Kasimpasa - Alanyaspor","datetime":"2026-11-22T13:00:00Z","pick":"1"}
        self.assertEqual(identity(match),("Kasimpasa","Alanyaspor","tur.1","401888248"))
        self.assertEqual(identity({"home":"A","away":"B","sport":"basketball"}),("A","B",None,None))

    def test_match_real_espn_event_id_without_explicit_home_away(self):
        day=datetime.now(timezone.utc).date().isoformat()
        kickoff=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        ticket={"date":day,"tickets":[{"id":"A","matches":[{
            "fixture_id":"espn:football:tur.1:401888248",
            "match":"Kasimpasa - Alanyaspor",
            "datetime":kickoff,"pick":"1"}]}]}
        event={"id":"401888248","date":kickoff,
               "status":{"type":{"state":"in","completed":False,"shortDetail":"54'"},"displayClock":"54:00"},
               "competitions":[{"competitors":[
                   {"homeAway":"home","score":"2","team":{"displayName":"Kasimpasa"}},
                   {"homeAway":"away","score":"1","team":{"displayName":"Alanyaspor"}}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            input_path=Path(tmp)/"data.json"
            output_path=Path(tmp)/"live.json"
            input_path.write_text(json.dumps(ticket),encoding="utf-8")
            with patch("sync_live_scores.fetch",return_value=[event]) as fetched:
                run(str(input_path),str(output_path))
            self.assertEqual(fetched.call_args.args[0],"tur.1")
            rows=json.loads(output_path.read_text())["matches"]
            self.assertEqual(rows[0]["state"],"live")
            self.assertEqual(rows[0]["score"],"2:1")
            self.assertEqual(rows[0]["event_id"],"401888248")
            self.assertEqual(rows[0]["minute"],"54")

    def test_wrong_fixture_id_stays_unverified(self):
        now=datetime.now(timezone.utc)
        kickoff=now.replace(microsecond=0).isoformat()
        ticket={"date":now.date().isoformat(),"tickets":[{"id":"B","matches":[{
            "fixture_id":"espn:football:ger.1:777",
            "match":"Alpha - Beta","datetime":kickoff,"pick":"3+"}]}]}
        event={"id":"778","date":kickoff,
               "status":{"type":{"state":"in","completed":False}},
               "competitions":[{"competitors":[
                   {"homeAway":"home","score":"2","team":{"displayName":"Alpha"}},
                   {"homeAway":"away","score":"1","team":{"displayName":"Beta"}}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            inp=Path(tmp)/"data.json"
            out=Path(tmp)/"live.json"
            inp.write_text(json.dumps(ticket),encoding="utf-8")
            with patch("sync_live_scores.fetch",return_value=[event]):
                run(str(inp),str(out))
            row=json.loads(out.read_text())["matches"][0]
            self.assertEqual(row["state"],"unverified")


if __name__=="__main__":
    unittest.main()
