#!/usr/bin/env python3
"""Read-only live results for published MemaraSix football legs.

Never edits data.json, archive.json, selections, odds, or bank. Match only
unambiguous same home/away teams and near-identical kickoff. Unmatched games
remain unverified rather than guessed. ESPN scoreboards are unofficial.
"""
import json, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from nba_live_points import enrich as enrich_nba_points
from football_identity import football_fixture, identity, norm
from football_scores_livescore import LEAGUES as LIVESCORE_LEAGUES
from football_scores_livescore import SOURCE as LIVESCORE_SOURCE
from football_scores_livescore import fetch as fetch_livescore

ESPN_SOURCE = "espn-public-unofficial"
FOOTBALL_SCORE_SOURCES = (ESPN_SOURCE, LIVESCORE_SOURCE)

ROOT = "https://site.api.espn.com/apis/site/v2/sports/soccer/"
LEAGUES = ("eng.1","esp.1","ger.1","ita.1","fra.1","ned.1","por.1","sco.1","bel.1","tur.1","pol.1","svk.1","srb.1",
           "uefa.champions","uefa.europa","uefa.europa.conf","eng.2","ger.2","ita.2","ger.dfb_pokal")
SAR = ZoneInfo("Europe/Sarajevo")
def provider_league(value):
    aliases = {"dfb-pokal": "ger.dfb_pokal", "dfb pokal": "ger.dfb_pokal", "german cup": "ger.dfb_pokal"}
    return aliases.get(str(value).strip().lower(), value)

def team_names(team):
    return {norm(team[key]) for key in ("displayName", "shortDisplayName", "name")
            if team.get(key)}

def dt(value):
    return datetime.fromisoformat(str(value).replace("Z","+00:00")).astimezone(timezone.utc)

def fetch(league,day):
    qs=urlencode({"dates":day,"limit":500})
    req=Request(ROOT+league+"/scoreboard?"+qs,
                headers={"Accept":"application/json","User-Agent":"MemaraSix-Scores/1.0"})
    with urlopen(req,timeout=15) as response:return json.load(response).get("events",[])

def check_pick(pick,home,away):
    choice=str(pick).strip().upper()
    total=home+away
    if choice=="1":return home>away
    if choice=="2":return away>home
    if choice=="X":return home==away
    if choice in ("1X","X1"):return home>=away
    if choice in ("X2","2X"):return away>=home
    if choice=="12":return home!=away
    if choice in ("3+","OVER 2.5","O2.5"):return total>=3
    if choice in ("2+","OVER 1.5","O1.5"):return total>=2
    if choice=="GG":return home>0 and away>0
    if choice=="NG":return home==0 or away==0
    # Unknown markets must be judged separately; no automatic green/red.
    return None

