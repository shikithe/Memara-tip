#!/usr/bin/env python3
"""Read-only pre-match quote evidence for the MemaraSix analyst.

Fetches public schedule and price sources in parallel; never writes GitHub,
approvals or a ledger. Unmatched fixtures and failed sources are explicit.
The analyst must verify league, team identity, current open markets and news.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import gzip
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
SAR = ZoneInfo("Europe/Sarajevo")
FON = "https://line01w.bk6bba-resources.com/events/list?lang=en&scopeMarket=1600"
SB = "https://www.singlebet.net/odds/"
LIVE = "https://prod-public-api.livescore.com/v1/api/app/date/soccer/{date}/0?countryCode=GB"
BOOKS = ("1xBet", "bet365", "Betano", "Betfair")
LEAGUES = {
    "ENGLESKA": ("eng.1", "England", ("Premier League",)),
    "ITALIJA": ("ita.1", "Italy", ("Serie A",)),
    "ŠPANIJA": ("esp.1", "Spain", ("La Liga", "Primera")),
    "NJEMAČKA": ("ger.1", "Germany", ("Bundesliga",)),
    "FRANCUSKA": ("fra.1", "France", ("Ligue 1",)),
    "PORTUGAL": ("por.1", "Portugal", ("Premier League", "Primeira", "Liga Portugal")),
    "NIZOZEMSKA": ("ned.1", "Netherlands", ("Eredivisie",)),
    "BELGIJA": ("bel.1", "Belgium", ("Premier League", "Pro League", "Jupiler")),
    "POLJSKA": ("pol.1", "Poland", ("Ekstraklasa",)),
    "SLOVAČKA": ("svk.1", "Slovakia", ("Super Liga", "Super League", "Niké")),
    "SRBIJA": ("srb.1", "Serbia", ("Super Liga", "Super League")),
    "TURSKA": ("tur.1", "Turkey", ("Super Lig", "Süper Lig", "Super League")),
    "IZRAEL": ("isr.1", "Israel", ("Premier League",)),
    "EGIPAT": ("egy.1", "Egypt", ("Premier League",)),
    "TUNIS": ("tun.1", "Tunisia", ("League 1", "Ligue 1", "Ligue I")),
    "SAUDIJSKA ARABIJA": ("ksa.1", "Saudi Arabia", ("Pro League", "Premier League")),
    "IRAN": ("irn.1", "Iran", ("Pro League", "Premier League", "Persian Gulf")),
}
UEFA = {
    "LIGA ŠAMPIONA": ("uefa.champions", "UEFA", ("Champions League",)),
    "LIGA EVROPE": ("uefa.europa", "UEFA", ("Europa League",)),
    "KONFERENCIJSKA LIGA": ("uefa.europa.conf", "UEFA", ("Conference League",)),
}
def plain(s):
    return " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()))

ALIAS_GROUPS = [
    ("Coventry", "Coventry City"), ("Manchester United", "Manchester Utd", "Man United", "Man Utd"),
    ("Nottingham", "Nottingham Forest", "Nottm Forest", "Notingham Forest"),
    ("Santa Clara", "Santa Clara CF"), ("Estrela", "Estrela Amadora", "Estrela da Amadora"),
    ("Genk", "Racing Genk", "KRC Genk"), ("Lommel", "Lommel SK", "Lommel United"),
    ("Gent", "KAA Gent"), ("Antwerp", "Royal Antwerp"),
    ("Mechelen", "KV Mechelen"), ("Waregem", "Zulte Waregem", "Zulte-Waregem"),
    ("ENPPI", "ENPPI Cairo", "Al Sharkeyah ENPPI"),
    ("National Bank", "National Bank SC", "National Bank Egypt", "National Bank of Egypt"),
    ("Pyramids", "Pyramids FC"), ("Zamalek", "Zamalek SC", "El Zamalek"),
    ("CS Sfaxien", "CS Sfaxien Sfax"), ("ES Metlaoui", "Etoile Metlaoui"),
    ("Club Africain", "Club Africain Tunis", "Club Afrikan"), ("Hammam Lif", "CS Hammam-Lif"),
    ("Zarzis", "ES Zarzis"), ("Etoile Sahel", "Etoile du Sahel", "Etoile du Sahel Sousse"),
    ("Olympique Beja", "Olympique de Beja"), ("Saint Truiden", "Sint-Truidense", "STVV", "St Truiden"),
]
ALIASES = {plain(a): plain(group[0]) for group in ALIAS_GROUPS for a in group}
def key(s):
    p = plain(s)
    return ALIASES.get(p, p)
def same(h, a, x, y):
    return key(h) == key(x) and key(a) == key(y)

def offer_rows(text, date):
    if not re.search(r"(?m)^Datum:\s*" + re.escape(date) + r"\s*$", text):
        raise ValueError("Offer date is missing or differs from requested date")
    rows = []
    league = None
    for line in text.splitlines():
        if " – " in line:
            first, rest = line.split(" – ", 1)
            if first == "ENGLESKA" and rest == "CHAMPIONSHIP":
                league = ("eng.2", "England", ("Championship",))
            elif first in LEAGUES:
                league = LEAGUES[first]
            elif first == "UEFA":
                league = UEFA.get(rest)
        m = re.fullmatch(r"\d+\. (.+?) [–-] (.+)", line)
        if m and league:
            rows.append(dict(home=m[1], away=m[2], league=league[0], country=league[1], competition=league[2]))
        if not rows:
            continue
        compact = re.fullmatch(r"(\d{2}:\d{2}) BiH \| LiveScore (\d+)", line)
        if compact:
            rows[-1]["live_id"] = compact[2]
            line = "Početak: " + compact[1]
        t = re.match(r"Početak:\s*(\d{2}:\d{2})", line)
        if t:
            rows[-1]["start_utc"] = dt.datetime.fromisoformat(date + "T" + t[1]).replace(tzinfo=SAR).astimezone(UTC).isoformat()
        i = re.match(r"LiveScore ID:\s*(\d+)", line)
        if i:
            rows[-1]["live_id"] = i[1]
    return rows

class Page(HTMLParser):
    def __init__(self, s):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.hidden, self.headings, self.in_h1 = [], [], 0, [], False
        self.feed(s)
    def handle_starttag(self, name, attrs):
        if name in ("script", "style"):
            self.hidden += 1
        if name == "h1":
            self.in_h1 = True
        if name == "a":
            href = dict(attrs).get("href", "")
            if href:
                self.links.append(href)
    def handle_endtag(self, name):
        if name in ("script", "style") and self.hidden:
            self.hidden -= 1
        if name == "h1":
            self.in_h1 = False
    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())
            if self.in_h1:
                self.headings.append(data.strip())
    @property
    def text(self):
        return " ".join(" ".join(self.parts).split())

def decode_body(raw):
    # Some public feeds send gzip despite Accept-Encoding: identity.
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", errors="replace")

def read_url(url):
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache", "Accept-Encoding": "identity"})
        with urlopen(req, timeout=12) as response:
            body = decode_body(response.read(25_000_000))
        return {"source": url, "checked_at_utc": dt.datetime.now(UTC).isoformat(), "body": body}
    except (OSError, ValueError) as e:
        return {"source": url, "checked_at_utc": dt.datetime.now(UTC).isoformat(), "error": str(e)}
def parallel(urls):
    with cf.ThreadPoolExecutor(max_workers=12) as pool:
        return dict(zip(urls, pool.map(read_url, urls)))
def json_body(r):
    try:
        return json.loads(r.get("body", ""), parse_float=Decimal)
    except (ValueError, TypeError):
        return {}
def decimal(v):
    try:
        n = Decimal(str(v))
        return str(n) if n.is_finite() and n > 1 else None
    except InvalidOperation:
        return None

def live_index(data):
    return {str(e.get("Eid")): (stage, e) for stage in data.get("Stages", []) for e in stage.get("Events", [])}
def date_ok(row, stage, event, now):
    try:
        kickoff = dt.datetime.strptime(str(event["Esd"]), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        expected = dt.datetime.fromisoformat(row["start_utc"])
        actual = [event[k][0]["Nm"] for k in ("T1", "T2")]
        if kickoff != expected:
            return False, "Changed or unconfirmed kickoff"
        if event["Eps"] != "NS":
            return False, "LiveScore state " + str(event["Eps"])
        if kickoff.astimezone(SAR).hour < 14 or kickoff <= now + dt.timedelta(minutes=20):
            return False, "Kickoff before 14:00 or within 20 minutes"
        return True, actual
    except (KeyError, ValueError, IndexError, TypeError) as e:
        return False, "Unverified LiveScore fixture: " + str(e)

def fon_rows(data, row, names):
    sports = {e["id"]: e.get("name", "") for e in data.get("sports", [])}
    factors = {x["e"]: x.get("factors", []) for x in data.get("customFactors", [])}
    blocked = {b["eventId"] for b in data.get("eventBlocks", [])}
    start = dt.datetime.fromisoformat(row["start_utc"]).timestamp()
    matches, similar = [], []
    for e in data.get("events", []):
        if e.get("level") != 1 or e.get("place") != "line" or e.get("startTime") != start:
            continue
        if not e.get("team1") or not e.get("team2"):
            continue
        sport = sports.get(e.get("sportId"), "")
        prefix = plain(sport)
        scope = (row["country"] == "UEFA" or plain(row["country"]) in prefix) and any(plain(c) in prefix for c in row["competition"])
        if not scope:
            continue
        entry = {"event_id": e["id"], "home": e["team1"], "away": e["team2"], "competition": sport,
                 "start_utc": row["start_utc"], "market_state": "line", "blocked": e["id"] in blocked}
        if not ((same(row["home"], row["away"], e["team1"], e["team2"]) or
                 same(*names, e["team1"], e["team2"])) and scope):
            if scope:
                similar.append(entry)
            continue
        if entry["blocked"]:
            similar.append(entry)
            continue
        q = {}
        for f in factors.get(e["id"], []):
            k = {921:"1",922:"X",923:"2",924:"1X",925:"X2",1571:"12",4241:"GG",4242:"NG"}.get(f["f"])
            if f["f"] in (930,1730,1733,1736,1739,1742,931,1731,1734,1737,1740,1743) and f.get("pt") in ("1.5","2.5"):
                k = ("U" if f["f"] in (931,1731,1734,1737,1740,1743) else "") + str(int(f["pt"][0])+1) + "+"
            if k and not f.get("blocked") and decimal(f.get("v")):
                q[k] = decimal(f["v"])
        if q:
            entry["quotes"] = {"Fonbet": q}
            matches.append(entry)
    return (matches[0] if len(matches)==1 else None), similar + (matches if len(matches)!=1 else [])

def sb_quotes(text):
    if "Match Winner Bookmaker" not in text or " starts in " not in text:
        return {}
    data = text.replace("Line 1.5 (main line)", "Line 1.5").replace("Line 2.5 (main line)", "Line 2.5")
    data = data.split("Match Winner Bookmaker", 1)[1].split("Home/Away Bookmaker",1)[0]
    values = {}
    for ks, pattern in [("1 X 2", "Home Draw Away"), ("1X 12 X2", "Home/Draw Home/Away Draw/Away"),
        ("3+ U3+", "Line 2.5 Bookmaker Over Under"), ("2+ U2+", "Line 1.5 Bookmaker Over Under"),
        ("GG NG", "Both Teams To Score Bookmaker Yes No")]:
        if pattern not in data:
            continue
        part = re.split(r" Line | Double Chance | Goals Over/Under | Both Teams To Score | Home/Away ",data.split(pattern,1)[1])[0]
        for bk, prices in re.findall(r"(bet365|1xBet|Betano|Betfair) ((?:[\d.]+|–)(?: (?:[\d.]+|–)){1,2})",part):
            if len(ks.split()) != len(prices.split()):
                continue
            q = values.setdefault(bk,{})
            q.update({k:decimal(v) for k,v in zip(ks.split(),prices.split()) if decimal(v)})
    return values

def sb_link(href, date):
    m = re.fullmatch(r"/odds/(.+?)-vs-(.+?)-" + re.escape(date) + r"-\d+/",href)
    return (m[1],m[2],urljoin(SB,href)) if m else None
def sb_page_ok(page,row,names):
    text = page.text
    heading = re.fullmatch(r"(.+?) v (.+)", " ".join(page.headings).strip(),re.I)
    if not heading or not (same(row["home"],row["away"],heading[1],heading[2]) or same(*names,heading[1],heading[2])):
        return False
    m = re.search(r"Kick-off ([A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}), (\d{2}:\d{2}) WAT starts in",text)
    if not m:
        return False
    kickoff = dt.datetime.fromisoformat(row["start_utc"]).astimezone(dt.timezone(dt.timedelta(hours=1)))
    return m[1] in (kickoff.strftime("%a %d %b"), kickoff.strftime("%a %d %b").replace(" 0"," ")) and m[2] == kickoff.strftime("%H:%M")

def collect(offer,date,initial=None,pages=None,now=None):
    rows=offer_rows(offer,date)
    now=now or dt.datetime.now(UTC)
    live_url=LIVE.format(date=date.replace("-",""))
    sources=initial if initial is not None else parallel([live_url,FON,SB])
    live=live_index(json_body(sources.get(live_url,{})))
    fon=json_body(sources.get(FON,{}))
    links=[sb_link(h,date) for h in Page(sources.get(SB,{}).get("body","")).links]
    links=list(dict.fromkeys(x for x in links if x))
    applicable={}
    for row in rows:
        row["quotes"]=[]
        if not row.get("start_utc") or row.get("live_id") not in live:
            row["status"]="missing verified kickoff or LiveScore ID";continue
        stage,event=live[row["live_id"]]
        ok, names=date_ok(row,stage,event,now)
        row.update(live_state=event.get("Eps"),live_names=[event[k][0].get("Nm") for k in ("T1","T2")],live_source=live_url,
                   live_stage=stage.get("Snm"),live_country=stage.get("Cnm"),
                   live_checked_at_utc=sources.get(live_url,{}).get("checked_at_utc"))
        if not ok:
            row["status"]=names;continue
        row["status"]="scheduled; analyst must confirm source identity and price"
        best,possible=fon_rows(fon,row,names)
        if best:
            row["quotes"].append(dict(best,source=FON,checked_at_utc=sources[FON].get("checked_at_utc"),source_update_time="unknown"))
        if possible:
            row["fonbet_identity_review"]=possible
        matched=[link for h,a,link in links if same(row["home"],row["away"],h,a) or same(*names,h,a)]
        if len(matched)==1:
            applicable[matched[0]]=row
        elif matched:
            row["singlebet_identity_review"]=matched
        if not matched:
            row["singlebet_note"]="No unique exact alias match in public index; try league / match pages or another source."
    pages=pages if pages is not None else parallel(applicable)
    for link,row in applicable.items():
        r=pages.get(link,{})
        page=Page(r.get("body",""))
        if sb_page_ok(page,row,row["live_names"]):
            q=sb_quotes(page.text)
            if q:
                row["quotes"].append(dict(source=link,checked_at_utc=r.get("checked_at_utc"),source_update_time="unknown",
                                          quotes=q,market_state="public prematch",identity_requires_review=True))
                continue
        row["singlebet_note"]="Page missing, kickoff mismatch, or no open prices: "+str(r.get("error",""))
    return {"date":date,"snapshot_kind":"historical_test" if initial is not None else "live_read",
            "checked_at_utc":now.isoformat(),"fixtures":rows,
            "sources":{url:{k:v for k,v in r.items() if k!="body"} for url,r in sources.items()},
            "notice":"Evidence only. Confirm teams, league and schedule; refresh injuries. Missing price is not estimated. Only use actual open markets."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--date",required=True);p.add_argument("--offer",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if dt.datetime.now(SAR).date().isoformat()!=args.date:
        p.error("Live snapshot can only be fetched for today's Sarajevo date")
    result=collect(args.offer.read_text(encoding="utf-8"),args.date)
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False,default=str)+"\n",encoding="utf-8")
    print(json.dumps({"fixtures":len(result["fixtures"]),"priced":sum(bool(r["quotes"]) for r in result["fixtures"]),"output":str(args.output)}))
if __name__=="__main__":
    main()
