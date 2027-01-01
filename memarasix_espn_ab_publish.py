#!/usr/bin/env python3
"""Validate and publish independently researched, virtual football A/B tickets."""
import json
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from football_identity import football_fixture, identity, norm
from football_scores_livescore import DIRECT_LEAGUES
from football_scores_livescore import LEAGUES as LIVESCORE_LEAGUES

SAR = ZoneInfo("Europe/Sarajevo")
APPROVAL = "memarasix-football-ai-approved.json"
CENT = Decimal("0.01")
LEAGUES = frozenset(("eng.1","eng.2", "esp.1", "ger.1", "ita.1", "fra.1", "por.1",
                     "ned.1", "bel.1", "pol.1", "svk.1", "srb.1", "tur.1",
                     "uefa.champions", "uefa.europa", "uefa.europa.conf")) | DIRECT_LEAGUES
# 12 remains supported by historical score settlement, not by new A approvals.
MARKETS = {"A": {"1", "X", "2", "1X", "X2", "2+", "3+", "GG"}, "B": {"3+"}}

def utc(value):
    v = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if v.tzinfo is None:
        raise ValueError("timestamp must contain timezone")
    return v.astimezone(timezone.utc)

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def write(path, obj):
    dest = Path(path)
    temp = dest.with_name(dest.name + ".tmp")
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(dest)

def number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid numeric value") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("invalid numeric value")
    return result

def fixture_keys(match):
    home, away, _, _ = identity(match)
    keys = set()
    if match.get("fixture_id"):
        keys.add(("id", match["fixture_id"]))
    if home and away:
        keys.add(("teams", norm(home), norm(away)))
    return keys

def valid_text(value):
    return isinstance(value, str) and bool(value.strip())

def validate_leg(match, tid, now, approved_at, start, end):
    if not isinstance(match, dict):
        raise ValueError("invalid football leg")
    home, away, provider_league, _ = identity(match)
    if (match.get("sport") == "basketball"
            or not all(valid_text(value) for value in (home, away, match.get("fixture_id")))
            or not norm(home) or not norm(away) or norm(home) == norm(away)
            or match.get("league") not in LEAGUES
            or (provider_league and provider_league != match["league"])):
        raise ValueError("missing fixture identity or unsupported league")
    provider, _, event_id = football_fixture(match)
    if match["league"] in DIRECT_LEAGUES and provider != "livescore":
        raise ValueError("this league requires a LiveScore football fixture ID")
    if provider == "livescore":
        if match["league"] not in LIVESCORE_LEAGUES:
            raise ValueError("this league is not tracked by LiveScore")
        if match.get("event_id") is not None and str(match["event_id"]) != event_id:
            raise ValueError("event_id does not match the LiveScore fixture ID")
    if match.get("pick") not in ({"2+"} if tid == "C" else MARKETS[tid]):
        raise ValueError(f"invalid market for ticket {tid}")
    if tid != "C" and match["league"] == "uefa.europa.conf" and match.get("pick") not in {"3+", "GG"}:
        raise ValueError("invalid market for UEFA Conference League: only 3+ and GG")
    kickoff = utc(match.get("start_utc") or match.get("datetime"))
    if not start <= kickoff < end:
        raise ValueError("kickoff outside the daily offer")
    if kickoff <= max(now, approved_at) + timedelta(minutes=20):
        raise ValueError("kickoff must be more than 20 minutes away")
    if kickoff < datetime.combine(start.date(), time(14), SAR):
        raise ValueError("kickoff must be at or after 14:00 Europe/Sarajevo")

    price = number(match.get("odd"))
    if price <= 1 or (tid != "C" and price > 3):
        raise ValueError("invalid decimal odds")
    source = urlparse(match.get("source") or "")
    if source.scheme not in ("http", "https") or not source.hostname:
        raise ValueError("missing quote source URL")
    checked_at = utc(match.get("quote_checked_at_utc"))
    if not start <= checked_at <= approved_at or checked_at >= kickoff:
        raise ValueError("invalid quote check timestamp")
    probability = number(match.get("final_probability_pct"))
    if not 0 < probability <= 100 or not valid_text(match.get("analysis")):
        raise ValueError("missing independent probability or leg analysis")
    odds_type = match.get("odds_type", "bookmaker")
    bookmaker = match.get("bookmaker")
    if odds_type == "bookmaker":
        if not valid_text(bookmaker):
            raise ValueError("bookmaker name is required for a bookmaker quote")
    elif odds_type == "fairxg_fair":
        if bookmaker or not (source.hostname == "fairxg.com" or source.hostname.endswith(".fairxg.com")):
            raise ValueError("FairXG fair odds must link to FairXG and omit bookmaker")
    elif odds_type == "model_fair":
        quoted_probability = number(match.get("fair_probability_pct"))
        if (bookmaker or not valid_text(match.get("probability_model"))
                or not 0 < quoted_probability <= 100
                or abs(price - Decimal(100) / quoted_probability) > CENT / 2):
            raise ValueError("model fair odds must document their model and match its probability")
    else:
        raise ValueError("unknown odds type")
    return dict(match, odds_type=odds_type), price