def extract(events, league):
    parsed=[]
    for e in events:
        try:
            c=e["competitions"][0]
            competitors=c["competitors"]
            h=next(x for x in competitors if x["homeAway"]=="home")
            a=next(x for x in competitors if x["homeAway"]=="away")
            ts=dt(e.get("date") or c["date"])
            state=(e.get("status") or {}).get("type") or {}
            status=state.get("state")
            sh, sa = None, None
            if status in ("in", "post"):
                sh, sa = int(h["score"]), int(a["score"])
            finished=status=="post" and bool(state.get("completed"))
            # Only verified full-time result; penalities/extra time need review.
            detail=str(state.get("description") or "")
            display_clock=str((e.get("status") or {}).get("displayClock") or "").strip()
            short_detail=str(state.get("shortDetail") or "").strip()
            minute=None
            if status=="in":
                for candidate in (short_detail,display_clock,str(state.get("detail") or "")):
                    match=re.fullmatch(r"(\d{1,3})(?:\s*['′’]?\s*\+\s*(\d{1,2}))?\s*(?:['′’]|min(?:ute)?s?)?",candidate.strip(),re.I)
                    if match:
                        minute=match.group(1)
                        if match.group(2):
                            minute+="+"+match.group(2)
                        break
                if minute is None:
                    clock_match=re.fullmatch(r"(\d{1,3}):[0-5]\d",display_clock)
                    if clock_match:
                        minute=clock_match.group(1)
                if minute is None:
                    clock_value=(e.get("status") or {}).get("clock")
                    if isinstance(clock_value,(int,float)) and 0<=clock_value<=130*60:
                        minute=str(int(clock_value//60))
            # Cup matches are settled on regulation only. Never credit goals scored
            # during extra time/shootouts. If no explicit regulation score is supplied,
            # retain an unverified state instead of guessing the 90-minute outcome.
            status_info = e.get("status") or {}
            status_text = " ".join(str(state.get(key) or "") for key in
                                   ("name", "description", "detail", "shortDetail"))
            period = status_info.get("period")
            beyond_regulation = (isinstance(period, int) and period > 2) or bool(
                re.search(r"extra[ _-]?time|after[ _-]?extra|\baet\b|shoot[ _-]?out|penalt(?:y|ies)[ _-]?(?:shootout|kicks)|\b(?:penalties|pens)\b", status_text, re.I))
            if beyond_regulation:
                # Period-tagged half scores, when explicitly supplied by ESPN, exclude ET.
                def regulation_score(competitor):
                    halves = [row for row in competitor.get("linescores", [])
                              if isinstance(row, dict) and row.get("period") in (1, 2)]
                    if len(halves) != 2 or {row["period"] for row in halves} != {1, 2}:
                        return None
                    values = [row.get("value") for row in halves]
                    if not all(isinstance(value, (int, float)) and value >= 0 and int(value) == value for value in values):
                        return None
                    return sum(int(value) for value in values)
                rh, ra = regulation_score(h), regulation_score(a)
                if rh is not None and ra is not None and status in ("in", "post"):
                    sh, sa, finished = rh, ra, True
                    status = "post"
                    minute = None
                else:
                    sh, sa, finished = None, None, False
                    status = "unverified"
                    minute = None
            paused=status=="in" and (short_detail.upper()=="HT"
                    or bool(re.search(r"half.?time|interval|break",detail+" "+short_detail,re.I)))
            if paused and minute == "0":
                minute = None
            parsed.append({"event_id":str(e["id"]),"league":league,
                  "home_names":team_names(h["team"]),"away_names":team_names(a["team"]),
                  "start":ts,"home_score":sh,"away_score":sa,
                  "state":"final" if finished else "live" if status=="in" else "scheduled" if status=="pre" else "unverified",
                  "detail":detail,"minute":minute,
                  "match_phase":"half_time" if paused else None})
        except (KeyError,TypeError,ValueError,IndexError,StopIteration):
            continue
    return parsed

def run(source="data.json",output="live-scores.json"):
    published=json.loads(Path(source).read_text(encoding="utf-8"))
    now=datetime.now(timezone.utc)
    matches=[(t["id"],i,m) for t in published.get("tickets",[]) for i,m in enumerate(t.get("matches",[]))]
    leagues_by_day={}
    for _,_,m in matches:
        if m.get('sport')=='basketball':continue
        if football_fixture(m)[0] == "livescore":
            continue
        try:
            start=dt(m.get("start_sarajevo") or m.get("start_utc") or m["datetime"])
            if start <= now + timedelta(hours=36):
                day=start.astimezone(SAR).strftime("%Y%m%d")
                _, _, derived_league, _ = identity(m)
                league=provider_league(m.get("league") or derived_league)
                leagues=leagues_by_day.setdefault(day,set())
                if isinstance(league,str) and re.fullmatch(r"[a-z0-9._]+",league):
                    leagues.add(league)
                    if league == "usa.1":
                        # ESPN lists overnight MLS matches under the US Eastern date.
                        provider_day = start.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
                        leagues_by_day.setdefault(provider_day, set()).add(league)
                else:
                    leagues.update(LEAGUES)
        except (KeyError,ValueError,TypeError):
            pass
    all_events=[];errors=[]
    for day,leagues in sorted(leagues_by_day.items()):
        for league in sorted(leagues):
            try:all_events.extend(extract(fetch(league,day),league))
            except Exception:errors.append(league+":"+day)
    # Keep the last observation through provider outages without refreshing its timestamp.
    previous = {}
    try:
        old = json.loads(Path(output).read_text(encoding="utf-8"))
        if old.get("date") == published.get("date"):
            for item in old.get("matches", []):
                football_score = (item.get("sport") != "basketball"
                                  and item.get("source") in FOOTBALL_SCORE_SOURCES
                                  and item.get("score")
                                  and item.get("state") in ("live", "stale"))
                final = (item.get("state") == "final"
                         and item.get("source") in (*FOOTBALL_SCORE_SOURCES, "nba-official-scorers-report"))
                if football_score or final:
                    key = (item.get("ticket"),item.get("index"),item.get("home"),item.get("away"))
                    previous[key] = item if final else {
                        **item, "observed_at_utc": item.get("observed_at_utc") or old.get("updated_at_utc"),
                    }
    except (OSError,ValueError,TypeError):
        pass
    livescore_days = {}
    results=[]
    for ticket,index,m in matches:
        home, away, derived_league, derived_event_id = identity(m)
        uses_livescore = football_fixture(m)[0] == "livescore"
        record={"ticket":ticket,"index":index,"home":home,
                "away":away,"state":"unverified"}
        if m.get("fixture_id"):
            record["fixture_id"] = m.get("fixture_id")
        try:
            kickoff=dt(m.get("start_sarajevo") or m.get("start_utc") or m["datetime"])
            league=provider_league(m.get("league") or derived_league)
            is_fairxg=str(m.get("fixture_id") or "").startswith("fairxg:")
            tolerance=900 if is_fairxg else 5400
            candidates=[e for e in all_events
                        if not uses_livescore and abs((e["start"]-kickoff).total_seconds())<=tolerance
                        and (e["league"]==league or (not league and not is_fairxg))]
            event_id=str(m.get("event_id") or derived_event_id or "")
            if event_id.isdigit():
                candidates=[e for e in candidates if e["event_id"]==event_id]
            else:
                candidates=[e for e in candidates if norm(home) in e["home_names"]
                            and norm(away) in e["away_names"]]
            unique={e["event_id"]:e for e in candidates}
            source_name = ESPN_SOURCE
            espn_day = kickoff.astimezone(SAR).strftime("%Y%m%d")
            espn_failed = f"{league}:{espn_day}" in errors
            if league in LIVESCORE_LEAGUES and (uses_livescore or (not unique and (not event_id or espn_failed))):
                day = kickoff.strftime("%Y%m%d")
                if day not in livescore_days:
                    try:
                        livescore_days[day] = fetch_livescore(day)
                    except (OSError, ValueError, KeyError, TypeError):
                        livescore_days[day] = []
                        errors.append("livescore:" + day)
                unique = {
                    e["event_id"]: e for e in livescore_days[day]
                    if e["league"] == league
                    and (not uses_livescore or (
                        e["league"] == derived_league and e["event_id"] == derived_event_id
                    ))
                    and abs(e["start"] - kickoff) <= timedelta(minutes=15)
                    and norm(home) in e["home_names"] and norm(away) in e["away_names"]
                }
                source_name = LIVESCORE_SOURCE
            if len(unique)==1:
                e=next(iter(unique.values()))
                record.update({"state":e["state"],
                    "source":source_name,"event_id":e["event_id"],"league":e["league"],"minute":e.get("minute"),
                    "observed_at_utc":now.isoformat()})
                if e["home_score"] is not None and e["away_score"] is not None:
                    record["score"] = f'{e["home_score"]}:{e["away_score"]}'
                if e["match_phase"]:
                    record["match_phase"]=e["match_phase"]
                if e["state"]=="final":
                    outcome=check_pick(m.get("pick"),e["home_score"],e["away_score"])
                    record["result_status"]="pogođen" if outcome is True else "promašen" if outcome is False else "nepoznat"
                elif e["state"]=="live":
                    pick=str(m.get("pick","")).strip().upper()
                    threshold={"3+":3,"OVER 2.5":3,"O2.5":3,
                               "2+":2,"OVER 1.5":2,"O1.5":2}.get(pick)
                    if (threshold is not None and e["home_score"]+e["away_score"]>=threshold) or (pick=="GG" and e["home_score"]>0 and e["away_score"]>0):
                        record["result_status"]="pogođen"
        except (KeyError,ValueError,TypeError):
            pass
        key = (ticket,index,home,away)
        prior = previous.get(key)
        if prior and (not prior.get("fixture_id") or prior["fixture_id"] == record.get("fixture_id")):
            if prior["state"] == "final" and record["state"] != "final":
                record = dict(prior)
            elif prior["state"] in ("live", "stale"):
                if record["state"] in ("unverified", "scheduled"):
                    record = {**prior, "state": "stale"}
                elif record["state"] == "live" and not record.get("minute"):
                    record["last_minute"] = prior.get("minute") or prior.get("last_minute")
        results.append(record)
    results=enrich_nba_points(published,results,previous,now)
    payload={"date":published.get("date"),"updated_at_utc":now.isoformat(),
            "source":ESPN_SOURCE,"errors_count":len(errors),
            "matches":results,"bank_unchanged":True}
    target=Path(output);target.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Scores",len(results),"matched",sum(x["state"]!="unverified" for x in results),"final",sum(x["state"]=="final" for x in results),"errors",len(errors))

if __name__=="__main__":run()
