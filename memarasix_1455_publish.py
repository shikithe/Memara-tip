#!/usr/bin/env python3
"""One-time GitHub publisher. Fail closed: no invented odds, no stale matches, no overwrites."""
import hashlib, json, os, sys, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from memarasix_verified_quotes import verified_candidates
from memarasix_approval_gate import check_files

ROOT=Path(__file__).resolve().parent
UTC=timezone.utc
def dt(v):
    return datetime.fromisoformat(v.replace("Z","+00:00")).astimezone(UTC)
def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
def audit(reason, extra=None):
    result={"timestamp_utc":datetime.now(UTC).isoformat(),"status":"blocked","reason":reason,**(extra or {})}
    Path("memarasix-1455-audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False))
    return 0
def remote(path):
    url="https://raw.githubusercontent.com/shikithe/Slavojka/main/"+path
    req=urllib.request.Request(url,headers={"User-Agent":"MemaraSix-1455-GitHub-Publisher","Cache-Control":"no-cache"})
    with urllib.request.urlopen(req,timeout=35) as r:
        return json.loads(r.read())
def publication_clock_allowed(local, ready_sync_late=False):
    clock=local.strftime("%H:%M")
    return ("12:00"<=clock<="12:30" or
            (ready_sync_late and "12:30"<clock<"23:00"))


def digest_active(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,
                                     separators=(",",":")).encode("utf-8")).hexdigest()


def valid_ready_receipt(root, day, offer):
    # Never use the extended publication window without a real, matching
    # source snapshot that MemaraSix previously synchronized successfully.
    try:
        receipt=load(root/"listasix-data/sync-receipt.json")
        active=load(root/"listasix-data/active-list.json")
        return (receipt.get("date")==day and
                receipt.get("active_sha256")==digest_active(active) and
                receipt.get("active_sha256")==digest_active(offer))
    except (OSError,ValueError,TypeError,KeyError):
        return False



def publish_nba_c(checked, now, local):
    """Technical publisher only: AI separately approves two NBA players and their source quotes."""
    data=load(ROOT/"data.json")
    current=local.date().isoformat()
    if data.get("date")!=current and not data.get("settled",False):
        return audit("Bank from prior day is unsettled; no NBA C stake permitted")
    same_day=data.get("date")==current
    existing=list(data.get("tickets",[])) if same_day else []
    if any(t.get("id")=="C" for t in existing):
        return audit("NBA ticket C already published today")
    bank=float(data.get("bank_before",data.get("bank_after",0)) if same_day else data.get("bank_after",0))
    if bank<=0: return audit("Invalid bank for NBA C")
    budget=round(bank*.1,2)
    spent_before=round(sum(float(t.get("stake",0)) for t in existing),2)
    approval=load(ROOT/"memarasix-1455-approved.json")
    # Explicit one-day user-approved exception only: 21 Nov 2026 manual C,
    # stake 2% of the original day's bank, even if A/B used the prior 10% allocation.
    manual_c_2pct=(current in ("2026-11-21", "2026-11-22") and
        approval.get("manual_c_stake_override")==f"{current}_2pct_bank_start" and
        len(approval.get("tickets",[]))==1 and
        approval["tickets"][0].get("id")=="C")
    stake=round(bank*.02,2) if manual_c_2pct else round(bank*.015,2)
    if stake<=0 or (not manual_c_2pct and spent_before+stake>budget+0.001):
        return audit("NBA C exceeds remaining daily stake budget")
    matches=checked["verified_matches"]
    item={"id":"C","label":"NBA · DVA IGRAČA","matches":matches,
          "odds":round(checked["combined_odds"],2),"stake":stake,
          "status":"objavljen","payout":0,
          "analysis":load(ROOT/"memarasix-1455-approved.json")["tickets"][0]["analysis"],
          "scout_analysis":load(ROOT/"memarasix-1455-approved.json")["tickets"][0].get("scout_analysis")}
    balance=round(float(data.get("bank_after",0))-stake,2)
    if balance<0: return audit("Insufficient bank balance")
    statuses=dict(data.get("pending_ticket_statuses",{})) if same_day else {}
    statuses["C"]="objavljen"
    data.update({"date":current,"published":data.get("published") if existing else local.strftime("%d.%m.%Y. u %H:%M (Europe/Sarajevo)"),
          "published_at_utc":data.get("published_at_utc") if existing else now.isoformat(),
          "publication_type":"independent_ai_approved_github_nba_c",
          "bank_before":bank,"daily_budget":budget,
          "daily_stake":round(spent_before+stake,2),
          "bank_after_stakes":round(bank-spent_before-stake,2),"bank_after":balance,
          "tickets":existing+[item],"settled":False,"provisional":False,
          "pending_ticket_statuses":statuses,"odds_verified":False,
          "odds_verification_note":"AI selected publicly displayed bookmaker comparison quotes; not independently refreshed by GitHub or confirmed in individual bookmaker accounts.",
          "analysis_status":"Two AI-approved NBA player-point selections; quote validity is AI responsibility"})
    tmp=ROOT/"data.json.tmp"
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(ROOT/"data.json")
    audit_result={"timestamp_utc":now.isoformat(),"status":"published","tickets":["C"],
                  "nba_player_count":2,"combined_odds":item["odds"],"daily_stake_added":stake}
    Path("memarasix-1455-audit.json").write_text(json.dumps(audit_result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit_result,ensure_ascii=False))
    return 0