def daily_limits(opening_bank):
    daily_cap = (opening_bank * Decimal("0.10")).quantize(CENT, rounding=ROUND_FLOOR)
    c_reserve = (opening_bank * Decimal("0.015")).quantize(CENT, rounding=ROUND_CEILING)
    return daily_cap, c_reserve

def verify(approval, feed, current, now):
    """Validate the approval contract without depending on the legacy feed."""
    local_date = now.astimezone(SAR).date()
    today = local_date.isoformat()
    if approval.get("date") != today:
        raise ValueError("approval is not for today")
    if approval.get("approval_source") != "chatgpt_ai_analyst" or approval.get("publication_allowed") is not True:
        raise ValueError("AI approval is missing")
    approved_at = utc(approval["approved_at_utc"])
    start = datetime.combine(local_date, time(9), SAR)
    end = datetime.combine(local_date + timedelta(days=1), time(9), SAR)
    publication_start = start
    deadline = datetime.combine(local_date, time(13), SAR)
    if approval.get("publication_mode") == "scheduled_1300":
        publication_start = deadline
        deadline = publication_start + timedelta(minutes=15)
        end = datetime.combine(local_date + timedelta(days=1), time.min, SAR)
    elif today in {"2026-12-02", "2026-12-04", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13", "2026-12-14", "2026-12-17", "2026-12-23", "2026-12-27", "2027-01-01"} and approval.get("publication_override") == f"user_requested_{today}":
        deadline = datetime.combine(local_date, time.max, SAR)
    if not start <= approved_at <= now or approved_at > deadline:
        raise ValueError("invalid approval timestamp")
    tickets = approval.get("tickets")
    if not isinstance(tickets, list) or not tickets:
        raise ValueError("no approved A/B tickets")
    same_day = current.get("date") == today
    existing = current.get("tickets", []) if same_day else []
    existing_ab = [t for t in existing if t.get("id") in MARKETS and t.get("matches")]
    ids = {t["id"] for t in existing_ab}
    used = {key for t in existing_ab for match in t["matches"] for key in fixture_keys(match)}
    seen = set()
    selections = []
    for ticket in tickets:
        if not isinstance(ticket, dict):
            raise ValueError("malformed approved ticket")
        tid = ticket.get("id")
        if tid not in ("A", "B") or tid in seen:
            raise ValueError("duplicate or invalid ticket identifier")
        seen.add(tid)
        if tid in ids:
            continue
        if not publication_start <= now <= deadline:
            raise ValueError(f"publication window is {publication_start:%H:%M}–{deadline:%H:%M} Europe/Sarajevo")
        if not isinstance(ticket.get("matches"), list) or len(ticket["matches"]) != 2:
            raise ValueError("approved ticket must have exactly two matches")
        if not valid_text(ticket.get("analysis")):
            raise ValueError("missing AI analysis")
        combined = Decimal(1)
        matches = []
        for leg in ticket["matches"]:
            match, price = validate_leg(leg, tid, now, approved_at, start, end)
            keys = fixture_keys(match)
            if keys & used:
                raise ValueError("a fixture cannot appear twice across A/B")
            used.update(keys)
            matches.append(match)
            combined *= price
        low, high = (Decimal("1.70"), Decimal("2.00")) if tid == "A" else (Decimal("2.00"), Decimal("3.00"))
        if not low <= combined <= high:
            raise ValueError(f"combined odds must be between {low} and {high} for {tid}")
        if any(m["odds_type"] != "bookmaker" for m in matches):
            raise ValueError("A/B require actual bookmaker prices")
        if len({m["bookmaker"].strip().casefold() for m in matches}) != 1:
            raise ValueError("both legs must use the same bookmaker")
        for m in matches:
            if number(m["final_probability_pct"]) * number(m["odd"]) <= 100:
                raise ValueError("each leg must exceed its break-even probability")
        joint_pct = number(matches[0]["final_probability_pct"]) * number(matches[1]["final_probability_pct"]) / 100
        if joint_pct * combined <= 100:
            raise ValueError("ticket must exceed its break-even probability")
        if abs(number(ticket.get("combined_odds")) - combined) > CENT / 2:
            raise ValueError("submitted combined odds do not match the two legs")
        item = dict(ticket, matches=matches, combined_odds=float(combined))
        item["joint_probability_pct_if_independent"] = float(joint_pct)
        item.pop("odds", None)
        item.setdefault("label", {"A": "FIXEVI", "B": "GOLOVI 3+"}[tid])
        selections.append(item)
    return selections

def publish(root=Path("."), now=None, feed=None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(SAR).date().isoformat()
    current = read(root/"data.json")
    approval = read(root/APPROVAL)
    same_day = current.get("date") == today
    if not same_day:
        if current.get("date", "") > today or not current.get("settled", False):
            raise ValueError("prior bank not settled or future-dated")
        if current.get("tickets"):
            raise ValueError("prior tickets must be archived by daily rollover first")
    selections = verify(approval, None, current, now)
    if not selections:
        return {"status":"no_update", "reason":"A/B already published"}
    existing = list(current.get("tickets", [])) if same_day else []
    selected_ids = {t["id"] for t in selections}
    existing = [t for t in existing if t.get("id") not in selected_ids]
    opening_bank = number(current.get("bank_before", current["bank_after"]) if same_day else current["bank_after"])
    balance = number(current["bank_after"])
    if opening_bank <= 0 or balance <= 0:
        raise ValueError("invalid bank")
    # The user's bank rule reserves 1.5% of the starting daily bank for C.
    # A/B may spend at most 8.5% together; never absorb C's reserve.
    daily_cap, nba_reserve = daily_limits(opening_bank)
    football_budget = max(Decimal(0), daily_cap - nba_reserve)
    spent = sum((number(t.get("stake", 0)) for t in existing), Decimal(0))
    spent_ab = sum((number(t.get("stake", 0)) for t in existing if t.get("id") in MARKETS), Decimal(0))
    base = (opening_bank - spent).quantize(CENT)
    if same_day and "bank_after_stakes" in current and number(current["bank_after_stakes"]) != base:
        raise ValueError("existing bank after stakes does not reconcile")
    # Preserve historic A:B 65:25 ratio, scaled proportionally into 8.5%.
    stake_a = (football_budget * 65 / 90).quantize(CENT)
    stakes = {"A": stake_a, "B": football_budget - stake_a}
    added = Decimal(0)
    for t in selections:
        stake = stakes[t["id"]]
        if (stake <= 0
                or spent_ab + added + stake > football_budget
                or spent + added + stake > daily_cap
                or balance < added + stake):
            raise ValueError("insufficient A/B stake budget; NBA C reserve protected")
        t.update({"stake": float(stake), "status": "objavljen", "payout": 0})
        added += stake
    statuses = dict(current.get("pending_ticket_statuses", {})) if same_day else {}
    reasons = dict(current.get("pending_ticket_reasons", {})) if same_day else {}
    for t in selections:
        statuses[t["id"]] = "objavljen"
        reasons[t["id"]] = ""
    current.update({
        "date": today,
        "published": current.get("published") if existing else now.astimezone(SAR).strftime("%d.%m.%Y. u %H:%M (Europe/Sarajevo)"),
        "published_at_utc": current.get("published_at_utc") if existing else now.isoformat(),
        "publication_type": "independent_ai_fairxg_direct_github_publisher",
        "bank_before": float(opening_bank), "daily_budget": float(daily_cap),
        "football_ab_budget": float(football_budget), "reserved_nba_c_budget": float(nba_reserve),
        "daily_stake": float((spent + added).quantize(CENT)),
        "bank_after": float((balance - added).quantize(CENT)),
        "bank_after_stakes": float(base - added),
        "tickets": existing + selections, "settled": False, "provisional": False,
        "analysis_status": "MemaraSix A/B · nezavisna analiza fudbalske ponude",
        "selection_method": "MemaraSix A/B · FairXG i alternativni izvori",
        "pending_ticket_statuses": statuses, "pending_ticket_reasons": reasons,
        "odds_verified": False,
        "odds_verification_note": "Vrsta i izvor kvote navedeni su uz svaki virtuelni tip."
    })
    write(root/"data.json", current)
    return {"status":"published", "tickets":[t["id"] for t in selections],
            "daily_stake_added": float(added), "bank_after_stakes": current["bank_after_stakes"]}

def main():
    try:
        result = publish()
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        result = {"status": "blocked", "reason": str(exc)[:280]}
    result["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
    write("memarasix-1455-audit.json", result)
    print(json.dumps(result, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
