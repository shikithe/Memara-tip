"""Match-day public LiveScore feed for the MemaraSix football leagues."""
import json
import re
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from football_identity import norm

SOURCE = "livescore-public"
URL = "https://prod-public-api.livescore.com/v1/api/app/date/soccer/{day}/0?countryCode=GB"
COMPETITIONS = {
    ("england", "65"): "eng.1",
    ("england", "70"): "eng.2",
    ("spain", "75"): "esp.1",
    ("germany", "67"): "ger.1",
    ("italy", "77"): "ita.1",
    ("france", "68"): "fra.1",
    ("portugal", "79"): "por.1",
    ("holland", "64"): "ned.1",
    ("belgium", "73"): "bel.1",
    ("poland", "92"): "pol.1",
    ("slovakia", "772"): "svk.1",
    ("serbia", "320"): "srb.1",
}
# These competitions use an explicit LiveScore event ID in every approval.
# Ccd and Scd are available even on first divisions with no provider CompId.
DIRECT_COMPETITIONS = {
    ("israel", "premier-league"): "isr.1",
    ("egypt", "premier-league"): "egy.1",
    ("tunisia", "ligue-i"): "tun.1",
    ("saudi-arabia", "saudi-professional-league"): "ksa.1",
    ("iran", "persian-gulf-pro-league"): "irn.1",
}
DIRECT_LEAGUES = frozenset(DIRECT_COMPETITIONS.values())
LEAGUES = frozenset(COMPETITIONS.values()) | DIRECT_LEAGUES
MINUTE = re.compile(r"(\d{1,3})(?:['′’]?\s*\+\s*(\d{1,2}))?['′’]")


def extract(stages):
    rows = []
    for stage in stages:
        country = stage.get("Ccd")
        league = DIRECT_COMPETITIONS.get((country, stage.get("Scd"))) or COMPETITIONS.get(
            (country, str(stage.get("CompId")))
        )
        if not league:
            continue
        for event in stage.get("Events", []):
            try:
                status = str(event["Eps"]).strip()
                minute = MINUTE.fullmatch(status)
                phase = "half_time" if status == "HT" else None
                state = {"NS": "scheduled", "FT": "final", "HT": "live",
                         "Postp.": "postponed", "Canc.": "cancelled"}.get(status)
                if minute:
                    state = "live"
                if state is None:
                    continue
                home, away = (norm(event[key][0]["Nm"]) for key in ("T1", "T2"))
                event_id = str(event["Eid"])
                start = datetime.strptime(str(event["Esd"]), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                if not home or not away or not event_id.isdigit():
                    continue
                home_score, away_score = None, None
                if state in ("live", "final"):
                    home_score, away_score = (int(event[key]) for key in ("Tr1", "Tr2"))
                    if min(home_score, away_score) < 0:
                        continue
                clock = "+".join(part for part in minute.groups() if part) if minute else None
                rows.append(dict(
                    event_id=event_id, league=league, home_names={home}, away_names={away},
                    start=start, home_score=home_score, away_score=away_score, state=state,
                    minute=clock, match_phase=phase,
                ))
            except (KeyError, ValueError, IndexError, TypeError):
                continue
    return rows


def fetch(day):
    request = Request(URL.format(day=day), headers={"Accept": "application/json"})
    with urlopen(request, timeout=12) as response:
        payload = json.load(response)
    return extract(payload["Stages"])