def main():
    now=datetime.now(UTC)
    local=now.astimezone(ZoneInfo("Europe/Sarajevo"))
    # Event-driven: no publication clock. The independent AI approval commit
    # triggers GitHub, and the receipt / kickoffs / odds decide eligibility.
    try:
        checked=check_files(ROOT,now)
    except ValueError as exc:
        return audit("Independent AI approval or confirmed ListaSix sync missing",
                     {"detail":str(exc)[:240]})
    if checked.get("nba_c"):
        return publish_nba_c(checked,now,local)
    data=load(ROOT/"data.json")
    if data.get("date")!=local.date().isoformat():
        # Prior settled day remains the bank source until the first daily publication.
        if data.get("date", "")>local.date().isoformat() or not data.get("settled",False):
            return audit("Previous day not settled or data.json date is in the future")
    # Preserve previously published tickets; allow another approved ID the same day.
    same_day=data.get("date")==local.date().isoformat()
    existing=list(data.get("tickets",[])) if same_day else []
    existing_ids={t.get("id") for t in existing}
    # Use current ListaSix data directly; never trust a stale imported local copy.
    try:
        offer=remote("shared/active-list.json")
        history=remote("shared/agent/history-h2h.json")
    except Exception as exc:
        return audit("Current ListaSix data unavailable; stale local copies are forbidden",
                     {"detail":str(exc)[:200]})
    if offer.get("date")!=local.date().isoformat() or history.get("date")!=offer.get("date"):
        return audit("Offer and history dates mismatch or stale")
    if not valid_ready_receipt(ROOT,local.date().isoformat(),offer):
        return audit("Publisher source differs from synchronized and AI-approved ListaSix snapshot")
    if checked["source_active_sha256"]!=digest_active(offer):
        return audit("AI approval snapshot differs from current ListaSix snapshot")
    if not offer.get("publication_allowed") or dt(offer["expires_at"])<=now:
        return audit("Offer not publication-allowed or expired")
    if not history.get("leagues") or not history.get("fixtures"):
        return audit("History lacks populated leagues/fixtures")
    if not offer.get("fixtures"):
        return audit("Current ListaSix has no valid fixtures")
    try:
        provider=remote("shared/kvoter/provider-offers.json")
        reconciled=remote("shared/kvoter/matched_fixtures.json")
    except Exception as exc:
        return audit("Cannot independently verify bookmaker offers",{"detail":str(exc)[:200]})
    offers=provider.get("offers",[])
    if not offers:
        return audit("No bookmaker offers")
    if not reconciled.get("fixtures"):
        return audit("Kvoter has no verified provider/ESPN match records")
    # Incomplete ESPN team form must not mechanically veto a separately
    # researched and explicitly approved ticket.  Kvoter still verifies each
    # exact ESPN fixture, real provider event, bookmaker, market and price.
    # The independent AI approval process owns form/injury/context assessment.
    candidates=verified_candidates(offer,history,reconciled,provider,now,dt,min_form=0)
    print(json.dumps({"VERIFIED_ALIAS_CANDIDATES":len(candidates),
                      "matched_fixtures":len(reconciled["fixtures"]),
                      "provider_offers":len(offers)},ensure_ascii=False))
    # GitHub owns the publication write. A separate independently reviewed AI selection
    # is required; raw bookmaker consensus is not itself a reliable prediction.
    approval=ROOT/"memarasix-1455-approved.json"
    if not approval.exists():
        return audit("No independently reviewed A/B/C selection file; never auto-bet from market odds alone",
                     {"verified_fixture_matches":len(reconciled["fixtures"]),"eligible_market_quotes":len(candidates),
                      "required_file":approval.name})
    approved=load(approval)
    if (approved.get("date")!=local.date().isoformat() or not approved.get("tickets")
            or approved.get("approval_source")!="chatgpt_ai_analyst"
            or not approved.get("publication_allowed")):
        return audit("AI approval has wrong date, missing tickets, or is not authorized")
    # A, B and C are independent; reject only the ticket that fails validation.
    approved_ids=[t.get("id") for t in approved["tickets"]]
    if len(approved_ids)!=len(set(approved_ids)):
        return audit("Duplicate approved ticket IDs")
    selected=[]
    rejected={}
    used={leg.get("fixture_id") for t in existing for leg in t.get("matches",[]) if leg.get("fixture_id")}
    used.update((leg.get("home"),leg.get("away"),leg.get("start_utc",leg.get("datetime")))
                for t in existing for leg in t.get("matches",[]) if leg.get("home") and leg.get("away"))
    for ticket in approved["tickets"]:
        tid=ticket.get("id")
        if tid in existing_ids:
            rejected[tid]="Already published today"
            continue
        if tid not in ("A","B","C"):
            rejected[str(tid)]="Unknown ticket ID"
            continue
        legs=ticket.get("matches",[])
        if not legs:
            rejected[tid]="No approved matches"
            continue
        if not isinstance(ticket.get("analysis"),str) or len(ticket["analysis"].strip())<40:
            rejected[tid]="No substantive independent AI analysis on approved ticket"
            continue
        verified=[]
        problem=None
        for leg in legs:
            fid=leg.get("fixture_id")
            possible=[c for c in candidates if c["fixture_id"]==fid and c["pick"]==leg.get("pick")
                      and c["bookmaker"]==leg.get("bookmaker")]
            if not possible:
                problem="No verified matching bookmaker quote"
                break
            compatible=[c for c in possible if abs(float(leg.get("odd",0))-c["odd"])<=0.01]
            if not compatible:
                problem="Approved odds differ from verified quote"
                break
            c=compatible[0]
            signature=(c["home"],c["away"],c["start_utc"])
            if fid in used or signature in used or any(v["fixture_id"]==fid for v in verified):
                problem="Repeated fixture across tickets"
                break
            if tid=="B" and c["pick"]!="3+":
                problem="Ticket B requires Over 2.5"
                break
            verified.append(c)
        if problem:
            rejected[tid]=problem
            continue
        total=1.0
        for c in verified: total*=c["odd"]
        if tid in ("A","B") and not 2.0<=total<=3.0:
            rejected[tid]="A/B combined odds outside 2–3"
            continue
        if tid=="C":
            rejected[tid]="C must use NBA player-points approval path"
            continue
        selected.append({"id":tid,"matches":verified,"odds":round(total,2),
                         "analysis":ticket.get("analysis","Independently reviewed ListaSix selection"),
                         "label":{"A":"GLAVNI TIKET","B":"GOLOVI","C":"KEŠ KOLICA"}[tid]})
        for c in verified:
            used.add(c["fixture_id"])
            used.add((c["home"],c["away"],c["start_utc"]))
    if not selected:
        return audit("No new eligible approved tickets",{"rejected":rejected})
    bank=float(data.get("bank_before",data.get("bank_after",0)) if same_day else data.get("bank_after",0))
    if bank<=0: return audit("Invalid bank")
    budget=round(bank*.1,2)
    shares={"A":.65,"B":.25,"C":.10}
    # The two approved A/B tickets may share the whole 10% budget only
    # when published together, with no C and no earlier tickets.
    if not existing and {x["id"] for x in selected}=={"A","B"}:
        shares={"A":.70,"B":.30,"C":.10}
    already_spent=round(sum(float(t.get("stake",0)) for t in existing),2)
    remaining=round(budget-already_spent,2)
    if remaining<0: return audit("Existing stakes exceed daily budget")
    accepted=[]
    spent=0.0
    for t in selected:
        stake=round(budget*shares[t["id"]],2)
        if stake<=0 or round(spent+stake,2)>remaining:
            rejected[t["id"]]="Insufficient remaining daily stake budget"
            continue
        t.update({"stake":stake,"status":"objavljen","payout":0})
        spent=round(spent+stake,2)
        accepted.append(t)
    if not accepted:
        return audit("No approved ticket fits remaining daily budget",{"rejected":rejected})
    balance=round((float(data.get("bank_after",0)) if same_day else bank)-spent,2)
    if balance<0: return audit("Insufficient balance")
    statuses=dict(data.get("pending_ticket_statuses",{})) if same_day else {}
    reasons=dict(data.get("pending_ticket_reasons",{})) if same_day else {}
    for t in accepted:
        statuses[t["id"]]="objavljen"
        reasons[t["id"]]=""
    for tid,reason in rejected.items():
        if tid not in existing_ids:
            statuses[tid]="nije odobren"
            reasons[tid]=reason
    data.update({"date":local.date().isoformat(),
      "published":data.get("published") if existing else local.strftime("%d.%m.%Y. u %H:%M (Europe/Sarajevo)"),
      "published_at_utc":data.get("published_at_utc") if existing else now.isoformat(),
      "publication_type":"independent_verified_github",
      "bank_before":bank,"daily_budget":budget,
      "daily_stake":round(already_spent+spent,2),"bank_after_stakes":balance,
      "bank_after":balance,"tickets":existing+accepted,"settled":False,"provisional":False,
      "pending_ticket_statuses":statuses,"pending_ticket_reasons":reasons,
      "odds_verified":True,"analysis_status":"Independent verified ticket publication",
      "selection_method":"Each approved ticket independently checked"})
    result={"timestamp_utc":now.isoformat(),"status":"published",
            "tickets":[t["id"] for t in accepted],"rejected":rejected,
            "daily_stake_added":spent,"bank_after_stakes":balance}
    Path("memarasix-1455-audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False))
    tmp=ROOT/"data.json.tmp"
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(ROOT/"data.json")
    return 0
if __name__=="__main__":
    sys.exit(main())
