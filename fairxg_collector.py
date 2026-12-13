import re,json,datetime,pathlib
from urllib.parse import urljoin
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
URL="https://fairxg.com/predictions/today/football"
LEAGUES={"Premier League":"eng.1","La Liga":"esp.1","Bundesliga":"ger.1","Serie A":"ita.1","Ligue 1":"fra.1","Primeira Liga":"por.1","Eredivisie":"ned.1","Belgian Pro League":"bel.1","Pro League":"bel.1","Ekstraklasa":"pol.1","Slovak Super Liga":"svk.1","Serbian SuperLiga":"srb.1","Süper Lig":"tur.1","Champions League":"uefa.champions","Europa League":"uefa.europa","Conference League":"uefa.europa.conf"}
def over25(soup):
    text=" ".join(soup.stripped_strings)
    section=re.search(r"\bTotal goals\b(.*?)\bBoth teams to score\b",text,re.I|re.S)
    if not section: return None
    m=re.search(r"\bOver\s*2\.5\s*(\d{1,3})\s*%\s*(\d+\.\d+)",section[1],re.I)
    if not m: return None
    p,odd=int(m[1]),float(m[2])
    if not 0<p<=100 or odd<1: return None
    return p,odd

def kickoff(soup, day):
    # Only accept explicit timezone-aware timestamps; never guess the source timezone.
    candidates=[]
    for el in soup.select("time[datetime], [data-kickoff], [data-start-time], [data-start-utc], [itemprop=startDate]"):
        for attr in ("datetime","data-kickoff","data-start-time","data-start-utc","content"):
            if el.get(attr): candidates.append((el[attr],attr))
    def walk(obj):
        if isinstance(obj,dict):
            typ=obj.get("@type",[])
            if "SportsEvent" in ([typ] if isinstance(typ,str) else typ or []) and obj.get("startDate"):
                candidates.append((obj["startDate"],"SportsEvent.startDate"))
            for v in obj.values(): walk(v)
        elif isinstance(obj,list):
            for v in obj: walk(v)
    for script in soup.select('script[type="application/ld+json"]'):
        try: walk(json.loads(script.string or script.get_text()))
        except (ValueError,TypeError): pass
    valid={}
    for raw,source in candidates:
        try:
            dt=datetime.datetime.fromisoformat(str(raw).replace("Z","+00:00"))
            if dt.tzinfo is None or dt.astimezone(ZoneInfo("Europe/Sarajevo")).date()!=day: continue
            utc=dt.astimezone(datetime.timezone.utc).isoformat()
            valid[utc]=source
        except (ValueError,TypeError): continue
    if len(valid)!=1: return None,None
    return next(iter(valid.items()))

def main():
    now=datetime.datetime.now(ZoneInfo("Europe/Sarajevo"))
    day=now.date()
    session=requests.Session()
    session.mount("https://",HTTPAdapter(max_retries=Retry(total=3,backoff_factor=2,status_forcelist=[429,500,502,503,504])))
    response=session.get(URL,timeout=40)
    response.raise_for_status()
    soup=BeautifulSoup(response.text,"html.parser")
    rows={}
    for a in soup.select("a[href]"):
        t=" ".join(a.stripped_strings)
        match=re.search(r"(\d{2}-\d{2})\s+(.+?)\s+(\d+)%\s*(\d+\.\d+)\s+(\d+)%\s*(\d+\.\d+)\s+(\d+)%\s*(\d+\.\d+)\s+(\d+)%\s*xG\s*(\d+\.\d+)\s+(\d+)%\s*(\d+\.\d+)",t)
        if not match or match[1]!=day.strftime("%m-%d"): continue
        label=match[2]
        league=next((x for x in sorted(LEAGUES,key=len,reverse=True) if label.endswith(" "+x)),None)
        if not league: continue
        p=[int(match[i]) for i in (3,5,7)]
        if not 98<=sum(p)<=102: continue
        def market(prob,odd=None):
            return {"fairxg_probability_pct":prob,"fair_odds":odd if odd is not None else round(100/prob,3) if prob else None,"bookmaker_odds":None}
        markets={k:market(v,float(match[i])) for k,v,i in zip(("1","X","2"),p,(4,6,8))}
        markets.update({"1X":market(round(100*(p[0]+p[1])/sum(p),2)),"X2":market(round(100*(p[1]+p[2])/sum(p),2)),"3+":market(int(match[9])),"GG":market(int(match[11]),float(match[12]))})
        if LEAGUES[league]=="uefa.europa.conf": markets={k:markets[k] for k in ("3+","GG")}
        rows[a["href"]]={"source_fixture":a["href"],"fixture_label_raw":label[:-len(league)].strip(),"league":LEAGUES[league],"date":str(day),"start_utc":None,"xg_total":float(match[10]),"markets":markets}
    if not rows: raise RuntimeError("No dated rows parsed; existing offer preserved")
    for row in rows.values():
        row["markets"]["3+"]["fair_odds_source"]="calculated_from_rounded_fairxg_probability"
        try:
            detail=session.get(urljoin(URL,row["source_fixture"]),timeout=15)
            detail.raise_for_status()
            detail_soup=BeautifulSoup(detail.text,"html.parser")
            direct=over25(detail_soup)
            if direct:
                prob,odd=direct
                row["markets"]["3+"].update({"fairxg_probability_pct":prob,"fair_odds":odd,"fair_odds_source":"fairxg_direct_total_goals"})
            start,source=kickoff(detail_soup,day)
            row["start_utc"]=start
            row["kickoff_source"]=source
            row["start_sarajevo"]=datetime.datetime.fromisoformat(start).astimezone(ZoneInfo("Europe/Sarajevo")).isoformat() if start else None
        except requests.RequestException as exc:
            row["kickoff_error"]=str(exc)
    print("Verified kickoffs:",sum(bool(row["start_utc"]) for row in rows.values()),"/",len(rows))
    folder=pathlib.Path("ponuda");folder.mkdir(exist_ok=True)
    path=folder/f"{day}.fairxg-candidate.json"
    data={"date":str(day),"source":URL,"fetched_at":now.isoformat(),"status":"incomplete_unverified","analysis_ready":False,"fixture_count":len(rows),"direct_over25_count":sum(row["markets"]["3+"]["fair_odds_source"]=="fairxg_direct_total_goals" for row in rows.values()),"kickoff_verified_count":sum(bool(row["start_utc"]) for row in rows.values()),"league_counts":{league:sum(row["league"]==league for row in rows.values()) for league in sorted(set(LEAGUES.values()))},"fixtures":list(rows.values()),"limitations":["Raw team labels; bookmaker prices not collected; unresolved kickoffs remain null","League coverage not independently verified"]}
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Saved {len(rows)} candidate rows to {path}")
if __name__=="__main__": main()
